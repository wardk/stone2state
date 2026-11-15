from dataclasses import replace
from types import SimpleNamespace
import unittest

import numpy as np

from backend.compare_network_mvp import persistence, regional_values, weighted_correlation
from backend.network_mvp import NetworkExperimentConfig, develop_network
from backend.topology import CylindricalTopology


class ComparisonTests(unittest.TestCase):
    def test_regional_values_weight_sources_and_ignore_unassigned_cells(self):
        values, support = regional_values([.1, .5], np.array([[0, 1, -1, 1]]),
                                          np.array([[1., 3., 100., 2.]]), columns=2, rows=1)
        np.testing.assert_allclose(values, [.4, .5])
        np.testing.assert_array_equal(support, [4, 2])

    def test_correlation_handles_constants_and_weights(self):
        self.assertIsNone(weighted_correlation([0, 0], [1, 2], [1, 1]))
        self.assertAlmostEqual(weighted_correlation([1, 2, 100], [1, 2, -100], [1, 1, 0]), 1)
        self.assertAlmostEqual(weighted_correlation([1, 2], [2, 1], [1, 1]), -1)

    def test_corridor_persistence_counts_substantial_use(self):
        runs = [{"edge_exchange": [1, 100, 0]}, {"edge_exchange": [2, 0, 100]}]
        self.assertEqual(persistence(runs, [2, 5, 5]), [.5, .5, .5])

    def test_fixed_partition_preserves_baseline_across_exchange_seeds(self):
        candidates = [SimpleNamespace(id=f"c{i}", x_km=i*100, y_km=500) for i in range(4)]
        links = [dict(a=a, b=b, hours=20, local_hours=20, capacity=.7, mode="pack")
                 for a, b in ((0, 1), (1, 2), (2, 3))]
        support = np.full(4, 1000.)
        profiles = np.array([[.1], [.1], [.9], [.9]])
        topology = CylindricalTopology(2000, 1000, 20, 10)
        config = NetworkExperimentConfig()
        partition = [[0, 1], [2, 3]]
        a = develop_network(candidates, links, support, profiles, topology, config, fixed_members=partition)
        b = develop_network(candidates, links, support, profiles, topology,
                            replace(config, development_seed=9), fixed_members=partition)
        self.assertEqual([c["members"] for c in a["clusters"]], partition)
        self.assertEqual(a["baseline"], b["baseline"])
        self.assertEqual(a["cluster_of"], b["cluster_of"])
        self.assertEqual(partition, [[0, 1], [2, 3]])
        with self.assertRaises(ValueError):
            develop_network(candidates, links, support, profiles, topology, config, fixed_members=[[0, 1], [1, 3]])


if __name__ == "__main__":
    unittest.main()
