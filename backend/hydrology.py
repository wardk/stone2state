from __future__ import annotations

import heapq
from collections import deque

import numpy as np

from .generation_result import RuleParameter, StageContract, timed_generation

from .topology import CylindricalTopology
from .ocean_connectivity import connected_ocean
from .world import (
    Estuary, HydrologyLayer, Lake, RiverNode, RiverSegment,
    SecondaryRiverReach, HydrologyConfig,
)
from .surface_classes import SURFACE_CLASS_NAMES, SURFACE_LAKE, SURFACE_LAND, SURFACE_OCEAN


_NEIGHBORS = (
    (-1, -1), (0, -1), (1, -1),
    (-1, 0),             (1, 0),
    (-1, 1),  (0, 1),   (1, 1),
)


def _routing_hash(*values: int) -> int:
    """Return a stable coordinate hash for direction-neutral tie breaking."""
    result = 0x9E3779B9
    for value in values:
        result ^= (value + 0x9E3779B9 + (result << 6) + (result >> 2)) & 0xFFFFFFFF
        result &= 0xFFFFFFFF
    result ^= result >> 16
    result = (result * 0x7FEB352D) & 0xFFFFFFFF
    result ^= result >> 15
    return result


def _priority_flood(
    topology: CylindricalTopology,
    elevation_m: np.ndarray,
    sea_level_m: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[int, int]], np.ndarray, np.ndarray]:
    """Fill land depressions and record an outlet-directed flood ordering.

    Only below-sea cells connected to a polar marine boundary are ocean
    outlets. Enclosed below-sea basins remain land depressions and can become
    lakes at their spill level. East/west neighbors wrap; north/south do not.
    The parent relation is retained as an acyclic fallback for filled flats;
    final flow directions are selected separately from surface gradients.
    """
    h, w = elevation_m.shape
    ocean = connected_ocean(topology, elevation_m, sea_level_m)
    filled = elevation_m.astype(float).copy()
    downstream_x = np.full((h, w), -1, dtype=np.int32)
    downstream_y = np.full((h, w), -1, dtype=np.int32)
    visited = np.zeros((h, w), dtype=bool)
    queue: list[tuple[float, int, int, int]] = []
    order: list[tuple[int, int]] = []
    flood_rank = np.full((h, w), -1, dtype=np.int64)

    outlet_cells = np.argwhere(ocean)
    if len(outlet_cells) == 0:
        # A completely land-covered test or configured world still needs
        # explicit outlets. The bounded polar edges are the only valid ones.
        outlet_cells = np.array(
            [(0, x) for x in range(w)] + [(h - 1, x) for x in range(w)],
            dtype=int,
        )

    for y_value, x_value in outlet_cells:
        y, x = int(y_value), int(x_value)
        if visited[y, x]:
            continue
        visited[y, x] = True
        heapq.heappush(queue, (float(filled[y, x]), _routing_hash(x, y), y, x))
        if not ocean[y, x]:
            order.append((x, y))

    next_rank = 0
    while queue:
        current_height, _, y, x = heapq.heappop(queue)
        flood_rank[y, x] = next_rank
        next_rank += 1
        for dx, dy in _NEIGHBORS:
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            if visited[ny, nx]:
                continue
            visited[ny, nx] = True
            downstream_x[ny, nx] = x
            downstream_y[ny, nx] = y
            filled[ny, nx] = max(float(elevation_m[ny, nx]), current_height)
            heapq.heappush(
                queue,
                (float(filled[ny, nx]), _routing_hash(nx, ny), ny, nx),
            )
            if not ocean[ny, nx]:
                order.append((nx, ny))

    return filled, downstream_x, downstream_y, order, ocean, flood_rank


