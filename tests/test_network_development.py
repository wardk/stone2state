from dataclasses import replace
import unittest

import numpy as np

from backend.generation import generate_world
from backend.compare_network_integration import routed_catchment_variant, routed_connection_variant
from backend.network_development import generate_network_development
from backend.world import WorldConfig


class NetworkDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(grid_width=32, grid_height=20, seed=7))

    def test_canonical_ids_and_conserved_support(self):
        world = self.world
        layer = world.network_development
        candidate_ids = {item.id for item in world.population_geography.candidates}
        connection_ids = {item.id for item in world.population_geography.connections}
        self.assertEqual({item.candidate_id for item in layer.centres}, candidate_ids)
        self.assertEqual({item.connection_id for item in layer.links}, connection_ids)
        self.assertAlmostEqual(layer.assigned_support_people + layer.unassigned_support_people,
                               world.population_geography.support.conservative_support_people.sum(), places=4)
        self.assertLessEqual(layer.developed_support_people, layer.assigned_support_people + 1e-6)
        self.assertAlmostEqual(layer.dispersed_support_people + layer.developed_support_people,
                               layer.assigned_support_people, places=4)
        for exchange in layer.exchanges:
            self.assertTrue(exchange.path)
            self.assertTrue(all(leg.connection_id in connection_ids for leg in exchange.path))
            self.assertTrue(set(exchange.junction_centre_ids) <= candidate_ids)
            self.assertTrue(set(exchange.transfer_centre_ids) <= candidate_ids)
            for leg in exchange.path:
                self.assertIn(leg.mode, next(edge for edge in world.population_geography.connections
                                             if edge.id == leg.connection_id).eligible_modes)

    def test_ecological_resources_influence_exchange_on_the_same_geography(self):
        world = self.world
        ecological = {"giant_pulp", "shed_keratin", "carcass_salvage"}
        self.assertLessEqual(ecological, set(world.network_development.resource_ids))
        # Keep the same basket and denominator: only ecological availability changes.
        resources = replace(world.resource_potential, by_resource={
            key: np.zeros_like(values) if key in ecological else values
            for key, values in world.resource_potential.by_resource.items()
        })
        control = generate_network_development(world.config.network_development, world.topology,
                                               world.population_geography, resources)
        actual = world.network_development
        self.assertEqual(actual.assigned_support_people, control.assigned_support_people)
        self.assertEqual(actual.unassigned_support_people, control.unassigned_support_people)
        self.assertEqual([c.centre_ids for c in actual.clusters], [c.centre_ids for c in control.clusters])
        self.assertEqual([c.baseline_strength for c in actual.centres], [c.baseline_strength for c in control.centres])
        self.assertNotEqual([c.development_strength for c in actual.centres],
                            [c.development_strength for c in control.centres])
        self.assertNotEqual([link.sustained_activity_index for link in actual.links],
                            [link.sustained_activity_index for link in control.links])
        # The old explicit basket remains a control, unaffected by ecological fields.
        legacy_config = replace(world.config.network_development, profile_resources=tuple(
            key for key in actual.resource_ids if key not in ecological))
        legacy = generate_network_development(legacy_config, world.topology,
                                              world.population_geography, world.resource_potential)
        legacy_zeroed = generate_network_development(legacy_config, world.topology,
                                                     world.population_geography, resources)
        self.assertEqual(legacy.centres, legacy_zeroed.centres)
        self.assertEqual(legacy.links, legacy_zeroed.links)

    def test_exchange_control_and_seed_isolation(self):
        world = self.world
        config = world.config.network_development
        geography = world.population_geography
        resources = world.resource_potential
        control = generate_network_development(replace(config, exchange_strength=0), world.topology, geography, resources)
        self.assertFalse(control.exchanges)
        self.assertTrue(all(abs(item.development_strength - item.baseline_strength) < 1e-10
                            for item in control.centres))
        variant = generate_network_development(replace(config, development_seed=config.development_seed + 1),
                                               world.topology, geography, resources)
        self.assertEqual({item.candidate_id for item in variant.centres},
                         {item.candidate_id for item in world.network_development.centres})
        self.assertEqual({item.connection_id for item in variant.links},
                         {item.connection_id for item in world.network_development.links})
        self.assertNotEqual([item.development_strength for item in variant.centres],
                            [item.development_strength for item in world.network_development.centres])

    def test_directional_costs_and_link_selection_threshold(self):
        world = self.world
        layer = world.network_development
        for link in layer.links:
            if link.effective_freight_hours_by_direction is not None:
                self.assertEqual(len(link.effective_freight_hours_by_direction), 2)
                self.assertTrue(all(0 < value < float("inf") for value in link.effective_freight_hours_by_direction))
        stricter = generate_network_development(
            replace(world.config.network_development, sustained_activity_fraction=0.05),
            world.topology, world.population_geography, world.resource_potential)
        self.assertLessEqual(sum(item.selected for item in stricter.links),
                             sum(item.selected for item in layer.links))

    def test_route_comparisons_preserve_sources_and_never_add_links(self):
        world = self.world
        routed = routed_catchment_variant(world)
        self.assertEqual([item.source_id for item in routed.entitlements],
                         [item.source_id for item in world.population_geography.entitlements])
        result = generate_network_development(world.config.network_development,
                                              world.topology, routed, world.resource_potential)
        self.assertAlmostEqual(result.assigned_support_people + result.unassigned_support_people,
                               world.population_geography.support.conservative_support_people.sum(), places=4)
        canonical = {item.id for item in world.population_geography.connections}
        for mode in ("pack", "river_or_lake"):
            variant = routed_connection_variant(world, mode)
            self.assertTrue({item.id for item in variant.connections} <= canonical)


if __name__ == "__main__":
    unittest.main()
