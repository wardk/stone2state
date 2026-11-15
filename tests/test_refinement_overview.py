from __future__ import annotations

from types import SimpleNamespace
import unittest

import numpy as np

from backend.refinement_overview import build_refinement_overview
from backend.surface_classes import SURFACE_LAND, SURFACE_OCEAN
from backend.topology import CylindricalTopology
from backend.world import WorldConfig


def world_with_river(edges, elevation):
    config = WorldConfig(width_km=200, height_km=150, grid_width=8, grid_height=6)
    parents = sorted({source for source, _ in edges})
    hydrology = SimpleNamespace(
        river_nodes=[{"x_index": x, "y_index": y} for x, y in parents],
        lake_id=np.full((6, 8), -1, dtype=int))
    return SimpleNamespace(config=config, topology=CylindricalTopology(200, 150, 8, 6),
                           elevation=SimpleNamespace(elevation_m=elevation), hydrology=hydrology)


class RefinementOverviewTests(unittest.TestCase):
    def test_overview_preserves_parent_surface_class_and_river_addresses(self):
        elevation = np.full((6, 8), 100.0)
        elevation[2, 2] = -15.0
        elevation[:, 7] = -20.0
        world = world_with_river([((1, 2), (2, 2))], elevation)
        classes = np.full((6, 8), SURFACE_LAND, dtype=np.int8)
        classes[:, 7] = SURFACE_OCEAN
        world.hydrology.surface_class_code = classes
        data = build_refinement_overview(world)
        self.assertEqual(data["grid_width"], 8)
        self.assertEqual(data["grid_height"], 6)
        self.assertEqual(len(data["elevation_m"]), 48)
        self.assertEqual(data["surface_class_code"][2 * 8 + 2], SURFACE_LAND)
        self.assertEqual(data["surface_class_code"][2 * 8 + 7], SURFACE_OCEAN)
        self.assertIn({"x": 1, "y": 2}, data["river_nodes"])


if __name__ == "__main__":
    unittest.main()
