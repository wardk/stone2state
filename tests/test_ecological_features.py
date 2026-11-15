import json
from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

from backend.dossier import DOSSIER_RESOURCES, FIELD_GUIDE_RESOURCES, dossier_from_export
from backend.ecological_features import EcologicalFeaturesConfig, _regions, build_ecological_features
from backend.export import export_world, world_to_dict
from backend.fieldbook import fieldbook_from_export
from backend.generation import generate_world
from backend.surface_classes import SURFACE_LAND, SURFACE_OCEAN
from backend.topology import CylindricalTopology
from backend.volcanism import GeologicalSite
from backend.world import ClimateConfig, LandscapeFoundationConfig, TectonicsConfig, WorldConfig


class EcologicalHabitatTests(unittest.TestCase):
    def setUp(self):
        self.topology = CylindricalTopology(800, 600, 8, 6)
        shape = (6, 8)
        self.climate = SimpleNamespace(
            annual_temperature_c=np.full(shape, 20.), atmospheric_moisture=np.full(shape, .7),
            seasonal_precipitation_mm=np.full((4, *shape), 180.), continentality=np.full(shape, .1),
        )
        self.elevation = SimpleNamespace(slope_m_per_km=np.full(shape, 25.))
        self.hydrology = SimpleNamespace(surface_class_code=np.full(shape, SURFACE_LAND),
                                         geomorphic_floodplain_fraction=np.full(shape, .2))
        self.vegetation = SimpleNamespace(tree_cover_fraction=np.full(shape, .25))

    def build(self):
        return build_ecological_features(EcologicalFeaturesConfig(), self.topology, self.climate,
                                         self.elevation, self.hydrology, self.vegetation).layer

    def test_giants_require_hydration_and_cannot_occupy_remote_open_ocean(self):
        wet = self.build()
        self.assertGreater(float(wet.giganticus_presence.mean()), .5)
        self.climate.atmospheric_moisture[:] = 0
        self.climate.seasonal_precipitation_mm[:] = 0
        dry = self.build()
        self.assertTrue(np.all(dry.giganticus_presence == 0))
        self.assertTrue(np.all(dry.stranding_likelihood == 0))
        self.hydrology.surface_class_code[:] = SURFACE_OCEAN
        self.climate.atmospheric_moisture[:] = .7
        self.climate.seasonal_precipitation_mm[:] = 180
        self.assertTrue(np.all(self.build().giganticus_presence == 0))

    def test_raptors_favour_warm_rugged_open_ground(self):
        rugged = float(self.build().aeroraptor_presence.mean())
        self.elevation.slope_m_per_km[:] = 0
        self.assertLess(float(self.build().aeroraptor_presence.mean()), rugged)
        self.elevation.slope_m_per_km[:] = 25
        self.climate.annual_temperature_c[:] = -10
        self.assertTrue(np.all(self.build().aeroraptor_presence == 0))

    def test_regions_join_across_longitude_seam_but_not_across_poles(self):
        values = np.zeros((6, 8))
        values[2:4, (0, 7)] = .8
        regions = _regions(values, "test", "test", EcologicalFeaturesConfig(), self.topology)
        self.assertEqual(len(regions), 1)
        self.assertEqual(len(regions[0].cell_indices), 4)
        values[:] = 0
        values[(0, 5), :3] = .8
        self.assertEqual(len(_regions(values, "test", "test", EcologicalFeaturesConfig(), self.topology)), 2)

    def test_stranding_markers_stay_on_land_and_respect_spacing(self):
        self.elevation.slope_m_per_km[:] = 40
        ecology = self.build()
        markers = [feature for feature in ecology.features if feature.kind == "stranding_site"]
        self.assertTrue(markers)
        for i, marker in enumerate(markers):
            self.assertEqual(self.hydrology.surface_class_code[marker.y_index, marker.x_index], SURFACE_LAND)
            for other in markers[:i]:
                self.assertGreaterEqual(self.topology.distance(
                    self.topology.cell_center(marker.x_index, marker.y_index),
                    self.topology.cell_center(other.x_index, other.y_index)), 350)

    def test_geothermal_colonies_stay_on_one_connected_landmass_and_are_repeatable(self):
        self.vegetation.potential_productivity_kg_m2_year = np.full((6, 8), .8)
        self.hydrology.surface_class_code[:, (0, 3, 4, 7)] = SURFACE_OCEAN
        sites = []
        for n, (x, y) in enumerate(((1, 1), (1, 2), (2, 3), (5, 1), (6, 2), (6, 3))):
            px, py = self.topology.cell_center(x, y)
            sites.append(GeologicalSite(f"hydro.{n}", "hydrothermal_complex", x, y, px, py,
                                        "zone", "volcanic", .8, "candidate"))
        volcanism = SimpleNamespace(hydrothermal_complexes=tuple(sites))
        cfg = EcologicalFeaturesConfig(lithothermes_colony_probability=1,
                                       lithothermes_colony_spacing_km=50)
        def generate(seed):
            return build_ecological_features(cfg, self.topology, self.climate, self.elevation,
                                             self.hydrology, self.vegetation, volcanism, seed).layer
        first, again = generate(81), generate(81)
        self.assertEqual(first.geothermal_candidates, again.geothermal_candidates)
        self.assertTrue(np.array_equal(first.lithothermes_presence, again.lithothermes_presence))
        self.assertGreater(first.lithothermes_presence.max(), 0)
        selected = [candidate for candidate in first.geothermal_candidates if candidate.status == "selected"]
        self.assertEqual(len({candidate.landmass_id for candidate in selected}), 1)
        self.assertEqual({candidate.landmass_id for candidate in selected}, {first.lithothermes_landmass_id})
        for candidate in first.geothermal_candidates:
            if candidate.landmass_id != first.lithothermes_landmass_id:
                self.assertEqual(candidate.status, "outside_range")


class EcologicalIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = WorldConfig(grid_width=32, grid_height=20,
                                 landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=6)),
                                 climate=ClimateConfig(moisture_transport_iterations=4))
        cls.world = generate_world(config=cls.config)

    def test_disabling_ecology_removes_its_resources_without_changing_upstream_support(self):
        disabled = generate_world(config=replace(self.config, ecological_features=EcologicalFeaturesConfig(enabled=False)))
        self.assertFalse(disabled.ecological_features.features)
        for key, field in self.world.resource_potential.by_resource.items():
            if key in DOSSIER_RESOURCES or key in {"abandoned_tower_aggregate", "shed_lithothermes_plates", "spent_cocoon_fibre"}:
                if key in DOSSIER_RESOURCES:
                    self.assertGreater(float(field.max()), 0)
                self.assertTrue(np.all(disabled.resource_potential.by_resource[key] == 0))
            else:
                np.testing.assert_array_equal(field, disabled.resource_potential.by_resource[key], err_msg=key)
        np.testing.assert_array_equal(self.world.elevation_m, disabled.elevation_m)
        for key, field in self.world.food_production_potential.by_category.items():
            np.testing.assert_array_equal(field.realized_yield_kg_per_ha_year,
                                          disabled.food_production_potential.by_category[key].realized_yield_kg_per_ha_year)
        np.testing.assert_array_equal(self.world.population_geography.support.conservative_support_people,
                                      disabled.population_geography.support.conservative_support_people)

    def test_resources_follow_hosts_and_have_explainable_formulas(self):
        world = self.world
        no_hosts = world.ecological_features.giganticus_presence == 0
        for key in ("giant_pulp", "shed_keratin"):
            self.assertTrue(np.all(world.resource_potential.by_resource[key][no_hosts] == 0))
        np.testing.assert_array_equal(world.resource_potential.by_resource["carcass_salvage"],
                                      world.ecological_features.stranding_likelihood)
        y, x = np.unravel_index(np.argmax(world.resource_potential.by_resource["giant_pulp"]), world.elevation_m.shape)
        explanation = world.get_resource_potential(*world.topology.cell_center(int(x), int(y)), "giant_pulp")
        self.assertEqual(explanation["potential"], float(world.resource_potential.by_resource["giant_pulp"][y, x]))
        self.assertTrue(explanation["strongest_positive_contributors"])

    def test_geothermal_resources_and_fieldbook_follow_selected_sites(self):
        world = self.world
        selected = world.ecological_features.lithothermes_presence > 0
        for key in ("abandoned_tower_aggregate", "shed_lithothermes_plates", "spent_cocoon_fibre"):
            self.assertTrue(np.all(world.resource_potential.by_resource[key][~selected] == 0), key)
        data = world_to_dict(world)
        fieldbook = fieldbook_from_export(data)
        self.assertEqual(fieldbook["ecological_features"]["geothermal_candidates"],
                         data["ecological_features"]["geothermal_candidates"])
        for key in ("ecology_lithothermes_eligible", "ecology_lithothermes_range",
                    "ecology_lithothermes_presence", "ecology_glyptoryctes_presence",
                    "resource_potential_abandoned_tower_aggregate", "resource_potential_shed_lithothermes_plates",
                    "resource_potential_spent_cocoon_fibre"):
            self.assertEqual(fieldbook["cell_columns"][key], data["cell_columns"][key])

    def test_deterministic_features_and_compact_export_match_the_world(self):
        again = generate_world(config=self.config)
        self.assertEqual(self.world.ecological_features.features, again.ecological_features.features)
        data = world_to_dict(self.world)
        dossier = dossier_from_export(data)
        self.assertEqual(dossier["seed"], self.config.seed)
        self.assertEqual(len(dossier["features"]), len(self.world.ecological_features.features))
        self.assertEqual(set(dossier["resource_definitions"]), set(FIELD_GUIDE_RESOURCES))
        for key, values in dossier["cell_columns"].items():
            self.assertEqual(values, data["cell_columns"][key])
        for feature in dossier["features"]:
            index = feature["y_index"] * self.config.grid_width + feature["x_index"]
            for key in FIELD_GUIDE_RESOURCES:
                self.assertEqual(feature["resources"][key], dossier["cell_columns"][f"resource_potential_{key}"][index])
        with tempfile.TemporaryDirectory() as directory:
            export_world(self.world, Path(directory) / "world.json")
            exported = json.loads((Path(directory) / "dracotheuthis.json").read_text(encoding="utf-8"))
            self.assertEqual(exported, json.loads(json.dumps(dossier)))


if __name__ == "__main__":
    unittest.main()
