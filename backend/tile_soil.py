"""Local mineral-soil opportunity on the 1 km terrain and drainage tiles.

The parent supplies bedrock identity and broad soil/climate guidance. No
sediment is routed across tile boundaries here: the coarse surface model owns
that long-distance process. Salinity matches its parent mean. Mineral nutrients
use the parent index as a baseline while retaining local differences.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import distance_transform_edt, uniform_filter

from .landscape_foundation import LITHOLOGY, LITHOLOGY_TEXTURES
from .surface_and_soil import PARENT, PARENT_MATERIAL_NAMES, SOIL_CLASS_NAMES
from .tile_interior import STREAM_DISCHARGE_M3_S
from .tile_refinement import _hash

RULE_VERSION = "tile-soil-5"
NOISE_SPACING_KM = 8


@dataclass(frozen=True)
class SoilTile:
    parent_material_code: np.ndarray
    soil_class_code: np.ndarray
    depth_m: np.ndarray
    sand_fraction: np.ndarray
    silt_fraction: np.ndarray
    clay_fraction: np.ndarray
    coarse_fragment_fraction: np.ndarray
    ph: np.ndarray
    mineral_nutrient_supply: np.ndarray
    permeability_mm_h: np.ndarray
    available_water_capacity_mm: np.ndarray
    waterlogging_fraction: np.ndarray
    salinity: np.ndarray


def _field(parent, name):
    data = getattr(parent, "soil_refinement", None)
    if data is not None:
        value = getattr(data, name, None)
        if value is not None:
            return value
    vegetation = getattr(parent, "vegetation_refinement", None)
    if vegetation is not None:
        value = getattr(vegetation, name, None)
        if value is not None:
            return value
    if name == "bedrock_hardness":
        return getattr(getattr(parent, "bedrock", None), "hardness", None)
    for layer in ("bedrock", "climate", "soil", "elevation"):
        value = getattr(getattr(parent, layer, None), name, None)
        if value is not None:
            return value
    return None


def has_soil_inputs(parent) -> bool:
    required = ("lithology_code", "chemical_weatherability", "bedrock_hardness",
                "fracture_permeability", "base_cation_supply", "carbonate_fraction",
                "clay_yield", "annual_precipitation_mm", "soil_depth_m")
    return all(_field(parent, name) is not None for name in required)


def _noise(seed: int, world_width: int, east: np.ndarray, south: np.ndarray) -> np.ndarray:
    """Smooth world-addressed variation, periodic at the east-west seam."""
    nodes = max(2, round(world_width / NOISE_SPACING_KM))
    u = east * nodes / world_width
    v = south / NOISE_SPACING_KM
    ix, iy = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fx, fy = u - ix, v - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    def corner(dx, dy):
        return _hash(seed, 71, (ix + dx) % nodes, iy + dy) / 4294967296.0
    north = corner(0, 0) * (1 - fx) + corner(1, 0) * fx
    south_value = corner(0, 1) * (1 - fx) + corner(1, 1) * fx
    return north * (1 - fy) + south_value * fy


def _interpolate_parent(values: np.ndarray, x: int, y: int, size: int) -> np.ndarray:
    """Interpolate a broad parent field across parent centres."""
    values = np.asarray(values, dtype=float)
    rows, columns = np.indices((size, size))
    u = x + (columns + 0.5) / size - 0.5
    v = np.clip(y + (rows + 0.5) / size - 0.5, 0, values.shape[0] - 1)
    x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fx, fy = u - x0, v - y0
    x1 = (x0 + 1) % values.shape[1]
    y1 = np.minimum(y0 + 1, values.shape[0] - 1)
    x0 %= values.shape[1]
    return ((1 - fy) * ((1 - fx) * values[y0, x0] + fx * values[y0, x1])
            + fy * ((1 - fx) * values[y1, x0] + fx * values[y1, x1]))


def _salinity_control(parent, values: np.ndarray, size: int) -> np.ndarray:
    """Control values whose interpolated tile averages recover parent means."""
    cached = getattr(parent, "_salinity_control", None)
    if cached is not None and cached[0] is values and cached[1] == size:
        return cached[2]
    positions = (np.arange(size) + 0.5) / size - 0.5
    positions[0], positions[-1] = -0.5, 0.5
    side = float(np.mean(np.maximum(positions, 0.0)))
    centre = 1.0 - 2.0 * side
    control = values.copy()
    for _ in range(24):
        horizontal = centre * control + side * (np.roll(control, 1, axis=1)
                                                 + np.roll(control, -1, axis=1))
        reconstructed = centre * horizontal + side * (
            np.concatenate((horizontal[:1], horizontal[:-1]), axis=0)
            + np.concatenate((horizontal[1:], horizontal[-1:]), axis=0))
        control += values - reconstructed
    try:
        parent._salinity_control = (values, size, control)
    except (AttributeError, TypeError):
        pass
    return control


def _local_salinity(parent, x: int, y: int, dry: np.ndarray, ground: np.ndarray,
                    slope: np.ndarray, rain: np.ndarray, permeability: np.ndarray,
                    waterlogging: np.ndarray, stream_distance: np.ndarray,
                    flow_concentration: np.ndarray | None = None) -> np.ndarray:
    """Place the parent's salt index on dry cells using local drainage clues."""
    result = np.zeros_like(ground, dtype=float)
    parent_values = _field(parent, "salinity")
    if parent_values is None or not dry.any():
        return result  # Older parent exports have no salinity guidance.
    values = np.asarray(parent_values, dtype=float)
    target = float(np.clip(values[y, x], 0.0, 1.0))
    if target == 0.0:
        return result

    # Interpolate between parent centres across the whole tile. Both cells at
    # a tile join sample the same boundary coordinate, so their values agree.
    height, width = values.shape
    control = _salinity_control(parent, values, dry.shape[0])
    size = dry.shape[0]
    rows, columns = np.indices(dry.shape)
    u = x + (columns + 0.5) / size - 0.5
    v = y + (rows + 0.5) / size - 0.5
    u[:, 0], u[:, -1] = x - 0.5, x + 0.5
    v[0, :], v[-1, :] = y - 0.5, y + 0.5
    v = np.clip(v, 0, height - 1)
    x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fx, fy = u - x0, v - y0
    x1, y1 = (x0 + 1) % width, np.minimum(y0 + 1, height - 1)
    x0 %= width
    baseline = ((1 - fy) * ((1 - fx) * control[y0, x0] + fx * control[y0, x1])
                + fy * ((1 - fx) * control[y1, x0] + fx * control[y1, x1]))

    # A zero-mean parent must remain zero; taper the adjacent tile to that
    # shared edge instead of introducing salt into the zero tile.
    for distance, neighbour in ((columns, values[y, (x - 1) % width]),
                                (size - 1 - columns, values[y, (x + 1) % width]),
                                (rows, values[max(y - 1, 0), x]),
                                (size - 1 - rows, values[min(y + 1, height - 1), x])):
        if neighbour == 0.0:
            fade = np.clip(distance / 5.0, 0.0, 1.0)
            baseline *= fade * fade * (3.0 - 2.0 * fade)
    for row, column, dy, dx in ((0, 0, -1, -1), (0, -1, -1, 1),
                                (-1, 0, 1, -1), (-1, -1, 1, 1)):
        other_y, other_x = np.clip(y + dy, 0, height - 1), (x + dx) % width
        if min(values[y, x], values[y, other_x], values[other_y, x],
               values[other_y, other_x]) == 0.0:
            baseline[row, column] = 0.0
    edge_distance = np.minimum.reduce((columns, size - 1 - columns,
                                       rows, size - 1 - rows))
    weight = np.clip(edge_distance / 3.0, 0.0, 1.0)
    weight = weight * weight * (3.0 - 2.0 * weight)

    # Aridity gates salt accumulation. Slow drainage and low ground rank
    # concentration sites; nearby flowing freshwater lowers that rank.
    aridity = np.clip((700.0 - rain) / 650.0, 0.0, 1.0)
    drainage = np.clip(0.36 * permeability / 60.0 + 0.34 * slope / 25.0
                       + 0.30 * (1.0 - waterlogging), 0.0, 1.0)
    low_ground = np.clip((uniform_filter(ground, size=7) - ground) / 25.0, 0.0, 1.0)
    freshwater = np.exp(-stream_distance / 2.0)
    score = aridity * (0.25 + 0.45 * (1.0 - drainage) + 0.30 * low_ground)
    if flow_concentration is not None:
        score += aridity * 0.25 * flow_concentration * (1.0 - drainage)
    score *= 1.0 - 0.55 * freshwater

    # Local drainage adds modest variation. Adjust its interior offset to
    # preserve the parent mean while leaving shared borders fixed.
    local = 0.35 * (score - float(np.mean(score[dry])))
    low, high = -2.0, 2.0
    for _ in range(45):
        shift = (low + high) / 2.0
        trial = np.clip(baseline + weight * (local + shift), 0.0, 1.0)
        if float(np.mean(trial[dry])) < target:
            low = shift
        else:
            high = shift
    result[dry] = np.clip(baseline + weight * (local + (low + high) / 2.0), 0.0, 1.0)[dry]
    return result


