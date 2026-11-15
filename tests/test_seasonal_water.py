from __future__ import annotations

import unittest

import numpy as np

from backend.seasonal_water import build_seasonal_water_budget, seasonal_mean_temperature


class SeasonalWaterTests(unittest.TestCase):
    def test_four_season_budget_closes_and_dry_season_gets_delayed_flow(self):
        precipitation = np.array([[[100.0]], [[0.0]], [[0.0]], [[0.0]]])
        budget = build_seasonal_water_budget(
            precipitation, np.array([[18.0]]), np.array([[0.0]]),
            np.array([[20.0]]), np.array([[True]]), 0.35,
            (91.310625,) * 4,
        )
        self.assertAlmostEqual(float(np.sum(budget.runoff_mm)), 35.0, places=8)
        self.assertGreater(float(budget.runoff_mm[1, 0, 0]), 0.0)
        self.assertAlmostEqual(float(np.sum(budget.evapotranspiration_mm)), 65.0, places=8)
        self.assertLess(budget.maximum_balance_error_mm, 1e-7)

    def test_cold_season_snow_releases_when_warm(self):
        precipitation = np.array([[[100.0]], [[0.0]], [[0.0]], [[0.0]]])
        budget = build_seasonal_water_budget(
            precipitation, np.array([[0.0]]), np.array([[12.0]]),
            np.array([[45.0]]), np.array([[True]]), 0.35,
            (91.310625,) * 4,
        )
        self.assertGreater(float(budget.snow_mm[0, 0, 0]), 0.0)
        self.assertGreater(float(np.sum(budget.snowmelt_mm)), 0.0)
        self.assertAlmostEqual(float(np.sum(budget.runoff_mm)), 35.0, places=8)

    def test_permanently_cold_proxy_is_visible(self):
        precipitation = np.full((4, 1, 1), 25.0)
        budget = build_seasonal_water_budget(
            precipitation, np.array([[-20.0]]), np.array([[0.0]]),
            np.array([[80.0]]), np.array([[True]]), 0.35,
            (91.310625,) * 4,
        )
        self.assertGreater(float(np.sum(budget.proxy_melt_mm)), 0.0)
        self.assertAlmostEqual(float(np.sum(budget.runoff_mm)), 35.0, places=8)

    def test_seasonal_temperature_reverses_hemisphere(self):
        mean = np.zeros((1, 2))
        amplitude = np.full((1, 2), 10.0)
        latitude = np.array([[45.0, -45.0]])
        seasons = seasonal_mean_temperature(mean, amplitude, latitude,
                                            (91.310625,) * 4)
        self.assertLess(seasons[0, 0, 0], seasons[2, 0, 0])
        self.assertGreater(seasons[0, 0, 1], seasons[2, 0, 1])

    def test_heavy_rain_cannot_overfill_groundwater_store(self):
        precipitation = np.array([[[3000.0]], [[0.0]], [[0.0]], [[0.0]]])
        budget = build_seasonal_water_budget(
            precipitation, np.array([[20.0]]), np.array([[0.0]]),
            np.array([[15.0]]), np.array([[True]]), 0.35,
            (91.310625,) * 4,
        )
        self.assertLessEqual(float(np.max(budget.groundwater_storage_end_mm)), 250.0)
        self.assertAlmostEqual(float(np.sum(budget.runoff_mm)), 1050.0, places=8)
        self.assertLess(budget.maximum_balance_error_mm, 1e-7)


if __name__ == "__main__":
    unittest.main()
