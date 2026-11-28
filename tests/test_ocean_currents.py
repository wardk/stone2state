import time
import unittest

import numpy as np

from backend.climate import generate_climate
from backend.ocean_currents import (
    OceanCurrentsConfig, compute_coastal_sst_bleed, compute_ocean_currents,
)
from backend.topology import CylindricalTopology
from backend.world import ClimateConfig, WorldConfig


class TestOceanCurrents(unittest.TestCase):
    def _make_synthetic_basin(
        self,
        h: int = 100,
        w: int = 160,
        world_w_km: float = 8000.0,
        world_h_km: float = 5000.0,
    ):
        """Eén breed oceaanbekken tussen twee continenten (12.5%..87.5% is oceaan)."""
        ocean = np.zeros((h, w), dtype=bool)
        x0 = w // 8
        x1 = w - x0
        ocean[:, x0:x1] = True
        lat_1d = 90.0 - (np.arange(h) + 0.5) / h * 180.0
        lat_2d = np.repeat(lat_1d[:, None], w, axis=1)
        base_sst = 28.0 * np.clip(np.cos(np.deg2rad(lat_2d)), 0.0, 1.0) ** 1.3 - 1.5
        dx_km = world_w_km / w
        dy_km = world_h_km / h
        return ocean, lat_2d, base_sst, dx_km, dy_km

    def test_default_world_config_has_ocean_currents_disabled(self):
        cfg = WorldConfig()
        cfg.validate()
        self.assertFalse(cfg.climate.ocean_currents.enabled)

    def test_disabled_returns_exact_zeros(self):
        ocean, lat_2d, base_sst, dx, dy = self._make_synthetic_basin()
        res = compute_ocean_currents(
            ocean, lat_2d, base_sst, OceanCurrentsConfig(enabled=False),
            cell_width_km=dx, cell_height_km=dy,
        )
        self.assertTrue(np.all(res.current_u_ms == 0.0))
        self.assertTrue(np.all(res.current_v_ms == 0.0))
        self.assertTrue(np.all(res.sst_anomaly_c == 0.0))
        self.assertTrue(np.all(res.basin_id == 0))

    def test_gyre_rotation_and_western_intensification(self):
        ocean, lat_2d, base_sst, dx, dy = self._make_synthetic_basin()
        res = compute_ocean_currents(
            ocean, lat_2d, base_sst, OceanCurrentsConfig(enabled=True),
            cell_width_km=dx, cell_height_km=dy,
        )

        row_30n = int(np.argmin(np.abs(lat_2d[:, 0] - 30.0)))
        v_west_nh = float(np.mean(res.current_v_ms[row_30n, 22:30]))
        v_east_nh = float(np.mean(res.current_v_ms[row_30n, 130:138]))
        self.assertGreater(v_west_nh, 0.0, "NH westelijke randstroom moet noordwaarts zijn")
        self.assertLess(v_east_nh, 0.0, "NH oostelijke randstroom moet zuidwaarts zijn")
        self.assertGreater(abs(v_west_nh), abs(v_east_nh), "Westelijke intensificatie vereist")

        row_30s = int(np.argmin(np.abs(lat_2d[:, 0] + 30.0)))
        v_west_sh = float(np.mean(res.current_v_ms[row_30s, 22:30]))
        v_east_sh = float(np.mean(res.current_v_ms[row_30s, 130:138]))
        self.assertLess(v_west_sh, 0.0, "SH westelijke randstroom moet zuidwaarts zijn")
        self.assertGreater(v_east_sh, 0.0, "SH oostelijke randstroom moet noordwaarts zijn")

    def test_sst_anomaly_signs_and_bounds(self):
        ocean, lat_2d, base_sst, dx, dy = self._make_synthetic_basin()
        cfg = OceanCurrentsConfig(enabled=True)
        res = compute_ocean_currents(
            ocean, lat_2d, base_sst, cfg, cell_width_km=dx, cell_height_km=dy,
        )

        self.assertFalse(np.any(np.isnan(res.sst_anomaly_c)))
        self.assertTrue(np.all(res.sst_anomaly_c[~ocean] == 0.0))
        self.assertLessEqual(float(np.max(np.abs(res.sst_anomaly_c))), cfg.max_sst_anomaly_c + 1e-5)

        row_35n = int(np.argmin(np.abs(lat_2d[:, 0] - 35.0)))
        anom_west = float(np.mean(res.sst_anomaly_c[row_35n, 22:32]))
        anom_east = float(np.mean(res.sst_anomaly_c[row_35n, 126:138]))
        self.assertGreater(anom_west, 0.5)
        self.assertLess(anom_east, -0.5)

    def test_all_ocean_cap_and_zero_circumpolar_drift(self):
        """Reviewer-check 1a: eind-cap mag niet doorbroken worden en 0.0 drift geeft 0.0 m/s."""
        h, w = 60, 100
        ocean = np.ones((h, w), dtype=bool)
        lat_1d = 90.0 - (np.arange(h) + 0.5) / h * 180.0
        lat_2d = np.repeat(lat_1d[:, None], w, axis=1)
        base_sst = 20.0 * np.cos(np.deg2rad(lat_2d))

        # Cap 0.1 m/s met circumpolar_speed_ms 0.45 -> mag nooit boven 0.1 m/s uitkomen
        res_capped = compute_ocean_currents(
            ocean, lat_2d, base_sst,
            OceanCurrentsConfig(enabled=True, max_current_speed_ms=0.1, circumpolar_speed_ms=0.45),
        )
        self.assertLessEqual(float(np.max(res_capped.current_speed_ms)), 0.1 + 1e-6)
        self.assertGreater(float(np.max(res_capped.current_speed_ms)), 0.09)

        # Zero circumpolar drift op all-ocean -> exact 0.0 m/s overal
        res_zero = compute_ocean_currents(
            ocean, lat_2d, base_sst,
            OceanCurrentsConfig(enabled=True, circumpolar_speed_ms=0.0),
        )
        self.assertEqual(float(np.max(res_zero.current_speed_ms)), 0.0)

    def test_gyre_strength_scales_velocity_proportionally(self):
        """Reviewer-check 1b: 10x lagere gyre-sterkte geeft ~10x lagere snelheid."""
        ocean, lat_2d, base_sst, dx, dy = self._make_synthetic_basin()
        cfg_full = OceanCurrentsConfig(
            enabled=True, subtropical_strength=1.0, subpolar_strength=0.55,
            max_current_speed_ms=10.0,  # Hoge cap om puur lineaire schaling te testen
        )
        cfg_tenth = OceanCurrentsConfig(
            enabled=True, subtropical_strength=0.1, subpolar_strength=0.055,
            max_current_speed_ms=10.0,
        )
        res_full = compute_ocean_currents(
            ocean, lat_2d, base_sst, cfg_full, cell_width_km=dx, cell_height_km=dy,
        )
        res_tenth = compute_ocean_currents(
            ocean, lat_2d, base_sst, cfg_tenth, cell_width_km=dx, cell_height_km=dy,
        )
        ratio = float(np.mean(res_full.current_speed_ms[ocean])) / max(
            1e-9, float(np.mean(res_tenth.current_speed_ms[ocean]))
        )
        self.assertAlmostEqual(ratio, 10.0, delta=0.05)

    def test_sst_anomaly_consistent_across_doubled_resolution(self):
        """Reviewer-check 2: verdubbelen van resolutie behoudt piek- en kustanomalie."""
        cfg = OceanCurrentsConfig(enabled=True)

        o1, lat1, sst1, dx1, dy1 = self._make_synthetic_basin(h=100, w=160)
        r1 = compute_ocean_currents(o1, lat1, sst1, cfg, cell_width_km=dx1, cell_height_km=dy1)

        o2, lat2, sst2, dx2, dy2 = self._make_synthetic_basin(h=200, w=320)
        r2 = compute_ocean_currents(o2, lat2, sst2, cfg, cell_width_km=dx2, cell_height_km=dy2)

        peak1 = float(np.max(np.abs(r1.sst_anomaly_c)))
        peak2 = float(np.max(np.abs(r2.sst_anomaly_c)))
        rel_diff_peak = abs(peak1 - peak2) / max(peak1, peak2)
        self.assertLess(
            rel_diff_peak, 0.18,
            f"Piek-SST-anomalie week te sterk af tussen resoluties: {peak1:.2f} vs {peak2:.2f} °C",
        )

        # Vergelijk ook gemiddelde anomalie over het hele bekken (RMS)
        rms1 = float(np.sqrt(np.mean(r1.sst_anomaly_c[o1] ** 2)))
        rms2 = float(np.sqrt(np.mean(r2.sst_anomaly_c[o2] ** 2)))
        rel_diff_rms = abs(rms1 - rms2) / max(rms1, rms2)
        self.assertLess(
            rel_diff_rms, 0.15,
            f"RMS SST-anomalie week te sterk af tussen resoluties: {rms1:.2f} vs {rms2:.2f} °C",
        )

    def test_dateline_wrap_merges_single_basin(self):
        ocean = np.zeros((40, 80), dtype=bool)
        ocean[:, :25] = True
        ocean[:, 55:] = True
        lat_1d = 90.0 - (np.arange(40) + 0.5) / 40 * 180.0
        lat_2d = np.repeat(lat_1d[:, None], 80, axis=1)
        base_sst = 20.0 * np.cos(np.deg2rad(lat_2d))
        res = compute_ocean_currents(ocean, lat_2d, base_sst, OceanCurrentsConfig(enabled=True))
        unique_basins = set(np.unique(res.basin_id[ocean]).tolist())
        self.assertEqual(unique_basins, {1})

    def test_combined_heat_update_stays_in_initial_temperature_range(self):
        h, w = 64, 80
        ocean, latitude, _sst, _dx, _dy = self._make_synthetic_basin(h=h, w=w)
        ocean.fill(True)
        baseline = 20.0 + (-1.0) ** np.indices(ocean.shape).sum(axis=0)
        config = OceanCurrentsConfig(
            enabled=True, circumpolar_speed_ms=1.8, advection_duration_days=1.12,
            sst_relaxation_days=0.45, thermal_diffusivity_m2_s=6400.0,
            max_sst_anomaly_c=1000.0,
        )
        config.validate()
        result = compute_ocean_currents(ocean, latitude, baseline, config)
        temperature = baseline + result.sst_anomaly_c
        self.assertGreaterEqual(float(temperature.min()), 19.0)
        self.assertLessEqual(float(temperature.max()), 21.0)

    def test_coastal_bleed_is_consistent_at_matched_land_distances(self):
        def near_coast(cell_km: float) -> float:
            row_count = int(200 / cell_km)
            coast_column = int(400 / cell_km)
            ocean = np.zeros((row_count, 2 * coast_column), dtype=bool)
            ocean[:, :coast_column] = True
            bleed = compute_coastal_sst_bleed(
                ocean * 3.0, ocean, np.zeros(ocean.shape), 0.35, bleed_km=28.0,
                cell_width_km=cell_km, cell_height_km=cell_km,
            )
            self.assertTrue(np.all(bleed[ocean] == 0.0))
            return float(bleed[:, coast_column:coast_column + int(50 / cell_km)].mean())

        coarse = near_coast(25)
        fine = near_coast(12.5)
        self.assertGreater(coarse, 0.1)
        self.assertAlmostEqual(coarse, fine, delta=0.025)

    def test_generate_climate_integration_and_backward_compatibility(self):
        h, w = 60, 100
        topology = CylindricalTopology(8000.0, 5000.0, w, h)
        elevation = np.full((h, w), -2000.0, dtype=float)
        elevation[:, :15] = 400.0
        elevation[:, 85:] = 400.0

        cfg_off = ClimateConfig(ocean_currents=OceanCurrentsConfig(enabled=False))
        cfg_on = ClimateConfig(ocean_currents=OceanCurrentsConfig(enabled=True))

        layer_off = generate_climate(cfg_off, topology, elevation, np.random.default_rng(7), sea_level_m=0.0)
        layer_on = generate_climate(cfg_on, topology, elevation, np.random.default_rng(7), sea_level_m=0.0)

        self.assertTrue(np.all(layer_off.ocean_current_speed_ms == 0.0))
        self.assertTrue(np.all(layer_off.ocean_sst_anomaly_c == 0.0))

        np.testing.assert_allclose(layer_off.wind_x, layer_on.wind_x)
        np.testing.assert_allclose(layer_off.wind_y, layer_on.wind_y)
        self.assertGreater(float(np.max(np.abs(layer_on.ocean_sst_anomaly_c))), 0.5)

        reconstructed = (
            layer_on.temperature_latitude_c
            + layer_on.temperature_elevation_effect_c
            + layer_on.temperature_ocean_effect_c
        )
        np.testing.assert_allclose(layer_on.annual_temperature_c, reconstructed, atol=1e-9)

    def test_performance_standard_grid(self):
        ocean, lat_2d, base_sst, dx, dy = self._make_synthetic_basin(h=200, w=320)
        t0 = time.perf_counter()
        compute_ocean_currents(
            ocean, lat_2d, base_sst, OceanCurrentsConfig(enabled=True),
            cell_width_km=dx, cell_height_km=dy,
        )
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.5, f"2D-gyres duurden {elapsed:.2f}s op 320x200")


if __name__ == "__main__":
    unittest.main()