def _local_nutrients(parent, x: int, y: int, dry: np.ndarray,
                     raw: np.ndarray) -> np.ndarray:
    """Center local nutrient differences on the parent index."""
    result = np.zeros_like(raw, dtype=float)
    if not dry.any():
        return result
    parent_values = _field(parent, "mineral_nutrient_supply")
    if parent_values is None:
        result[dry] = raw[dry]  # Older parent exports lack the anchor.
        return result
    target = float(np.clip(parent_values[y, x], 0.0, 1.0))
    # Clipping at 0 or 1 can move the mean away from the parent. In
    # particular, an exact mean of 1 would flatten every local difference.
    result[dry] = np.clip(raw[dry] + target - float(np.mean(raw[dry])), 0.0, 1.0)
    return result


def _local_flow_concentration(tile) -> np.ndarray:
    """Count contributing dry cells along the already generated drainage tree."""
    accumulation = (~tile.is_water).astype(float).ravel()
    receiver = tile.receiver.ravel()
    for cell in np.argsort(tile.drainage_level_m.ravel())[::-1]:
        downstream = int(receiver[cell])
        if downstream >= 0:
            accumulation[downstream] += accumulation[cell]
    return np.clip(np.log1p(accumulation.reshape(tile.is_water.shape))
                   / np.log1p(tile.size * tile.size), 0.0, 1.0)


