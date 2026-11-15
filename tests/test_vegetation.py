from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace

import numpy as np

from backend.generation import generate_world
from backend.vegetation import generate_vegetation
from backend.world import ClimateConfig, TectonicsConfig, VegetationConfig, WorldConfig


def small_config(seed: int = 8642) -> WorldConfig:
    return WorldConfig(
        width_km=2400,
        height_km=1600,
        grid_width=80,
        grid_height=52,
        seed=seed,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=11)),
        climate=ClimateConfig(moisture_transport_iterations=20),
    )


class VegetationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=small_config())

    def test_vegetation_is_deterministic(self):
        other = generate_world(config=small_config())
        for first, second in (
            (self.world.vegetation.biome_code, other.vegetation.biome_code),
            (self.world.vegetation.potential_productivity_kg_m2_year, other.vegetation.potential_productivity_kg_m2_year),
            (self.world.vegetation.tree_cover_fraction, other.vegetation.tree_cover_fraction),
        ):
            np.testing.assert_array_equal(first, second)

    def test_fields_are_bounded_and_water_has_no_terrestrial_vegetation(self):
        layer = self.world.vegetation
        water = (self.world.elevation_m < self.world.config.landscape_foundation.elevation.sea_level_m) | (self.world.hydrology.lake_id >= 0)
        land = ~water
        bounded = (
            layer.growing_season_fraction,
            layer.moisture_availability,
            layer.nutrient_availability,
            layer.tree_cover_fraction,
            layer.shrub_cover_fraction,
            layer.grass_cover_fraction,
            layer.bare_ground_fraction,
            layer.flammability,
        )
        for field in bounded:
            self.assertTrue(np.isfinite(field).all())
            self.assertTrue(np.all((field >= 0.0) & (field <= 1.0)))
        np.testing.assert_allclose(
            layer.tree_cover_fraction[land]
            + layer.shrub_cover_fraction[land]
            + layer.grass_cover_fraction[land]
            + layer.bare_ground_fraction[land],
            1.0,
        )
        self.assertTrue(np.all(layer.potential_productivity_kg_m2_year[water] == 0.0))
        self.assertTrue(np.all(layer.biome_code[water] == 0))

    def test_layer_has_world_scale_variety(self):
        land = (self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m) & (self.world.hydrology.lake_id < 0)
        self.assertGreaterEqual(np.unique(self.world.vegetation.biome_code[land]).size, 4)
        self.assertGreater(float(np.ptp(self.world.vegetation.potential_productivity_kg_m2_year[land])), 0.5)
        self.assertGreater(float(np.max(self.world.vegetation.tree_cover_fraction[land])), 0.25)

    def test_vegetation_settings_do_not_change_parent_layers(self):
        original = generate_world(config=small_config(900))
        changed = generate_world(config=replace(
            small_config(900),
            vegetation=VegetationConfig(maximum_productivity_kg_m2_year=1.2),
        ))
        np.testing.assert_array_equal(original.elevation_m, changed.elevation_m)
        np.testing.assert_array_equal(original.climate.annual_precipitation_mm, changed.climate.annual_precipitation_mm)
        np.testing.assert_array_equal(original.hydrology.downstream_x, changed.hydrology.downstream_x)
        np.testing.assert_array_equal(original.soil.soil_class_code, changed.soil.soil_class_code)
        self.assertFalse(np.array_equal(
            original.vegetation.potential_productivity_kg_m2_year,
            changed.vegetation.potential_productivity_kg_m2_year,
        ))

    def test_flow_accumulation_alone_does_not_create_biome_checkerboard(self):
        shape = self.world.elevation_m.shape
        checkerboard = 1 + 31 * (np.indices(shape).sum(axis=0) % 2)
        baseline_hydrology = replace(
            self.world.hydrology,
            flow_accumulation_cells=np.ones(shape, dtype=np.int64),
            secondary_channel_area_km2=np.zeros(shape, dtype=float),
            geomorphic_floodplain_fraction=np.zeros(shape, dtype=float),
            perenniality_index=np.ones(shape, dtype=float),
        )
        checkerboard_hydrology = replace(
            baseline_hydrology,
            flow_accumulation_cells=checkerboard,
        )

        baseline = generate_vegetation(
            self.world.config.vegetation,
            self.world.elevation_m,
            self.world.climate,
            baseline_hydrology,
            self.world.soil,
            np.random.default_rng(123),
            cell_area_km2=self.world.topology.cell_width_km * self.world.topology.cell_height_km,
        )
        changed = generate_vegetation(
            self.world.config.vegetation,
            self.world.elevation_m,
            self.world.climate,
            checkerboard_hydrology,
            self.world.soil,
            np.random.default_rng(123),
            cell_area_km2=self.world.topology.cell_width_km * self.world.topology.cell_height_km,
        )

        np.testing.assert_array_equal(baseline.moisture_availability, changed.moisture_availability)
        np.testing.assert_array_equal(baseline.biome_code, changed.biome_code)

    def test_queries_wrap_in_x(self):
        y = self.world.config.height_km * 0.45
        self.assertEqual(
            self.world.get_vegetation(-20, y),
            self.world.get_vegetation(self.world.config.width_km - 20, y),
        )
        self.assertEqual(
            self.world.get_biome(-20, y),
            self.world.get_biome(self.world.config.width_km - 20, y),
        )


if __name__ == "__main__":
    unittest.main()
