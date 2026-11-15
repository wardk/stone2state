from __future__ import annotations

import heapq

import numpy as np

from .plates import PlateGeometry
from .topology import CylindricalTopology
from .world import Boundary, ElevationLayer, Plate, ElevationConfig, TectonicsConfig

# Final elevation limits; published by landscape_foundation.RULE_PARAMETERS.
MINIMUM_ELEVATION_M = -7000
MAXIMUM_ELEVATION_M = 6500


def _smooth_periodic(field: np.ndarray, passes: int = 4) -> np.ndarray:
    result = field.astype(float)
    for _ in range(passes):
        # x rolls, while y edges repeat their nearest valid row.
        up = np.vstack((result[0:1], result[:-1]))
        down = np.vstack((result[1:], result[-1:]))
        result = (result * 4 + np.roll(result, 1, 1) + np.roll(result, -1, 1) + up + down) / 8
    return result


def _hash_fraction(value: int) -> float:
    """Return a stable pseudo-random fraction without consuming layer RNG."""
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value / 0xFFFFFFFF


def _arc_variation(pair_code: int, position: float, scale: float, channel: int) -> float:
    """Smooth, addressable variation along an arc, including negative positions."""
    coordinate = position / scale
    index = int(np.floor(coordinate))
    fraction = coordinate - index
    blend = fraction * fraction * (3.0 - 2.0 * fraction)
    code = pair_code * 0x9E3779B1 + channel * 0xC2B2AE35
    left = _hash_fraction(code + index * 0x85EBCA77)
    right = _hash_fraction(code + (index + 1) * 0x85EBCA77)
    return left * (1.0 - blend) + right * blend


def _island_arc_profile(
    config: ElevationConfig, pair_code: int, along_arc: float, distance: float,
    peak_cache: dict | None = None,
) -> float:
    """Volcanic clusters and submerged gaps on a continuous tectonic arc.

    Activity varies over several peak spacings. Peak heights then vary within
    each active stretch, so a convergent margin need not all emerge as islands.
    Offset varies gradually rather than scattering peaks away from their arc.
    """
    spacing = config.island_arc_spacing_km * (0.82 + 0.36 * ((pair_code % 101) / 100.0))
    offset = config.island_arc_offset_km * (
        0.65 + 0.7 * _arc_variation(pair_code, along_arc, 2.5 * spacing, 1))
    nearest_peak = int(round(along_arc / spacing))
    best = 0.0
    for peak_index in range(nearest_peak - 1, nearest_peak + 2):
        key = (pair_code, peak_index)
        peak = peak_cache.get(key) if peak_cache is not None else None
        if peak is None:
            peak_code = pair_code * 0x9E3779B1 + peak_index * 0x85EBCA77
            center = peak_index * spacing + (_hash_fraction(peak_code) - 0.5) * spacing * 0.8
            activity = 0.2 + 0.8 * min(1.0, 1.6 * _arc_variation(
                pair_code, center, 3.0 * spacing, 0))
            amplitude = activity * (0.5 + 0.5 * _hash_fraction(peak_code + 2))
            length = spacing * (0.14 + 0.13 * _hash_fraction(peak_code + 1))
            width = config.island_arc_width_km * (0.7 + 0.6 * _hash_fraction(peak_code + 4))
            peak = (center, amplitude, length, width)
            if peak_cache is not None:
                peak_cache[key] = peak
        center, amplitude, length, width = peak
        profile = amplitude * np.exp(-0.5 * (
            ((along_arc - center) / length) ** 2 + ((distance - offset) / width) ** 2))
        best = max(best, float(profile))
    return best


def base_elevation(config: ElevationConfig, crust: np.ndarray) -> np.ndarray:
    elevation = config
    continental = (crust == "continental").astype(float)
    margin = _smooth_periodic(continental, passes=6)
    return elevation.oceanic_base_m + margin * (elevation.continental_base_m - elevation.oceanic_base_m)


def regional_relief(
    config: ElevationConfig, topology: CylindricalTopology, rng: np.random.Generator, crust: np.ndarray
) -> np.ndarray:
    h, w = crust.shape
    x = (np.arange(w) + 0.5) / w * 2 * np.pi
    y = (np.arange(h) + 0.5) / h * np.pi
    xx, yy = np.meshgrid(x, y)
    field = np.zeros((h, w), dtype=float)
    # Long waves are exactly periodic in x, preserving cylinder continuity.
    for _ in range(7):
        kx = int(rng.integers(1, 5))
        ky = int(rng.integers(1, 4))
        phase_x, phase_y = rng.uniform(0, 2 * np.pi, 2)
        amplitude = rng.uniform(0.35, 1.0) / (kx + ky)
        field += amplitude * np.sin(kx * xx + phase_x) * np.cos(ky * yy + phase_y)
    field /= max(float(np.max(np.abs(field))), 1e-9)
    scale = np.where(crust == "continental", 1.0, 0.55)
    return field * config.regional_relief_strength_m * scale


