"""Explanations come from one place: the stage code, its published metadata, or stored results.

These tests fail when ``World``, the model atlas, or the viewer would describe a
formula, threshold, or decision differently from the stage that computes it.
"""

import importlib
import inspect
import re
import unittest
from pathlib import Path

import numpy as np

from backend.agriculture import trapezoid_suitability
from backend.export import world_to_dict
from backend.generation import generate_world
from backend.model_atlas import RELATION_ENRICHMENTS, RELATIONS, check_atlas_against_contracts, _relation_id
from backend.resource_potential import (
    CONTRACT as RESOURCE_CONTRACT, DEFAULT_RESOURCE_DEFINITIONS, NO_REGIONAL_VARIATION, RESOURCE_SIGNALS,
    SIGNALS_BY_ID, domain_mask, regional_multiplier, resource_formulas, signal_reads,
)
from backend.stage_contracts import all_rule_parameters
from backend.surface_classes import SURFACE_LAND
from backend.world import ClimateConfig, LandscapeFoundationConfig, TectonicsConfig, WorldConfig

ROOT = Path(__file__).resolve().parents[1]

# Viewer functions that turn a selected cell, river, resource, or connection into prose.
EXPLANATION_RENDERERS = (
    "flowReliabilityText", "routingStory", "renderHydrologyExplanation", "renderPrecipitationExplanation",
    "elevationPosition", "elevationBoundaryStory", "renderElevationExplanation",
    "renderSurfaceMaterialExplanation", "oceanDistanceBand", "renderTemperatureExplanation",
    "renderSecondaryRiverExplanation", "renderExplainability", "renderResourcePotential",
    "renderConnectionInspector", "renderConnectionExplainability", "renderRiverExplainability",
)
# Numeric literals the renderers may contain, none of them a model number: formatting
# precision and percent (0-4, 100), thousands separators in prose ("1,000" -> 000),
# the 0.05 "no measurable change" display epsilon, 120 km continentality display bands,
# and the worked unit examples (25 km x 12 m = 0.300 km^2; 40 km^2 for three months = 10
# km^2-year; cyan saturation at 2 km^2).  Anything else must come from rule_parameters,
# config, or an exported field.
ALLOWED_RENDERER_LITERALS = {
    "0", "1", "2", "3", "4", "10", "12", "25", "30", "40", "100", "120", "000", ".05", "0.05", "0.300",
}


def _js_function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    depth = 0
    for index in range(source.index("{", start), len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start:index + 1]
    raise ValueError(f"unterminated function {name}")


class RuleParameterTests(unittest.TestCase):
    def test_every_rule_parameter_names_a_constant_its_module_uses(self):
        parameters = all_rule_parameters()
        self.assertTrue(parameters)
        for parameter_id, parameter in parameters.items():
            module_name, _, constant = parameter["constant"].rpartition(".")
            module = importlib.import_module(module_name)
            self.assertEqual(getattr(module, constant), parameter["value"], parameter_id)
            # Declared once and read at least once: the stage computes with this name, not a copy.
            uses = re.findall(rf"\b{constant}\b", inspect.getsource(module))
            self.assertGreaterEqual(len(uses), 2, f"{constant} is declared but not used in {module_name}")

    def test_viewer_reads_only_published_rule_parameters(self):
        source = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
        referenced = set(re.findall(r"""rule\("([^"]+)"\)""", source))
        self.assertTrue(referenced)
        self.assertLessEqual(referenced, set(all_rule_parameters()))

    def test_explanation_renderers_hold_no_model_numbers(self):
        source = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
        literal = re.compile(r"(?<![\w.$#])(\d+(?:\.\d+)?|\.\d+)(?![\w.])")
        for name in EXPLANATION_RENDERERS:
            found = set(literal.findall(_js_function(source, name)))
            self.assertLessEqual(found, ALLOWED_RENDERER_LITERALS, f"{name} contains model-looking numbers")


class ResourceFormulaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = WorldConfig(
            width_km=1200, height_km=750, grid_width=48, grid_height=30, seed=91827,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
            climate=ClimateConfig(moisture_transport_iterations=10),
        )
        cls.world = generate_world(config=cls.config)
        cls.formulas = resource_formulas(cls.config.resource_potential)

    def test_formulas_cover_every_resource_and_name_declared_signals(self):
        self.assertEqual(set(self.formulas), {definition.id for definition in DEFAULT_RESOURCE_DEFINITIONS})
        used = {term.signal for formula in self.formulas.values() for factor in formula.factors for term in factor.terms}
        self.assertEqual(used, set(SIGNALS_BY_ID))
        order = list(self.formulas)
        for resource_id, formula in self.formulas.items():
            for factor in formula.factors:
                for term in factor.terms:
                    if term.signal.startswith("resource."):
                        self.assertLess(order.index(term.signal.partition(".")[2]), order.index(resource_id))

    def test_signal_reads_are_declared_stage_reads(self):
        reads = set(RESOURCE_CONTRACT.reads)
        for signal in RESOURCE_SIGNALS:
            self.assertLessEqual(set(signal_reads(signal)), reads, signal.id)

    def test_stage_fields_recompose_from_the_declared_formulas(self):
        """The stored field is the formula's base, varied, masked, and lifted only near formations."""
        signals = self.world.resource_signals()
        land = self.world.hydrology.surface_class_code == SURFACE_LAND
        seed = self.world.layer_seeds["resource_potential"]
        # A formation's Gaussian lifts its resource (slightly) everywhere, so those fields are only bounded below.
        lifted = {item.resource_id for item in self.world.resource_potential.exceptional_formations}
        for definition in DEFAULT_RESOURCE_DEFINITIONS:
            base = signals[f"resource.{definition.id}"]
            values = base if definition.id in NO_REGIONAL_VARIATION else np.clip(
                base * regional_multiplier(base.shape, definition.id, self.config.resource_potential, seed), 0, 1)
            mask = domain_mask(definition, self.world.hydrology.surface_class_code)
            if mask is not None:
                values = np.where(mask, values, 0.0)
            stored = self.world.resource_potential.by_resource[definition.id]
            if definition.id in lifted:
                self.assertTrue(np.all(stored >= values), definition.id)
                self.assertTrue(np.all(stored[~land] == values[~land]), definition.id)
            else:
                np.testing.assert_array_equal(stored, values, definition.id)

    def test_world_explanation_is_the_formula_evaluated_at_the_cell(self):
        for index, resource_id in enumerate(self.formulas):
            x_km = (index * 173.0) % self.config.width_km
            y_km = 60.0 + (index * 97.0) % (self.config.height_km - 120.0)
            explanation = self.world.get_resource_potential(x_km, y_km, resource_id)
            product = np.prod([factor["value"] for factor in explanation["formula"]])
            self.assertAlmostEqual(float(np.clip(product, 0, 1)), explanation["pre_variation_potential"], places=12)
            for factor in explanation["formula"]:
                if not factor["clipped"]:
                    total = factor["offset"] + sum(term["contribution"] for term in factor["terms"])
                    self.assertAlmostEqual(total, factor["value"], places=12, msg=resource_id)
            expected = (
                min(max(explanation["pre_variation_potential"] * explanation["regional_variation_multiplier"], 0), 1)
                if explanation["in_spatial_domain"] else 0.0
            )
            self.assertAlmostEqual(
                explanation["potential"], expected + explanation["exceptional_formation_lift"], places=12,
            )
            if not explanation["exceptional_formations"]:
                self.assertLess(abs(explanation["exceptional_formation_lift"]), .02, resource_id)

    def test_atlas_resource_inputs_come_from_the_formulas(self):
        check = check_atlas_against_contracts()
        self.assertEqual(check.errors, ())
        nodes_by_ref: dict[str, set[str]] = {}
        for node_id, ref in check.field_refs.items():
            if ref:
                nodes_by_ref.setdefault(ref, set()).add(node_id)
        incoming: dict[str, set[str]] = {}
        for relation in RELATIONS:
            incoming.setdefault(relation.target, set()).add(relation.source)
        for resource_id, formula in self.formulas.items():
            expected = set()
            for factor in formula.factors:
                for term in factor.terms:
                    signal = SIGNALS_BY_ID[term.signal]
                    expected |= set(signal.atlas_sources) or {
                        next(iter(nodes)) for ref in signal_reads(signal)
                        if len(nodes := nodes_by_ref.get(ref, set())) == 1
                    }
            self.assertLessEqual(expected, incoming.get(f"resource_potential.{resource_id}", set()), resource_id)


class StoredDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(
            width_km=1200, height_km=750, grid_width=48, grid_height=30, seed=4411,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
            climate=ClimateConfig(moisture_transport_iterations=10),
        ))

    def test_secondary_channel_flags_explain_every_absent_reach(self):
        hydrology = self.world.hydrology
        flags = hydrology.secondary_channel_exclusion_flags
        np.testing.assert_array_equal(flags == 0, hydrology.secondary_channel_area_km2 > 0)
        major_edge = 1 << hydrology.secondary_channel_exclusion_names.index("major_channel_edge")
        self.assertTrue(np.all(hydrology.major_channel[(flags & major_edge) > 0]))

    def test_connections_record_the_shares_their_modes_were_tested_on(self):
        cfg = self.world.config.population_geography
        for edge in self.world.population_geography.connections:
            if "foot" in edge.cost_hours_by_mode:
                self.assertGreaterEqual(edge.corridor_land_fraction, cfg.connection_min_land_fraction)
            if "river_or_lake" in edge.eligible_modes:
                self.assertGreaterEqual(edge.corridor_navigable_fraction, cfg.connection_min_navigable_fraction)

    def test_export_publishes_the_metadata_the_viewer_reads(self):
        data = world_to_dict(self.world)
        self.assertEqual(data["rule_parameters"], all_rule_parameters())
        self.assertEqual(
            data["secondary_channel_exclusion_names"], list(self.world.hydrology.secondary_channel_exclusion_names),
        )
        for column in ("flow_concentration_index", "secondary_channel_exclusion_flags",
                       "resource_signal_workable_terrain", "resource_signal_surface_water_access"):
            self.assertIn(column, data["cell_columns"])
        resources = data["resource_potential"]
        self.assertEqual(set(resources["formulas"]), set(resources["definitions"]))
        grid_width = self.world.config.grid_width
        topology = self.world.topology
        for formation in self.world.resource_potential.exceptional_formations:
            cells = resources["formation_influence_cells"][formation.id]
            centre = formation.center_y_index * grid_width + formation.center_x_index
            self.assertIn(centre, {cell for cell, _ in cells})
            for cell, _ in cells[:5]:
                y, x = divmod(cell, grid_width)
                listed = self.world.get_resource_potential(
                    (x + .5) * topology.cell_width_km, (y + .5) * topology.cell_height_km, formation.resource_id,
                )["exceptional_formations"]
                self.assertIn(formation.id, {item["id"] for item in listed})


class AtlasEnrichmentTests(unittest.TestCase):
    def test_curves_are_the_implemented_responses(self):
        grain = next(
            system for system in WorldConfig().agriculture.production_systems if system.id == "grain"
        ).temperature_response
        function = RELATION_ENRICHMENTS[_relation_id("climate.temperature", "agriculture.temperature", "input")]["function"]
        for name in ("minimum", "optimum_low", "optimum_high", "maximum"):
            self.assertEqual(function["parameters"][name], getattr(grain, name))
        for sample in function["display_samples"]:
            self.assertAlmostEqual(sample["y"], float(trapezoid_suitability(float(sample["x"]), grain)), places=3)
        runoff = RELATION_ENRICHMENTS[_relation_id("climate.precipitation", "hydrology.runoff", "increases")]["function"]
        self.assertEqual(runoff["parameters"]["coefficient"], WorldConfig().hydrology.runoff_coefficient)
        freshwater = RELATION_ENRICHMENTS[_relation_id(
            "hydrology.discharge", "population_geography.freshwater_sources", "increases",
        )]["function"]
        self.assertEqual(
            freshwater["parameters"]["scale_m3_s"], WorldConfig().population_geography.freshwater_discharge_response_m3_s,
        )


if __name__ == "__main__":
    unittest.main()
