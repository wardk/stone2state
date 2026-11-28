"""Parametrisch model voor seizoenswinden, moessons en kust-upwelling (Fase 2)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SeasonalWindsConfig:
    """Configuratie voor seizoenswinden en kust-upwelling in de klimaatlaag."""

    enabled: bool = False
    itcz_shift_deg: float = 10.0         # Maximale seizoensverschuiving van de windgordels (°)
    monsoon_strength: float = 0.55       # Sterkte van continentale zomer/winter-windomkering
    monsoon_smoothing_passes: int = 14   # Schaal waarop landmassa's een moesson aandrijven
    coastal_smoothing_passes: int = 3    # Breedte van de kustzone voor upwelling-geometrie
    upwelling_strength: float = 1.0      # Schaalfactor op kust-upwelling (0..1)

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("seasonal_winds.enabled must be a boolean")
        if not 0.0 <= self.itcz_shift_deg <= 30.0:
            raise ValueError("itcz_shift_deg must be between 0 and 30")
        if not 0.0 <= self.monsoon_strength <= 2.0:
            raise ValueError("monsoon_strength must be between 0 and 2")
        if type(self.monsoon_smoothing_passes) is not int or self.monsoon_smoothing_passes < 1:
            raise ValueError("monsoon_smoothing_passes must be at least 1")
        if type(self.coastal_smoothing_passes) is not int or self.coastal_smoothing_passes < 1:
            raise ValueError("coastal_smoothing_passes must be at least 1")
        if not 0.0 <= self.upwelling_strength <= 2.0:
            raise ValueError("upwelling_strength must be between 0 and 2")


@dataclass(frozen=True)
class SeasonalWindsResult:
    """Uitvoervelden van de seizoenswinden- en upwelling-laag.

    Seizoensindices (as 0, lengte 4) volgen de vaste kalenderkwartalen van climate.py:
      0 = NH-winter / SH-zomer (ITCZ zuidwaarts)
      1 = NH-lente  / SH-herfst (equinox)
      2 = NH-zomer  / SH-winter (ITCZ noordwaarts)
      3 = NH-herfst / SH-lente  (equinox)
    """

    seasonal_wind_x: np.ndarray            # (4, H, W) oostwaartse eenheidsvector
    seasonal_wind_y: np.ndarray            # (4, H, W) zuidwaartse eenheidsvector (conform climate.py)
    seasonal_upwelling_index: np.ndarray   # (4, H, W) kust-upwelling in [0, 1], 0 op land
    annual_upwelling_index: np.ndarray     # (H, W) jaargemiddelde kust-upwelling in [0, 1]


def empty_seasonal_winds(shape: tuple[int, int]) -> SeasonalWindsResult:
    """Retourneert exacte nulvelden wanneer seasonal_winds.enabled == False."""
    h, w = shape
    zeros_4 = np.zeros((4, h, w), dtype=np.float32)
    zeros_2 = np.zeros((h, w), dtype=np.float32)
    return SeasonalWindsResult(
        seasonal_wind_x=zeros_4.copy(),
        seasonal_wind_y=zeros_4.copy(),
        seasonal_upwelling_index=zeros_4.copy(),
        annual_upwelling_index=zeros_2,
    )


def _smooth_periodic(field: np.ndarray, passes: int) -> np.ndarray:
    """Gladstrijken met oost-west wrapping en begrensde polen."""
    result = field.astype(np.float64, copy=True)
    for _ in range(passes):
        up = np.vstack((result[0:1], result[:-1]))
        down = np.vstack((result[1:], result[-1:]))
        result = (
            result * 4.0
            + np.roll(result, 1, axis=1)
            + np.roll(result, -1, axis=1)
            + up
            + down
        ) / 8.0
    return result


def _coastal_offshore_geometry(
    ocean_mask: np.ndarray,
    passes: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Berekent de offshore kustnormaal (oost, noord) en kustnabijheid (0..1)."""
    land = (~ocean_mask).astype(np.float64)
    land_smooth = _smooth_periodic(land, passes=passes)

    # Gradiënt van land_smooth wijst richting land; het tegengestelde wijst zee-inwaarts (offshore)
    dland_dx = 0.5 * (np.roll(land_smooth, -1, axis=1) - np.roll(land_smooth, 1, axis=1))
    dland_drow = np.zeros_like(land_smooth)
    dland_drow[1:-1] = 0.5 * (land_smooth[2:] - land_smooth[:-2])
    dland_drow[0] = land_smooth[1] - land_smooth[0]
    dland_drow[-1] = land_smooth[-1] - land_smooth[-2]

    # In (Oost, Noord)-coördinaten: noord is -row, dus offshore_n = -(-dland_drow) = +dland_drow
    off_e = -dland_dx
    off_n = dland_drow
    mag = np.hypot(off_e, off_n)

    safe_mag = np.where(mag > 1e-6, mag, 1.0)
    off_e_unit = np.where(mag > 1e-6, off_e / safe_mag, 0.0)
    off_n_unit = np.where(mag > 1e-6, off_n / safe_mag, 0.0)
    coastal_weight = np.where(ocean_mask, np.clip(mag / 0.25, 0.0, 1.0), 0.0)
    return off_e_unit, off_n_unit, coastal_weight


