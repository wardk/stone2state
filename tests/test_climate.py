from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace
from unittest.mock import patch

import numpy as np

from backend.surface_classes import SURFACE_OCEAN

from backend.climate import _distance_to_ocean_km, generate_climate
from backend.elevation import generate_elevation
from backend.generation import generate_world
from backend.topology import CylindricalTopology
from backend.world import ClimateConfig, TectonicsConfig, WorldConfig


def small_config(seed: int = 314) -> WorldConfig:
    return WorldConfig(
        grid_width=72,
        grid_height=44,
        seed=seed,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
        climate=ClimateConfig(moisture_transport_iterations=45),
    )


class ClimateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=small_config())

    def test_standalone_climate_uses_elevation_relative_to_explicit_sea_level(self):
        settings = ClimateConfig(moisture_transport_iterations=10)
        topology = CylindricalTopology(800, 400, 8, 4)
        elevation = np.tile(np.array([-200, -50, 0, 100, 400, 900, 100, -50]), (4, 1))
        baseline = generate_climate(
            settings, topology, elevation, np.random.default_rng(77), sea_level_m=0,
        )
        shifted = generate_climate(
            settings, topology, elevation + 125, np.random.default_rng(77), sea_level_m=125,
        )
        for name in baseline.__dataclass_fields__:
            np.testing.assert_array_equal(getattr(baseline, name), getattr(shifted, name))

    def test_climate_is_deterministic(self):
        other = generate_world(config=small_config())
        np.testing.assert_allclose(
            self.world.climate.annual_temperature_c,
            other.climate.annual_temperature_c,
        )
        np.testing.assert_allclose(
            self.world.climate.annual_precipitation_mm,
            other.climate.annual_precipitation_mm,
        )

    def test_ocean_distance_wraps_across_seam(self):
        topology = CylindricalTopology(800, 400, 8, 4)
        ocean = np.zeros((4, 8), dtype=bool)
        ocean[2, 0] = True
        distance = _distance_to_ocean_km(topology, ocean)
        self.assertEqual(distance[2, 7], topology.cell_width_km)

    def test_fields_are_finite_and_precipitation_is_nonnegative(self):
        climate = self.world.climate
        for field in (
            climate.annual_temperature_c,
            climate.seasonal_temperature_amplitude_c,
            climate.wind_x,
            climate.wind_y,
            climate.atmospheric_moisture,
            climate.annual_precipitation_mm,
            climate.seasonal_precipitation_mm,
        ):
            self.assertTrue(np.isfinite(field).all())
        self.assertTrue(np.all(climate.annual_precipitation_mm >= 0))

    def test_seasons_sum_to_annual_precipitation(self):
        np.testing.assert_allclose(
            self.world.climate.seasonal_precipitation_mm.sum(axis=0),
            self.world.climate.annual_precipitation_mm,
        )

    def test_elevation_component_only_cools_land(self):
        climate = self.world.climate
        land = self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m
        self.assertTrue(np.all(climate.temperature_elevation_effect_c[land] <= 0))
        high = land & (self.world.elevation_m > 1500)
        self.assertTrue(np.any(high))
        self.assertLess(float(np.mean(climate.temperature_elevation_effect_c[high])), -8.0)

    def test_hemispheres_have_opposite_temperature_phases(self):
        x = self.world.config.width_km * 0.37
        north_y = self.world.config.height_km * 0.25
        south_y = self.world.config.height_km * 0.75
        self.assertGreater(
            self.world.get_temperature(x, north_y, 200),
            self.world.get_temperature(x, north_y, 17.5),
        )
        self.assertLess(
            self.world.get_temperature(x, south_y, 200),
            self.world.get_temperature(x, south_y, 17.5),
        )

    def test_climate_queries_wrap_in_x(self):
        y = self.world.config.height_km * 0.42
        self.assertEqual(
            self.world.get_temperature(-25, y),
            self.world.get_temperature(self.world.config.width_km - 25, y),
        )
        self.assertEqual(
            self.world.get_precipitation(-25, y, "summer"),
            self.world.get_precipitation(self.world.config.width_km - 25, y, 2),
        )

    def test_climate_configuration_does_not_change_parent_layers(self):
        original = generate_world(config=small_config(99))
        warmer_config = replace(
            small_config(99),
            climate=replace(small_config(99).climate, equatorial_temperature_c=34),
        )
        warmer = generate_world(config=warmer_config)
        np.testing.assert_array_equal(original.plate_ids, warmer.plate_ids)
        np.testing.assert_allclose(original.elevation_m, warmer.elevation_m)
        self.assertGreater(
            float(np.max(warmer.annual_temperature_c)),
            float(np.max(original.annual_temperature_c)),
        )

    def test_climate_rng_is_independent_from_elevation_rng_consumption(self):
        config = small_config(101)
        baseline = generate_world(config=config)

        def elevation_with_extra_rng_consumption(*args, **kwargs):
            result = generate_elevation(*args, **kwargs)
            args[-1].random(10_000)
            return result

        with patch("backend.landscape_foundation.generate_elevation", side_effect=elevation_with_extra_rng_consumption):
            changed = generate_world(config=config)
        np.testing.assert_allclose(
            baseline.climate.annual_precipitation_mm,
            changed.climate.annual_precipitation_mm,
        )

    def test_orographic_component_is_present_and_explainable(self):
        orographic = self.world.climate.orographic_precipitation_mm
        ocean = self.world.hydrology.surface_class_code == SURFACE_OCEAN
        land = ~ocean
        self.assertGreater(float(np.max(orographic[land])), 0.0)
        self.assertTrue(np.all(orographic[ocean] == 0.0))
        np.testing.assert_allclose(
            self.world.climate.annual_precipitation_mm,
            self.world.climate.background_precipitation_mm + orographic,
        )

    def test_ocean_uses_marine_classification(self):
        ocean_cells = np.argwhere(self.world.hydrology.surface_class_code == SURFACE_OCEAN)
        self.assertGreater(len(ocean_cells), 0)
        y, x = ocean_cells[len(ocean_cells) // 2]
        wx, wy = self.world.topology.cell_center(int(x), int(y))
        description = self.world.get_climate_summary(wx, wy)["description"]
        self.assertIn("marine", description)
        self.assertNotIn(description, {"warm arid", "warm dry", "polar arid"})


if __name__ == "__main__":
    unittest.main()
