"""Behavioural checks for the physical sailing opportunity layer."""
import unittest
from types import SimpleNamespace

import numpy as np

from backend.sailing import SailingConfig, generate_sailing
from backend.surface_classes import SURFACE_LAND, SURFACE_OCEAN
from backend.topology import CylindricalTopology


def layer(rows, wind=(1.0, 0.0), influence=0.3):
    surface = np.array([[SURFACE_OCEAN if cell == "~" else SURFACE_LAND for cell in row]
                        for row in rows], dtype=np.int8)
    height, width = surface.shape
    topology = CylindricalTopology(width * 10, height * 10, width, height)
    climate = SimpleNamespace(wind_x=np.full(surface.shape, wind[0]),
                              wind_y=np.full(surface.shape, wind[1]))
    resources = SimpleNamespace(by_resource={"sheltered_harbour": np.zeros(surface.shape)})
    return generate_sailing(SailingConfig(influence), topology,
                            SimpleNamespace(surface_class_code=surface), climate, resources)


class SailingTests(unittest.TestCase):
    def test_directional_cost_and_neutral_symmetry(self):
        sailing = layer(["#~~~~#"])
        east = sailing.route((0, 0), (5, 0), include_path=True)
        west = sailing.route((5, 0), (0, 0), include_path=True)
        neutral_east = sailing.route((0, 0), (5, 0), wind_aware=False)
        neutral_west = sailing.route((5, 0), (0, 0), wind_aware=False)
        self.assertEqual((east.status, west.status), ("found", "found"))
        self.assertAlmostEqual(neutral_east.open_water_difficulty_km_equivalent,
                               neutral_west.open_water_difficulty_km_equivalent)
        self.assertNotEqual(east.open_water_difficulty_km_equivalent,
                            west.open_water_difficulty_km_equivalent)
        self.assertEqual(east.path, ((1, 0), (2, 0), (3, 0), (4, 0)))
        self.assertAlmostEqual(east.open_water_difficulty_km_equivalent, 21)
        self.assertAlmostEqual(west.open_water_difficulty_km_equivalent, 39)

    def test_wrap_and_disconnected_seas(self):
        sailing = layer(["~##~##"])
        self.assertEqual(sailing.route((1, 0), (4, 0)).status, "disconnected")
        sailing = layer(["~##~~"], wind=(1, 0))
        # Cells 5 and 0 are adjacent through the cylindrical display seam.
        self.assertEqual(sailing.move((4, 0), 1, 0).destination, (0, 0))
        self.assertIsNone(sailing.move((0, 0), 0, -1))

    def test_land_corner_cannot_be_cut(self):
        sailing = layer(["~#", "#~"])
        self.assertIsNone(sailing.move((0, 0), 1, 1))
        self.assertNotEqual(sailing.ocean_component[0, 0], sailing.ocean_component[1, 1])

    def test_wind_changes_only_cost(self):
        east = layer(["#~~~~#"], wind=(1, 0))
        west = layer(["#~~~~#"], wind=(-1, 0))
        route_east = east.route((0, 0), (5, 0))
        route_west = west.route((0, 0), (5, 0))
        self.assertTrue(np.array_equal(east.ocean_mask, west.ocean_mask))
        self.assertEqual(east.coastal_access((0, 0)), west.coastal_access((0, 0)))
        self.assertTrue(np.array_equal(east.sheltered_harbour, west.sheltered_harbour))
        self.assertNotEqual(route_east.open_water_difficulty_km_equivalent,
                            route_west.open_water_difficulty_km_equivalent)

    def test_limit_is_distinct_from_disconnection_and_paths_are_deterministic(self):
        sailing = layer(["#~~~~#"])
        first = sailing.route((0, 0), (5, 0), include_path=True, max_difficulty=10)
        self.assertEqual(first.status, "limit_exceeded")
        other = sailing.route((5, 0), (0, 0), include_path=True)
        second = sailing.route((0, 0), (5, 0), include_path=True)
        self.assertEqual(second, sailing.route((0, 0), (5, 0), include_path=True))
        self.assertEqual(other.status, "found")
        forwards = sailing.routes_from((0, 0), ((5, 0), (0, 0)), include_path=True)
        reversed_order = sailing.routes_from((0, 0), ((0, 0), (5, 0)), include_path=True)
        self.assertEqual(forwards, reversed_order)

    def test_config_rejects_nonpositive_move_cost(self):
        with self.assertRaises(ValueError):
            SailingConfig(1.0).validate()

    def test_bulk_cache_matches_individual_moves_and_is_lazy(self):
        sailing = layer(["#~~~~#", "#~~~~#", "##~~##"], wind=(0.6, -0.8))
        self.assertNotIn("_bulk_move_costs", sailing.__dict__)
        steps = ((-1, 0), (1, 0), (0, -1), (0, 1),
                 (-1, -1), (1, -1), (-1, 1), (1, 1))
        costs = sailing._bulk_move_costs
        for y in range(sailing.topology.grid_height):
            for x in range(sailing.topology.grid_width):
                for i, (dx, dy) in enumerate(steps):
                    move = sailing.move((x, y), dx, dy)
                    if move is None:
                        self.assertTrue(np.isinf(costs[i, y, x]))
                    else:
                        self.assertAlmostEqual(move.difficulty_km_equivalent, costs[i, y, x])

    def test_world_generation_does_not_materialize_costs_or_all_pairs(self):
        from backend.generation import generate_world
        from backend.world import WorldConfig
        world = generate_world(config=WorldConfig(grid_width=40, grid_height=25))
        self.assertNotIn("_bulk_move_costs", world.sailing.__dict__)
        self.assertFalse(any("route_cache" in name or "all_pairs" in name
                             for name in world.sailing.__dict__))


if __name__ == "__main__":
    unittest.main()
