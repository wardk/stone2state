from dataclasses import replace
import unittest

from backend.generation import generate_world
from backend.settlement_snapshot import generate_settlement_snapshot
from backend.world import WorldConfig


class SettlementSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(grid_width=32, grid_height=20, seed=7))

    def test_conserved_sources_and_canonical_sites(self):
        world = self.world
        layer = world.settlement_snapshot
        candidate_ids = {item.id for item in world.population_geography.candidates}
        connection_ids = {item.id for item in world.population_geography.connections}
        self.assertEqual({item.candidate_id for item in layer.candidate_decisions}, candidate_ids)
        self.assertTrue({item.candidate_id for item in layer.settlements} <= candidate_ids)
        self.assertEqual(len({item.id for item in layer.settlements}), len(layer.settlements))
        self.assertTrue(all(set(item.potential_connection_ids) <= connection_ids for item in layer.settlements))
        self.assertTrue(all(item.population_reference_people >= world.config.settlement_snapshot.minimum_mapped_population
                            for item in layer.settlements))
        self.assertAlmostEqual(layer.urban_reference_people + layer.rural_centre_reference_people,
                               layer.settled_reference_people, places=4)
        self.assertEqual({item.tier for item in layer.settlements},
                         {"regional urban centre", "local rural centre"})
        self.assertAlmostEqual(sum(item.rural_reference_people for item in layer.rural_place_estimates),
                               layer.dispersed_reference_people, places=4)
        for row in layer.source_allocations:
            self.assertAlmostEqual(sum(amount for _, amount in row.settlement_allocations)
                                   + row.dispersed_reference_people + row.unplaced_reference_people,
                                   row.target_reference_people, places=6)
        entitlements = {item.source_id: item for item in world.population_geography.entitlements}
        for row in layer.source_allocations:
            shares = {item.centre_id: item.fraction for item in entitlements[row.source_id].assignments}
            for cid, amount in row.settlement_allocations:
                self.assertLessEqual(amount, row.target_reference_people * shares[cid] + 1e-6)
        self.assertAlmostEqual(layer.settled_reference_people + layer.dispersed_reference_people
                               + layer.unplaced_reference_people, layer.target_reference_people, places=4)
        self.assertAlmostEqual(layer.dispersed_population.sum(), layer.dispersed_reference_people, places=4)

    def test_zero_centre_shares_keep_population_dispersed(self):
        world = self.world
        config = replace(world.config.settlement_snapshot, urban_share=0, rural_centre_share=0)
        layer = generate_settlement_snapshot(config, world.topology,
                                             world.population_geography, world.network_development)
        self.assertFalse(layer.settlements)
        self.assertAlmostEqual(layer.target_reference_people, layer.dispersed_reference_people, places=4)

    def test_snapshot_seed_does_not_change_upstream(self):
        world = self.world
        config = replace(world.config.settlement_snapshot, snapshot_seed=22, persistence_strength=0.8)
        variant = generate_settlement_snapshot(config, world.topology,
                                               world.population_geography, world.network_development)
        self.assertEqual({item.candidate_id for item in variant.candidate_decisions},
                         {item.id for item in world.population_geography.candidates})
        self.assertAlmostEqual(variant.target_reference_people,
                               world.settlement_snapshot.target_reference_people, places=4)
        self.assertNotEqual([item.site_score for item in variant.candidate_decisions],
                            [item.site_score for item in world.settlement_snapshot.candidate_decisions])
        self.assertFalse(hasattr(world.network_development.centres[0], "selected"))

    def test_reordered_canonical_records_do_not_change_snapshot(self):
        world = self.world
        geography = replace(world.population_geography,
                            candidates=tuple(reversed(world.population_geography.candidates)),
                            connections=tuple(reversed(world.population_geography.connections)),
                            entitlements=tuple(reversed(world.population_geography.entitlements)))
        network = replace(world.network_development,
                          centres=tuple(reversed(world.network_development.centres)))
        variant = generate_settlement_snapshot(world.config.settlement_snapshot, world.topology,
                                               geography, network)
        self.assertEqual(variant.candidate_decisions, world.settlement_snapshot.candidate_decisions)
        self.assertEqual(variant.settlements, world.settlement_snapshot.settlements)
        self.assertEqual(variant.source_allocations, world.settlement_snapshot.source_allocations)

    def test_concentration_and_urban_share_affect_snapshot(self):
        world = self.world
        config = world.config.settlement_snapshot
        spread = generate_settlement_snapshot(replace(config, centre_concentration=0), world.topology,
                                              world.population_geography, world.network_development)
        concentrated = generate_settlement_snapshot(replace(config, centre_concentration=1), world.topology,
                                                    world.population_geography, world.network_development)
        more_settled = generate_settlement_snapshot(replace(config, urban_share=0.3), world.topology,
                                                   world.population_geography, world.network_development)
        self.assertGreater(
            sum(item.tier == "regional urban centre" for item in spread.settlements),
            sum(item.tier == "regional urban centre" for item in concentrated.settlements),
        )
        self.assertGreater(more_settled.settled_reference_people, world.settlement_snapshot.settled_reference_people)
        self.assertAlmostEqual(more_settled.target_reference_people,
                               world.settlement_snapshot.target_reference_people, places=4)


if __name__ == "__main__":
    unittest.main()
