"""Four-season climatological water accounting for the parent hydrology.

Volumes are expressed as water depth in millimetres over a cell. The final
seasonal runoff depths sum to the existing annual runoff target. Snow and a
groundwater reservoir shift water between seasons without creating volume.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SeasonalWaterBudget:
    temperature_c: np.ndarray
    rain_mm: np.ndarray
    snow_mm: np.ndarray
    snowmelt_mm: np.ndarray
    evapotranspiration_mm: np.ndarray
    runoff_mm: np.ndarray
    snow_storage_end_mm: np.ndarray
    groundwater_storage_end_mm: np.ndarray
    proxy_melt_mm: np.ndarray
    maximum_balance_error_mm: float


def seasonal_mean_temperature(annual_c: np.ndarray, amplitude_c: np.ndarray,
                              latitude_deg: np.ndarray,
                              durations_days: tuple[float, float, float, float]) -> np.ndarray:
    """Integrate the existing annual temperature cosine over calendar quarters."""
    durations = np.asarray(durations_days, dtype=float)
    year = float(durations.sum())
    starts = np.concatenate(([0.0], np.cumsum(durations)[:-1]))
    omega = 2 * np.pi / year
    peak = np.where(latitude_deg >= 0, 200.0, 17.5)
    means = []
    for start, days in zip(starts, durations):
        coefficient = (np.sin(omega * (start + days - peak)) -
                       np.sin(omega * (start - peak))) / (omega * days)
        means.append(annual_c + amplitude_c * coefficient)
    return np.stack(means)


def _cyclic_store(inputs: np.ndarray, release_fraction: float,
                  capacity_mm: float = 250.0) -> tuple[np.ndarray, np.ndarray]:
    """Return release and a bounded store in a steady repeating year."""
    remaining = 1.0 - release_fraction
    store = np.zeros_like(inputs[0])
    # The map is contractive by at most remaining**4 per year, including when
    # the capacity binds. Thirty cycles are far below float64 precision.
    for _ in range(30):
        for season in range(4):
            store = remaining * np.minimum(store + inputs[season], capacity_mm)
    release = np.empty_like(inputs)
    ending = np.empty_like(inputs)
    for season in range(4):
        available = store + inputs[season]
        store = remaining * np.minimum(available, capacity_mm)
        release[season] = available - store
        ending[season] = store
    return release, ending


def build_seasonal_water_budget(
    precipitation_mm: np.ndarray,
    annual_temperature_c: np.ndarray,
    temperature_amplitude_c: np.ndarray,
    latitude_deg: np.ndarray,
    land: np.ndarray,
    runoff_coefficient: float,
    durations_days: tuple[float, float, float, float],
) -> SeasonalWaterBudget:
    if precipitation_mm.shape != (4, *land.shape):
        raise ValueError("seasonal precipitation must have shape (4, height, width)")
    if not 0 < runoff_coefficient <= 1:
        raise ValueError("runoff coefficient must be in (0, 1]")
    temperature = seasonal_mean_temperature(
        annual_temperature_c, temperature_amplitude_c, latitude_deg, durations_days)
    precipitation = np.where(land[None, :, :], np.maximum(precipitation_mm, 0.0), 0.0)
    snow_fraction = np.clip((2.0 - temperature) / 4.0, 0.0, 1.0)
    snow = precipitation * snow_fraction
    rain = precipitation - snow
    days = np.asarray(durations_days, dtype=float)[:, None, None]
    melt_capacity = np.maximum(temperature + 1.0, 0.0) * days * 4.0
    # Permanent cold otherwise has no cyclic solution. Keep the annual parent
    # budget intact via an explicit proxy release in its warmest season.
    proxy_total = np.maximum(np.sum(snow, axis=0) - np.sum(melt_capacity, axis=0), 0.0)
    warmest = np.argmax(temperature, axis=0)
    proxy = np.stack([np.where(warmest == season, proxy_total, 0.0)
                      for season in range(4)])
    capacity = melt_capacity + proxy

    def snow_year(initial):
        store = initial
        melted = []
        ending = []
        for season in range(4):
            available = store + snow[season]
            melt = np.minimum(available, capacity[season])
            store = available - melt
            melted.append(melt)
            ending.append(store)
        return store, np.stack(melted), np.stack(ending)

    initial = np.zeros_like(land, dtype=float)
    for _ in range(8):
        final, _, _ = snow_year(initial)
        if np.max(np.abs(final - initial)) < 1e-9:
            break
        initial = final
    _, snowmelt, snow_storage = snow_year(initial)
    liquid = rain + snowmelt
    annual = np.sum(precipitation, axis=0)
    # Warm seasons receive a larger share of the fixed annual ET budget,
    # without evaporating more liquid than arrives in that season.
    warmth = np.clip((temperature + 10.0) / 35.0, 0.0, 1.5)
    weights = liquid * (0.5 + warmth)
    et_target = (1.0 - runoff_coefficient) * annual
    low = np.zeros_like(annual)
    high = np.full_like(annual, 4.0)
    for _ in range(60):
        middle = (low + high) / 2.0
        et = np.minimum(liquid, middle[None, :, :] * weights)
        too_little = np.sum(et, axis=0) < et_target
        low = np.where(too_little, middle, low)
        high = np.where(too_little, high, middle)
    evapotranspiration = np.minimum(liquid, high[None, :, :] * weights)
    quick = np.maximum(liquid - evapotranspiration, 0.0)
    groundwater_release, groundwater_storage = _cyclic_store(0.4 * quick, 0.55)
    runoff = 0.6 * quick + groundwater_release
    snow_balance = np.max(np.abs(annual - np.sum(liquid, axis=0)))
    runoff_balance = np.max(np.abs(np.sum(runoff, axis=0) - runoff_coefficient * annual))
    storage_balance = np.max(np.abs(snow_storage[-1] - initial))
    groundwater_balance = np.max(np.abs(
        precipitation - evapotranspiration - runoff -
        (snow_storage - np.roll(snow_storage, 1, axis=0)) -
        (groundwater_storage - np.roll(groundwater_storage, 1, axis=0))))
    error = float(max(snow_balance, runoff_balance, storage_balance, groundwater_balance))
    return SeasonalWaterBudget(
        temperature, rain, snow, snowmelt, evapotranspiration, runoff,
        snow_storage, groundwater_storage, proxy, error)
