import time
import unittest

import numpy as np

from backend.climate import generate_climate
from backend.seasonal_winds import (
    SeasonalWindsConfig,
    compute_coastal_upwelling,
    compute_seasonal_winds,
)
from backend.topology import CylindricalTopology
from backend.world import ClimateConfig, WorldConfig


class TestSeasonalWinds(unittest.TestCase):
    def _make_lat_grid(self, h: int = 100, w: int = 160) -> np.ndarray:
        lat_1d = 90.0 - (np.arange(h) + 0.5) / h * 180.0
        return np.repeat(lat_1d[:, None], w, axis=1)

    def _make_base_winds(self, lat_2d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lat_rad = np.deg2rad(lat_2d)
        wx = -np.cos(4.0 * lat_rad)
        wy = 0.24 * np.sin(6.0 * lat_rad)
        mag = np.maximum(np.hypot(wx, wy), 1e-9)
        return wx / mag, wy / mag

    def test_default_world_config_has_seasonal_winds_disabled(self):
        cfg = WorldConfig()
        cfg.validate()
        self.assertFalse(cfg.climate.seasonal_winds.enabled)

    def test_disabled_returns_exact_zeros(self):
        lat_2d = self._make_lat_grid()
        ocean = np.ones_like(lat_2d, dtype=bool)
        wx, wy = self._make_base_winds(lat_2d)
        res = compute_seasonal_winds(ocean, lat_2d, wx, wy, SeasonalWindsConfig(enabled=False))
        self.assertEqual(res.seasonal_wind_x.shape, (4, 100, 160))
        self.assertTrue(np.all(res.seasonal_wind_x == 0.0))
        self.assertTrue(np.all(res.seasonal_wind_y == 0.0))
        self.assertTrue(np.all(res.seasonal_upwelling_index == 0.0))
        self.assertTrue(np.all(res.annual_upwelling_index == 0.0))

    def test_itcz_shifts_north_in_nh_summer_and_south_in_sh_summer(self):
        lat_2d = self._make_lat_grid()
        ocean = np.ones_like(lat_2d, dtype=bool)
        wx, wy = self._make_base_winds(lat_2d)
        cfg = SeasonalWindsConfig(enabled=True, monsoon_strength=0.0)
        res = compute_seasonal_winds(ocean, lat_2d, wx, wy, cfg)

        # Op ~5° N waait de wind in seizoen 2 (NH-zomer, ITCZ op 10° N) noordwaarts (wy < 0),
        # en in seizoen 0 (SH-zomer, ITCZ op 10° S) zuidwaarts (wy > 0).
        row_5n = int(np.argmin(np.abs(lat_2d[:, 0] - 5.0)))
        wy_sh_summer = float(np.mean(res.seasonal_wind_y[0, row_5n, :]))
        wy_nh_summer = float(np.mean(res.seasonal_wind_y[2, row_5n, :]))
        self.assertGreater(wy_sh_summer, 0.05)
        self.assertLess(wy_nh_summer, -0.05)

    def test_monsoon_reverses_coastal_wind_between_summer_and_winter(self):
        lat_2d = self._make_lat_grid()
        ocean = np.ones_like(lat_2d, dtype=bool)
        # Groot NH-continent tussen 12° N en 50° N
        nh_land = (lat_2d >= 12.0) & (lat_2d <= 50.0)
        ocean[:, 35:125] = ~nh_land[:, 35:125]
        wx, wy = self._make_base_winds(lat_2d)

        res_no_monsoon = compute_seasonal_winds(
            ocean, lat_2d, wx, wy, SeasonalWindsConfig(enabled=True, monsoon_strength=0.0)
        )
        res_monsoon = compute_seasonal_winds(
            ocean, lat_2d, wx, wy, SeasonalWindsConfig(enabled=True, monsoon_strength=0.65)
        )

        # Net ten zuiden van het continent (~9° N): moesson vergroot het zomer-winter verschil
        row_9n = int(np.argmin(np.abs(lat_2d[:, 0] - 9.0)))
        swing_no_monsoon = float(
            np.mean(res_no_monsoon.seasonal_wind_y[0, row_9n, 55:105]
                    - res_no_monsoon.seasonal_wind_y[2, row_9n, 55:105])
        )
        swing_monsoon = float(
            np.mean(res_monsoon.seasonal_wind_y[0, row_9n, 55:105]
                    - res_monsoon.seasonal_wind_y[2, row_9n, 55:105])
        )
        self.assertGreater(swing_monsoon, swing_no_monsoon + 0.15)

    def test_ekman_coastal_upwelling_nh_and_sh(self):
        lat_2d = self._make_lat_grid()
        ocean = np.zeros_like(lat_2d, dtype=bool)
        ocean[:, 20:140] = True  # Westkust van oostelijk continent ligt bij kolom 139

        # Wind naar het zuiden (wy = +1): upwelling op NH-westkust, GEEN op SH-westkust
        zeros = np.zeros_like(lat_2d)
        south_wind = np.ones_like(lat_2d)
        upw_south = compute_coastal_upwelling(zeros, south_wind, ocean, lat_2d)

        row_30n = int(np.argmin(np.abs(lat_2d[:, 0] - 30.0)))
        row_30s = int(np.argmin(np.abs(lat_2d[:, 0] + 30.0)))
        self.assertGreater(float(upw_south[row_30n, 139]), 0.5)
        self.assertEqual(float(upw_south[row_30s, 139]), 0.0)

        # Wind naar het noorden (wy = -1): upwelling op SH-westkust (Humboldt!), GEEN op NH-westkust
        north_wind = -np.ones_like(lat_2d)
        upw_north = compute_coastal_upwelling(zeros, north_wind, ocean, lat_2d)
        self.assertGreater(float(upw_north[row_30s, 139]), 0.5)
        self.assertEqual(float(upw_north[row_30n, 139]), 0.0)

        # Op land en diep op open oceaan is kust-upwelling exact nul
        self.assertTrue(np.all(upw_north[~ocean] == 0.0))
        self.assertEqual(float(upw_north[row_30s, 80]), 0.0)

    def test_generate_climate_integration_and_backward_compatibility(self):
        h, w = 60, 100
        topology = CylindricalTopology(8000.0, 5000.0, w, h)
        elevation = np.full((h, w), -2000.0, dtype=float)
        elevation[:, :15] = 400.0
        elevation[:, 85:] = 400.0

        cfg_off = ClimateConfig(seasonal_winds=SeasonalWindsConfig(enabled=False))
        cfg_on = ClimateConfig(seasonal_winds=SeasonalWindsConfig(enabled=True))

        layer_off = generate_climate(cfg_off, topology, elevation, np.random.default_rng(7), sea_level_m=0.0)
        layer_on = generate_climate(cfg_on, topology, elevation, np.random.default_rng(7), sea_level_m=0.0)

        self.assertTrue(np.all(layer_off.seasonal_wind_x == 0.0))
        self.assertTrue(np.all(layer_off.annual_upwelling_index == 0.0))

        # Bestaande klimaatvelden en RNG-stroom blijven exact gelijk
        np.testing.assert_allclose(layer_off.wind_x, layer_on.wind_x)
        np.testing.assert_allclose(layer_off.wind_y, layer_on.wind_y)
        np.testing.assert_allclose(layer_off.annual_temperature_c, layer_on.annual_temperature_c)

        # Eenheidsvectoren hebben lengte 1 en upwelling ligt in [0, 1]
        mags = np.hypot(layer_on.seasonal_wind_x, layer_on.seasonal_wind_y)
        np.testing.assert_allclose(mags, 1.0, atol=1e-5)
        self.assertGreater(float(np.max(layer_on.annual_upwelling_index)), 0.1)
        self.assertLessEqual(float(np.max(layer_on.annual_upwelling_index)), 1.0)
        np.testing.assert_allclose(
            layer_on.annual_upwelling_index,
            np.mean(layer_on.seasonal_upwelling_index, axis=0),
            atol=1e-6,
        )

    def test_performance_standard_grid(self):
        lat_2d = self._make_lat_grid(h=200, w=320)
        ocean = np.zeros_like(lat_2d, dtype=bool)
        ocean[:, 40:280] = True
        wx, wy = self._make_base_winds(lat_2d)
        t0 = time.perf_counter()
        compute_seasonal_winds(ocean, lat_2d, wx, wy, SeasonalWindsConfig(enabled=True))
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.0, f"Seizoenswinden duurden {elapsed:.2f}s op 320x200")

    def test_zero_axial_tilt_preserves_seeded_wind_in_all_seasons(self):
        h, w = 60, 100
        topology = CylindricalTopology(8000.0, 5000.0, w, h)
        elevation = np.full((h, w), -2000.0)
        elevation[:, :15] = 400.0
        climate = generate_climate(
            ClimateConfig(axial_tilt_deg=0.0, seasonal_winds=SeasonalWindsConfig(enabled=True)),
            topology, elevation, np.random.default_rng(7), sea_level_m=0.0,
        )
        for season in range(4):
            np.testing.assert_allclose(climate.seasonal_wind_x[season], climate.wind_x, atol=1e-7)
            np.testing.assert_allclose(climate.seasonal_wind_y[season], climate.wind_y, atol=1e-7)


if __name__ == "__main__":
    unittest.main()