def _flow_directions(
    topology: CylindricalTopology,
    filled_elevation_m: np.ndarray,
    ocean: np.ndarray,
    flood_rank: np.ndarray,
    fallback_x: np.ndarray,
    fallback_y: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Route land by steepest descent, using flood order only across flats."""
    h, w = filled_elevation_m.shape
    land = ~ocean
    downstream_x = fallback_x.copy()
    downstream_y = fallback_y.copy()
    diagonal_km = float(np.hypot(topology.cell_width_km, topology.cell_height_km))
    tolerance = 1e-9

    for y_value, x_value in np.argwhere(land):
        x, y = int(x_value), int(y_value)
        # Bounded polar cells are explicit outlets in an all-land world.
        if fallback_x[y, x] < 0 or fallback_y[y, x] < 0:
            continue
        current_height = float(filled_elevation_m[y, x])
        lower: list[tuple[float, int, int, int]] = []
        flat: list[tuple[int, int, int, int]] = []
        for offset_x, offset_y in _NEIGHBORS:
            neighbor = topology.neighbor_cell(x, y, offset_x, offset_y)
            if neighbor is None:
                continue
            nx, ny = neighbor
            neighbor_height = float(filled_elevation_m[ny, nx])
            distance_km = (
                diagonal_km
                if offset_x != 0 and offset_y != 0
                else topology.cell_width_km if offset_x != 0 else topology.cell_height_km
            )
            tie = _routing_hash(x, y, nx, ny)
            if ocean[ny, nx] or neighbor_height < current_height - tolerance:
                slope = (current_height - neighbor_height) / distance_km
                lower.append((slope, tie, nx, ny))
            elif (
                abs(neighbor_height - current_height) <= tolerance
                and flood_rank[ny, nx] >= 0
                and flood_rank[ny, nx] < flood_rank[y, x]
            ):
                flat.append((int(flood_rank[ny, nx]), tie, nx, ny))

        if lower:
            _, _, nx, ny = max(lower, key=lambda item: (item[0], item[1]))
            downstream_x[y, x], downstream_y[y, x] = nx, ny
        elif flat:
            _, _, nx, ny = min(flat, key=lambda item: (item[0], item[1]))
            downstream_x[y, x], downstream_y[y, x] = nx, ny

    return downstream_x, downstream_y


def _label_lakes(
    lake_depth_m: np.ndarray,
    minimum_depth_m: float,
    topology: CylindricalTopology,
) -> np.ndarray:
    """Label whole flooded depressions whose deepest cell is significant."""
    flooded = lake_depth_m > 1e-9
    labels = np.full(flooded.shape, -1, dtype=np.int32)
    visited = np.zeros(flooded.shape, dtype=bool)
    next_id = 0
    for y_value, x_value in np.argwhere(flooded):
        y, x = int(y_value), int(x_value)
        if visited[y, x]:
            continue
        visited[y, x] = True
        component: list[tuple[int, int]] = []
        queue = deque([(x, y)])
        while queue:
            cx, cy = queue.popleft()
            component.append((cx, cy))
            for dx, dy in _NEIGHBORS:
                neighbor = topology.neighbor_cell(cx, cy, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if flooded[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    queue.append((nx, ny))
        if max(float(lake_depth_m[cy, cx]) for cx, cy in component) >= minimum_depth_m:
            for cx, cy in component:
                labels[cy, cx] = next_id
            next_id += 1
    return labels


def _enclosed_below_sea_basins(
    topology: CylindricalTopology,
    elevation_m: np.ndarray,
    filled_elevation_m: np.ndarray,
    ocean: np.ndarray,
    lake_id: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    sea_level_m: float,
) -> tuple[np.ndarray, list[dict]]:
    """Identify enclosed low components and their modeled spill routes."""
    enclosed = (elevation_m < sea_level_m) & ~ocean
    labels = np.full(enclosed.shape, -1, dtype=np.int32)
    records = []
    _, width = enclosed.shape
    cell_area = topology.cell_width_km * topology.cell_height_km
    for y_value, x_value in np.argwhere(enclosed):
        x, y = int(x_value), int(y_value)
        if labels[y, x] >= 0:
            continue
        basin_id = len(records)
        labels[y, x] = basin_id
        queue = deque([(x, y)])
        cells = []
        exits = []
        while queue:
            cx, cy = queue.popleft()
            cells.append((cx, cy))
            dx, dy = int(downstream_x[cy, cx]), int(downstream_y[cy, cx])
            if dx >= 0 and dy >= 0 and not enclosed[dy, dx]:
                exits.append((float(filled_elevation_m[cy, cx]),
                              cy * width + cx, dy * width + dx, cx, cy, dx, dy))
            for offset_x, offset_y in _NEIGHBORS:
                neighbor = topology.neighbor_cell(cx, cy, offset_x, offset_y)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if enclosed[ny, nx] and labels[ny, nx] < 0:
                    labels[ny, nx] = basin_id
                    queue.append((nx, ny))
        outlet = min(exits) if exits else None
        associated_lakes = sorted({int(lake_id[cy, cx]) for cx, cy in cells
                                   if lake_id[cy, cx] >= 0})
        records.append({
            "id": basin_id, "cell_count": len(cells), "area_km2": len(cells) * cell_area,
            "minimum_ground_elevation_m": min(float(elevation_m[cy, cx]) for cx, cy in cells),
            "spill_elevation_m": min(float(filled_elevation_m[cy, cx]) for cx, cy in cells),
            "outlet_parent": [outlet[3], outlet[4]] if outlet else None,
            "downstream_parent": [outlet[5], outlet[6]] if outlet else None,
            "lake_ids": associated_lakes,
            "water_level_status": "provisional_spill_level_no_water_balance",
        })
    return labels, records


def _route_lakes(
    topology: CylindricalTopology,
    filled_elevation_m: np.ndarray,
    lake_depth_m: np.ndarray,
    lake_id: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
) -> list[Lake]:
    """Give each lake one outlet and route its internal cells toward it."""
    cell_area_km2 = topology.cell_width_km * topology.cell_height_km
    lakes: list[Lake] = []
    original_x = downstream_x.copy()
    original_y = downstream_y.copy()
    lake_count = int(np.max(lake_id)) + 1

    for current_id in range(lake_count):
        cells_yx = np.argwhere(lake_id == current_id)
        cells = [(int(x), int(y)) for y, x in cells_yx]
        exits: list[tuple[float, float, int, int, int, int]] = []
        for x, y in cells:
            dx, dy = int(original_x[y, x]), int(original_y[y, x])
            if dx >= 0 and dy >= 0 and lake_id[dy, dx] != current_id:
                exits.append((
                    float(filled_elevation_m[y, x]),
                    float(filled_elevation_m[dy, dx]),
                    dy * topology.grid_width + dx,
                    y * topology.grid_width + x,
                    dx,
                    dy,
                ))
        if not exits:
            raise ValueError(f"Lake {current_id} has no drainage outlet")
        _, _, _, outlet_flat, exit_x, exit_y = min(exits)
        outlet_x = outlet_flat % topology.grid_width
        outlet_y = outlet_flat // topology.grid_width

        visited = {(outlet_x, outlet_y)}
        queue = deque([(outlet_x, outlet_y)])
        downstream_x[outlet_y, outlet_x] = exit_x
        downstream_y[outlet_y, outlet_x] = exit_y
        while queue:
            parent_x, parent_y = queue.popleft()
            for dx, dy in _NEIGHBORS:
                neighbor = topology.neighbor_cell(parent_x, parent_y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if lake_id[ny, nx] == current_id and (nx, ny) not in visited:
                    visited.add((nx, ny))
                    downstream_x[ny, nx] = parent_x
                    downstream_y[ny, nx] = parent_y
                    queue.append((nx, ny))
        if len(visited) != len(cells):
            raise ValueError(f"Lake {current_id} is not internally connected")

        lakes.append(Lake(
            id=current_id,
            outlet_x=outlet_x,
            outlet_y=outlet_y,
            downstream_x=exit_x,
            downstream_y=exit_y,
            surface_elevation_m=float(filled_elevation_m[outlet_y, outlet_x]),
            max_depth_m=max(float(lake_depth_m[y, x]) for x, y in cells),
            area_km2=len(cells) * cell_area_km2,
        ))
    return lakes


def _source_order(
    land: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
) -> list[tuple[int, int]]:
    """Return an upstream-to-downstream topological ordering."""
    upstream_count = np.zeros(land.shape, dtype=np.int32)
    for y, x in np.argwhere(land):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            upstream_count[dy, dx] += 1

    queue: list[tuple[int, int]] = []
    for y, x in np.argwhere(land & (upstream_count == 0)):
        heapq.heappush(queue, (int(y), int(x)))
    result: list[tuple[int, int]] = []
    while queue:
        y, x = heapq.heappop(queue)
        result.append((x, y))
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            upstream_count[dy, dx] -= 1
            if upstream_count[dy, dx] == 0:
                heapq.heappush(queue, (dy, dx))
    if len(result) != int(np.count_nonzero(land)):
        raise ValueError("Hydrology routing contains a cycle")
    return result


def _stream_order(
    land: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    source_order: list[tuple[int, int]],
) -> np.ndarray:
    result = np.zeros(land.shape, dtype=np.int16)
    highest_upstream = np.zeros(land.shape, dtype=np.int16)
    highest_count = np.zeros(land.shape, dtype=np.int16)
    for x, y in source_order:
        highest = int(highest_upstream[y, x])
        result[y, x] = 1 if highest == 0 else highest + int(highest_count[y, x] >= 2)
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            value = int(result[y, x])
            if value > highest_upstream[dy, dx]:
                highest_upstream[dy, dx] = value
                highest_count[dy, dx] = 1
            elif value == highest_upstream[dy, dx]:
                highest_count[dy, dx] += 1
    return result


def _watersheds(
    land: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    source_order: list[tuple[int, int]],
) -> np.ndarray:
    h, w = land.shape
    outlet = np.full((h, w), -1, dtype=np.int64)
    for x, y in reversed(source_order):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx < 0 or dy < 0:
            outlet[y, x] = y * w + x
        elif land[dy, dx]:
            outlet[y, x] = outlet[dy, dx]
        else:
            outlet[y, x] = dy * w + dx

    unique_outlets = sorted(int(value) for value in np.unique(outlet[land]) if value >= 0)
    outlet_to_watershed = {value: index for index, value in enumerate(unique_outlets)}
    result = np.full((h, w), -1, dtype=np.int32)
    for y, x in np.argwhere(land):
        result[y, x] = outlet_to_watershed[int(outlet[y, x])]
    return result


def _accumulate_flow(
    topology: CylindricalTopology,
    land: np.ndarray,
    precipitation_mm: np.ndarray,
    runoff_coefficient: float,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    source_order: list[tuple[int, int]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    local_runoff_mm = np.where(land, precipitation_mm * runoff_coefficient, 0.0)
    accumulation = land.astype(np.int64)
    cell_area_km2 = topology.cell_width_km * topology.cell_height_km
    # One millimetre over one square kilometre is 1,000 cubic metres.
    discharge = local_runoff_mm * cell_area_km2 * 1000.0 / (DAYS_PER_YEAR * 24 * 60 * 60)

    for x, y in source_order:
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            accumulation[dy, dx] += accumulation[y, x]
            discharge[dy, dx] += discharge[y, x]
    return local_runoff_mm, accumulation, discharge


def _seasonal_flow(
    topology: CylindricalTopology,
    land: np.ndarray,
    seasonal_local_runoff_mm: np.ndarray,
    season_duration_days: tuple[float, float, float, float],
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    source_order: list[tuple[int, int]],
) -> np.ndarray:
    """Accumulate four climatological seasonal runoff volumes on one routing graph."""
    if seasonal_local_runoff_mm.shape != (4, *land.shape):
        raise ValueError("seasonal runoff must have shape (4, height, width)")
    cell_area_km2 = topology.cell_width_km * topology.cell_height_km
    local_volume_m3 = np.where(
        land[None, :, :], seasonal_local_runoff_mm, 0.0
    ) * cell_area_km2 * 1000.0
    accumulated_volume_m3 = local_volume_m3.copy()
    for x, y in source_order:
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            accumulated_volume_m3[:, dy, dx] += accumulated_volume_m3[:, y, x]
    seconds = np.asarray(season_duration_days, dtype=float)[:, None, None] * 24 * 60 * 60
    return accumulated_volume_m3 / seconds


def _filled_surface_gradient_m_per_km(
    topology: CylindricalTopology, filled_elevation_m: np.ndarray,
) -> np.ndarray:
    """Return the steepest adjacent drop on the depression-filled surface.

    Deliberately not the terrain slope owned by the elevation layer: filling
    flattens lake basins, and the steepest neighbour tracks the valley floor a
    floodplain would occupy rather than the cell's average relief.
    """
    result = np.zeros(filled_elevation_m.shape, dtype=float)
    h, w = result.shape
    for y in range(h):
        for x in range(w):
            center = topology.cell_center(x, y)
            for dx, dy in _NEIGHBORS:
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                distance = topology.distance(center, topology.cell_center(nx, ny))
                result[y, x] = max(
                    result[y, x], abs(float(filled_elevation_m[ny, nx] - filled_elevation_m[y, x])) / distance
                )
    return result


def channel_width_m(
    mean_discharge_m3_s: float | np.ndarray,
    reference_discharge_m3_s: float,
    reference_width_m: float,
    discharge_exponent: float,
    minimum_width_m: float,
    maximum_width_m: float,
) -> float | np.ndarray:
    """Bounded hydraulic-geometry width: width scales with a power of mean discharge."""
    width = reference_width_m * (
        np.maximum(mean_discharge_m3_s, 0.0) / reference_discharge_m3_s
    ) ** discharge_exponent
    return np.clip(width, minimum_width_m, maximum_width_m)


def major_channel_widths_m(
    config: HydrologyConfig,
    major_channel: np.ndarray,
    discharge: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
) -> np.ndarray:
    """Width of each major cell's reach to its downstream cell.

    A reach between two major cells uses their mean discharge; a reach ending
    in a lake, the ocean, or smaller channels uses the upstream discharge.
    """
    valid = (downstream_x >= 0) & (downstream_y >= 0)
    downstream_major = np.zeros(major_channel.shape, dtype=bool)
    downstream_discharge = np.zeros(discharge.shape, dtype=float)
    downstream_major[valid] = major_channel[downstream_y[valid], downstream_x[valid]]
    downstream_discharge[valid] = discharge[downstream_y[valid], downstream_x[valid]]
    mean = np.where(downstream_major, (discharge + downstream_discharge) / 2.0, discharge)
    width = channel_width_m(
        mean, config.major_reference_discharge_m3_s, config.major_reference_width_m,
        config.major_width_discharge_exponent, config.major_minimum_width_m, config.major_maximum_width_m,
    )
    return np.where(major_channel, width, 0.0)


# Why a cell has no secondary-channel reach: one bit per failed rule, all rules
# evaluated, so explanations can list every reason.  Zero means a reach exists.
SECONDARY_CHANNEL_EXCLUSION_NAMES = (
    "not_dry_land", "no_downstream_cell", "major_channel_edge",
    "small_drainage_area", "low_discharge", "low_perenniality",
)
_EXCLUDED = {name: 1 << index for index, name in enumerate(SECONDARY_CHANNEL_EXCLUSION_NAMES)}


def secondary_channel_exclusions(
    config: HydrologyConfig,
    topology: CylindricalTopology,
    land: np.ndarray,
    lake_id: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    accumulation: np.ndarray,
    discharge: np.ndarray,
    perenniality: np.ndarray,
    major_cells: np.ndarray,
) -> np.ndarray:
    """Bit flags of the secondary-channel rules each cell fails (``SECONDARY_CHANNEL_EXCLUSION_NAMES``).

    A directed connection is secondary when it starts on dry land, has a
    downstream cell, is not a physical major-channel edge (a major cell draining
    to a major cell, a lake, or the ocean), and meets the drainage-area,
    discharge, and perenniality minima.
    """
    h, w = land.shape
    cfg = config
    cell_area = topology.cell_width_km * topology.cell_height_km
    dry_land = land & (lake_id < 0)
    valid = (downstream_x >= 0) & (downstream_x < w) & (downstream_y >= 0) & (downstream_y < h)
    dx, dy = np.where(valid, downstream_x, 0), np.where(valid, downstream_y, 0)
    downstream_water = ~land[dy, dx] | (lake_id[dy, dx] >= 0)
    major_edge = valid & major_cells & (major_cells[dy, dx] | downstream_water)
    flags = np.zeros((h, w), dtype=np.int16)
    for name, failed in (
        ("not_dry_land", ~dry_land),
        ("no_downstream_cell", ~valid),
        ("major_channel_edge", major_edge),
        ("small_drainage_area", accumulation * cell_area < cfg.secondary_min_drainage_area_km2),
        ("low_discharge", discharge < cfg.secondary_min_discharge_m3_s),
        ("low_perenniality", perenniality < cfg.secondary_min_perenniality),
    ):
        flags[failed] |= _EXCLUDED[name]
    return flags


def _secondary_reaches(
    config: HydrologyConfig,
    topology: CylindricalTopology,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    discharge: np.ndarray,
    seasonal_discharge: np.ndarray,
    perenniality: np.ndarray,
    watershed_id: np.ndarray,
    exclusions: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[SecondaryRiverReach]]:
    """One reach per cell that passes every secondary-channel rule."""
    h, w = exclusions.shape
    cfg = config
    ids = np.full((h, w), -1, dtype=np.int32)
    lengths = np.zeros((h, w), dtype=float)
    widths = np.zeros((h, w), dtype=float)
    areas = np.zeros((h, w), dtype=float)
    reaches: list[SecondaryRiverReach] = []
    for y_value, x_value in np.argwhere(exclusions == 0):
        x, y = int(x_value), int(y_value)
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        length = topology.distance(topology.cell_center(x, y), topology.cell_center(dx, dy))
        if length <= 0:
            continue
        mean_discharge = float(discharge[y, x])
        width_m = float(channel_width_m(
            mean_discharge, cfg.secondary_reference_discharge_m3_s, cfg.secondary_reference_width_m,
            cfg.secondary_width_discharge_exponent, cfg.secondary_minimum_width_m, cfg.secondary_maximum_width_m,
        ))
        area = length * width_m / 1000.0
        resource_id = f"secondary_river:{x}:{y}:{dx}:{dy}"
        reach = SecondaryRiverReach(
            resource_id, x, y, dx, dy, int(watershed_id[y, x]), length,
            mean_discharge, float(np.max(seasonal_discharge[:, y, x])), width_m,
            area, float(perenniality[y, x]),
        )
        ids[y, x] = len(reaches)
        lengths[y, x], widths[y, x], areas[y, x] = length, width_m, area
        reaches.append(reach)
    return ids, lengths, widths, areas, reaches


def _floodplains(
    config: HydrologyConfig,
    topology: CylindricalTopology,
    land: np.ndarray,
    lake_id: np.ndarray,
    accumulation: np.ndarray,
    discharge: np.ndarray,
    seasonal_discharge: np.ndarray,
    river_cells: np.ndarray,
    filled_gradient_m_per_km: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    cfg = config
    cell_area = topology.cell_width_km * topology.cell_height_km
    drainage_area = accumulation.astype(float) * cell_area
    eligible = (
        land & (lake_id < 0) & river_cells
        & (discharge >= cfg.floodplain_min_discharge_m3_s)
        & (drainage_area >= cfg.floodplain_min_drainage_area_km2)
    )
    # Fixed physical half-saturation: response is 0.5 at the reference basin area.
    size_response = drainage_area / (drainage_area + cfg.floodplain_reference_drainage_area_km2)
    flatness = np.exp(-filled_gradient_m_per_km / cfg.floodplain_slope_response_scale_m_per_km)
    geomorphic = np.where(
        eligible, cfg.floodplain_maximum_fraction * size_response * flatness, 0.0
    )
    ratios = seasonal_discharge / np.maximum(discharge[None, :, :], 1e-12)
    overbank = np.clip(
        (ratios - cfg.floodplain_overbank_ratio_start) / cfg.floodplain_overbank_ratio_range,
        0.0, 1.0,
    )
    duration = np.where(eligible, np.mean(overbank, axis=0), 0.0)
    inundated = geomorphic * np.max(overbank, axis=0)
    area_time = cell_area * geomorphic * duration
    return geomorphic, inundated, duration, area_time


def _estuaries(
    config: HydrologyConfig,
    topology: CylindricalTopology,
    land: np.ndarray,
    elevation_m: np.ndarray,
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    accumulation: np.ndarray,
    discharge: np.ndarray,
    seasonal_discharge: np.ndarray,
    watershed_id: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[Estuary]]:
    cfg = config
    h, w = land.shape
    cell_area = topology.cell_width_km * topology.cell_height_km
    candidates: list[dict[str, float | int | str]] = []
    by_ocean: dict[tuple[int, int], list[int]] = {}
    for y_value, x_value in np.argwhere(land):
        x, y = int(x_value), int(y_value)
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if not (0 <= dx < w and 0 <= dy < h) or land[dy, dx]:
            continue
        drainage_area = float(accumulation[y, x] * cell_area)
        mean_q = float(discharge[y, x])
        if drainage_area < cfg.estuary_min_drainage_area_km2 or mean_q < cfg.estuary_min_discharge_m3_s:
            continue
        local_land_elevations = [float(elevation_m[y, x])]
        for nx_offset, ny_offset in _NEIGHBORS:
            neighbor = topology.neighbor_cell(x, y, nx_offset, ny_offset)
            if neighbor is not None and land[neighbor[1], neighbor[0]]:
                local_land_elevations.append(float(elevation_m[neighbor[1], neighbor[0]]))
        relief = max(local_land_elevations) - min(local_land_elevations)
        lowland = 0.5 + 0.5 * np.exp(-relief / cfg.estuary_coastal_relief_scale_m)
        base_area = cfg.estuary_reference_area_km2 * (
            mean_q / cfg.estuary_reference_discharge_m3_s
        ) ** cfg.estuary_area_exponent
        effective = float(np.clip(base_area * lowland, cfg.estuary_minimum_area_km2, cfg.estuary_maximum_area_km2))
        freshwater = float(np.clip(mean_q / max(effective * 5.0, 1e-12), 0.0, 1.0))
        sediment = float(np.clip(np.log1p(drainage_area) / np.log1p(100_000.0), 0.0, 1.0))
        candidate = {
            "id": f"estuary:{x}:{y}:{dx}:{dy}", "x": x, "y": y, "dx": dx, "dy": dy,
            "watershed": int(watershed_id[y, x]), "mean": mean_q,
            "high": float(np.max(seasonal_discharge[:, y, x])), "effective": effective,
            "freshwater": freshwater, "sediment": sediment, "lowland": float(lowland),
        }
        candidates.append(candidate)
        by_ocean.setdefault((dx, dy), []).append(len(candidates) - 1)
    allocations = np.zeros(len(candidates), dtype=float)
    for indexes in by_ocean.values():
        total_effective = sum(float(candidates[i]["effective"]) for i in indexes)
        scale = min(1.0, cell_area / max(total_effective, 1e-12))
        for i in indexes:
            allocations[i] = float(candidates[i]["effective"]) * scale
    ids = np.full((h, w), -1, dtype=np.int32)
    areas = np.zeros((h, w), dtype=float)
    entities: list[Estuary] = []
    for i, item in enumerate(candidates):
        entity = Estuary(
            str(item["id"]), int(item["x"]), int(item["y"]), int(item["dx"]), int(item["dy"]),
            int(item["watershed"]), float(item["mean"]), float(item["high"]),
            float(item["effective"]), float(allocations[i]), float(item["freshwater"]),
            float(item["sediment"]), float(item["lowland"]),
        )
        ids[entity.mouth_y, entity.mouth_x] = i
        areas[entity.mouth_y, entity.mouth_x] += entity.allocated_area_km2
        entities.append(entity)
    return ids, areas, entities


def _river_graph(
    topology: CylindricalTopology,
    land: np.ndarray,
    discharge_m3_s: np.ndarray,
    flow_accumulation_cells: np.ndarray,
    stream_order: np.ndarray,
    watershed_id: np.ndarray,
    lake_id: np.ndarray,
    lakes: list[Lake],
    downstream_x: np.ndarray,
    downstream_y: np.ndarray,
    threshold_m3_s: float,
    minimum_drainage_area_km2: float,
    minimum_stream_order: int,
) -> tuple[np.ndarray, list[RiverNode], list[RiverSegment]]:
    h, w = land.shape
    drainage_area_km2 = (
        flow_accumulation_cells * topology.cell_width_km * topology.cell_height_km
    )
    river = (
        land
        & (lake_id < 0)
        & (discharge_m3_s >= threshold_m3_s)
        & (drainage_area_km2 >= minimum_drainage_area_km2)
        & (stream_order >= minimum_stream_order)
    )
    lake_outflow = {
        (lake.downstream_x, lake.downstream_y): lake.id
        for lake in lakes
        if lake.downstream_x >= 0 and lake.downstream_y >= 0
    }
    lake_inflow: dict[tuple[int, int], int] = {}
    for y, x in np.argwhere(river):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and lake_id[dy, dx] >= 0:
            lake_inflow[(int(x), int(y))] = int(lake_id[dy, dx])
    upstream_count = np.zeros((h, w), dtype=np.int32)
    for y, x in np.argwhere(river):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and river[dy, dx]:
            upstream_count[dy, dx] += 1

    node_cells: set[tuple[int, int]] = set()
    for y_value, x_value in np.argwhere(river):
        y, x = int(y_value), int(x_value)
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        downstream_is_river = dx >= 0 and dy >= 0 and river[dy, dx]
        if (
            upstream_count[y, x] != 1
            or not downstream_is_river
            or (x, y) in lake_outflow
            or (x, y) in lake_inflow
        ):
            node_cells.add((x, y))

    sorted_nodes = sorted(node_cells, key=lambda cell: cell[1] * w + cell[0])
    node_id_by_cell = {cell: index for index, cell in enumerate(sorted_nodes)}
    nodes: list[RiverNode] = []
    for node_id, (x, y) in enumerate(sorted_nodes):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        interface_lake_id: int | None = None
        if (x, y) in lake_inflow:
            kind = "lake_inlet"
            interface_lake_id = lake_inflow[(x, y)]
        elif (x, y) in lake_outflow:
            kind = "lake_outlet"
            interface_lake_id = lake_outflow[(x, y)]
        elif dx < 0 or dy < 0 or not river[dy, dx]:
            kind = "mouth"
        elif upstream_count[y, x] == 0:
            kind = "source"
        else:
            kind = "confluence"
        nodes.append(RiverNode(
            node_id, x, y, kind, float(discharge_m3_s[y, x]), interface_lake_id
        ))

    segment_specs: list[tuple[int, int, tuple[tuple[int, int], ...]]] = []
    for start in sorted_nodes:
        x, y = start
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx < 0 or dy < 0 or not river[dy, dx]:
            continue
        path = [start]
        current = (dx, dy)
        while current not in node_id_by_cell:
            path.append(current)
            cx, cy = current
            nx, ny = int(downstream_x[cy, cx]), int(downstream_y[cy, cx])
            if nx < 0 or ny < 0 or not river[ny, nx]:
                break
            current = (nx, ny)
        if current in node_id_by_cell:
            path.append(current)
            segment_specs.append(
                (node_id_by_cell[start], node_id_by_cell[current], tuple(path))
            )

    river_segment_id = np.full((h, w), -1, dtype=np.int32)
    segments: list[RiverSegment] = []
    for segment_id, (upstream_node, downstream_node, path) in enumerate(segment_specs):
        length_km = 0.0
        for (ax, ay), (bx, by) in zip(path, path[1:]):
            wx_a, wy_a = topology.cell_center(ax, ay)
            wx_b, wy_b = topology.cell_center(bx, by)
            length_km += topology.distance((wx_a, wy_a), (wx_b, wy_b))
        values = np.array([discharge_m3_s[y, x] for x, y in path], dtype=float)
        start_x, start_y = path[0]
        segment = RiverSegment(
            id=segment_id,
            upstream_node_id=upstream_node,
            downstream_node_id=downstream_node,
            watershed_id=int(watershed_id[start_y, start_x]),
            length_km=length_km,
            mean_discharge_m3_s=float(np.mean(values)),
            max_discharge_m3_s=float(np.max(values)),
            cells=path,
        )
        segments.append(segment)
        for x, y in path:
            river_segment_id[y, x] = segment_id
    return river_segment_id, nodes, segments


# Mean Gregorian year used to turn annual runoff volumes into discharge.
DAYS_PER_YEAR = 365.2425

RULE_PARAMETERS = (
    RuleParameter(
        "hydrology.days_per_year", "backend.hydrology.DAYS_PER_YEAR", "days",
        "Annual runoff volume is divided by this many days, in seconds, to give mean discharge.",
    ),
)

CONTRACT = StageContract(
    "hydrology",
    produces=("hydrology",),
    reads=(
        "climate.annual_precipitation_mm", "climate.seasonal_precipitation_mm",
        "climate.annual_temperature_c", "climate.seasonal_temperature_amplitude_c",
        "climate.latitude_deg",
        "elevation.elevation_m",
    ),
    source="backend.hydrology.generate_hydrology",
)


def generate_hydrology(
    config: HydrologyConfig,
    topology: CylindricalTopology,
    elevation_m: np.ndarray,
    annual_precipitation_mm: np.ndarray,
    seasonal_precipitation_mm: np.ndarray | None = None,
    *,
    sea_level_m: float,
    annual_temperature_c: np.ndarray | None = None,
    seasonal_temperature_amplitude_c: np.ndarray | None = None,
    latitude_deg: np.ndarray | None = None,
) -> HydrologyLayer:
    hydrology = config
    filled, flood_parent_x, flood_parent_y, _, ocean, flood_rank = _priority_flood(
        topology, elevation_m, sea_level_m
    )
    downstream_x, downstream_y = _flow_directions(
        topology, filled, ocean, flood_rank, flood_parent_x, flood_parent_y
    )
    land = ~ocean
    lake_depth = np.where(land, np.maximum(filled - elevation_m, 0.0), 0.0)
    lake_id = _label_lakes(
        lake_depth, hydrology.lake_min_depth_m, topology
    )
    lakes = _route_lakes(
        topology, filled, lake_depth, lake_id, downstream_x, downstream_y
    )
    enclosed_basin_id, enclosed_basins = _enclosed_below_sea_basins(
        topology, elevation_m, filled, ocean, lake_id,
        downstream_x, downstream_y, sea_level_m,
    )
    source_order = _source_order(land, downstream_x, downstream_y)
    stream_order = _stream_order(land, downstream_x, downstream_y, source_order)
    watershed_id = _watersheds(land, downstream_x, downstream_y, source_order)
    local_runoff, accumulation, discharge = _accumulate_flow(
        topology,
        land,
        annual_precipitation_mm,
        hydrology.runoff_coefficient,
        downstream_x,
        downstream_y,
        source_order,
    )
    if seasonal_precipitation_mm is None:
        seasonal_precipitation_mm = np.broadcast_to(
            annual_precipitation_mm[None, :, :] / 4.0,
            (4, *annual_precipitation_mm.shape),
        )
    from .seasonal_water import build_seasonal_water_budget

    temperature = (annual_temperature_c if annual_temperature_c is not None
                   else np.full(elevation_m.shape, 20.0))
    amplitude = (seasonal_temperature_amplitude_c
                 if seasonal_temperature_amplitude_c is not None
                 else np.zeros(elevation_m.shape))
    latitude = latitude_deg if latitude_deg is not None else np.zeros(elevation_m.shape)
    seasonal_budget = build_seasonal_water_budget(
        seasonal_precipitation_mm, temperature, amplitude, latitude, land,
        hydrology.runoff_coefficient, hydrology.season_duration_days,
    )
    seasonal_discharge = _seasonal_flow(
        topology, land, seasonal_budget.runoff_mm,
        hydrology.season_duration_days, downstream_x, downstream_y, source_order,
    )
    high_flow_ratio = np.where(
        land, np.max(seasonal_discharge, axis=0) / np.maximum(discharge, 1e-12), 0.0
    )
    low_flow_ratio = np.where(
        land, np.min(seasonal_discharge, axis=0) / np.maximum(discharge, 1e-12), 0.0
    )
    perenniality = np.where(
        land, np.clip(low_flow_ratio / hydrology.perennial_reference_ratio, 0.0, 1.0), 0.0
    )
    segment_id, nodes, segments = _river_graph(
        topology,
        land,
        discharge,
        accumulation,
        stream_order,
        watershed_id,
        lake_id,
        lakes,
        downstream_x,
        downstream_y,
        hydrology.river_min_discharge_m3_s,
        hydrology.river_min_drainage_area_km2,
        hydrology.river_min_stream_order,
    )
    cell_area_km2 = topology.cell_width_km * topology.cell_height_km
    # This is the physical major/secondary boundary. river_segment_id remains a
    # separately configurable named/display graph.
    major_cells = (
        land & (lake_id < 0)
        & (discharge >= hydrology.major_channel_min_discharge_m3_s)
        & (accumulation * cell_area_km2 >= hydrology.major_channel_min_drainage_area_km2)
        & (stream_order >= hydrology.major_channel_min_stream_order)
    )
    exclusions = secondary_channel_exclusions(
        config, topology, land, lake_id, downstream_x, downstream_y, accumulation,
        discharge, perenniality, major_cells,
    )
    secondary_id, secondary_length, secondary_width, secondary_area, secondary_reaches = _secondary_reaches(
        config, topology, downstream_x, downstream_y, discharge, seasonal_discharge, perenniality,
        watershed_id, exclusions,
    )
    filled_gradient = _filled_surface_gradient_m_per_km(topology, filled)
    geomorphic, inundated, duration, floodplain_area_time = _floodplains(
        config, topology, land, lake_id, accumulation, discharge, seasonal_discharge,
        major_cells | (secondary_id >= 0), filled_gradient,
    )
    estuary_id, estuary_area, estuaries = _estuaries(
        config, topology, land, elevation_m, downstream_x, downstream_y, accumulation,
        discharge, seasonal_discharge, watershed_id,
    )
    surface_class = np.full(elevation_m.shape, SURFACE_LAND, dtype=np.int8)
    surface_class[ocean] = SURFACE_OCEAN
    surface_class[land & (lake_id >= 0)] = SURFACE_LAKE
    return HydrologyLayer(
        filled_elevation_m=filled,
        lake_depth_m=lake_depth,
        lake_id=lake_id,
        enclosed_basin_id=enclosed_basin_id,
        enclosed_basins=enclosed_basins,
        downstream_x=downstream_x,
        downstream_y=downstream_y,
        flow_accumulation_cells=accumulation,
        stream_order=stream_order,
        local_runoff_mm=local_runoff,
        discharge_m3_s=discharge,
        seasonal_discharge_m3_s=seasonal_discharge,
        seasonal_local_runoff_mm=seasonal_budget.runoff_mm,
        seasonal_temperature_c=seasonal_budget.temperature_c,
        seasonal_rain_mm=seasonal_budget.rain_mm,
        seasonal_snow_mm=seasonal_budget.snow_mm,
        seasonal_snowmelt_mm=seasonal_budget.snowmelt_mm,
        seasonal_evapotranspiration_mm=seasonal_budget.evapotranspiration_mm,
        seasonal_snow_storage_end_mm=seasonal_budget.snow_storage_end_mm,
        seasonal_groundwater_storage_end_mm=seasonal_budget.groundwater_storage_end_mm,
        seasonal_proxy_melt_mm=seasonal_budget.proxy_melt_mm,
        seasonal_budget_maximum_error_mm=seasonal_budget.maximum_balance_error_mm,
        high_flow_ratio=high_flow_ratio,
        low_flow_ratio=low_flow_ratio,
        perenniality_index=perenniality,
        watershed_id=watershed_id,
        river_segment_id=segment_id,
        secondary_river_reach_id=secondary_id,
        secondary_channel_length_km=secondary_length,
        secondary_channel_width_m=secondary_width,
        secondary_channel_area_km2=secondary_area,
        secondary_channel_exclusion_flags=exclusions,
        secondary_channel_exclusion_names=SECONDARY_CHANNEL_EXCLUSION_NAMES,
        geomorphic_floodplain_fraction=geomorphic,
        seasonally_inundated_fraction=inundated,
        inundation_duration_fraction=duration,
        floodplain_aquatic_area_equivalent_km2=floodplain_area_time,
        estuary_id=estuary_id,
        estuary_area_km2=estuary_area,
        surface_class_code=surface_class,
        surface_class_names=SURFACE_CLASS_NAMES,
        major_channel=major_cells,
        major_channel_width_m=major_channel_widths_m(
            hydrology, major_cells, discharge, downstream_x, downstream_y,
        ),
        lakes=lakes,
        river_nodes=nodes,
        river_segments=segments,
        secondary_river_reaches=secondary_reaches,
        estuaries=estuaries,
    )


build_hydrology = timed_generation("hydrology_generation_seconds")(generate_hydrology)
