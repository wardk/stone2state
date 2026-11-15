"""Checks for the isolated unmet-resource overseas experiment."""
import unittest

import numpy as np

from backend.overseas_mvp import OverseasConfig, apply_deals, regional_resource_access, score_opportunity, select_deals


class OverseasMvpTests(unittest.TestCase):
    def setUp(self):
        self.config = OverseasConfig()
        self.profiles = np.array([[.05, .8], [.8, .05], [.95, .8], [.1, .5]])
        self.mass = np.array([1_000_000., 500_000., 20_000., 100_000.])

    def test_unmet_resource_can_attract_a_much_weaker_supplier(self):
        access = regional_resource_access(self.profiles, ())
        score = score_opportunity(access, self.profiles, 0, 2, 0,
                                  self.mass, .6, 2100, 20, self.config)
        self.assertGreater(score, self.config.minimum_score)
        changed_mass = self.mass.copy()
        changed_mass[2] = 2_000_000
        self.assertEqual(score, score_opportunity(access, self.profiles, 0, 2, 0,
                                                  changed_mass, .6, 2100, 20, self.config))

    def test_regional_partner_removes_the_resource_gap(self):
        before = regional_resource_access(self.profiles, ())
        after = regional_resource_access(self.profiles, [{"a": 0, "b": 1, "cost": 0}])
        self.assertGreater(after[0, 0], before[0, 0])
        self.assertGreater(score_opportunity(before, self.profiles, 0, 2, 0,
                                             self.mass, .6, 2100, 20, self.config), 0)
        self.assertEqual(score_opportunity(after, self.profiles, 0, 2, 0,
                                            self.mass, .6, 2100, 20, self.config), 0)

    def test_relative_sailing_difficulty_changes_offer_score(self):
        access = regional_resource_access(self.profiles, ())
        neutral = score_opportunity(access, self.profiles, 0, 2, 0,
                                    self.mass, .6, 1800, 20, self.config)
        harder = score_opportunity(access, self.profiles, 0, 2, 0,
                                   self.mass, .6, 2100, 20, self.config)
        self.assertAlmostEqual(harder / neutral, np.exp(-300 / self.config.sea_difficulty_scale_km_equivalent))

    def test_best_offers_respect_resource_and_supplier_limits(self):
        offers = [dict(buyer=b, supplier=s, resource=r, score=score)
                  for b, s, r, score in ((0, 1, "salt", .1), (0, 2, "salt", .09),
                                          (0, 1, "iron", .08), (0, 1, "copper", .07),
                                          (2, 1, "salt", .06))]
        chosen = select_deals(offers, self.config)
        self.assertEqual([(o["buyer"], o["supplier"], o["resource"]) for o in chosen],
                         [(0, 1, "salt"), (0, 1, "iron"), (2, 1, "salt")])

    def test_uplift_is_bounded_and_separate_gateway_receives_service_gain(self):
        clusters = [{"members": [0]}, {"members": [1]}, {"members": [2]}]
        deals = [{"buyer": 0, "supplier": 1, "buyer_gateway_cluster": 2, "score": .04}]
        final, roles = apply_deals([.5, .2, .3], clusters, deals, 3)
        self.assertGreater(final[0], .5)
        self.assertGreater(final[1], .2)
        self.assertGreater(final[2], .3)
        self.assertGreater(final[0] - .5, final[2] - .3)
        self.assertTrue(np.all(final <= 1))
        control, _ = apply_deals([.5, .2, .3], clusters, [], 3)
        np.testing.assert_array_equal(control, [.5, .2, .3])
        self.assertEqual(roles[0]["gateway"], 2)

    def test_invalid_distance_limits_rejected(self):
        with self.assertRaises(ValueError):
            OverseasConfig(min_sea_km=4000, max_sea_km=1400).validate()


if __name__ == "__main__":
    unittest.main()
