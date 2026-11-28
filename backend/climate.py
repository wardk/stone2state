from __future__ import annotations

import heapq

import numpy as np

from .ocean_connectivity import connected_ocean
from .ocean_currents import compute_coastal_sst_bleed, compute_ocean_currents
from .seasonal_winds import compute_seasonal_winds

from .generation_result import RuleParameter, StageContract, timed_generation

from .topology import CylindricalTopology
from .world import ClimateLayer, ClimateConfig


def _smooth_periodic(field: np.ndarray, passes: int = 4) -> np.ndarray:
    result = field.astype(float)
    for _ in range(passes):
        up = np.vstack((result[0:1], result[:-1]))
        down = np.vstack((result[1:], result[-1:]))
        result = (
            result * 4
            + np.roll(result, 1, axis=1)
            + np.roll(result, -1, axis=1)
            + up
            + down
        ) / 8
    return result


def _distance_to_ocean_km(
    topology: CylindricalTopology,
    ocean: np.ndarray,
) -> np.ndarray:
    """Multi-source distance whose east/west neighbors wrap around the world."""
    h, w = ocean.shape
    distance = np.full((h, w), np.inf, dtype=float)
    queue: list[tuple[float, int, int]] = []
    for y, x in np.argwhere(ocean):
        distance[y, x] = 0.0
        heapq.heappush(queue, (0.0, int(x), int(y)))
    if not queue:
        return np.full((h, w), topology.width_km, dtype=float)

    diagonal = float(np.hypot(topology.cell_width_km, topology.cell_height_km))
    steps = (
        (-1, 0, topology.cell_width_km), (1, 0, topology.cell_width_km),
        (0, -1, topology.cell_height_km), (0, 1, topology.cell_height_km),
        (-1, -1, diagonal), (1, -1, diagonal),
        (-1, 1, diagonal), (1, 1, diagonal),
    )
    while queue:
        current, x, y = heapq.heappop(queue)
        if current != distance[y, x]:
            continue
        for dx, dy, cost in steps:
            ny = y + dy
            if ny < 0 or ny >= h:
                continue
            nx = (x + dx) % w
            candidate = current + cost
            if candidate < distance[ny, nx]:
                distance[ny, nx] = candidate
                heapq.heappush(queue, (candidate, nx, ny))
    return distance


def _periodic_variation(
    shape: tuple[int, int],
    rng: np.random.Generator,
    waves: int = 5,
) -> np.ndarray:
    h, w = shape
    x = (np.arange(w) + 0.5) / w * 2 * np.pi
    y = (np.arange(h) + 0.5) / h * np.pi
    xx, yy = np.meshgrid(x, y)
    field = np.zeros(shape, dtype=float)
    for _ in range(waves):
        kx = int(rng.integers(1, 5))
        ky = int(rng.integers(1, 4))
        phase_x, phase_y = rng.uniform(0, 2 * np.pi, 2)
        field += np.sin(kx * xx + phase_x) * np.cos(ky * yy + phase_y) / (kx + ky)
    scale = max(float(np.max(np.abs(field))), 1e-9)
    return field / scale