def _stream_distance(parent, tile, minimum_discharge: float = STREAM_DISCHARGE_M3_S) -> np.ndarray:
    """Measure qualifying channels across diagonal portals and this tile."""
    size = tile.size
    discharge = getattr(tile, "discharge_m3_s", None)
    streams = tile.is_stream if discharge is None else discharge >= minimum_discharge
    distance = (distance_transform_edt(~streams) if streams.any()
                else np.full((size, size), np.inf))
    config = parent.config
    hydrology = config["hydrology"] if isinstance(config, dict) else config.hydrology
    days = (hydrology["season_duration_days"] if isinstance(hydrology, dict)
            else hydrology.season_duration_days)
    year_seconds = sum(days) * 86400.0
    rows, columns = np.indices((size, size))
    for name, corner in tile.interface.corners.items():
        cx = 0 if "w" in name else size
        cy = 0 if "n" in name else size
        for link in corner.links:
            if link.source_cell is None or link.receiver_cell is None:
                continue
            if (link.seasonal_volume_m3 is not None
                    and sum(link.seasonal_volume_m3) / year_seconds < minimum_discharge):
                continue
            # The portal joins two diagonally opposite corner cells. The
            # other two tiles still need the channel's nearby soil influence.
            sx = -0.5 if link.source_cell[0] == size - 1 else 0.5
            sy = -0.5 if link.source_cell[1] == size - 1 else 0.5
            for sign in (1, -1):
                distance = np.minimum(distance, np.hypot(
                    columns + 0.5 - (cx + sign * sx),
                    rows + 0.5 - (cy + sign * sy)))
    return distance


