from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from backend.regional_server import RegionalHandler
from backend.production_mode_guide import GUIDE, guide_bytes
from backend.species_catalogue import (
    APPROVED, ROOT, RUNTIME, dump_yaml, load_yaml, merge_submission, production_mode_registry, runtime_bytes,
    runtime_payload, validate, validate_production_modes,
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
        self.assertEqual(guide_bytes(self.approved), GUIDE.read_bytes())

    def test_mode_registry_rejects_overlapping_pools_and_invalid_parameters(self):
        registry = deepcopy(production_mode_registry())
        treatments = registry["modes"]["andean_bench"]["land_treatments"]
        registry["modes"]["andean_bench"]["pulse_rotation_treatment"] = "raised_beds"
        treatments["raised_beds"]["land_pool"] = treatments["fields"]["land_pool"]
        treatments["raised_beds"]["parameters"]["area_fraction"] = 1.1
        paths = {issue["path"] for issue in validate_production_modes(registry)}
        self.assertIn("modes.andean_bench.land_treatments.raised_beds.land_pool", paths)
        self.assertIn("modes.andean_bench.land_treatments.raised_beds.parameters.area_fraction", paths)
        self.assertIn("modes.andean_bench.pulse_rotation_treatment", paths)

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
        bean = next(row for row in payload["species"] if row["Species_ID"] == "FL_123")
        self.assertEqual(bean["products"][0]["food_id"], "food.pulse")
        self.assertEqual(bean["products"][0]["production_mode_ids"], ["baseline", "pulse_rotation"])
        managed = {row["Species_ID"]: row for row in payload["production_species"]}
        self.assertEqual(set(managed), {"FL_243", "FL_244", "FL_245", "FL_249", "FL_250", "FL_251", "FL_252"})
        self.assertTrue(set(managed).isdisjoint(row["Species_ID"] for row in payload["species"]))
        self.assertEqual(managed["FL_249"]["products"][0]["production_mode_ids"], ["irrigated_rice_terrace"])
        self.assertEqual(managed["FL_243"]["products"][0]["production_mode_ids"], ["sluice_managed_fields"])
        for ident in ("FL_244", "FL_245"):
            self.assertEqual(managed[ident]["products"][0]["intercrop_group"], "floodplain_seed_mix")
        draft = deepcopy(self.approved)
        rice = next(row for row in draft["species"] if row["id"] == "FL_249")
        rice["harvest_operations"][0]["production_mode_ids"].append("not_a_mode")
        self.assertIn("species.FL_249.harvest_operations.0.production_mode_ids.1", {issue["path"] for issue in validate(draft)})

    def test_shared_harvest_links_and_effort_are_validated(self):
        draft = deepcopy(self.approved)
        cattail = next(row for row in draft["species"] if row["id"] == "FL_243")
        self.assertEqual({product["harvest_operation_id"] for product in cattail["products"]}, {"cattail_rhizomes"})
        cattail["harvest_operations"][0]["effort_tier"] = 5
        cattail["products"][1]["production_system_ids"] = ["roots"]
        cattail["products"][1]["food_id"] = "food.root"
        paths = {issue["path"] for issue in validate(draft)}
        self.assertIn("species.FL_243.harvest_operations.0.effort_tier", paths)
        self.assertIn("species.FL_243.products.1.harvest_operation_id", paths)

    def test_livestock_operations_project_and_validate_feed_rates(self):
        payload = runtime_payload(self.approved)
        livestock = {row["Species_ID"]: row for row in payload["species"]
                     if any("livestock" in operation for operation in row.get("harvest_operations", []))}
        self.assertEqual(set(livestock), {"FA_006", "FA_015", "FA_016", "FA_055"})
        self.assertEqual(livestock["FA_015"]["products"][0]["food_id"], "food.terrestrial_meat")
        draft = deepcopy(self.approved)
        pig = next(row for row in draft["species"] if row["id"] == "FA_015")
        pig["harvest_operations"][0]["livestock"]["max_grain_fraction"] = 1.1
        self.assertIn("species.FA_015.harvest_operations.0.livestock.max_grain_fraction",
                      {issue["path"] for issue in validate(draft)})

    def test_upland_dairy_requires_a_mode_link_and_edible_product(self):
        payload = runtime_payload(self.approved)
        sheep = next(row for row in payload["species"] if row["Species_ID"] == "FA_016")
        cheese = next(row for row in sheep["products"] if row["food_id"] == "food.dairy")
        self.assertEqual(cheese["production_mode_ids"], ["upland_dairying"])
        self.assertEqual(cheese["nutrition"]["fat_kg_per_edible_kg"], 0.32)
        draft = deepcopy(self.approved)
        sheep = next(row for row in draft["species"] if row["id"] == "FA_016")
        sheep["harvest_operations"][1]["production_mode_ids"] = ["baseline"]
        sheep["harvest_operations"][1]["livestock"]["annual_forage_dry_kg_per_ewe"] = 0
        del sheep["products"][1]["post_harvest"]
        paths = {issue["path"] for issue in validate(draft)}
        self.assertIn("species.FA_016.harvest_operations.1.production_mode_ids", paths)
        self.assertIn("species.FA_016.harvest_operations.1.livestock.annual_forage_dry_kg_per_ewe", paths)
        self.assertIn("species.FA_016.products.1.post_harvest", paths)

    def test_product_nutrition_and_recovery_project_and_validate(self):
        payload = runtime_payload(self.approved)
        palm = next(row for row in payload["species"] if row["Species_ID"] == "FL_077")["products"][0]
        elder = next(row for row in payload["production_species"] if row["Species_ID"] == "FL_244")["products"][0]
        self.assertEqual(palm["post_harvest"]["harvest_to_food_fraction"], 0.10)
        self.assertEqual(elder["nutrition"]["fat_kg_per_edible_kg"], 0.25)
        draft = deepcopy(self.approved)
        bad_palm = next(row for row in draft["species"] if row["id"] == "FL_077")["products"][0]
        bad_palm["post_harvest"]["storage_survival"] = 1.1
        self.assertIn("species.FL_077.products.0.post_harvest.storage_survival",
                      {issue["path"] for issue in validate(draft)})

    def test_linseed_food_and_feed_share_gross_mass(self):
        payload = runtime_payload(self.approved)
        flax = next(row for row in payload["species"] if row["Species_ID"] == "FL_026")["products"][0]
        self.assertEqual(flax["production_mode_ids"], ["oilseed_fields"])
        self.assertEqual(flax["feed_recovery"]["name"], "Linseed press cake")
        draft = deepcopy(self.approved)
        bad_flax = next(row for row in draft["species"] if row["id"] == "FL_026")["products"][0]
        bad_flax["feed_recovery"]["dry_kg_per_kg_harvest"] = 0.90
        self.assertIn("species.FL_026.products.0.feed_recovery", {issue["path"] for issue in validate(draft)})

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
