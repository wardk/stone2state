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

from .landscape_foundation import LITHOLOGY, LITHOLOGY_NAMES, LITHOLOGY_TEXTURES
from .surface_and_soil import PARENT, PARENT_MATERIAL_NAMES, SOIL_CLASS_NAMES
from .tile_interior import STREAM_DISCHARGE_M3_S
from .tile_refinement import _hash

RULE_VERSION = "tile-soil-11"
NOISE_SPACING_KM = 8
# Vary the contact by up to one quarter of the spacing between parent centres
# where contrasting parent cells meet along a straight edge.
CONTACT_VARIATION = 0.5
VOLCANIC_LITHOLOGIES = (LITHOLOGY["felsic_volcanic"], LITHOLOGY["mafic_volcanic"])
BEDROCK_TEXTURES = np.array(
    [LITHOLOGY_TEXTURES[name] for name in LITHOLOGY_NAMES] + [(0.4, 0.4, 0.2)]
)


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


def _noise(seed: int, world_width: int, east: np.ndarray, south: np.ndarray,
           *, channel: int = 71) -> np.ndarray:
    """Smooth world-addressed variation, periodic at the east-west seam."""
    nodes = max(2, round(world_width / NOISE_SPACING_KM))
    u = east * nodes / world_width
    v = south / NOISE_SPACING_KM
    ix, iy = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fx, fy = u - ix, v - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    def corner(dx, dy):
        return _hash(seed, channel, (ix + dx) % nodes, iy + dy) / 4294967296.0
    north = corner(0, 0) * (1 - fx) + corner(1, 0) * fx
    south_value = corner(0, 1) * (1 - fx) + corner(1, 1) * fx
    return north * (1 - fy) + south_value * fy


def _interpolate_parent(values: np.ndarray, x: int, y: int, size: int,
                        *, match_edges: bool = False,
                        offset: tuple[np.ndarray, np.ndarray] | None = None) -> np.ndarray:
    """Interpolate a broad parent field across parent centres."""
    values = np.asarray(values, dtype=float)
    rows, columns = np.indices((size, size))
    u = x + (columns + 0.5) / size - 0.5
    v = y + (rows + 0.5) / size - 0.5
    if offset is not None:
        u += offset[0]
        v += offset[1]
    if match_edges:
        u[:, 0], u[:, -1] = x - 0.5, x + 0.5
        v[0, :], v[-1, :] = y - 0.5, y + 0.5
    v = np.clip(v, 0, values.shape[0] - 1)
    x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fx, fy = u - x0, v - y0
    x1 = (x0 + 1) % values.shape[1]
    y1 = np.minimum(y0 + 1, values.shape[0] - 1)
    x0 %= values.shape[1]
    north = values[y0, x0] + fx * (values[y0, x1] - values[y0, x0])
    south = values[y1, x0] + fx * (values[y1, x1] - values[y1, x0])
    return north + fy * (south - north)


def _parent_neighbourhood(values: np.ndarray, x: int, y: int) -> np.ndarray:
    height, width = values.shape
    rows = np.clip(np.arange(y - 1, y + 2), 0, height - 1)
    columns = np.arange(x - 1, x + 2) % width
    return values[np.ix_(rows, columns)]


def _refine_contact(nearby_cover: np.ndarray, size: int, noise: np.ndarray) -> np.ndarray:
    """Interpolate categorical coverage and vary the contact with world noise."""
    support = _interpolate_parent(nearby_cover, 1, 1, size)
    return support > 0.5 + CONTACT_VARIATION * (noise - 0.5)


def _volcanic_cover(lithology: np.ndarray, x: int, y: int, size: int,
                    noise: np.ndarray) -> np.ndarray:
    nearby = _parent_neighbourhood(lithology, x, y)
    return _refine_contact(np.isin(nearby, VOLCANIC_LITHOLOGIES), size, noise)