def _local_waterlogging(parent, tile, x: int, y: int, dry: np.ndarray,
                        rain: np.ndarray, slope: np.ndarray,
                        permeability: np.ndarray,
                        stream_distance: np.ndarray,
                        flow_concentration: np.ndarray) -> np.ndarray:
    """Combine seasonal surplus, drainage position, and parent wetness."""
    seasonal_values = _field(parent, "seasonal_precipitation_mm")
    if seasonal_values is None:
        wettest = rain / 4.0
    else:
        wettest = np.maximum.reduce([
            _interpolate_parent(seasonal_values[season], x, y, tile.size)
            for season in range(4)
        ])
    annual_surplus = np.clip((rain - 450.0) / 1500.0, 0.0, 1.0)
    wet_surplus = np.clip((wettest * 4.0 - 500.0) / 1600.0, 0.0, 1.0)
    climate_surplus = 0.65 * annual_surplus + 0.35 * wet_surplus
    convergence = np.maximum(flow_concentration,
                             0.6 * np.exp(-stream_distance / 3.0))
    raw = np.clip(climate_surplus * np.exp(-slope / 9.0)
                  * (0.35 + 0.75 * convergence)
                  * (1.25 - permeability / 140.0), 0.0, 1.0)
    result = np.zeros_like(raw)
    if not dry.any():
        return result
    parent_values = _field(parent, "waterlogging_fraction")
    if parent_values is None:
        result[dry] = raw[dry]
        return result
    target = float(np.clip(parent_values[y, x], 0.0, 1.0))
    result[dry] = np.clip(raw[dry] + target - float(np.mean(raw[dry])), 0.0, 1.0)
    return result


