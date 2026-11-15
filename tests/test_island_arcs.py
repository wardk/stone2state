import unittest

import numpy as np

from backend.elevation import _arc_variation, _island_arc_profile
from backend.world import ElevationConfig


class IslandArcTests(unittest.TestCase):
    def test_activity_is_continuous_at_lattice_boundaries(self):
        for pair in (61, 135, 1079):
            for index in range(-5, 6):
                position = index * 1200.0
                left = _arc_variation(pair, position - 0.01, 1200, 0)
                right = _arc_variation(pair, position + 0.01, 1200, 0)
                self.assertAlmostEqual(left, right, places=8)
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(left, 1)

    def test_long_arcs_include_emergent_clusters_and_submerged_peaks(self):
        config = ElevationConfig()
        for pair in (61, 135, 1079):
            positions = np.arange(-10000.0, 10000.0, 25.0)
            profile = np.array([max(_island_arc_profile(config, pair, y, d)
                                    for d in (75, 100, 125, 150, 175, 200))
                                for y in positions])
            self.assertTrue(np.isfinite(profile).all())
            self.assertTrue(np.all((profile >= 0) & (profile <= 1)))
            emerged = profile * config.island_arc_strength_m + config.oceanic_base_m >= 0
            self.assertTrue(np.any(emerged))
            # Long quiet sections, rather than only regular between-peak gaps.
            gaps = np.diff(np.flatnonzero(np.r_[True, emerged, True])) - 1
            self.assertGreater(np.max(gaps) * 25, 3 * config.island_arc_spacing_km)
            self.assertLess(np.mean(emerged), 0.25)

    def test_arc_remains_concentrated_behind_boundary(self):
        config = ElevationConfig()
        for y in np.arange(-4000.0, 4000.0, 100):
            middle = max(_island_arc_profile(config, 61, y, d)
                         for d in (75, 100, 125, 150, 175, 200))
            self.assertLess(_island_arc_profile(config, 61, y, 525), middle)


if __name__ == "__main__":
    unittest.main()