def _periodic_value_noise(
    shape: tuple[int, int],
    topology: CylindricalTopology,
    scale_km: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Interpolate a random lattice that wraps in x and is bounded in y."""
    h, w = shape
    lattice_w = max(2, int(np.ceil(topology.width_km / scale_km)))
    lattice_h = max(2, int(np.ceil(topology.height_km / scale_km)) + 1)
    lattice = rng.normal(size=(lattice_h, lattice_w))

    x_position = np.arange(w, dtype=float) / w * lattice_w
    x0 = np.floor(x_position).astype(int) % lattice_w
    x1 = (x0 + 1) % lattice_w
    tx = x_position - np.floor(x_position)
    tx = tx * tx * (3.0 - 2.0 * tx)

    if h == 1:
        y_position = np.zeros(1, dtype=float)
    else:
        y_position = np.arange(h, dtype=float) / (h - 1) * (lattice_h - 1)
    y0 = np.minimum(np.floor(y_position).astype(int), lattice_h - 2)
    y1 = y0 + 1
    ty = y_position - y0
    ty = ty * ty * (3.0 - 2.0 * ty)

    top = lattice[y0[:, None], x0[None, :]] * (1.0 - tx)[None, :] + lattice[
        y0[:, None], x1[None, :]
    ] * tx[None, :]
    bottom = lattice[y1[:, None], x0[None, :]] * (1.0 - tx)[None, :] + lattice[
        y1[:, None], x1[None, :]
    ] * tx[None, :]
    field = top * (1.0 - ty)[:, None] + bottom * ty[:, None]
    field -= float(np.mean(field))
    deviation = float(np.std(field))
    return field / deviation if deviation > 1e-9 else np.zeros(shape, dtype=float)


def terrain_detail(
    config: ElevationConfig,
    topology: CylindricalTopology,
    rng: np.random.Generator,
    crust: np.ndarray,
) -> np.ndarray:
    """Add deterministic hills and valleys at several resolvable spatial scales."""
    elevation = config
    if elevation.terrain_detail_strength_m == 0:
        return np.zeros(crust.shape, dtype=float)
    field = np.zeros(crust.shape, dtype=float)
    for scale_km, weight in zip(
        elevation.terrain_detail_scales_km, elevation.terrain_detail_weights
    ):
        if weight > 0:
            field += weight * _periodic_value_noise(
                crust.shape, topology, scale_km, rng
            )
    maximum = max(float(np.max(np.abs(field))), 1e-9)
    field /= maximum
    continental = _smooth_periodic((crust == "continental").astype(float), passes=3)
    crust_scale = 0.55 + 0.45 * continental
    return field * elevation.terrain_detail_strength_m * crust_scale


def tectonic_relief(
    config: ElevationConfig,
    topology: CylindricalTopology,
    plate_ids: np.ndarray,
    plates: list[Plate],
    boundaries: list[Boundary],
    tectonics_config: TectonicsConfig | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    elevation = config
    h, w = plate_ids.shape
    geometry = PlateGeometry(topology, plates, tectonics_config)
    # Shared peaks are evaluated once per generation, not once per nearby cell.
    arc_peak_cache: dict = {}
    nearest_distance = np.full((h, w), np.inf, dtype=float)
    nearest_id = np.full((h, w), -1, dtype=np.int32)
    radius_km = max(elevation.tectonic_falloff_km * 3.0, 75.0)
    priority = {"weak": 0, "transform": 1, "divergent": 2, "convergent": 3}

    # Seed both cells adjoining each boundary edge. When several segments meet
    # in one cell, keep the geologically stronger interaction. From there a
    # single multi-source distance field assigns every cell to one boundary.
    seeds: dict[tuple[int, int], int] = {}
    for boundary in boundaries:
        half_x = topology.cell_width_km * 0.51 * boundary.normal_x
        half_y = topology.cell_height_km * 0.51 * boundary.normal_y
        for side in (-1, 1):
            wx = topology.wrap_x(boundary.x_km + side * half_x)
            wy = min(max(boundary.y_km + side * half_y, 0), topology.height_km - 1e-9)
            gx = min(int(wx / topology.cell_width_km), w - 1)
            gy = min(int(wy / topology.cell_height_km), h - 1)
            previous = seeds.get((gx, gy))
            if previous is None or priority[boundary.type] > priority[boundaries[previous].type]:
                seeds[(gx, gy)] = boundary.id

    queue: list[tuple[float, int, int, int]] = []
    for (gx, gy), boundary_id in seeds.items():
        nearest_distance[gy, gx] = 0.0
        nearest_id[gy, gx] = boundary_id
        heapq.heappush(queue, (0.0, gx, gy, boundary_id))

    diagonal = float(np.hypot(topology.cell_width_km, topology.cell_height_km))
    steps = (
        (-1, 0, topology.cell_width_km), (1, 0, topology.cell_width_km),
        (0, -1, topology.cell_height_km), (0, 1, topology.cell_height_km),
        (-1, -1, diagonal), (1, -1, diagonal),
        (-1, 1, diagonal), (1, 1, diagonal),
    )
    while queue:
        distance, gx, gy, boundary_id = heapq.heappop(queue)
        if distance != nearest_distance[gy, gx] or boundary_id != nearest_id[gy, gx]:
            continue
        for dx, dy, step_distance in steps:
            ny = gy + dy
            if ny < 0 or ny >= h:
                continue
            nx = (gx + dx) % w
            candidate = distance + step_distance
            if candidate <= radius_km and candidate < nearest_distance[ny, nx]:
                nearest_distance[ny, nx] = candidate
                nearest_id[ny, nx] = boundary_id
                heapq.heappush(queue, (candidate, nx, ny, boundary_id))

    effect = np.zeros((h, w), dtype=float)
    for gy, gx in np.ndindex(h, w):
        boundary_id = int(nearest_id[gy, gx])
        if boundary_id < 0:
            continue
        boundary = boundaries[boundary_id]
        pa, pb = plates[boundary.plate_a], plates[boundary.plate_b]
        crust = plates[int(plate_ids[gy, gx])].crust
        decay = np.exp(-nearest_distance[gy, gx] / elevation.tectonic_falloff_km)
        if boundary.type == "convergent":
            if pa.crust == "continental" and pb.crust == "continental":
                strength = elevation.convergent_strength_m
            elif pa.crust == "oceanic" and pb.crust == "oceanic":
                # Ocean-ocean subduction is asymmetric: one plate descends to
                # form a trench while discrete volcanoes rise on the overriding
                # plate. A stable plate-id tie-breaker keeps that role consistent
                # along the whole boundary (and matches the geology layer).
                overriding_plate_id = min(pa.id, pb.id)
                if int(plate_ids[gy, gx]) == overriding_plate_id:
                    # Put the volcanic chain behind the trench instead of on the
                    # plate edge. Broad activity variation leaves long submerged
                    # stretches between uneven clusters of volcanic peaks.
                    reference = plates[overriding_plate_id]
                    other = plates[max(pa.id, pb.id)]
                    reference_x, reference_y = geometry.sites[reference.id]
                    other_x, other_y = geometry.sites[other.id]
                    boundary_x, _ = geometry.coordinates(boundary.x_km, boundary.y_km)
                    normal_x = (topology.delta_x(boundary_x, other_x)
                                - topology.delta_x(boundary_x, reference_x))
                    normal_y = other_y - reference_y
                    normal_length = float(np.hypot(normal_x, normal_y))
                    tangent_x, tangent_y = -normal_y / normal_length, normal_x / normal_length
                    cell_x, cell_y = geometry.coordinates(*topology.cell_center(gx, gy))
                    along_arc = (
                        topology.delta_x(reference_x, cell_x) * tangent_x
                        + (cell_y - reference_y) * tangent_y
                    )
                    pair_code = min(pa.id, pb.id) * 37 + max(pa.id, pb.id) * 61
                    strength = elevation.island_arc_strength_m * _island_arc_profile(
                        elevation, pair_code, along_arc, nearest_distance[gy, gx], arc_peak_cache)
                    decay = 1.0  # The arc profile already supplies transverse falloff.
                else:
                    strength = -1700
            else:
                strength = 0.82 * elevation.convergent_strength_m if crust == "continental" else -1800
        elif boundary.type == "divergent":
            strength = elevation.divergent_strength_m if crust == "oceanic" else -850
        elif boundary.type == "transform":
            # Transform motion is primarily horizontal, so give it only a
            # modest, smoothly decaying uplift rather than cell-scale
            # alternating uplift/depression stripes.
            strength = elevation.transform_strength_m
        else:
            strength = 0
        effect[gy, gx] = strength * decay
    return effect, nearest_id


def _slope_m_per_km(topology: CylindricalTopology, elevation_m: np.ndarray) -> np.ndarray:
    dx = (np.roll(elevation_m, -1, axis=1) - np.roll(elevation_m, 1, axis=1)) / (
        2.0 * topology.cell_width_km
    )
    dy = np.gradient(elevation_m, topology.cell_height_km, axis=0, edge_order=1)
    return np.hypot(dx, dy)


def generate_elevation(
    config: ElevationConfig,
    topology: CylindricalTopology,
    plate_ids: np.ndarray,
    crust: np.ndarray,
    plates: list[Plate],
    boundaries: list[Boundary],
    rng: np.random.Generator,
    *, tectonics_config: TectonicsConfig | None = None,
) -> ElevationLayer:
    base = base_elevation(config, crust)
    tectonic, nearest = tectonic_relief(config, topology, plate_ids, plates, boundaries, tectonics_config)
    regional = regional_relief(config, topology, rng, crust)
    detail = terrain_detail(config, topology, rng, crust)
    unclipped = base + tectonic + regional + detail
    final = np.clip(unclipped, MINIMUM_ELEVATION_M, MAXIMUM_ELEVATION_M)
    clip_adjustment = final - unclipped
    return ElevationLayer(
        base, tectonic, regional, detail, unclipped, clip_adjustment, final, nearest,
        _slope_m_per_km(topology, final),
    )
