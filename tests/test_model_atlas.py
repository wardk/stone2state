import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backend.agriculture import calculate_yield, trapezoid_suitability
from backend.export_model_atlas import export_model_atlas
from backend.food import CellFoodEnvironment
from backend.food_catalog import PRODUCTION_SYSTEMS
from backend.atlas_gaps import KNOWN_ATLAS_GAPS
from backend.model_atlas import atlas_to_dict, check_atlas_against_contracts, evidence_test_exists


class ModelAtlasSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.atlas = atlas_to_dict()

    def test_relations_have_stable_unique_ids_and_structured_semantics(self):
        relations = self.atlas["relations"]
        self.assertEqual(len(relations), len({item["id"] for item in relations}))
        for relation in relations:
            self.assertTrue(relation["id"].startswith("rel."))
            self.assertIn(relation["sign"], {"positive", "negative", "none"})
            self.assertIn("implementation_status", relation)
            self.assertIn("verification_status", relation)
            self.assertIn("function", relation)

    def test_bedrock_is_upstream_of_surface_and_soil(self):
        nodes = {node["id"]: node for node in self.atlas["nodes"]}
        for node in self.atlas["nodes"]:
            if node["source"]["module"] == "backend.surface_and_soil":
                self.assertEqual(node["subsystem"], "surface_and_soil", node["id"])
            if node["source"]["module"] == "backend.landscape_foundation":
                self.assertEqual(node["subsystem"], "landscape_foundation", node["id"])
        self.assertNotIn(["hydrology", "landscape_foundation"], self.atlas["subsystem_relations"])
        for node in self.atlas["nodes"]:
            if node["id"].startswith(("tectonics.", "elevation.")):
                self.assertEqual(node["subsystem"], "landscape_foundation")
        edges = [tuple(edge) for edge in self.atlas["subsystem_relations"]]
        self.assertEqual(len(edges), len(set(edges)))
        self.assertTrue(all(source != target for source, target in edges))
        for source in ("landscape_foundation", "climate", "hydrology"):
            self.assertIn((source, "surface_and_soil"), edges)
        self.assertEqual(nodes["soil.coarse_fragments"]["output_field"], "coarse_fragment_fraction")
        self.assertEqual(nodes["soil.erosion_risk"]["output_field"], "soil_erosion_risk")

    def test_soil_rules_use_the_implemented_causes(self):
        links = {(r["source"], r["target"]) for r in self.atlas["relations"]}
        self.assertIn(("hydrology.runoff", "geology.erosion"), links)
        self.assertIn(("geology.fractures", "soil.permeability"), links)
        self.assertIn(("soil.coarse_fragments", "soil.water_capacity"), links)
        self.assertIn(("geology.floodplain_influence", "soil.class"), links)
        self.assertNotIn(("soil.waterlogging", "soil.class"), links)
        self.assertNotIn(("soil.texture", "soil.class"), links)

    def test_gates_and_modifiers_reference_known_targets(self):
        node_ids = {item["id"] for item in self.atlas["nodes"]}
        relation_ids = {item["id"] for item in self.atlas["relations"]}
        self.assertEqual({item["gate_type"] for item in self.atlas["gates"]}, {"AND", "OR", "NOT"})
        for gate in self.atlas["gates"]:
            self.assertIn(gate["target_id"], node_ids)
            self.assertTrue(set(gate["inputs"]).issubset(node_ids))
        for modifier in self.atlas["modifiers"]:
            self.assertIn(modifier["variable_id"], node_ids)
            self.assertIn(modifier["relation_id"], relation_ids)

    def test_standalone_export_is_deterministic_and_world_independent(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.json"
            second = Path(directory) / "second.json"
            browser_data = Path(directory) / "model_atlas.js"
            export_model_atlas(first, browser_data)
            export_model_atlas(second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            exported = json.loads(first.read_text(encoding="utf-8"))
            self.assertTrue(browser_data.read_text(encoding="utf-8").startswith("// Generated"))
            self.assertIn('window.MODEL_ATLAS = {', browser_data.read_text(encoding="utf-8"))
            self.assertNotIn("cell_columns", exported)
            self.assertNotIn("seed", exported)
            self.assertFalse(exported["coverage"]["world_overlay_required"])

    def test_direct_file_entrypoint_loads_generated_data_before_the_app(self):
        html = Path("causal-explorer/index.html").read_text(encoding="utf-8")
        self.assertIn('src="model_atlas.js', html)
        self.assertLess(html.index('src="model_atlas.js'), html.index('src="app.js'))

    def test_gate_edges_and_explicit_rule_are_rendered(self):
        app = Path("causal-explorer/app.js").read_text(encoding="utf-8")
        self.assertIn("renderGateEdges(result.positions, model.gates)", app)
        self.assertIn("AND — both must pass", app)
        self.assertIn('label.textContent="REQUIRED"', app)


class ModelAtlasContractTests(unittest.TestCase):
    """The atlas must agree with the stage contracts, which the tracer checks against the code."""

    @classmethod
    def setUpClass(cls):
        cls.check = check_atlas_against_contracts()
        cls.atlas = atlas_to_dict()

    def test_atlas_does_not_contradict_the_contracts(self):
        self.assertEqual(self.check.errors, (), "\n".join(self.check.errors))

    def test_known_gaps_match_the_recorded_baseline(self):
        new = sorted(self.check.gaps - KNOWN_ATLAS_GAPS, key=str)
        closed = sorted(KNOWN_ATLAS_GAPS - self.check.gaps, key=str)
        self.assertFalse(
            new or closed,
            "Update the atlas or backend/atlas_gaps.py:\n"
            f"  new gaps (describe them in the atlas): {new}\n"
            f"  closed gaps (remove them from the baseline): {closed}",
        )

    def test_subsystem_graph_is_derived_from_contract_reads(self):
        edges = {tuple(edge) for edge in self.atlas["subsystem_relations"]}
        self.assertEqual(edges, set(self.check.subsystem_relations))
        self.assertIn(("hydrology", "agriculture"), edges)
        self.assertNotIn(("hydrology", "landscape_foundation"), edges)

    def test_evidence_tests_exist(self):
        cited = [
            test
            for item in (*self.atlas["relations"], *self.atlas["gates"], *self.atlas["modifiers"])
            for test in item["evidence_tests"]
        ]
        self.assertTrue(cited)
        self.assertEqual([test for test in cited if not evidence_test_exists(test)], [])

    def test_statuses_are_computed_not_asserted(self):
        relations = {item["id"]: item for item in self.atlas["relations"]}
        cross = relations["rel.climate.temperature.input.agriculture.temperature"]
        self.assertEqual(cross["implementation_status"], "implemented")
        self.assertEqual(cross["implementation_references"][0]["symbol"], "generate_food_production_potential")
        within = relations["rel.soil.depth.increases.soil.water_capacity"]
        self.assertEqual((within["implementation_status"], within["verification_status"]), ("declared", "unverified"))
        omitted = relations["rel.vegetation.cover.modulates.hydrology.runoff"]
        self.assertEqual(omitted["implementation_status"], "omitted")
        nodes = {item["id"]: item for item in self.atlas["nodes"]}
        self.assertEqual(nodes["hydrology.lakes"]["field_ref"], "hydrology.lake_id")
        self.assertEqual(nodes["soil.weathering"]["implementation_status"], "concept")
        self.assertNotIn("structurally_verified", {item["verification_status"] for item in self.atlas["nodes"]})

    def test_reviewed_stale_and_misplaced_claims_stay_fixed(self):
        links = {(r["source"], r["target"]) for r in self.atlas["relations"]}
        self.assertNotIn(("hydrology.accumulation", "vegetation.moisture"), links)
        self.assertIn(("hydrology.floodplain_area_time", "agriculture.flood_overlap"), links)
        for source in ("soil.depth", "soil.coarse_fragments", "soil.erosion_risk", "hydrology.surface_class"):
            self.assertIn((source, "agriculture.land_capability"), links)


class ModelAtlasBehaviorTests(unittest.TestCase):
    def test_grain_temperature_response_is_optimum_shaped(self):
        response = PRODUCTION_SYSTEMS["grain"].temperature_response
        values = trapezoid_suitability(np.array([-5.0, 12.0, 24.0, 43.0]), response)
        self.assertEqual(values.tolist(), [0.0, 1.0, 1.0, 0.0])

    def test_food_yield_uses_the_minimum_factor(self):
        environment = CellFoodEnvironment(
            x_index=0, y_index=0, cell_area_km2=1.0, usable_land_fraction=1.0,
            annual_temperature_c=18.0, growing_season_fraction=0.8,
            moisture_availability=0.55, mineral_nutrient_supply=0.1,
            slope_m_per_km=0.0, waterlogging_fraction=0.0, salinity=0.0,
            land_capability_fractions={"cultivable_fields": 1.0},
        )
        result = calculate_yield(environment, PRODUCTION_SYSTEMS["grain"])
        self.assertEqual(result.environment_factor, min(result.response_factors.values()))
        self.assertIn("nutrient", result.limiting_factors)


if __name__ == "__main__":
    unittest.main()