def compute_coastal_upwelling(
    wind_x: np.ndarray,
    wind_y: np.ndarray,
    ocean_mask: np.ndarray,
    lat_deg: np.ndarray,
    *,
    coastal_smoothing_passes: int = 3,
    upwelling_strength: float = 1.0,
) -> np.ndarray:
    """Berekent kust-upwelling (0..1) uit Ekman-transport door wind en Corioliskracht.

    wind_x is oostwaarts (+), wind_y is zuidwaarts (+) conform climate.py.
    """
    ocean_bool = np.asarray(ocean_mask, dtype=bool)
    off_e, off_n, coastal_weight = _coastal_offshore_geometry(
        ocean_bool, passes=coastal_smoothing_passes
    )

    # Zet wind om naar (Oost, Noord)-coördinaten
    w_e = np.asarray(wind_x, dtype=np.float64)
    w_n = -np.asarray(wind_y, dtype=np.float64)

    # Coriolisfactor: +1 op NH (90° rechts van wind), -1 op SH (90° links van wind), 0 op evenaar
    coriolis = np.clip(
        np.sin(np.deg2rad(lat_deg)) / np.sin(np.deg2rad(15.0)),
        -1.0,
        1.0,
    )
    ekman_e = coriolis * w_n
    ekman_n = -coriolis * w_e

    # Alleen offshore Ekman-transport (> 0) duwt oppervlaktewater weg en veroorzaakt upwelling
    ekman_offshore = ekman_e * off_e + ekman_n * off_n
    upwelling = np.where(
        ocean_bool,
        np.clip(ekman_offshore, 0.0, 1.0) * coastal_weight * upwelling_strength,
        0.0,
    )
    return np.clip(upwelling, 0.0, 1.0).astype(np.float32)