def generate_soil_tile(parent, tile) -> SoilTile:
    """Derive one land tile without reading or changing any neighbouring tile."""
    if not has_soil_inputs(parent):
        raise ValueError("regional parent has no soil-refinement inputs")
    x, y = tile.parent
    size = tile.size
    rows, columns = np.indices((size, size))
    config = parent.config
    seed = int(config["seed"] if isinstance(config, dict) else config.seed)
    noise = _noise(seed, parent.topology.grid_width * size,
                   x * size + columns + 0.5, y * size + rows + 0.5)
    dry = ~tile.is_water
    ground = np.asarray(tile.surface_m, dtype=float)
    south_gradient, east_gradient = np.gradient(ground)
    slope = np.hypot(east_gradient, south_gradient)
    stream_distance = _stream_distance(parent, tile)
    near_channel = (stream_distance <= 1.5) & (slope < 12)
    floodplain = (stream_distance <= 2.5) & (slope < 6)
    if tile.discharge_m3_s is not None:
        floodplain &= _stream_distance(parent, tile, 5.0) <= 2.5

    lithology = int(_field(parent, "lithology_code")[y, x])
    texture = next((LITHOLOGY_TEXTURES[name] for name, code in LITHOLOGY.items()
                    if code == lithology), (0.4, 0.4, 0.2))
    material = np.full((size, size), PARENT["residual_regolith"], dtype=np.int16)
    material[slope > 38] = PARENT["exposed_bedrock"]
    material[(slope > 20) & (slope <= 38)] = PARENT["colluvium"]
    if lithology in (LITHOLOGY["felsic_volcanic"], LITHOLOGY["mafic_volcanic"]):
        material[slope <= 20] = PARENT["volcanic_deposit"]
    material[near_channel] = PARENT["alluvium"]
    material[floodplain] = PARENT["floodplain"]
    material[~dry] = PARENT["submerged_bedrock"]

    sand = np.full((size, size), texture[0], dtype=float)
    silt = np.full((size, size), texture[1], dtype=float)
    clay = np.full((size, size), texture[2], dtype=float)
    deposited = near_channel | floodplain
    sand[deposited], silt[deposited], clay[deposited] = 0.30, 0.48, 0.22
    colluvial = material == PARENT["colluvium"]
    sand[colluvial] += 0.12
    silt[colluvial] -= 0.07
    clay[colluvial] -= 0.05
    texture_sum = sand + silt + clay
    sand, silt, clay = sand / texture_sum, silt / texture_sum, clay / texture_sum

    parent_depth = _interpolate_parent(_field(parent, "soil_depth_m"), x, y, size)
    parent_slope_field = _field(parent, "slope_m_per_km")
    parent_slope = (_interpolate_parent(parent_slope_field, x, y, size)
                    if parent_slope_field is not None else 12.0)
    depth = parent_depth * (0.75 + 0.5 * noise) * np.exp(
        -np.maximum(slope - parent_slope, -20) / 35)
    depth += np.where(deposited, 0.6 + 0.5 * (1 - np.minimum(slope / 12, 1)), 0)
    depth[material == PARENT["exposed_bedrock"]] *= 0.18
    maximum = (config["surface_and_soil"]["maximum_soil_depth_m"] if isinstance(config, dict)
               else config.surface_and_soil.maximum_soil_depth_m)
    depth = np.clip(depth, 0, maximum)

    coarse = np.clip(0.08 + slope / 120 + 0.28 * (material == PARENT["exposed_bedrock"]), 0.02, 0.75)
    coarse[deposited] *= 0.35
    rain = _interpolate_parent(_field(parent, "annual_precipitation_mm"), x, y, size)
    temperature_values = _field(parent, "annual_temperature_c")
    if temperature_values is not None:
        temperature = _interpolate_parent(temperature_values, x, y, size)
        climate_config = config["climate"] if isinstance(config, dict) else config.climate
        lapse = (climate_config["lapse_rate_c_per_km"] if isinstance(climate_config, dict)
                 else climate_config.lapse_rate_c_per_km)
        parent_ground = _interpolate_parent(parent.elevation.elevation_m, x, y, size)
        temperature -= lapse * (ground - parent_ground) / 1000.0
        temperature_factor = np.clip((temperature + 8.0) / 32.0, 0.0, 1.0)
    else:
        temperature_factor = 1.0  # Preserve the old rule for older exports.
    leaching = np.clip((rain - 550) / 1900, 0, 1) * temperature_factor
    base = float(_field(parent, "base_cation_supply")[y, x])
    carbonate = float(_field(parent, "carbonate_fraction")[y, x])
    clay_yield = float(_field(parent, "clay_yield")[y, x])
    ph = np.clip(5.35 + 2.25 * carbonate + 0.85 * base - 1.35 * leaching, 3.8, 8.6)
    volcanic = material == PARENT["volcanic_deposit"]
    raw_nutrients = np.clip(0.12 + 0.70 * base + 0.22 * clay_yield
                            + 0.18 * volcanic - 0.42 * leaching
                            + 0.08 * deposited, 0, 1)
    nutrients = _local_nutrients(parent, x, y, dry, raw_nutrients)
    fracture = float(_field(parent, "fracture_permeability")[y, x])
    permeability = np.clip(4 + 62 * sand + 35 * fracture - 42 * clay, 0.5, 110)
    flow_concentration = _local_flow_concentration(tile)
    waterlogging = _local_waterlogging(parent, tile, x, y, dry, rain, slope,
                                       permeability, stream_distance,
                                       flow_concentration)
    salinity = _local_salinity(parent, x, y, dry, ground, slope, rain,
                               permeability, waterlogging, stream_distance,
                               flow_concentration)
    water_capacity = depth * np.clip(45 + 150 * silt + 205 * clay - 35 * sand, 35, 260) * (1 - 0.35 * coarse)
    soil_class = np.full((size, size), 11, dtype=np.int16)
    soil_class[depth < 0.28] = 2
    soil_class[colluvial & (depth >= 0.28)] = 3
    soil_class[near_channel] = 4
    soil_class[floodplain] = 12
    soil_class[(carbonate > 0.55) & ~deposited] = 7
    soil_class[dry & (salinity > 0.52)] = 9
    soil_class[~dry] = 0
    for array in (depth, sand, silt, clay, coarse, ph, nutrients, permeability,
                  water_capacity, waterlogging):
        array[~dry] = 0
    return SoilTile(material, soil_class, depth, sand, silt, clay, coarse, ph,
                    nutrients, permeability, water_capacity, waterlogging, salinity)