def _prevailing_winds(
    latitude_deg: np.ndarray,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    latitude_rad = np.deg2rad(latitude_deg)
    # Four smooth circulation cells yield tropical and polar easterlies with
    # mid-latitude westerlies, without artificial row discontinuities.
    wind_x = -np.cos(4.0 * latitude_rad)
    wind_y = 0.24 * np.sin(6.0 * latitude_rad)
    wind_x += 0.22 * _periodic_variation(latitude_deg.shape, rng)
    wind_y += 0.16 * _periodic_variation(latitude_deg.shape, rng)
    magnitude = np.maximum(np.hypot(wind_x, wind_y), 1e-9)
    return wind_x / magnitude, wind_y / magnitude


def _sample_upstream(field: np.ndarray, wind_x: np.ndarray, wind_y: np.ndarray) -> np.ndarray:
    """Bilinear upstream sampling with periodic x and bounded y."""
    h, w = field.shape
    xx, yy = np.meshgrid(np.arange(w), np.arange(h))
    source_x = (xx - 1.35 * wind_x) % w
    source_y = np.clip(yy - 1.35 * wind_y, 0, h - 1)
    x0 = np.floor(source_x).astype(int)
    y0 = np.floor(source_y).astype(int)
    x1 = (x0 + 1) % w
    y1 = np.minimum(y0 + 1, h - 1)
    fx = source_x - x0
    fy = source_y - y0
    return (
        field[y0, x0] * (1 - fx) * (1 - fy)
        + field[y0, x1] * fx * (1 - fy)
        + field[y1, x0] * (1 - fx) * fy
        + field[y1, x1] * fx * fy
    )


def _seasonal_precipitation(
    annual_mm: np.ndarray,
    latitude_deg: np.ndarray,
) -> np.ndarray:
    absolute_latitude = np.abs(latitude_deg)
    tropicality = np.exp(-((absolute_latitude - 15.0) / 14.0) ** 2)
    strength = np.clip(0.14 + 0.50 * tropicality, 0.0, 0.68)
    tropical = absolute_latitude < 28
    northern = latitude_deg >= 0
    peak = np.where(tropical, np.where(northern, 2, 0), np.where(northern, 0, 2))
    weights = []
    for season in range(4):
        weights.append(1.0 + strength * np.cos(2 * np.pi * (season - peak) / 4.0))
    stacked = np.stack(weights)
    fractions = stacked / np.sum(stacked, axis=0)
    return fractions * annual_mm[None, :, :]


# Fixed rules quoted by explanations; see RULE_PARAMETERS.
PRECIPITATION_CEILING_MM = 6000.0
OCEAN_MINIMUM_MODERATION = 0.36

RULE_PARAMETERS = (
    RuleParameter(
        "climate.precipitation_ceiling_mm", "backend.climate.PRECIPITATION_CEILING_MM", "mm/year",
        "Annual precipitation is clipped to this ceiling.",
    ),
    RuleParameter(
        "climate.ocean_minimum_moderation", "backend.climate.OCEAN_MINIMUM_MODERATION", "fraction",
        "Ocean cells close at least this share of the gap to the ocean reference temperature.",
    ),
)

CONTRACT = StageContract(
    "climate",
    produces=("climate",),
    reads=(
        "elevation.elevation_m",
    ),
    source="backend.climate.generate_climate",
)


def generate_climate(
    config: ClimateConfig,
    topology: CylindricalTopology,
    elevation_m: np.ndarray,
    rng: np.random.Generator,
    *,
    sea_level_m: float,
) -> ClimateLayer:
    climate = config
    h, w = elevation_m.shape
    latitude_rows = 90.0 - (np.arange(h) + 0.5) / h * 180.0
    latitude_deg = np.repeat(latitude_rows[:, None], w, axis=1)
    latitude_rad = np.deg2rad(latitude_deg)
    ocean = connected_ocean(topology, elevation_m, sea_level_m)

    solar_factor = np.clip(np.cos(latitude_rad), 0.0, 1.0) ** 0.72
    latitude_temperature = climate.polar_temperature_c + (
        climate.equatorial_temperature_c - climate.polar_temperature_c
    ) * solar_factor
    elevation_effect = -climate.lapse_rate_c_per_km * np.maximum(
        elevation_m - sea_level_m, 0.0
    ) / 1000.0

    ocean_distance = _distance_to_ocean_km(topology, ocean)
    continentality = np.clip(ocean_distance / climate.continentality_distance_km, 0.0, 1.0)
    moderation = climate.ocean_moderation_strength * (1.0 - continentality)
    moderation = np.where(ocean, np.maximum(moderation, OCEAN_MINIMUM_MODERATION), moderation)
    ocean_effect = (climate.ocean_temperature_c - latitude_temperature) * moderation

    # Estimate how ocean heat transport changes sea and coastal temperatures.
    base_sst_c = latitude_temperature + ocean_effect
    ocean_currents = compute_ocean_currents(
        ocean_mask=ocean,
        lat_deg=latitude_deg,
        base_sst_c=base_sst_c,
        config=climate.ocean_currents,
        cell_width_km=topology.cell_width_km,
        cell_height_km=topology.cell_height_km,
    )
    current_temperature_effect = None
    if climate.ocean_currents.enabled:
        coastal_bleed = compute_coastal_sst_bleed(
            sst_anomaly_c=ocean_currents.sst_anomaly_c,
            ocean_mask=ocean,
            continentality=continentality,
            coupling=climate.ocean_currents.coastal_land_coupling,
            bleed_km=climate.ocean_currents.coastal_bleed_km,
            cell_width_km=topology.cell_width_km,
            cell_height_km=topology.cell_height_km,
        )
        current_temperature_effect = np.where(ocean, ocean_currents.sst_anomaly_c, coastal_bleed)
        ocean_effect = ocean_effect + current_temperature_effect

    annual_temperature = latitude_temperature + elevation_effect + ocean_effect

    tilt_scale = climate.axial_tilt_deg / 23.5 if climate.axial_tilt_deg else 0.0
    latitude_seasonality = np.abs(np.sin(latitude_rad)) ** 0.85
    land_amplitude = climate.coastal_seasonal_amplitude_c + continentality * (
        climate.continental_seasonal_amplitude_c - climate.coastal_seasonal_amplitude_c
    )
    seasonal_amplitude = np.where(
        ocean,
        climate.ocean_seasonal_amplitude_c,
        1.8 + latitude_seasonality * land_amplitude,
    ) * tilt_scale

    wind_x, wind_y = _prevailing_winds(latitude_deg, rng)

    # Seasonal wind and upwelling are diagnostics alongside the prevailing wind.
    seasonal_winds = compute_seasonal_winds(
        ocean_mask=ocean,
        lat_deg=latitude_deg,
        annual_wind_x=wind_x,
        annual_wind_y=wind_y,
        config=climate.seasonal_winds,
        axial_tilt_deg=climate.axial_tilt_deg,
    )

    # The atmosphere only encounters terrain above sea level. Smoothing raw
    # bathymetry here would incorrectly turn submarine ridges and trenches into
    # rain bands visible across the ocean.
    surface_elevation = np.maximum(elevation_m - sea_level_m, 0.0)
    climate_elevation = _smooth_periodic(surface_elevation, passes=5)
    upstream_elevation = _sample_upstream(climate_elevation, wind_x, wind_y)
    terrain_rise_km = np.maximum(climate_elevation - upstream_elevation, 0.0) / 1000.0
    orographic_fraction = _smooth_periodic(np.clip(
        terrain_rise_km * climate.orographic_rain_strength, 0.0, 0.58
    ), passes=2)
    orographic_fraction = np.where(ocean, 0.0, orographic_fraction)
    itcz = 0.10 * np.exp(-(latitude_deg / 11.0) ** 2)
    storm_tracks = 0.018 * np.exp(-((np.abs(latitude_deg) - 52.0) / 13.0) ** 2)
    background_fraction = climate.moisture_loss_fraction + itcz + storm_tracks
    total_fraction = np.clip(background_fraction + orographic_fraction, 0.01, 0.72)

    humidity_capacity = 0.30 + 0.70 * np.sqrt(np.clip(np.cos(latitude_rad), 0.0, 1.0))
    moisture = np.where(ocean, humidity_capacity, 0.0)
    incoming = moisture.copy()
    for _ in range(climate.moisture_transport_iterations):
        incoming = _sample_upstream(moisture, wind_x, wind_y)
        available = np.where(ocean, np.maximum(incoming, humidity_capacity), incoming)
        moisture = available * (1.0 - total_fraction)
        moisture = np.where(ocean, humidity_capacity, moisture)

    available = np.where(ocean, np.maximum(incoming, humidity_capacity), incoming)
    recycling_fraction = (
        climate.land_recycling_rain_fraction * (1.0 - continentality) * (~ocean)
    )
    background_precipitation = (
        climate.minimum_precipitation_mm
        + available * (background_fraction + recycling_fraction) * climate.precipitation_scale_mm
    )
    orographic_precipitation = available * orographic_fraction * climate.precipitation_scale_mm
    annual_precipitation = np.clip(
        background_precipitation + orographic_precipitation, 0.0, PRECIPITATION_CEILING_MM
    )
    seasonal_precipitation = _seasonal_precipitation(annual_precipitation, latitude_deg)

    return ClimateLayer(
        latitude_deg=latitude_deg,
        temperature_latitude_c=latitude_temperature,
        temperature_elevation_effect_c=elevation_effect,
        temperature_ocean_effect_c=ocean_effect,
        annual_temperature_c=annual_temperature,
        seasonal_temperature_amplitude_c=seasonal_amplitude,
        continentality=continentality,
        wind_x=wind_x,
        wind_y=wind_y,
        atmospheric_moisture=moisture,
        background_precipitation_mm=background_precipitation,
        orographic_precipitation_mm=orographic_precipitation,
        annual_precipitation_mm=annual_precipitation,
        seasonal_precipitation_mm=seasonal_precipitation,
        ocean_current_u_ms=ocean_currents.current_u_ms,
        ocean_current_v_ms=ocean_currents.current_v_ms,
        ocean_current_speed_ms=ocean_currents.current_speed_ms,
        ocean_sst_anomaly_c=ocean_currents.sst_anomaly_c,
        ocean_current_temperature_effect_c=current_temperature_effect,
        ocean_gyre_streamfunction=ocean_currents.gyre_streamfunction,
        ocean_basin_id=ocean_currents.basin_id,
        seasonal_wind_x=seasonal_winds.seasonal_wind_x,
        seasonal_wind_y=seasonal_winds.seasonal_wind_y,
        seasonal_upwelling_index=seasonal_winds.seasonal_upwelling_index,
        annual_upwelling_index=seasonal_winds.annual_upwelling_index,
    )


build_climate = timed_generation("climate_generation_seconds")(generate_climate)
