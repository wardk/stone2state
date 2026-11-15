"""Behavioral checks for the isolated network experiment."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

import numpy as np

from backend.grid_routing import grid_search
from backend.network_mvp import NetworkExperimentConfig, develop_network, prepare_geography
from backend.generation import generate_world
from backend.world import WorldConfig
from backend.topology import CylindricalTopology


class NetworkMvpTests(unittest.TestCase):
    def setUp(self):
        self.topology = CylindricalTopology(2000, 1000, 20, 10)
        self.candidates = [SimpleNamespace(id=f"c{i}", x_km=x, y_km=500)
                           for i, x in enumerate((100, 200, 700, 800, 1300))]
        self.support = np.array([1000., 1200., 1100., 900., 1000.])
        self.profiles = np.array([[.9, .1], [.9, .1], [.1, .9], [.1, .9], [.5, .5]])
        self.links = [dict(a=a, b=b, hours=h, local_hours=h, capacity=.7, mode="pack")
                      for a, b, h in ((0, 1, 15), (2, 3, 15), (1, 2, 60))]
        self.config = NetworkExperimentConfig(historical_variation=0)

    def run_network(self, **changes):
        return develop_network(self.candidates, self.links, self.support, self.profiles,
                               self.topology, replace(self.config, **changes))

    def test_connected_complementary_clusters_develop_but_isolated_centre_does_not(self):
        result = self.run_network()
        self.assertEqual([c["members"] for c in result["clusters"]], [[0, 1], [2, 3], [4]])
        base, final = np.array(result["baseline"]), np.array(result["history"][-1]["occupation"])
        self.assertTrue(np.all(final[:4] > base[:4]))
        self.assertEqual(final[4], base[4])
        self.assertTrue(np.all(final <= 1))
        self.assertEqual(len(result["history"][-1]["trades"]), 1)

    def test_no_exchange_control_preserves_local_baseline(self):
        result = self.run_network(exchange_strength=0)
        for state in result["history"]:
            np.testing.assert_allclose(state["occupation"], result["baseline"])
            self.assertEqual(state["trades"], [])
            self.assertTrue(all(v == 0 for v in state["investment"]))

    def test_parallel_modes_do_not_duplicate_local_support(self):
        result = self.run_network()
        parallel = self.links + [dict(self.links[0], mode="river_or_lake")]
        other = develop_network(self.candidates, parallel, self.support, self.profiles,
                                self.topology, self.config)
        np.testing.assert_array_equal(result["baseline"], other["baseline"])

    def test_complementarity_and_feasibility_change_exchange(self):
        varied = self.run_network()
        similar = develop_network(self.candidates, self.links, self.support,
                                  np.full((5, 2), .5), self.topology, self.config)
        self.assertGreater(varied["history"][1]["trades"][0]["benefit"],
                           similar["history"][1]["trades"][0]["benefit"])
        expensive = [dict(l, hours=1000 if l["local_hours"] == 60 else l["hours"]) for l in self.links]
        costly = develop_network(self.candidates, expensive, self.support, self.profiles,
                                 self.topology, self.config)
        self.assertEqual(costly["history"][1]["trades"], [])
        np.testing.assert_allclose(costly["history"][-1]["occupation"], costly["baseline"])

    def test_exchange_participation_is_bounded_by_cluster_budget(self):
        result = self.run_network()
        for previous, state in zip(result["history"], result["history"][1:]):
            for cluster, activity in zip(result["clusters"], state["cluster_exchange"]):
                mass = sum(self.support[i] * previous["occupation"][i] for i in cluster["members"])
                self.assertLessEqual(activity, mass * .25 + 1e-9)

    def test_reproducible_and_investment_changes_later_costs(self):
        self.assertEqual(self.run_network(), self.run_network())
        invested = self.run_network()
        fixed = self.run_network(investment_strength=0)
        self.assertLess(invested["history"][-1]["trades"][0]["cost"], fixed["history"][-1]["trades"][0]["cost"])

    def test_routing_respects_water_and_cylinder(self):
        topology = CylindricalTopology(50, 30, 5, 3)
        rates = np.full((3, 5), np.inf)
        rates[1, 0] = rates[1, 4] = rates[1, 2] = 1
        distances, _, owners = grid_search(topology, rates, [((0, 1), 0)], 100)
        self.assertEqual(distances[(4, 1)], 10)
        self.assertNotIn((2, 1), owners)

    def test_diagonal_does_not_cross_blocked_corner(self):
        rates = np.full((3, 5), np.inf)
        rates[0, 0] = rates[1, 1] = 1
        distances, _, _ = grid_search(CylindricalTopology(50, 30, 5, 3), rates, [((0, 0), 0)], 100)
        self.assertNotIn((1, 1), distances)

    def test_empty_network_and_invalid_config(self):
        result = develop_network([], [], np.array([]), np.empty((0, 2)), self.topology, self.config)
        self.assertEqual(result["clusters"], [])
        with self.assertRaises(ValueError):
            self.run_network(trade_cost_scale_hours=0)

    def test_intermediate_junction_can_gain_without_an_endpoint_exchange(self):
        links = self.links[:2] + [dict(a=a, b=b, hours=30, local_hours=60, capacity=.7, mode=mode)
                                  for a, b, mode in ((1, 4, "pack"), (4, 2, "river_or_lake"))]
        support = self.support.copy()
        support[4] = 30
        result = develop_network(self.candidates, links, support, self.profiles, self.topology,
                                 replace(self.config, exchange_partners=1))
        state = result["history"][1]
        self.assertEqual([(t["a"], t["b"]) for t in state["trades"]], [(0, 1)])
        self.assertEqual(state["cluster_exchange"][2], 0)
        self.assertGreater(state["occupation"][4], result["baseline"][4])


class NetworkMvpGeographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(seed=7, grid_width=64, grid_height=40))
        cls.prepared = prepare_geography(cls.world, NetworkExperimentConfig())

    def test_source_support_is_conserved_and_water_unassigned(self):
        _, _, support, _, owners, fractions = self.prepared
        available = self.world.population_geography.support.conservative_support_people
        self.assertAlmostEqual(float(support.sum()), float((available * fractions).sum()), places=6)
        self.assertTrue(np.all((fractions >= 0) & (fractions <= 1)))
        self.assertTrue(np.all(owners[self.world.hydrology.surface_class_code != 2] == -1))
        self.assertLessEqual(float(support.sum()), float(available.sum()))

    def test_mode_routes_are_feasible_and_connect_their_own_endpoints(self):
        candidates, links, *_ = self.prepared
        self.assertTrue(links)
        for link in links:
            a, b = candidates[link["a"]], candidates[link["b"]]
            self.assertEqual(link["path"][0], (a.x_index, a.y_index))
            self.assertEqual(link["path"][-1], (b.x_index, b.y_index))
            for x, y in link["path"][1:-1]:
                if link["mode"] == "pack":
                    self.assertTrue(np.isfinite(self.world.population_geography.movement.foot_hours_per_km[y, x]))
                elif link["mode"] == "river_or_lake":
                    self.assertTrue(np.isfinite(self.world.population_geography.movement.inland_water_hours_per_km[y, x]))
                else:
                    self.assertEqual(self.world.hydrology.surface_class_code[y, x], 0)
            self.assertGreaterEqual(link["hours"], 0)


if __name__ == "__main__":
    unittest.main()
