from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from backend.regional_server import RegionalHandler
from backend.species_catalogue import (
    APPROVED, ROOT, RUNTIME, dump_yaml, load_yaml, merge_submission, runtime_bytes, runtime_payload, validate,
)
from backend.species_editor import Conflict, EditorStore


class SpeciesEditorRoutingTests(unittest.TestCase):
    def request(self, message, client="127.0.0.1"):
        handler = RegionalHandler.__new__(RegionalHandler)
        handler.server = SimpleNamespace(server_port=8000)
        handler.client_address = (client, 49500)
        handler.rfile = BytesIO(message)
        handler.wfile = BytesIO()
        handler.log_message = Mock()
        handler.editor_store = self.store
        handler.handle_one_request()
        headers, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        self.assertIn(b"Content-Type: application/json", headers)
        return int(headers.split()[1]), json.loads(body)

    def setUp(self):
        self.store = Mock()
        self.store.read.return_value = {"revision": "current"}
        self.store.apply.return_value = {"issues": []}

    def test_normal_server_routes_editor_on_both_local_addresses(self):
        for host in ("localhost", "127.0.0.1"):
            with self.subTest(host=host):
                request = f"GET /api/species-editor HTTP/1.1\r\nHost: {host}:8000\r\n\r\n"
                self.assertEqual(self.request(request.encode()), (200, {"revision": "current"}))

        self.assertEqual(self.request(
            b"POST /api/species-editor/validate HTTP/1.1\r\nHost: localhost:8000\r\n"
            b"Origin: http://localhost:8000\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
        ), (200, {"issues": []}))
        self.store.apply.assert_called_once_with("validate", {})

    def test_editor_blocks_remote_clients_and_cross_origin_writes(self):
        get = b"GET /api/species-editor HTTP/1.1\r\nHost: localhost:8000\r\n\r\n"
        self.assertEqual(self.request(get, client="192.0.2.1")[0], 403)
        self.assertEqual(self.request(
            b"POST /api/species-editor/validate HTTP/1.1\r\nHost: localhost:8000\r\n"
            b"Origin: http://example.invalid\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
        )[0], 403)
        self.store.read.assert_not_called()
        self.store.apply.assert_not_called()


class SpeciesCatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.approved = load_yaml(APPROVED.read_text(encoding="utf-8"))
        cls.submission = load_yaml((ROOT / "docs/species_contributor_example.yaml").read_text(encoding="utf-8"))

    def test_approved_yaml_rebuilds_the_runtime_file(self):
        self.assertEqual(validate(self.approved), [])
        self.assertEqual(runtime_bytes(self.approved), RUNTIME.read_bytes())

    def test_contributor_updates_keep_omitted_fields_and_runtime_order(self):
        draft = merge_submission(self.approved, self.submission)
        self.assertEqual(validate(draft), [])
        oak = next(record for record in draft["species"] if record["id"] == "FL_002")
        approved_oak = next(record for record in self.approved["species"] if record["id"] == "FL_002")
        self.assertEqual(oak["name"], {"nl": "Zomereik", "en": "Pedunculate oak"})
        self.assertEqual(oak["dispersal_class"], approved_oak["dispersal_class"])
        self.assertIn("MN_009", [record["id"] for record in draft["resources"]])
        self.assertEqual(
            [record["Species_ID"] for record in runtime_payload(draft)["species"]],
            [record["Species_ID"] for record in runtime_payload(self.approved)["species"]],
        )

    def test_validation_reports_record_and_field(self):
        draft = merge_submission(self.approved, self.submission)
        records = {record["id"]: record for record in draft["species"]}
        records["FL_001"]["habitat"]["ranges"][0]["opt"] = 999
        records["FL_002"]["products"][0]["resource_id"] = "missing"
        records["FA_057"]["dependencies"][0]["targets"][0]["id"] = "FL_MISSING"
        paths = {issue["path"] for issue in validate(draft)}
        self.assertIn("species.FL_001.habitat.ranges.0", paths)
        self.assertIn("species.FL_002.products.0.resource_id", paths)
        self.assertIn("species.FA_057.dependencies.0.targets.0.id", paths)

    def test_duplicate_yaml_keys_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate YAML key"):
            load_yaml("species: []\nspecies: []\n")

    def test_product_links_require_existing_methods_with_matching_outputs(self):
        draft = deepcopy(self.approved)
        product = {
            "id": "lentil_seed", "name": "Dry lentils", "part": "Seed",
            "uses": [{"kind": "human_food"}], "food_id": "food.pulse",
            "production_system_ids": ["pulses"],
            "land_capability_ids": ["cultivable_fields"],
        }
        draft["species"][0]["products"] = [product]
        self.assertEqual(validate(draft), [])
        self.assertEqual(runtime_payload(draft)["species"][0]["products"], [product])
        product["production_system_ids"] = ["pulses", "pulses", "grain", "missing"]
        issues = validate(draft)
        self.assertCountEqual([issue["path"].rsplit(".", 1)[-1] for issue in issues], ["1", "2", "3"])
        product["land_capability_ids"] = ["wet_ground", "wet_ground", "unusable"]
        self.assertEqual(len([issue for issue in validate(draft) if ".land_capability_ids." in issue["path"]]), 2)

    def test_production_modes_project_confirmed_products_and_keep_cultivars_out_of_wild_ranges(self):
        payload = runtime_payload(self.approved)
        managed = {row["Species_ID"]: row for row in payload["production_species"]}
        self.assertEqual(set(managed), {"FL_243", "FL_244", "FL_245", "FL_249", "FL_250", "FL_251", "FL_252"})
        self.assertTrue(set(managed).isdisjoint(row["Species_ID"] for row in payload["species"]))
        self.assertEqual(managed["FL_249"]["products"][0]["production_mode_ids"], ["irrigated_rice_terrace"])
        self.assertEqual(managed["FL_243"]["products"][0]["production_mode_ids"], ["sluice_managed_fields"])
        for ident in ("FL_244", "FL_245"):
            self.assertEqual(managed[ident]["products"][0]["intercrop_group"], "floodplain_seed_mix")
        draft = deepcopy(self.approved)
        rice = next(row for row in draft["species"] if row["id"] == "FL_249")
        rice["products"][0]["production_mode_ids"].append("not_a_mode")
        self.assertIn("species.FL_249.products.0.production_mode_ids.1", {issue["path"] for issue in validate(draft)})

    def test_selective_publication_and_preview(self):
        with TemporaryDirectory() as directory:
            files = [Path(directory) / name for name in ("approved.yaml", "runtime.json", "draft.yaml", "preview.json")]
            # Use a minimal self-contained catalogue so this test can run on any approved release.
            baseline = deepcopy(self.approved)
            baseline["species"] = [record for record in baseline["species"] if record["id"] == "FL_001"]
            baseline["resources"] = []
            files[0].write_bytes(dump_yaml(baseline))
            files[1].write_bytes(runtime_bytes(baseline))
            store = EditorStore(*files)
            state = store.read()
            payload = {"revision": state["revision"], "draft": deepcopy(state["draft"])}
            payload["draft"]["species"][0]["name"]["nl"] = "Draft pine"
            payload["draft"]["species"].append({"id": "MA_999", "name": {"en": "Draft marine"}})

            store.apply("preview", payload)
            self.assertIn(b"Draft pine", files[3].read_bytes())
            self.assertNotIn(b"Draft pine", files[1].read_bytes())
            self.assertNotIn(b"MA_999", files[3].read_bytes())

            saved = store.apply("save", payload)
            with self.assertRaises(Conflict):
                store.apply("publish", payload | {"selected": ["FL_001"]})

            released = store.apply("publish", payload | {"revision": saved["revision"], "selected": ["FL_001"]})
            self.assertTrue(released["in_sync"])
            self.assertIn(b"Draft pine", files[1].read_bytes())
            self.assertNotIn(b"MA_999", files[0].read_bytes())
            self.assertIn(b"MA_999", files[2].read_bytes())


if __name__ == "__main__":
    unittest.main()