def _refine_texture(lithology: np.ndarray, x: int, y: int, size: int,
                    east_noise: np.ndarray, south_noise: np.ndarray,
                    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Blend bedrock texture fractions across a locally varied contact."""
    nearby = _parent_neighbourhood(lithology, x, y)
    fallback = len(LITHOLOGY_NAMES)
    indices = np.where((nearby >= 0) & (nearby < fallback), nearby, fallback).astype(int)
    textures = BEDROCK_TEXTURES[indices]
    offset = (CONTACT_VARIATION * (east_noise - 0.5),
              CONTACT_VARIATION * (south_noise - 0.5))
    sand = _interpolate_parent(textures[:, :, 0], 1, 1, size, offset=offset)
    silt = _interpolate_parent(textures[:, :, 1], 1, 1, size, offset=offset)
    clay = _interpolate_parent(textures[:, :, 2], 1, 1, size, offset=offset)
    return sand, silt, clay


def _parent_mean_control(parent, values: np.ndarray, size: int, field: str) -> np.ndarray:
    """Control values whose interpolated tile averages recover parent means."""
    cache_name = f"_{field}_control"
    cached = getattr(parent, cache_name, None)
    if cached is not None and cached[0] is values and cached[1] == size:
        return cached[2]
    positions = (np.arange(size) + 0.5) / size - 0.5
    positions[0], positions[-1] = -0.5, 0.5
    side = float(np.mean(np.maximum(positions, 0.0)))
    centre = 1.0 - 2.0 * side
    control = np.array(values, dtype=float, copy=True)
    for _ in range(24):
        horizontal = centre * control + side * (np.roll(control, 1, axis=1)
                                                 + np.roll(control, -1, axis=1))
        reconstructed = centre * horizontal + side * (
            np.concatenate((horizontal[:1], horizontal[:-1]), axis=0)
            + np.concatenate((horizontal[1:], horizontal[-1:]), axis=0))
        control += values - reconstructed
    try:
        setattr(parent, cache_name, (values, size, control))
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
    size = dry.shape[0]
    control = _parent_mean_control(parent, values, size, "salinity")
    baseline = _interpolate_parent(control, x, y, size, match_edges=True)
    rows, columns = np.indices(dry.shape)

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


def _fit_parent_field(parent, field: str, parent_values: np.ndarray, x: int, y: int,
                      dry: np.ndarray, local: np.ndarray,
                      target: float) -> tuple[np.ndarray, np.ndarray]:
    """Fit the dry-cell mean while keeping the shared baseline at every edge."""
    size = dry.shape[0]
    control = _parent_mean_control(parent, parent_values, size, field)
    baseline = _interpolate_parent(control, x, y, size, match_edges=True)
    rows, columns = np.indices(dry.shape)
    edge_distance = np.minimum.reduce((columns, size - 1 - columns,
                                       rows, size - 1 - rows))
    weight = np.clip(edge_distance / 5.0, 0.0, 1.0)
    weight = weight * weight * (3.0 - 2.0 * weight)
    dry_weight = weight[dry]
    refined = baseline[dry] + dry_weight * local[dry]
    mean_weight = float(np.mean(dry_weight))
    if mean_weight > 0:
        refined += dry_weight * ((target - float(np.mean(refined))) / mean_weight)
    return refined, dry_weight


def _local_temperature(parent, tile, values: np.ndarray, lapse: float) -> np.ndarray:
    """Apply the lapse rate to local relief around the overworld temperature."""
    x, y = tile.parent
    dry = ~tile.is_water
    parent_ground = _interpolate_parent(parent.elevation.elevation_m, x, y, tile.size)
    relief = lapse * (parent_ground - tile.surface_m) / 1000.0
    temperature = _interpolate_parent(values, x, y, tile.size, match_edges=True)
    if dry.any():
        temperature[dry], _ = _fit_parent_field(
            parent, "annual_temperature_c", values, x, y, dry, relief, float(values[y, x]))
    return temperature


def _refine_soil_index(parent, field: str, x: int, y: int, dry: np.ndarray,
                       raw: np.ndarray) -> np.ndarray:
    """Refine a shared parent baseline with local soil differences."""
    result = np.zeros_like(raw, dtype=float)
    if not dry.any():
        return result
    parent_values = _field(parent, field)
    if parent_values is None:
        result[dry] = raw[dry]  # Older parent exports lack the anchor.
        return result
    target = float(np.clip(parent_values[y, x], 0.0, 1.0))
    local = raw - float(np.mean(raw[dry]))
    refined, dry_weight = _fit_parent_field(parent, field, parent_values, x, y, dry, local, target)
    # If the target is unreachable after clipping, retain the interior variation.
    bounded = np.clip(refined, 0.0, 1.0)
    fixed = dry_weight == 0
    min_mean = float(np.sum(bounded[fixed])) / len(bounded)
    max_mean = min_mean + float(np.mean(~fixed))
    if min_mean < target < max_mean and abs(float(np.mean(bounded)) - target) > 1e-12:
        limit = (1.0 + np.max(np.abs(refined))) / np.min(dry_weight[~fixed])
        low, high = -limit, limit
        for _ in range(45):
            shift = (low + high) / 2.0
            bounded = np.clip(refined + dry_weight * shift, 0.0, 1.0)
            if float(np.mean(bounded)) < target:
                low = shift
            else:
                high = shift
    result[dry] = bounded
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
    return _refine_soil_index(parent, "waterlogging_fraction", x, y, dry, raw)


def generate_soil_tile(parent, tile) -> SoilTile:
    """Derive one land tile without reading or changing any neighbouring tile."""
    if not has_soil_inputs(parent):
        raise ValueError("regional parent has no soil-refinement inputs")
    x, y = tile.parent
    size = tile.size
    rows, columns = np.indices((size, size))
    config = parent.config
    seed = int(config["seed"] if isinstance(config, dict) else config.seed)
    world_width = parent.topology.grid_width * size
    east = x * size + columns + 0.5
    south = y * size + rows + 0.5
    noise = _noise(seed, world_width, east, south)
    dry = ~tile.is_water
    ground = np.asarray(tile.surface_m, dtype=float)
    south_gradient, east_gradient = np.gradient(ground)
    slope = np.hypot(east_gradient, south_gradient)
    stream_distance = _stream_distance(parent, tile)
    near_channel = (stream_distance <= 1.5) & (slope < 12)
    flood_distance = (_stream_distance(parent, tile, 5.0)
                      if tile.discharge_m3_s is not None else stream_distance)
    floodplain = (flood_distance <= 2.5) & (slope < 6)
    # Blend soil properties by distance and slope. Material labels still use
    # the mapped corridors, whose outlines are too sharp for soil properties.
    deposition = np.maximum(
        np.exp(-0.5 * (stream_distance / 0.75) ** 2) * np.clip(1 - slope / 12, 0, 1),
        np.exp(-0.5 * (flood_distance / 1.25) ** 2) * np.clip(1 - slope / 6, 0, 1),
    )

    lithology_field = _field(parent, "lithology_code")
    material = np.full((size, size), PARENT["residual_regolith"], dtype=np.int16)
    material[slope > 38] = PARENT["exposed_bedrock"]
    material[(slope > 20) & (slope <= 38)] = PARENT["colluvium"]
    volcanic = (slope <= 20) & _volcanic_cover(lithology_field, x, y, size, noise)
    material[volcanic] = PARENT["volcanic_deposit"]
    material[near_channel] = PARENT["alluvium"]
    material[floodplain] = PARENT["floodplain"]
    material[~dry] = PARENT["submerged_bedrock"]

    sand, silt, clay = _refine_texture(
        lithology_field, x, y, size, noise, _noise(seed, world_width, east, south, channel=72))
    deposited = near_channel | floodplain
    sand += deposition * (0.30 - sand)
    silt += deposition * (0.48 - silt)
    clay += deposition * (0.22 - clay)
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
    depth += deposition * (0.6 + 0.5 * (1 - np.minimum(slope / 12, 1)))
    depth[material == PARENT["exposed_bedrock"]] *= 0.18
    maximum = (config["surface_and_soil"]["maximum_soil_depth_m"] if isinstance(config, dict)
               else config.surface_and_soil.maximum_soil_depth_m)
    depth = np.clip(depth, 0, maximum)

    coarse = np.clip(0.08 + slope / 120 + 0.28 * (material == PARENT["exposed_bedrock"]), 0.02, 0.75)
    coarse *= 1 - 0.65 * deposition
    rain = _interpolate_parent(_field(parent, "annual_precipitation_mm"), x, y, size)
    temperature_values = _field(parent, "annual_temperature_c")
    if temperature_values is not None:
        climate_config = config["climate"] if isinstance(config, dict) else config.climate
        lapse = (climate_config["lapse_rate_c_per_km"] if isinstance(climate_config, dict)
                 else climate_config.lapse_rate_c_per_km)
        temperature = _local_temperature(parent, tile, temperature_values, lapse)
        temperature_factor = np.clip((temperature + 8.0) / 32.0, 0.0, 1.0)
    else:
        temperature_factor = 1.0  # Preserve the old rule for older exports.
    leaching = np.clip((rain - 550) / 1900, 0, 1) * temperature_factor
    base = float(_field(parent, "base_cation_supply")[y, x])
    carbonate_field = _field(parent, "carbonate_fraction")
    carbonate = float(carbonate_field[y, x])
    clay_yield = float(_field(parent, "clay_yield")[y, x])
    ph = np.clip(5.35 + 2.25 * carbonate + 0.85 * base - 1.35 * leaching, 3.8, 8.6)
    raw_nutrients = np.clip(0.12 + 0.70 * base + 0.22 * clay_yield
                            + 0.18 * volcanic * (1 - deposition) - 0.42 * leaching
                            + 0.08 * deposition, 0, 1)
    nutrients = _refine_soil_index(parent, "mineral_nutrient_supply", x, y, dry, raw_nutrients)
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
    nearby_calcareous = _parent_neighbourhood(carbonate_field, x, y) > 0.55
    calcareous = _refine_contact(nearby_calcareous, size, noise)
    soil_class[calcareous & ~deposited] = 7
    soil_class[dry & (salinity > 0.52)] = 9
    soil_class[~dry] = 0
    for array in (depth, sand, silt, clay, coarse, ph, nutrients, permeability,
                  water_capacity, waterlogging):
        array[~dry] = 0
    return SoilTile(material, soil_class, depth, sand, silt, clay, coarse, ph,
                    nutrients, permeability, water_capacity, waterlogging, salinity)
