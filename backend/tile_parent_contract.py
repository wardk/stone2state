"""Parent facts for tile-local refinement (phase 0 of the tile-local plan).

The 25 km world routes water over a depression-filled surface that contains
flats. A 1 km tile that is generated from its own edges needs a parent water
level that *strictly* drops along every drainage link outside lakes, so that
every portal level can sit between its two parents. This module derives that
level, a provisional relief envelope, and a tile kind from the existing
parent fields, and audits the parent graph for the cases the tile scheme must
handle. It changes no generated world value.

See ``docs/tile_local_refinement_plan.md``.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from .surface_classes import SURFACE_OCEAN

CONTRACT_VERSION = "tile-parent-1"

# Provisional: 2 cm of fall per kilometre is the gentle end of large lowland
# rivers. It gives 0.5 m per orthogonal 25 km link.
DEFAULT_MIN_GRADIENT_M_PER_KM = 0.02
# Provisional floor so that a perfectly flat parent still has some terrain
# above its water.
MIN_RELIEF_M = 5.0

TILE_KIND_NAMES = ("ocean", "lake", "coast", "headwater", "river", "terminal")
(TILE_OCEAN, TILE_LAKE, TILE_COAST, TILE_HEADWATER, TILE_RIVER,
 TILE_TERMINAL) = range(len(TILE_KIND_NAMES))

_OCEAN_NODE = -1
_NO_RECEIVER = -2
SECONDS_PER_DAY = 24 * 60 * 60


@dataclass(frozen=True)
class TileParentContract:
    version: str
    min_gradient_m_per_km: float
    sea_level_m: float
    # Per parent cell, shape (grid_height, grid_width).
    water_level_m: np.ndarray
    base_level_m: np.ndarray
    raised_m: np.ndarray
    relief_m: np.ndarray
    tile_kind: np.ndarray
    # Graph bookkeeping used by the audit.
    unreached_cells: int
    lakes_without_single_exit: tuple[int, ...]


def _sea_level(parent) -> float:
    config = parent.config
    return float(config["landscape_foundation"]["elevation"]["sea_level_m"]
                 if isinstance(config, dict)
                 else config.landscape_foundation.elevation.sea_level_m)


def _season_days(parent) -> np.ndarray:
    config = parent.config
    hydrology = config["hydrology"] if isinstance(config, dict) else config.hydrology
    days = (hydrology["season_duration_days"] if isinstance(hydrology, dict)
            else hydrology.season_duration_days)
    return np.asarray(days, dtype=float)


def _ocean_mask(parent) -> np.ndarray:
    hydrology = parent.hydrology
    surface = getattr(hydrology, "surface_class_code", None)
    if surface is not None:
        return np.asarray(surface) == SURFACE_OCEAN
    return np.asarray(parent.elevation.elevation_m) < _sea_level(parent)


def _graph(parent):
    """Return the cell graph with each lake contracted to one node."""
    hydrology = parent.hydrology
    topology = parent.topology
    height, width = topology.grid_height, topology.grid_width
    cells = height * width
    ocean = _ocean_mask(parent).ravel()
    lake_id = np.asarray(hydrology.lake_id, dtype=np.int64).ravel()
    down_x = np.asarray(hydrology.downstream_x, dtype=np.int64).ravel()
    down_y = np.asarray(hydrology.downstream_y, dtype=np.int64).ravel()
    has_receiver = (down_x >= 0) & (down_y >= 0) & ~ocean
    receiver_cell = np.where(has_receiver, down_y * width + down_x, -1)

    index = np.arange(cells)
    node = np.where(lake_id >= 0, cells + lake_id, index)
    node = np.where(ocean, _OCEAN_NODE, node)

    source_x, source_y = index % width, index // width
    step_x = (down_x - source_x + width // 2) % width - width // 2
    step_y = down_y - source_y
    diagonal = has_receiver & (step_x != 0) & (step_y != 0)
    length_km = np.where(
        diagonal, float(np.hypot(topology.cell_width_km, topology.cell_height_km)),
        np.where(step_x != 0, topology.cell_width_km, topology.cell_height_km))

    receiver_node = np.full(cells, _NO_RECEIVER, dtype=np.int64)
    receiver_node[has_receiver] = node[receiver_cell[has_receiver]]
    # A link is a graph edge unless both ends are the same lake.
    link = has_receiver & (receiver_node != node)
    return {
        "cells": cells, "width": width, "height": height, "ocean": ocean,
        "lake_id": lake_id, "node": node, "receiver_cell": receiver_cell,
        "receiver_node": receiver_node, "has_receiver": has_receiver,
        "link": link, "diagonal": diagonal, "length_km": length_km,
        "step_x": step_x, "step_y": step_y,
    }


def _relief(parent, water_level: np.ndarray, ocean: np.ndarray) -> np.ndarray:
    elevation = np.asarray(parent.elevation.elevation_m, dtype=float)
    padded = np.pad(elevation, ((1, 1), (0, 0)), mode="edge")
    highest_neighbor = np.full(elevation.shape, -np.inf)
    for dy in (-1, 0, 1):
        rows = padded[1 + dy:1 + dy + elevation.shape[0]]
        for dx in (-1, 0, 1):
            if dx or dy:
                highest_neighbor = np.maximum(highest_neighbor, np.roll(rows, -dx, axis=1))
    relief = np.maximum.reduce([
        np.full(elevation.shape, MIN_RELIEF_M),
        elevation - water_level,
        0.5 * (highest_neighbor - water_level),
    ])
    return np.where(ocean, 0.0, relief)


def build_tile_parent_contract(
    parent, min_gradient_m_per_km: float = DEFAULT_MIN_GRADIENT_M_PER_KM,
) -> TileParentContract:
    """Derive strictly dropping water levels, relief, and tile kinds."""
    if min_gradient_m_per_km <= 0:
        raise ValueError("min_gradient_m_per_km must be positive")
    graph = _graph(parent)
    cells, width, height = graph["cells"], graph["width"], graph["height"]
    sea = _sea_level(parent)
    hydrology = parent.hydrology
    filled_source = getattr(hydrology, "filled_elevation_m", None)
    filled = np.asarray(filled_source if filled_source is not None
                        else parent.elevation.elevation_m, dtype=float).ravel()
    lake_id, node, ocean = graph["lake_id"], graph["node"], graph["ocean"]
    lake_count = int(lake_id.max()) + 1 if lake_id.size and lake_id.max() >= 0 else 0
    nodes = cells + lake_count

    base = np.empty(nodes)
    base[:cells] = filled
    receiver = np.full(nodes, _NO_RECEIVER, dtype=np.int64)
    drop = np.zeros(nodes)
    plain = graph["has_receiver"] & (lake_id < 0)
    receiver[:cells][plain] = graph["receiver_node"][plain]
    drop[:cells] = graph["length_km"] * min_gradient_m_per_km

    bad_lakes = []
    lake_exit = graph["link"] & (lake_id >= 0)
    for current in range(lake_count):
        members = np.flatnonzero(lake_id == current)
        exits = members[lake_exit[members]]
        base[cells + current] = float(filled[members].max()) if members.size else sea
        if exits.size != 1:
            bad_lakes.append(current)
        if exits.size:
            outlet = int(exits[np.argmin(filled[graph["receiver_cell"][exits]])])
            receiver[cells + current] = graph["receiver_node"][outlet]
            drop[cells + current] = graph["length_km"][outlet] * min_gradient_m_per_km

    active = np.ones(nodes, dtype=bool)
    active[:cells] = ~ocean & (lake_id < 0)
    children: dict[int, list[int]] = {}
    roots = []
    for current in np.flatnonzero(active):
        target = int(receiver[current])
        if target < 0:
            roots.append(int(current))
        else:
            children.setdefault(target, []).append(int(current))

    level = base.copy()
    reached = np.zeros(nodes, dtype=bool)
    queue = deque()
    for current in roots:
        if receiver[current] == _OCEAN_NODE:
            level[current] = max(base[current], sea + drop[current])
        reached[current] = True
        queue.append(current)
    while queue:
        current = queue.popleft()
        for child in children.get(current, ()):
            level[child] = max(base[child], level[current] + drop[child])
            reached[child] = True
            queue.append(child)

    cell_node = np.where(ocean, 0, node)
    water = np.where(ocean, sea, level[cell_node]).reshape(height, width)
    base_cells = np.where(ocean, sea, base[cell_node]).reshape(height, width)
    ocean_2d = ocean.reshape(height, width)

    inflow = np.zeros(cells, dtype=np.int64)
    sources = np.flatnonzero(graph["has_receiver"])
    np.add.at(inflow, graph["receiver_cell"][sources], 1)
    orthogonal_ocean = np.zeros((height, width), dtype=bool)
    orthogonal_ocean |= np.roll(ocean_2d, 1, axis=1) | np.roll(ocean_2d, -1, axis=1)
    orthogonal_ocean[1:] |= ocean_2d[:-1]
    orthogonal_ocean[:-1] |= ocean_2d[1:]
    kind = np.where(inflow > 0, TILE_RIVER, TILE_HEADWATER).astype(np.int8)
    kind[~graph["has_receiver"]] = TILE_TERMINAL
    kind = kind.reshape(height, width)
    kind[orthogonal_ocean] = TILE_COAST
    kind[lake_id.reshape(height, width) >= 0] = TILE_LAKE
    kind[ocean_2d] = TILE_OCEAN

    return TileParentContract(
        version=CONTRACT_VERSION, min_gradient_m_per_km=float(min_gradient_m_per_km),
        sea_level_m=sea, water_level_m=water, base_level_m=base_cells,
        raised_m=water - base_cells, relief_m=_relief(parent, water, ocean_2d),
        tile_kind=kind, unreached_cells=int(np.count_nonzero(active & ~reached)),
        lakes_without_single_exit=tuple(bad_lakes),
    )


def _raising_summary(contract: TileParentContract) -> dict:
    land = contract.tile_kind != TILE_OCEAN
    raised = contract.raised_m[land]
    moved = raised[raised > 1e-9]
    result = {
        "min_gradient_m_per_km": contract.min_gradient_m_per_km,
        "land_cells": int(land.sum()), "raised_cells": int(moved.size),
        "raised_lake_cells": int((contract.raised_m[contract.tile_kind == TILE_LAKE] > 1e-9).sum()),
        "raised_over_1m_cells": int((moved > 1.0).sum()),
        "raised_over_10m_cells": int((moved > 10.0).sum()),
        "total_raise_cell_m": float(moved.sum()),
    }
    for name, quantile in (("median", 0.5), ("p90", 0.9), ("p99", 0.99), ("max", 1.0)):
        result[f"{name}_raise_m"] = float(np.quantile(moved, quantile)) if moved.size else 0.0
    return result


def _budget_audit(parent, graph) -> dict:
    hydrology = parent.hydrology
    runoff = getattr(hydrology, "seasonal_local_runoff_mm", None)
    discharge = getattr(hydrology, "seasonal_discharge_m3_s", None)
    if runoff is None or discharge is None:
        return {"status": "missing_parent_seasonal_budget"}
    cells = graph["cells"]
    land = ~graph["ocean"]
    area_km2 = parent.topology.cell_width_km * parent.topology.cell_height_km
    seconds = _season_days(parent) * SECONDS_PER_DAY
    local = np.asarray(runoff, dtype=float).reshape(4, cells) * area_km2 * 1000.0
    local[:, ~land] = 0.0
    outflow = np.asarray(discharge, dtype=float).reshape(4, cells) * seconds[:, None]
    sources = np.flatnonzero(graph["has_receiver"])
    inflow = np.zeros((4, cells))
    for season in range(4):
        np.add.at(inflow[season], graph["receiver_cell"][sources], outflow[season, sources])
    residual = np.abs(outflow - local - inflow)[:, land]
    scale = np.maximum(outflow[:, land], 1.0)
    relative = residual / scale
    return {
        "status": "checked", "land_cells": int(land.sum()),
        "max_absolute_residual_m3": float(residual.max()) if residual.size else 0.0,
        "max_relative_residual": float(relative.max()) if relative.size else 0.0,
        "cell_seasons_over_1e-6_relative": int((relative > 1e-6).sum()),
    }


def _diagonal_audit(graph) -> dict:
    width, height = graph["width"], graph["height"]
    ocean, lake_id = graph["ocean"], graph["lake_id"]
    sources = np.flatnonzero(graph["diagonal"])
    x, y = sources % width, sources // width
    step_x, step_y = graph["step_x"][sources], graph["step_y"][sources]
    side_a = y * width + (x + step_x) % width
    side_b = (y + step_y) * width + x
    is_link = graph["link"][sources]
    to_ocean = ocean[graph["receiver_cell"][sources]]
    intra_lake = ~is_link

    # A corner is shared by one main and one anti diagonal.
    corner = (y + (step_y > 0)) * width + (x + (step_x > 0)) % width
    main = (step_x * step_y) > 0
    seen = {}
    for position in range(sources.size):
        entry = seen.setdefault(int(corner[position]), [False, False, False])
        entry[0 if main[position] else 1] = True
        entry[2] = entry[2] or bool(intra_lake[position])
    crossings = [entry for entry in seen.values() if entry[0] and entry[1]]

    orthogonal_ocean = ocean[side_a] | ocean[side_b]
    same_lake_sides = (lake_id[side_a] >= 0) & (lake_id[side_a] == lake_id[side_b])
    all_links = int(graph["link"].sum())
    diagonal_links = int(is_link.sum())
    return {
        "links": all_links, "diagonal_links": diagonal_links,
        "diagonal_share": diagonal_links / all_links if all_links else 0.0,
        "diagonal_links_into_ocean": int((is_link & to_ocean).sum()),
        "diagonal_into_ocean_without_orthogonal_ocean": int(
            (is_link & to_ocean & ~orthogonal_ocean).sum()),
        "diagonal_land_links_between_two_ocean_cells": int(
            (is_link & ~to_ocean & ocean[side_a] & ocean[side_b]).sum()),
        "diagonal_links_between_two_cells_of_one_lake": int(
            (is_link & same_lake_sides).sum()),
        "corners_with_crossing_links": len(crossings),
        "crossings_involving_an_intra_lake_link": sum(1 for entry in crossings if entry[2]),
    }


def audit_tile_parent(parent, gradients=(0.005, 0.01, DEFAULT_MIN_GRADIENT_M_PER_KM, 0.05, 0.1)) -> dict:
    """Report what the tile-local scheme must handle on this parent world."""
    graph = _graph(parent)
    contract = build_tile_parent_contract(parent)
    cells, width = graph["cells"], graph["width"]
    ocean, lake_id = graph["ocean"], graph["lake_id"]
    base = contract.base_level_m.ravel()
    water = contract.water_level_m.ravel()
    sources = np.flatnonzero(graph["link"])
    receivers = graph["receiver_cell"][sources]
    base_drop = base[sources] - base[receivers]
    required = graph["length_km"][sources] * contract.min_gradient_m_per_km
    final_drop = water[sources] - water[receivers]
    from_lake = lake_id[sources] >= 0

    inflow = np.zeros(cells, dtype=np.int64)
    with_receiver = np.flatnonzero(graph["link"])
    np.add.at(inflow, graph["receiver_cell"][with_receiver], 1)
    plain_land = ~ocean & (lake_id < 0)
    inlet_counts = np.bincount(inflow[plain_land], minlength=1)

    lake_count = int(lake_id.max()) + 1 if lake_id.max() >= 0 else 0
    filled_source = getattr(parent.hydrology, "filled_elevation_m", None)
    filled = np.asarray(filled_source if filled_source is not None
                        else parent.elevation.elevation_m, dtype=float).ravel()
    lake_spread = 0.0
    lakes_raised = 0
    for current in range(lake_count):
        members = np.flatnonzero(lake_id == current)
        if members.size:
            lake_spread = max(lake_spread, float(np.ptp(filled[members])))
            lakes_raised += int(contract.raised_m.ravel()[members[0]] > 1e-9)

    kinds = np.bincount(contract.tile_kind.ravel(), minlength=len(TILE_KIND_NAMES))
    relief = contract.relief_m.ravel()[~ocean]
    return {
        "contract_version": CONTRACT_VERSION,
        "grid": [width, graph["height"]],
        "cells": {"total": cells, "ocean": int(ocean.sum()),
                  "lake": int((lake_id >= 0).sum()), "other_land": int(plain_land.sum())},
        "tile_kinds": {name: int(kinds[index]) for index, name in enumerate(TILE_KIND_NAMES)},
        "graph": {
            "links": int(sources.size),
            "land_cells_without_receiver": int((~ocean & ~graph["has_receiver"]).sum()),
            "cells_not_reached_from_an_outlet": contract.unreached_cells,
            "inlets_per_land_cell": {str(count): int(number)
                                     for count, number in enumerate(inlet_counts) if number},
        },
        "lakes": {"count": lake_count,
                  "without_single_exit": list(contract.lakes_without_single_exit),
                  "max_filled_spread_within_lake_m": lake_spread,
                  "raised_at_default_gradient": lakes_raised},
        "parent_drop": {
            "links_with_no_drop": int((base_drop <= 1e-9).sum()),
            "links_with_negative_drop": int((base_drop < -1e-9).sum()),
            "most_negative_drop_m": float(base_drop.min()) if base_drop.size else 0.0,
            "no_drop_links_leaving_a_lake": int(((base_drop <= 1e-9) & from_lake).sum()),
            "links_below_default_minimum_drop": int((base_drop < required - 1e-9).sum()),
        },
        "water_level": {
            "links_failing_minimum_drop_after_pass": int((final_drop < required - 1e-6).sum()),
            "raising_by_gradient": [
                _raising_summary(contract if gradient == contract.min_gradient_m_per_km
                                 else build_tile_parent_contract(parent, gradient))
                for gradient in gradients],
        },
        "relief_m": {name: float(np.quantile(relief, quantile)) for name, quantile in
                     (("p10", 0.1), ("median", 0.5), ("p90", 0.9), ("max", 1.0))},
        "diagonals": _diagonal_audit(graph),
        "seasonal_budget": _budget_audit(parent, graph),
    }
