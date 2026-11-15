"""Geological site constraints and stable export behavior."""

import unittest
from dataclasses import replace

import numpy as np

from backend.generation import generate_world
from backend.volcanism import build_volcanism
from backend.world import WorldConfig


class VolcanismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig())

    def test_sites_have_supported_causes_and_distinct_ids(self):
        world = self.world
        layer = world.volcanism
        self.assertGreater(len(layer.volcanic_systems), 0)
        self.assertGreater(len(layer.hydrothermal_complexes), 0)
        self.assertEqual(len({s.id for s in layer.volcanic_systems}), len(layer.volcanic_systems))
        self.assertEqual(len({s.id for s in layer.hydrothermal_complexes}), len(layer.hydrothermal_complexes))
        for site in layer.volcanic_systems:
            self.assertIn(site.setting, {"continental_arc", "island_arc", "continental_rift"})
            self.assertGreater(layer.volcanic_potential[site.y_index, site.x_index], 0)
        for site in layer.hydrothermal_complexes:
            y, x = site.y_index, site.x_index
            self.assertEqual(int(world.hydrology.surface_class_code[y, x]), 2)
            self.assertGreaterEqual(layer.hydrothermal_recharge[y, x], world.config.volcanism.recharge_threshold)
            self.assertGreaterEqual(layer.hydrothermal_circulation[y, x], world.config.volcanism.permeability_threshold)
            self.assertGreaterEqual(layer.hydrothermal_potential[y, x], world.config.volcanism.hydrothermal_threshold)
        for sites, minimum in ((layer.volcanic_systems, world.config.volcanism.volcanic_spacing_km),
                               (layer.hydrothermal_complexes, world.config.volcanism.hydrothermal_spacing_km)):
            for i, site in enumerate(sites):
                for other in sites[i+1:]:
                    self.assertGreaterEqual(
                        world.topology.distance((site.x_km, site.y_km), (other.x_km, other.y_km)),
                        minimum - 1e-6,
                    )

    def test_repeatable_and_optional_without_upstream_changes(self):
        world = self.world
        args = (world.topology, world.bedrock, world.elevation, world.hydrology,
                world.climate, world.layer_seeds["volcanism"])
        repeated = build_volcanism(world.config.volcanism, *args).layer
        self.assertEqual([s.id for s in world.volcanism.volcanic_systems],
                         [s.id for s in repeated.volcanic_systems])
        disabled = build_volcanism(replace(world.config.volcanism, enabled=False), *args).layer
        self.assertFalse(disabled.volcanic_systems)
        self.assertFalse(disabled.hydrothermal_complexes)
        self.assertTrue(np.all(disabled.volcanic_potential == 0))
        self.assertTrue(np.all(disabled.hydrothermal_potential == 0))
        self.assertGreater(np.max(world.bedrock.geothermal_activity), 0)


if __name__ == "__main__":
    unittest.main()
