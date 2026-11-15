"""Checks for the food placement audit's optimistic capacity bound."""
import unittest

import numpy as np

from tools.audit_food_refinement import _best_mass


class BestMassTests(unittest.TestCase):
    def test_uses_best_dry_hectares_and_partial_cell(self):
        yield_kg_ha = np.array([[10.0, 20.0], [30.0, 40.0]])
        dry = np.array([[True, False], [True, True]])
        self.assertEqual(_best_mass(yield_kg_ha, 150.0, dry), 5500.0)

    def test_zero_area_has_zero_capacity(self):
        self.assertEqual(_best_mass(np.array([[100.0]]), 0.0,
                                    np.array([[True]])), 0.0)


if __name__ == "__main__":
    unittest.main()
