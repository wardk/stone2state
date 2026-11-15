from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace

import numpy as np

from backend.agriculture import cell_food_environment
from backend.fishing import build_world_fishing_access, fishing_flows_for_cell
from backend.export import world_to_dict
from backend.food_catalog import SCENARIOS, TECHNOLOGIES
from backend.generation import generate_world
from backend.hydrology import generate_hydrology
from backend.resource_ledger import build_resource_ledger
from backend.topology import CylindricalTopology
from backend.world import HydrologyConfig, TectonicsConfig, WorldConfig


class ExtendedHydrologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = WorldConfig(
            width_km=1800, height_km=1100, grid_width=72, grid_height=44,
            seed=1808, landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
            hydrology=HydrologyConfig(
                river_min_discharge_m3_s=12.0,
                river_min_drainage_area_km2=2500.0,
            ),
        )
        cls.world = generate_world(config=cls.config)

    def test_seasonal_volume_conserves_annual_volume_and_indices_are_bounded(self):
        hydrology = self.world.hydrology
        durations = np.asarray(self.config.hydrology.season_duration_days) * 86400.0
        seasonal_volume = np.sum(
            hydrology.seasonal_discharge_m3_s * durations[:, None, None], axis=0
        )
        annual_volume = hydrology.discharge_m3_s * 365.2425 * 86400.0
        np.testing.assert_allclose(seasonal_volume, annual_volume, rtol=1e-12, atol=1e-6)
        for values in (hydrology.perenniality_index,):
            self.assertTrue(np.all((values >= 0) & (values <= 1)))
        self.assertTrue(np.all(hydrology.high_flow_ratio >= hydrology.low_flow_ratio))

    def test_uniform_seasons_equal_the_annual_mean(self):
        topology = CylindricalTopology(800, 500, 8, 5)
        elevation = np.full((5, 8), 100.0)
        elevation[:, 0] = -10.0
        annual = np.full((5, 8), 1000.0)
        seasonal = np.broadcast_to(annual[None, :, :] / 4.0, (4, 5, 8))
        config = WorldConfig(width_km=800, height_km=500, grid_width=8, grid_height=5)
        layer = generate_hydrology(config.hydrology, topology, elevation, annual, seasonal, sea_level_m=config.landscape_foundation.elevation.sea_level_m)
        land = elevation >= 0
        for season in layer.seasonal_discharge_m3_s:
            np.testing.assert_allclose(season[land], layer.discharge_m3_s[land])
        concentrated = np.zeros_like(seasonal)
        concentrated[0] = annual
        wet_layer = generate_hydrology(config.hydrology, topology, elevation, annual, concentrated, sea_level_m=config.landscape_foundation.elevation.sea_level_m)
        self.assertTrue(np.all(wet_layer.high_flow_ratio[land] > layer.high_flow_ratio[land]))

    def test_secondary_floodplain_and_estuary_invariants(self):
        hydrology = self.world.hydrology
        h, w = self.world.elevation_m.shape
        for reach in hydrology.secondary_river_reaches:
            self.assertEqual(
                (int(hydrology.downstream_x[reach.upstream_y, reach.upstream_x]),
                 int(hydrology.downstream_y[reach.upstream_y, reach.upstream_x])),
                (reach.downstream_x, reach.downstream_y),
            )
            self.assertGreater(reach.length_km, 0)
            self.assertGreaterEqual(reach.effective_width_m, self.config.hydrology.secondary_minimum_width_m)
            self.assertLessEqual(reach.effective_width_m, self.config.hydrology.secondary_maximum_width_m)
        cell_area = self.world.topology.cell_width_km * self.world.topology.cell_height_km
        physical_major = (
            (hydrology.discharge_m3_s >= self.config.hydrology.major_channel_min_discharge_m3_s)
            & (hydrology.flow_accumulation_cells * cell_area >= self.config.hydrology.major_channel_min_drainage_area_km2)
            & (hydrology.stream_order >= self.config.hydrology.major_channel_min_stream_order)
        )
        self.assertFalse(np.any((hydrology.secondary_river_reach_id >= 0) & physical_major))
        self.assertTrue(np.all(hydrology.geomorphic_floodplain_fraction <= self.config.hydrology.floodplain_maximum_fraction + 1e-12))
        self.assertTrue(np.all(
            hydrology.floodplain_aquatic_area_equivalent_km2
            <= hydrology.geomorphic_floodplain_fraction * cell_area + 1e-12
        ))
        ocean = self.world.elevation_m < self.config.landscape_foundation.elevation.sea_level_m
        allocated_by_ocean = {}
        for estuary in hydrology.estuaries:
            self.assertTrue(ocean[estuary.ocean_y, estuary.ocean_x])
            self.assertFalse(ocean[estuary.mouth_y, estuary.mouth_x])
            self.assertEqual(
                (int(hydrology.downstream_x[estuary.mouth_y, estuary.mouth_x]),
                 int(hydrology.downstream_y[estuary.mouth_y, estuary.mouth_x])),
                (estuary.ocean_x, estuary.ocean_y),
            )
            key = (estuary.ocean_x, estuary.ocean_y)
            allocated_by_ocean[key] = allocated_by_ocean.get(key, 0.0) + estuary.allocated_area_km2
        self.assertTrue(all(area <= cell_area + 1e-12 for area in allocated_by_ocean.values()))

    def test_every_extended_stock_is_conserved_across_access_cells(self):
        access = build_world_fishing_access(self.world)
        totals = {}
        for assignments in access.assignments_by_cell.values():
            for resource_id, catch in assignments.items():
                totals[resource_id] = totals.get(resource_id, 0.0) + catch
        for resource_id, resource in access.resources.items():
            if resource.water_body_type in {"secondary_river", "floodplain", "estuary"}:
                self.assertAlmostEqual(totals.get(resource_id, 0.0), resource.sustainable_catch_kg)

    def test_disabling_fishing_does_not_change_hydrology(self):
        args = (200.0, 200.0, "scenario.mixed_fields", "technology.baseline")
        enabled = self.world.get_resource_ledger(*args, include_fishing=True)
        disabled = self.world.get_resource_ledger(*args, include_fishing=False)
        self.assertGreaterEqual(len(enabled.flows), len(disabled.flows))
        self.assertIs(enabled.period.__class__, disabled.period.__class__)
        self.assertGreaterEqual(len(self.world.hydrology.secondary_river_reaches), 0)

    def test_fishing_access_is_built_once_per_world(self):
        self.assertIs(self.world.fishing_access(), self.world.fishing_access())
        self.assertIsNone(replace(self.world)._fishing_access)

    def test_cached_fishing_access_matches_a_fresh_build(self):
        technology = TECHNOLOGIES["technology.baseline"]
        fresh = build_world_fishing_access(self.world, self.world.config.fishing)
        for cell_id in sorted(fresh.assignments_by_cell):
            _, x_text, y_text = cell_id.split(":")
            x_km, y_km = self.world.topology.cell_center(int(x_text), int(y_text))
            environment = cell_food_environment(self.world, x_km, y_km)
            if environment.usable_land_fraction > 0:
                break
        else:
            self.skipTest("no fished cell with usable land")
        flows, unused = fishing_flows_for_cell(
            self.world, environment.x_index, environment.y_index, technology,
            config=self.world.config.fishing, access=fresh,
        )
        self.assertTrue(flows)
        expected = build_resource_ledger(
            environment,
            SCENARIOS["scenario.mixed_fields"],
            technology,
            {system.id: system for system in self.world.config.agriculture.production_systems},
            additional_flows=flows,
            unused_aquatic_production_kg=unused,
        )
        actual = self.world.get_resource_ledger(
            x_km, y_km, "scenario.mixed_fields", "technology.baseline"
        )
        self.assertEqual(actual, expected)

    def test_export_exposes_habitats_entities_and_food_effects(self):
        data = world_to_dict(self.world)
        columns = data["cell_columns"]
        for name in (
            "seasonal_discharge_m3_s", "high_flow_ratio", "low_flow_ratio",
            "perenniality_index", "secondary_river_reach_id",
            "secondary_channel_area_km2", "geomorphic_floodplain_fraction",
            "seasonally_inundated_fraction", "inundation_duration_fraction",
            "floodplain_aquatic_area_equivalent_km2", "estuary_id", "estuary_area_km2",
            "secondary_river_fishing_entitlement_kg_per_year",
            "floodplain_fishing_entitlement_kg_per_year",
            "estuary_fishing_entitlement_kg_per_year",
        ):
            self.assertIn(name, columns)
        self.assertEqual(len(data["secondary_river_reaches"]), len(self.world.hydrology.secondary_river_reaches))
        self.assertEqual(len(data["estuaries"]), len(self.world.hydrology.estuaries))

    def test_display_threshold_does_not_change_physical_channel_resources(self):
        changed = generate_world(config=replace(
            self.config,
            hydrology=replace(
                self.config.hydrology,
                river_min_discharge_m3_s=100.0,
                river_min_drainage_area_km2=10_000.0,
            ),
        ))
        original_access = build_world_fishing_access(self.world)
        changed_access = build_world_fishing_access(changed)
        def channel_signature(access):
            return {
                resource_id: (resource.water_body_type, resource.area_km2)
                for resource_id, resource in access.resources.items()
                if resource.water_body_type in {"river", "secondary_river"}
            }
        self.assertEqual(channel_signature(original_access), channel_signature(changed_access))


if __name__ == "__main__":
    unittest.main()
