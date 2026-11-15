"""Potential natural vegetation on a generated 1 km tile.

The 25 km climate supplies broad conditions. Local elevation, water, and
mineral soil modify them without implying a new climate simulation.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from scipy.ndimage import distance_transform_edt

from .tile_soil import _interpolate_parent, _noise
from .vegetation import BIOME_NAMES, generate_vegetation
from .world import VegetationConfig

RULE_VERSION = "tile-vegetation-3"


def has_vegetation_inputs(parent) -> bool:
    columns = getattr(parent, "vegetation_refinement", None)
    return columns is not None and all(getattr(columns, name, None) is not None for name in (
        "annual_temperature_c", "seasonal_temperature_amplitude_c",
        "seasonal_precipitation_mm", "annual_precipitation_mm"))


def generate_vegetation_tile(parent, tile, soil):
    if not has_vegetation_inputs(parent):
        raise ValueError("regional parent has no vegetation-refinement inputs")
    x, y = tile.parent
    size = tile.size
    fields = parent.vegetation_refinement
    config = parent.config
    climate_config = config["climate"] if isinstance(config, dict) else config.climate
    vegetation_config = config["vegetation"] if isinstance(config, dict) else config.vegetation
    if isinstance(vegetation_config, dict):
        vegetation_config = VegetationConfig(**vegetation_config)
    lapse = (climate_config["lapse_rate_c_per_km"] if isinstance(climate_config, dict)
             else climate_config.lapse_rate_c_per_km)
    ground = np.asarray(tile.surface_m, dtype=float)
    parent_ground = _interpolate_parent(parent.elevation.elevation_m, x, y, size)
    temperature = _interpolate_parent(fields.annual_temperature_c, x, y, size)
    temperature -= lapse * (ground - parent_ground) / 1000.0
    amplitude = _interpolate_parent(fields.seasonal_temperature_amplitude_c, x, y, size)
    precipitation = _interpolate_parent(fields.annual_precipitation_mm, x, y, size)
    seasonal = np.stack([_interpolate_parent(values, x, y, size)
                         for values in fields.seasonal_precipitation_mm])
    # The coarse vegetation model gives riparian conditions only a small
    # cell-wide influence. Use a narrow local stream corridor for that share.
    stream_distance = (distance_transform_edt(~tile.is_stream) if tile.is_stream.any()
                       else np.full((size, size), np.inf))
    south_slope, east_slope = np.gradient(ground)
    slope = np.hypot(east_slope, south_slope)
    floodplain = np.where((stream_distance <= 2.5) & (slope < 6), 0.18, 0.0)
    channel = np.where(tile.is_stream, 0.02, 0.0)
    perenniality = np.where(tile.is_stream & (tile.discharge_m3_s > 0.1), 1.0, 0.0)
    hydrology = SimpleNamespace(
        surface_class_code=np.where(tile.is_water, 0, 2),
        secondary_channel_area_km2=channel,
        geomorphic_floodplain_fraction=floodplain,
        perenniality_index=perenniality,
    )
    local_soil = SimpleNamespace(
        available_water_capacity_mm=soil.available_water_capacity_mm,
        mineral_nutrient_supply=soil.mineral_nutrient_supply,
        ph=soil.ph, soil_depth_m=soil.depth_m,
        waterlogging_fraction=soil.waterlogging_fraction,
        salinity=soil.salinity,
    )
    rows, columns = np.indices((size, size))
    seed = int(config["seed"] if isinstance(config, dict) else config.seed)
    variation = 0.94 + 0.12 * _noise(seed + 137, parent.topology.grid_width * size,
                                     x * size + columns + 0.5, y * size + rows + 0.5)
    return generate_vegetation(
        vegetation_config, ground,
        SimpleNamespace(annual_temperature_c=temperature,
                        seasonal_temperature_amplitude_c=amplitude,
                        annual_precipitation_mm=precipitation,
                        seasonal_precipitation_mm=seasonal),
        hydrology, local_soil, np.random.default_rng(seed), cell_area_km2=1.0,
        productivity_variation=variation,
    )
