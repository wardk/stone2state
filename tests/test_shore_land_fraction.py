"""The parent food area follows the same deterministic shore mask as a tile."""
from __future__ import annotations

import unittest

import numpy as np

from backend.agriculture import cell_food_environment
from backend.generation import generate_world
from backend.shore_land_fraction import derive_shore_dry_land_fraction
from backend.tile_interior import generate_tile
from backend.tile_parent_contract import TILE_LAKE, TILE_OCEAN
from backend.tile_refinement import TileParent
from backend.world import LandscapeFoundationConfig, TectonicsConfig, WorldConfig


class ShoreLandFractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(
            width_km=800, height_km=500, grid_width=32, grid_height=20,
            seed=280880,
            landscape_foundation=LandscapeFoundationConfig(
                tectonics=TectonicsConfig(plate_count=8)),
        ))

    def test_parent_fraction_matches_requested_tile_without_changing_physics(self):
        world = self.world
        before_elevation = world.elevation.elevation_m.copy()
        before_receiver = world.hydrology.downstream_x.copy()
        before_discharge = world.hydrology.discharge_m3_s.copy()
        fractions, count, refined = derive_shore_dry_land_fraction(
            world.config, world.topology, world.elevation, world.hydrology)
        self.assertTrue(refined)
        self.assertGreater(count, 0)
        np.testing.assert_array_equal(fractions, world.food_production_potential.dry_land_fraction)
        np.testing.assert_array_equal(before_elevation, world.elevation.elevation_m)
        np.testing.assert_array_equal(before_receiver, world.hydrology.downstream_x)
        np.testing.assert_array_equal(before_discharge, world.hydrology.discharge_m3_s)
        tiles = TileParent.from_parent(world)
        y, x = np.argwhere((fractions > 0) & (fractions < 1))[0]
        tile = generate_tile(tiles, int(x), int(y))
        self.assertEqual(fractions[y, x], float(np.mean(~tile.is_water)))

    def test_food_area_is_bounded_by_dry_land(self):
        world = self.world
        food = world.food_production_potential
        dry = food.dry_land_fraction
        self.assertTrue(np.all((dry >= 0) & (dry <= 1)))
        tiles = TileParent.from_parent(world)
        water = np.isin(tiles.contract.tile_kind, (TILE_OCEAN, TILE_LAKE))
        self.assertTrue(np.all(dry[water] == 0))
        productive = sum(values for name, values in food.land_capability_fractions.items()
                         if name != "unusable")
        self.assertTrue(np.all(productive <= dry + 1e-12))
        y, x = np.argwhere((dry > 0) & (dry < 1))[0]
        environment = cell_food_environment(world, (int(x) + .5) * 25, (int(y) + .5) * 25)
        self.assertEqual(environment.usable_land_fraction, float(dry[y, x]))


if __name__ == "__main__":
    unittest.main()