def compute_seasonal_winds(
    ocean_mask: np.ndarray,
    lat_deg: np.ndarray,
    annual_wind_x: np.ndarray,
    annual_wind_y: np.ndarray,
    config: SeasonalWindsConfig,
    *,
    axial_tilt_deg: float = 23.5,
) -> SeasonalWindsResult:
    """Hoofdfunctie voor Fase 2: berekent 4 seizoenswindvelden en kust-upwelling."""
    if not config.enabled:
        return empty_seasonal_winds(ocean_mask.shape)

    ocean_bool = np.asarray(ocean_mask, dtype=bool)
    lat_2d = np.broadcast_to(np.asarray(lat_deg, dtype=np.float64), ocean_bool.shape)
    h, w = ocean_bool.shape

    # Basis-zonale wind (zonder RNG-storing) om de lokale variatie uit annual_wind te behouden
    lat_rad = np.deg2rad(lat_2d)
    base_zonal_x = -np.cos(4.0 * lat_rad)
    base_zonal_y = 0.24 * np.sin(6.0 * lat_rad)
    base_mag = np.maximum(np.hypot(base_zonal_x, base_zonal_y), 1e-9)
    pert_x = np.asarray(annual_wind_x, dtype=np.float64) - (base_zonal_x / base_mag)
    pert_y = np.asarray(annual_wind_y, dtype=np.float64) - (base_zonal_y / base_mag)

    # Continentale gradiënt voor het thermische moesson-effect (sterkst op 10°-45° breedte)
    land_mass = _smooth_periodic((~ocean_bool).astype(np.float64), passes=config.monsoon_smoothing_passes)
    grad_x = 0.5 * (np.roll(land_mass, -1, axis=1) - np.roll(land_mass, 1, axis=1))
    grad_y = np.zeros_like(land_mass)
    grad_y[1:-1] = 0.5 * (land_mass[2:] - land_mass[:-2])
    grad_y[0] = land_mass[1] - land_mass[0]
    grad_y[-1] = land_mass[-1] - land_mass[-2]

    grad_scale = max(float(np.percentile(np.hypot(grad_x, grad_y), 98.0)), 1e-6)
    monsoon_base_x = np.clip(grad_x / grad_scale, -1.5, 1.5)
    monsoon_base_y = np.clip(grad_y / grad_scale, -1.5, 1.5)
    monsoon_lat_envelope = np.sin(2.0 * np.deg2rad(np.clip(np.abs(lat_2d), 0.0, 90.0)))

    tilt_scale = axial_tilt_deg / 23.5 if axial_tilt_deg else 0.0
    hemi = np.sign(lat_2d)

    seasonal_wx = np.zeros((4, h, w), dtype=np.float32)
    seasonal_wy = np.zeros((4, h, w), dtype=np.float32)
    seasonal_upw = np.zeros((4, h, w), dtype=np.float32)

    for season in range(4):
        # season 0: -1 (NH winter / SH zomer), 1: 0, 2: +1 (NH zomer / SH winter), 3: 0
        season_phase = (-1.0, 0.0, 1.0, 0.0)[season]
        shift_deg = season_phase * config.itcz_shift_deg * tilt_scale

        # 1. Verschoven zonale druk- en windgordels (ITCZ-shift)
        eff_lat_rad = np.deg2rad(np.clip(lat_2d - shift_deg, -90.0, 90.0))
        zonal_x = -np.cos(4.0 * eff_lat_rad)
        zonal_y = 0.24 * np.sin(6.0 * eff_lat_rad)
        zonal_mag = np.maximum(np.hypot(zonal_x, zonal_y), 1e-9)
        wx = zonal_x / zonal_mag + pert_x
        wy = zonal_y / zonal_mag + pert_y

        # 2. Thermisch moesson-effect (+1 = zomerlagedruk op land -> onshore; -1 = winter -> offshore)
        if config.monsoon_strength > 0.0 and abs(season_phase) > 1e-6:
            thermal_sign = season_phase * hemi * monsoon_lat_envelope * tilt_scale
            mx = thermal_sign * monsoon_base_x
            my = thermal_sign * monsoon_base_y
            # Lichte Coriolis-afbuiging (~25°) zodat moessons schuin op de kust staan
            cos_a, sin_a = 0.9063, 0.4226
            # In (x=Oost, y=Zuid) is rechtsaf op NH: (x*cos - y*sin, x*sin + y*cos)
            deflect_x = mx * cos_a - hemi * my * sin_a
            deflect_y = hemi * mx * sin_a + my * cos_a
            wx = wx + config.monsoon_strength * deflect_x
            wy = wy + config.monsoon_strength * deflect_y

        mag = np.maximum(np.hypot(wx, wy), 1e-9)
        wx_unit = wx / mag
        wy_unit = wy / mag

        seasonal_wx[season] = wx_unit.astype(np.float32)
        seasonal_wy[season] = wy_unit.astype(np.float32)

        # 3. Kust-upwelling door seizoenswind + Ekman-transport
        seasonal_upw[season] = compute_coastal_upwelling(
            wx_unit,
            wy_unit,
            ocean_bool,
            lat_2d,
            coastal_smoothing_passes=config.coastal_smoothing_passes,
            upwelling_strength=config.upwelling_strength,
        )

    annual_upw = np.mean(seasonal_upw, axis=0).astype(np.float32)
    return SeasonalWindsResult(
        seasonal_wind_x=seasonal_wx,
        seasonal_wind_y=seasonal_wy,
        seasonal_upwelling_index=seasonal_upw,
        annual_upwelling_index=annual_upw,
    )
