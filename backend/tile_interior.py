"""1 km interiors for land tiles (phases 2 and 4 of the tile-local plan).

A tile interior is a pure function of its ``TileInterface``: four corners,
four edges, the links entering it, and the link leaving it. Nothing outside
two parent cells' distance is read. The steps are:

1. **Target terrain.** The four edge profiles are blended into a surface and
   given tile-seeded detail that vanishes at the border.
2. **Trunk.** Each inlet cell (or one hashed source cell in a headwater tile)
   is routed to where the tile's water leaves. Its water follows the target
   terrain, a little incised, and falls strictly from each inlet level. The
   terrain within a few kilometres is then drawn down towards the trunk as a
   valley, and nowhere lies below the water it would drain to.
3. **Drainage tree.** A priority flood from the trunk, with the tile's edges
   closed, raises every hollow until it drains. Inland flood routing favours
   the interior away from designated crossings; its receiver tree is retained.
4. **Final terrain.** Trunk beds lie below their water; dry cells lie above
   the cell they drain to.
5. **Budget.** The parent's local seasonal runoff is split over the cells and
   accumulated down the tree, so the tile hands on the parent's outflow.

Parent river flow leaves a tile in one of two ways:

* **portal**: through one outlet cell on an edge or at a corner, into a land
  tile;
* **shore**: into an ocean or lake that the tile borders or touches at a
  corner. Open water reaches into the tile, and the trunk ends at its shore.

Ocean and lake parents are entirely water and have no interior. Shore water
reaches into neighbouring land tiles across edges and corners, independently of the parent river's
outlet. Water beside a tile that drains elsewhere is geometric shore water:
it has that body's level and bed, but does not redirect the parent flow.

See ``docs/tile_local_refinement_plan.md``.
"""
from __future__ import annotations

from collections import deque
import heapq
from dataclasses import dataclass

import numpy as np

from .tile_refinement import (
    EDGE_RELIEF_SHARE, LAKE_OUTLET, MOUTH, TileInterface, TileParent, _MASK, _hash, _unit,
)

RULE_VERSION = "tile-interior-7"

# Every dry cell stands at least this far above the cell it drains to.
MIN_RISE_M_PER_KM = 0.1
# A dry cell beside the trunk stands at least this far above its water.
BANK_M = 0.5
# Trunk routing: meander at two scales, preference for low target terrain,
# and a penalty that keeps the trunk off the tile border between portals.
MEANDER_COST = 0.5
WANDER_STRENGTH = 1.2
WANDER_SPACING_KM = 4
TERRAIN_COST = 2.0
BORDER_COST = (6.0, 3.0, 1.5)
# Prefer interior drainage routes for small runoff on closed tile boundaries.
# This changes route selection rather than lifting the border terrain.
BORDER_ROUTE_PENALTY_M = 8.0
BORDER_ROUTE_DECAY_KM = 3.0
# The trunk water lies this far below the target terrain where it can.
INCISION_M = 1.0
INCISION_RELIEF_SHARE = 0.15
# Terrain is drawn down towards the trunk within this distance.
VALLEY_RADIUS_KM = 6.0
# ...except within this distance of the tile border.
BORDER_BAND_KM = 4.0
# The trunk keeps at least this share of an even fall in reserve downstream.
RESERVED_FALL_SHARE = 0.5
# A headwater trunk starts at least this steep.
HEADWATER_GRADIENT_M_PER_KM = 0.5
# Provisional hydraulic geometry for the trunk bed below its water surface.
DEPTH_COEFFICIENT_M = 0.4
DEPTH_EXPONENT = 0.35
DEPTH_RANGE_M = (0.3, 12.0)
# Cells carrying at least this annual mean flow are drawn as streams.
STREAM_DISCHARGE_M3_S = 0.5
# Shores: the target bed at any open-water edge, the least
# depth of a water cell, and the rise of the first dry cell above the water.
SHORE_DEPTH_M = 2.0
SHORE_DEPTH_RELIEF_SHARE = 0.3
SHORE_BED_M = 0.5
SHORE_RISE_M = 0.2
# Share of the parent's relief that the middle of a shore tile keeps above
# the water, so that it does not drown.
SHORE_INTERIOR_RELIEF_SHARE = 0.25
# How far open water reaches in from a shore side, in cells: where the side
# meets a land neighbour (a value both tiles derive from their shared edge),
# where it meets another shore side of the same tile, and overall.
SHORE_REACH_AT_LAND_KM = (1, 6)
SHORE_REACH_AT_CORNER_KM = (7, 10)
SHORE_REACH_VARIATION_KM = 2.5
SHORE_REACH_LIMIT_KM = (1, 10)
# Land is drawn down towards the shoreline within this distance.
COAST_RADIUS_KM = 5.0

PORTAL, SHORE = "portal", "shore"
SIDES = ("w", "e", "n", "s")

_TAG_COST, _TAG_DETAIL, _TAG_SOURCE, _TAG_WANDER = 11, 12, 13, 14
_TAG_REACH, _TAG_REACH_CORNER, _TAG_REACH_DETAIL = 15, 16, 17
# For each side: the sides at its first and last cell, and the corners there.
_SIDE_ENDS = {"n": (("w", "nw"), ("e", "ne")), "s": (("w", "sw"), ("e", "se")),
              "w": (("n", "nw"), ("s", "sw")), "e": (("n", "ne"), ("s", "se"))}
_STEPS = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
_DIAGONAL = 1.4142135623730951


class UnsupportedTile(ValueError):
    """The parent cell has no tile interior (it is water or has no outlet)."""


@dataclass(frozen=True)
class Tile:
    """One generated tile. Arrays are ``[row, column]``, north-west first."""
    parent: tuple[int, int]
    size: int
    interface: TileInterface
    # ``"portal"`` or ``"shore"``.
    mode: str
    target_m: np.ndarray
    # Ground height: bed under the trunk and under open water, land elsewhere.
    surface_m: np.ndarray
    # Water surface on the trunk and on open water; NaN on dry land.
    water_level_m: np.ndarray
    # The level each cell drains at: its water surface, or its ground if dry.
    drainage_level_m: np.ndarray
    # Flat index of the cell each cell drains to; -1 where water leaves the
    # tile: at the outlet cell, or on the open water of a shore tile.
    receiver: np.ndarray
    is_trunk: np.ndarray
    # Open water along any neighbouring ocean or lake edge.
    is_water: np.ndarray
    # Shore water that receives this parent's drainage.
    hydraulic_water: np.ndarray
    # 0 dry, 1 ocean, 2 lake; levels remain per cell in water_level_m.
    water_kind_code: np.ndarray
    # How far the flood raised the target terrain.
    fill_m: np.ndarray
    # Seasonal volume leaving each cell, shape (4, size, size); None without a
    # parent seasonal budget.
    seasonal_volume_m3: np.ndarray | None
    discharge_m3_s: np.ndarray | None
    # Portal tiles only.
    outlet_cell: tuple[int, int] | None
    # Shore tiles only: the body drained to and its shared sides.
    body_name: str | None
    body_level_m: float | None
    shore_sides: tuple[str, ...]
    # Contact cells for each parent inlet. A diagonal lake outlet may enter
    # through open lake water, then join the land trunk at its inner shore.
    inlet_cells: tuple[tuple[int, int], ...]
    inlet_water_cells: tuple[tuple[int, int] | None, ...]

    @property
    def is_stream(self) -> np.ndarray:
        if self.discharge_m3_s is None:
            return self.is_trunk.copy()
        return self.discharge_m3_s >= STREAM_DISCHARGE_M3_S

    @property
    def leaves_tile(self) -> np.ndarray:
        """Cells from which water leaves the tile."""
        if self.mode == SHORE:
            return self.hydraulic_water.copy()
        result = np.zeros((self.size, self.size), dtype=bool)
        result[self.outlet_cell[1], self.outlet_cell[0]] = True
        return result


def _across(interface: TileInterface, side: str):
    """The parent on the far side of ``side``, or None at the world's edge."""
    first, second = interface.edges[side].parents
    return first if side in ("w", "n") else second


def tile_mode(tiles: TileParent, interface: TileInterface):
    """Return the parent river's outlet mode, body, and shared sides."""
    outlet = interface.outlet
    if outlet is None:
        raise UnsupportedTile(f"tile {interface.parent} has no outlet")
    if tiles.water_body(interface.parent) is not None:
        raise UnsupportedTile(f"tile {interface.parent} is entirely water")
    if outlet.kind == MOUTH:
        body = tiles.water_body(outlet.receiver)
        sides = tuple(
            side for side in SIDES
            if interface.edges[side].kind == "open_water"
            and (tiles.water_body(_across(interface, side)) or ("", 0.0))[0] == body[0])
        return SHORE, body, sides
    return PORTAL, None, ()


def tile_group(tiles: TileParent, interface: TileInterface) -> str:
    """Classify a land tile for reporting.

    ``inland`` touches no water body. ``shore`` drains into a body it borders.
    ``corner_mouth`` drains into a body through a corner only. ``beside_water``
    touches a body it does not drain to.
    """
    mode, _, sides = tile_mode(tiles, interface)
    if mode == SHORE:
        return "shore" if sides else "corner_mouth"
    touches = (any(edge.kind == "open_water" for edge in interface.edges.values())
               or any(corner.water_level_m is not None for corner in interface.corners.values()))
    if not touches:
        return "inland"
    return "corner_mouth" if interface.outlet.kind == MOUTH else "beside_water"


def _edge_profiles(tiles: TileParent, interface: TileInterface,
                   relief: float) -> dict[str, np.ndarray]:
    """Edge heights as this tile's terrain sees them."""
    profiles = {}
    for side in SIDES:
        edge = interface.edges[side]
        heights = np.array(edge.heights_m, dtype=float)
        if edge.kind == "open_water":
            # Shoreline geometry follows the neighbouring body even when the
            # tile's river drains elsewhere. Hydraulic routing is separate.
            shore_body = tiles.water_body(_across(interface, side))
            heights[:] = shore_body[1] - max(SHORE_DEPTH_M, SHORE_DEPTH_RELIEF_SHARE * relief)
        profiles[side] = heights
    return profiles


def _target(west, east, north, south, size: int) -> np.ndarray:
    """Blend four edge profiles into an interior surface.

    Edges that meet at a corner need not agree there: each is held above its
    own pair of parents. A plane through the averaged edge ends carries the
    broad slope, and each edge's departure from it is spread inwards by
    inverse squared distance, so a border row follows its own edge.
    """
    west, east = np.asarray(west, dtype=float), np.asarray(east, dtype=float)
    north, south = np.asarray(north, dtype=float), np.asarray(south, dtype=float)
    position = (np.arange(size) + 0.5) / size
    across, down = position[None, :], position[:, None]
    north_west, north_east = 0.5 * (west[0] + north[0]), 0.5 * (east[0] + north[-1])
    south_west, south_east = 0.5 * (west[-1] + south[0]), 0.5 * (east[-1] + south[-1])
    plane = ((1 - across) * (1 - down) * north_west + across * (1 - down) * north_east
             + (1 - across) * down * south_west + across * down * south_east)
    along = position
    departures = (
        (west - ((1 - along) * north_west + along * south_west))[:, None],
        (east - ((1 - along) * north_east + along * south_east))[:, None],
        (north - ((1 - along) * north_west + along * north_east))[None, :],
        (south - ((1 - along) * south_west + along * south_east))[None, :],
    )
    reach = np.arange(size) + 0.5
    weights = (1.0 / reach[None, :] ** 2, 1.0 / (size - reach[None, :]) ** 2,
               1.0 / reach[:, None] ** 2, 1.0 / (size - reach[:, None]) ** 2)
    total = sum(np.broadcast_to(weight, (size, size)) for weight in weights)
    spread = sum(departure * weight for departure, weight in zip(departures, weights))
    return plane + spread / total


def _noise(seed: int, tag: int, x: int, y: int, size: int, spacing: int,
           zero_border: bool) -> np.ndarray:
    """Tile-seeded smooth variation in [-1, 1] with knots every ``spacing`` cells."""
    knots = max(size // spacing, 1)
    index = np.arange((knots + 1) ** 2, dtype=np.uint64)
    control = 2.0 * _unit(np.uint64(seed & _MASK), np.uint64(tag), np.uint64(x),
                          np.uint64(y), index).reshape(knots + 1, knots + 1) - 1.0
    if zero_border:
        control[0, :] = control[-1, :] = control[:, 0] = control[:, -1] = 0.0
    position = (np.arange(size) + 0.5) / size * knots
    low = np.minimum(position.astype(int), knots - 1)
    weight = position - low
    rows = control[low] * (1 - weight)[:, None] + control[low + 1] * weight[:, None]
    return rows[:, low] * (1 - weight)[None, :] + rows[:, low + 1] * weight[None, :]


def _side_cells(side: str, size: int) -> np.ndarray:
    """Flat indices of the border cells along ``side``."""
    span = np.arange(size)
    if side == "w":
        return span * size
    if side == "e":
        return span * size + size - 1
    if side == "n":
        return span
    return (size - 1) * size + span


def _shore_water(tiles: TileParent, interface: TileInterface, shore_sides, size: int) -> np.ndarray:
    """Open water reaching in from the shore sides, as a flat mask.

    Along each shore side the water reaches a varying number of cells into
    the tile. Where the side ends at a land neighbour, the reach is hashed
    from the edge the two tiles share, so their shorelines meet. Where it
    ends at another shore side, the reach is long, which rounds the corner.
    """
    low, high = SHORE_REACH_LIMIT_KM
    high = min(high, size // 2 - 2)
    span = np.arange(size)
    knots = max(size // 5, 1)
    water = np.zeros((size, size), dtype=bool)
    for side in shore_sides:
        ends = []
        for index, (other, corner_name) in enumerate(_SIDE_ENDS[side]):
            corner = interface.corners[corner_name]
            if other in shore_sides:
                first, last = SHORE_REACH_AT_CORNER_KM
                ends.append(first + _hash(tiles.seed, _TAG_REACH_CORNER, corner.x, corner.y)
                            % (last - first + 1))
            else:
                edge = interface.edges[other]
                first, last = SHORE_REACH_AT_LAND_KM
                # Which end of the shared edge this corner is.
                at_end = int(side in ("s", "e"))
                ends.append(first + _hash(tiles.seed, _TAG_REACH, int(edge.orientation == "h"),
                                          edge.x, edge.y, at_end) % (last - first + 1))
        own = interface.edges[side]
        control = np.zeros(knots + 1)
        for knot in range(1, knots):
            control[knot] = 2.0 * _unit(tiles.seed, _TAG_REACH_DETAIL,
                                        int(own.orientation == "h"), own.x, own.y, knot) - 1.0
        along = span / max(size - 1, 1)
        reach = (ends[0] + (ends[1] - ends[0]) * along
                 + SHORE_REACH_VARIATION_KM * np.interp(along * knots, np.arange(knots + 1), control))
        reach = np.clip(np.rint(reach), low, high).astype(int)
        if side == "n":
            water |= span[:, None] < reach[None, :]
        elif side == "s":
            water |= (size - 1 - span)[:, None] < reach[None, :]
        elif side == "w":
            water |= span[None, :] < reach[:, None]
        else:
            water |= (size - 1 - span)[None, :] < reach[:, None]
    return water.ravel()


def shore_geometry(tiles: TileParent, interface: TileInterface, active_body=None):
    """Water along shared water edges and diagonal water corners.

    ``active_body`` is the body receiving the parent river, if any. Other
    water is coastline geometry only and must not divert that river.
    """
    size = tiles.tile_size
    shape = (size, size)
    wet = np.zeros(shape, dtype=bool)
    levels = np.full(shape, np.nan)
    kinds = np.zeros(shape, dtype=np.uint8)
    hydraulic = np.zeros(shape, dtype=bool)
    nearest = np.full(shape, np.inf)
    row, col = np.indices(shape)
    groups = {}
    for side in SIDES:
        if interface.edges[side].kind != "open_water":
            continue
        body = tiles.water_body(_across(interface, side))
        if body is not None:
            groups.setdefault(body, []).append(side)
    for body, sides in groups.items():
        mask = _shore_water(tiles, interface, sides, size).reshape(shape)
        distance = np.minimum.reduce([
            {"w": col, "e": size - 1 - col,
             "n": row, "s": size - 1 - row}[side]
            for side in sides
        ])
        own = mask & (distance < nearest)
        wet[own] = True
        nearest[own] = distance[own]
        levels[own] = body[1]
        kinds[own] = 1 if body[0] == "ocean" else 2
        hydraulic[own] = body == active_body

    # When only the diagonal parent is water, its two neighbouring shore
    # masks already reach the shared land-land edges. Fill the missing fourth
    # quadrant with a small elliptical cap whose edge reaches use the very
    # same hashed endpoints. This rounds a four-parent water corner without
    # reading another tile interior or changing the drainage contract.
    x, y = interface.parent
    for corner_name, dx, dy, vertical, horizontal, vertical_end, horizontal_end in (
        ("nw", -1, -1, "w", "n", 0, 0),
        ("ne", 1, -1, "e", "n", 0, 1),
        ("sw", -1, 1, "w", "s", 1, 0),
        ("se", 1, 1, "e", "s", 1, 1),
    ):
        diagonal = tiles.wrap(x + dx, y + dy)
        if not tiles.exists(diagonal) or interface.corners[corner_name].water_conflict:
            continue
        body = tiles.water_body(diagonal)
        if body is None or body in groups:
            continue
        if (tiles.water_body(_across(interface, vertical)) is not None
                or tiles.water_body(_across(interface, horizontal)) is not None):
            continue
        vertical_edge = interface.edges[vertical]
        horizontal_edge = interface.edges[horizontal]
        first, last = SHORE_REACH_AT_LAND_KM
        vertical_reach = first + _hash(
            tiles.seed, _TAG_REACH, 0, vertical_edge.x, vertical_edge.y,
            vertical_end) % (last - first + 1)
        horizontal_reach = first + _hash(
            tiles.seed, _TAG_REACH, 1, horizontal_edge.x, horizontal_edge.y,
            horizontal_end) % (last - first + 1)
        from_horizontal = row if dy < 0 else size - 1 - row
        from_vertical = col if dx < 0 else size - 1 - col
        cap = (((from_horizontal + 0.5) / vertical_reach) ** 2
               + ((from_vertical + 0.5) / horizontal_reach) ** 2 <= 1.0)
        own = cap & ~wet
        wet[own] = True
        levels[own] = body[1]
        kinds[own] = 1 if body[0] == "ocean" else 2
        hydraulic[own] = body == active_body

    # A portal inlet from land must remain dry where passive shore water
    # crosses it. A lake outlet instead enters through its own open water;
    # its flow joins the land trunk at the inner shore.
    def keep_channel(point):
        cx, cy = point
        dx = 1 if cx == 0 else -1 if cx == size - 1 else 0
        dy = 1 if cy == 0 else -1 if cy == size - 1 else 0
        while 0 <= cx < size and 0 <= cy < size and wet[cy, cx] and not hydraulic[cy, cx]:
            wet[cy, cx] = False
            cx += dx
            cy += dy

    for inlet in interface.inlets:
        if inlet.kind != LAKE_OUTLET:
            keep_channel(inlet.receiver_cell)
    if active_body is None:
        keep_channel(interface.outlet.source_cell)
    levels[~wet] = np.nan
    kinds[~wet] = 0
    hydraulic &= wet
    return wet.ravel(), levels.ravel(), kinds.ravel(), hydraulic.ravel(), groups


def _inlet_contact(inlet, is_water, body_levels, water_kinds, outlet,
                   hydraulic_water, size):
    """Choose the first land cell and adjoining lake cell for an inlet."""
    start = inlet.receiver_cell[1] * size + inlet.receiver_cell[0]
    if not is_water[start] or inlet.kind != LAKE_OUTLET:
        return start, None
    lake = is_water & (water_kinds == 2) & np.isclose(body_levels, inlet.level_m)
    if not lake[start]:
        raise UnsupportedTile("lake outlet enters a different water body")
    destinations = ([outlet] if outlet >= 0 else np.flatnonzero(hydraulic_water))
    if not len(destinations):
        raise UnsupportedTile("lake outlet has no downstream destination")
    options = []
    for water_cell in np.flatnonzero(lake):
        wx, wy = water_cell % size, water_cell // size
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = wx + dx, wy + dy
            if not (0 <= nx < size and 0 <= ny < size):
                continue
            land_cell = ny * size + nx
            if is_water[land_cell]:
                continue
            distance = min((nx - target % size) ** 2 + (ny - target // size) ** 2
                           for target in destinations)
            options.append((distance, land_cell, water_cell))
    if not options:
        raise UnsupportedTile("lake outlet has no land-water edge")
    _, land_cell, water_cell = min(options)
    return int(land_cell), int(water_cell)


def _connected(seeds: np.ndarray, allowed: np.ndarray, size: int) -> np.ndarray:
    """Cells of ``allowed`` joined to ``seeds`` through orthogonal neighbours."""
    reached = np.zeros(size * size, dtype=bool)
    reached[seeds] = True
    queue = deque(int(cell) for cell in seeds)
    while queue:
        current = queue.popleft()
        column, row = current % size, current // size
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = column + dx, row + dy
            if 0 <= nx < size and 0 <= ny < size:
                neighbour = ny * size + nx
                if allowed[neighbour] and not reached[neighbour]:
                    reached[neighbour] = True
                    queue.append(neighbour)
    return reached


def _route(cost: np.ndarray, sources, size: int, open_water=None):
    """Cheapest path tree, with edge-only entries into open water."""
    cells = size * size
    best = np.full(cells, np.inf)
    following = np.full(cells, -1, dtype=np.int64)
    length = np.zeros(cells)
    queue = []
    for source in sources:
        best[source] = 0.0
        queue.append((0.0, int(source)))
    heapq.heapify(queue)
    flat_cost = cost.ravel()
    while queue:
        value, current = heapq.heappop(queue)
        if value > best[current]:
            continue
        column, row = current % size, current // size
        for dx, dy in _STEPS:
            if dx and dy and open_water is not None and open_water[current]:
                continue
            nx, ny = column + dx, row + dy
            if not (0 <= nx < size and 0 <= ny < size):
                continue
            step = _DIAGONAL if dx and dy else 1.0
            neighbour = ny * size + nx
            candidate = value + step * flat_cost[neighbour]
            if candidate < best[neighbour]:
                best[neighbour] = candidate
                following[neighbour] = current
                length[neighbour] = length[current] + step
                heapq.heappush(queue, (candidate, neighbour))
    return following, length


def generate_tile(tiles: TileParent, x: int, y: int) -> Tile:
    """Generate the 1 km interior of land parent cell ``(x, y)``."""
    x %= tiles.width
    interface = tiles.tile_interface(x, y)
    mode, body, shore_sides = tile_mode(tiles, interface)
    size = tiles.tile_size
    cells = size * size
    relief = float(tiles.contract.relief_m[y, x])
    node_level = float(tiles.contract.water_level_m[y, x])
    outlet_link = interface.outlet
    shore = mode == SHORE
    base = body[1] if shore else outlet_link.level_m
    is_water, body_levels, water_kinds, hydraulic_water, _ = shore_geometry(
        tiles, interface, body if shore else None)
    passive_water = is_water & ~hydraulic_water

    # 1. Target terrain.
    profiles = _edge_profiles(tiles, interface, relief)
    target = (_target(profiles["w"], profiles["e"], profiles["n"], profiles["s"], size)
              + EDGE_RELIEF_SHARE * relief * _noise(tiles.seed, _TAG_DETAIL, x, y, size, 5, True))
    span = np.arange(size)
    if shore:
        # Keep the middle of the tile above the water. A tile that is nearly
        # surrounded has little else to hold it up, so it keeps its own level.
        middle = slice(size // 2 - 2, size // 2 + 3)
        wanted_middle = base + max(1.0, SHORE_INTERIOR_RELIEF_SHARE * relief)
        if len(shore_sides) >= 3:
            wanted_middle = max(wanted_middle, node_level + SHORE_INTERIOR_RELIEF_SHARE * relief)
        lift = wanted_middle - float(target[middle, middle].mean())
        if lift > 0:
            bump = np.sin(np.pi * (span + 0.5) / size)
            target = target + lift * bump[:, None] * bump[None, :]
        outlet_cell, outlet = None, -1
        sources = np.flatnonzero(hydraulic_water)
        # Land slopes down to the shoreline.
        every = np.arange(cells)
        to_water = np.hypot((every % size)[:, None] - (sources % size)[None, :],
                            (every // size)[:, None] - (sources // size)[None, :]).min(axis=1)
        near_shore = np.clip(to_water / COAST_RADIUS_KM, 0.0, 1.0)
        shore_level = base + SHORE_RISE_M
        flat = target.ravel()
        target = (shore_level + np.maximum(flat - shore_level, 0.0)
                  * near_shore * near_shore * (3.0 - 2.0 * near_shore)).reshape(size, size)
        target = np.where(hydraulic_water.reshape(size, size), flat.reshape(size, size), target)
    else:
        outlet_cell = outlet_link.source_cell
        outlet = outlet_cell[1] * size + outlet_cell[0]
        sources = [outlet]

    # A neighbouring body's shore is geometric, not an extra outlet for this
    # parent's river. Its dry bank rises above that body's water level.
    if passive_water.any():
        from scipy.ndimage import maximum_filter
        near_level = maximum_filter(
            np.where(passive_water.reshape(size, size), body_levels.reshape(size, size),
                     -np.inf), size=3, mode="constant", cval=-np.inf)
        dry_bank = ~is_water.reshape(size, size) & np.isfinite(near_level)
        target[dry_bank] = np.maximum(target[dry_bank], near_level[dry_bank] + SHORE_RISE_M)

    # 2. Trunk.
    spread = float(target.max() - target.min())
    index = np.arange(cells, dtype=np.uint64)
    seed = np.uint64(tiles.seed & _MASK)
    wander = _noise(tiles.seed, _TAG_WANDER, x, y, size, WANDER_SPACING_KM, False)
    cost = ((1.0 + TERRAIN_COST * ((target.ravel() - target.min()) / spread if spread > 0 else 0.0))
            * (1.0 + MEANDER_COST * _unit(seed, np.uint64(_TAG_COST), np.uint64(x),
                                          np.uint64(y), index))
            ).reshape(size, size) * np.exp(WANDER_STRENGTH * wander)
    from_border = np.minimum(np.minimum(span[None, :], span[:, None]),
                             np.minimum(size - 1 - span[None, :], size - 1 - span[:, None]))
    for ring, penalty in enumerate(BORDER_COST):
        cost = cost + penalty * (from_border == ring)
    cost.ravel()[passive_water] = np.inf
    following, length = _route(cost, sources, size, hydraulic_water)

    contacts = [_inlet_contact(inlet, is_water, body_levels, water_kinds,
                               outlet, hydraulic_water, size)
                for inlet in interface.inlets]
    heads = [(cell, inlet.level_m)
             for inlet, (cell, _) in zip(interface.inlets, contacts)]
    heads = [(cell, level) for cell, level in heads if not is_water[cell]]
    dry_cells = np.flatnonzero(~is_water)
    if not heads and dry_cells.size:
        quarter = size // 4
        width = max(size - 2 * quarter, 1)
        column = quarter + _hash(tiles.seed, _TAG_SOURCE, x, y, 0) % width
        row = quarter + _hash(tiles.seed, _TAG_SOURCE, x, y, 1) % width
        head = row * size + column
        if is_water[head]:
            head = int(dry_cells[np.argmax(target.ravel()[dry_cells])])
        start = max(base + HEADWATER_GRADIENT_M_PER_KM * length[head],
                    float(target.ravel()[head]) - INCISION_M)
        heads = [(head, min(node_level, start))]
    # An even fall from every head gives each trunk cell a level that is
    # certainly reachable; a share of it is kept in reserve as a floor.
    even = np.full(cells, np.inf)
    head_level = np.full(cells, np.inf)
    receiver = np.full(cells, -1, dtype=np.int64)
    for head, level in heads:
        head_level[head] = min(head_level[head], level)
        total = length[head]
        current = head
        while not is_water[current]:
            along = base + (level - base) * (length[current] / total) if total > 0 else base
            even[current] = min(even[current], along)
            if current == outlet:
                break
            receiver[current] = following[current]
            current = int(following[current])
    is_trunk = np.isfinite(even)
    trunk = np.flatnonzero(is_trunk)
    floor = base + RESERVED_FALL_SHARE * (even - base)
    wanted = np.maximum(target.ravel() - INCISION_M - INCISION_RELIEF_SHARE * relief, floor)
    # Upstream cells first: each takes the wanted level unless water arriving
    # from above is already lower.
    water = np.full(cells, np.inf)
    lowest_above = head_level.copy()
    floor_above = np.full(cells, np.inf)
    for cell in sorted(trunk, key=lambda item: -length[item]):
        if cell == outlet:
            water[cell] = base
            break
        ceiling = lowest_above[cell]
        if np.isfinite(floor_above[cell]):
            ceiling -= 0.5 * (floor_above[cell] - floor[cell])
        # Half the reserved floor always stays below everything upstream.
        water[cell] = max(min(wanted[cell], ceiling), 0.5 * (floor[cell] + base))
        below = receiver[cell]
        lowest_above[below] = min(lowest_above[below], water[cell])
        floor_above[below] = min(floor_above[below], floor[cell])

    # A valley around the trunk.
    shaped = target.ravel().copy()
    if trunk.size:
        columns, rows = np.arange(cells) % size, np.arange(cells) // size
        distance = np.hypot(columns[:, None] - columns[trunk][None, :],
                            rows[:, None] - rows[trunk][None, :])
        near = np.clip(distance / VALLEY_RADIUS_KM, 0.0, 1.0)
        fade = near * near * (3.0 - 2.0 * near)
        # The drawdown fades out at the border, where both tiles follow the edge.
        edge_near = np.clip((from_border.ravel() + 0.5) / BORDER_BAND_KM, 0.0, 1.0)
        fade = 1.0 - (1.0 - fade) * (edge_near * edge_near * (3.0 - 2.0 * edge_near))[:, None]
        bank = water[trunk][None, :] + BANK_M
        shaped = (bank + np.maximum(shaped[:, None] - bank, 0.0) * fade).min(axis=1)
        # Never below the trunk water a cell would drain to, and banked beside it.
        drain_base = (water[trunk][None, :] + MIN_RISE_M_PER_KM * distance).min(axis=1)
        beside = np.where(distance < 1.5, water[trunk][None, :], -np.inf).max(axis=1)
        shaped = np.maximum(shaped, np.maximum(drain_base, beside + BANK_M))

    # 3. Priority flood from the trunk and open water with the tile edges closed.
    ground = shaped.copy()
    level = np.where(is_trunk, water, np.inf)
    level[is_water] = body_levels[is_water]
    visited = is_trunk | is_water
    route_penalty = (BORDER_ROUTE_PENALTY_M * np.exp(
        -from_border.ravel() / BORDER_ROUTE_DECAY_KM)
        if not shore else np.zeros(cells))
    route_penalty[is_trunk | is_water] = 0.0
    queue = [(float(level[cell] + route_penalty[cell]), int(cell))
             for cell in np.flatnonzero(is_trunk | hydraulic_water)]
    heapq.heapify(queue)
    while queue:
        _, current = heapq.heappop(queue)
        column, row = current % size, current // size
        first_rise = BANK_M if is_trunk[current] else SHORE_RISE_M if is_water[current] else None
        for dx, dy in _STEPS:
            if dx and dy and is_water[current]:
                continue
            nx, ny = column + dx, row + dy
            if not (0 <= nx < size and 0 <= ny < size):
                continue
            neighbour = ny * size + nx
            if visited[neighbour]:
                continue
            visited[neighbour] = True
            step = _DIAGONAL if dx and dy else 1.0
            rise = first_rise if first_rise is not None else MIN_RISE_M_PER_KM * step
            ground[neighbour] = max(ground[neighbour], level[current] + rise)
            level[neighbour] = ground[neighbour]
            receiver[neighbour] = current
            heapq.heappush(queue, (float(ground[neighbour] + route_penalty[neighbour]), neighbour))

    # The flood's receiver tree is retained. Replacing it with each cell's
    # steepest neighbour would send runoff back onto the low border profile.
    receiver[is_water] = -1

    # 5. Budget (before the beds, which need the discharge).
    volume = discharge = None
    if tiles.seasonal_local_runoff_m3 is not None and tiles.seasonal_outflow_m3 is not None:
        # The parent's prescribed runoff still leaves through its prescribed
        # outlet. Passive shore water is outside that local drainage budget.
        contributing = cells - int(passive_water.sum())
        volume = np.repeat(tiles.seasonal_local_runoff_m3[:, y, x][:, None]
                           / contributing, cells, axis=1)
        volume[:, passive_water] = 0.0
        for inlet, (cell, _) in zip(interface.inlets, contacts):
            volume[:, cell] += np.asarray(inlet.seasonal_volume_m3)
        for cell in np.argsort(-level, kind="stable"):
            if receiver[cell] >= 0:
                volume[:, receiver[cell]] += volume[:, cell]
        discharge = volume.sum(axis=0) / tiles.year_seconds
        # Open water is not a stream; what it received stays in the volumes.
        discharge[is_water] = 0.0

    # 4. Final terrain: beds below water on the trunk and under open water.
    surface = ground.copy()
    flow = discharge[trunk] if discharge is not None else np.ones(trunk.size)
    depth = np.clip(DEPTH_COEFFICIENT_M * np.maximum(flow, 0.0) ** DEPTH_EXPONENT, *DEPTH_RANGE_M)
    surface[trunk] = water[trunk] - depth
    surface[is_water] = np.minimum(target.ravel()[is_water], body_levels[is_water] - SHORE_BED_M)
    fill = np.where(is_trunk | is_water, 0.0, ground - shaped)
    water_surface = np.where(is_trunk, water, body_levels)

    shape = (size, size)
    return Tile(
        parent=(x, y), size=size, interface=interface, mode=mode,
        target_m=shaped.reshape(shape), surface_m=surface.reshape(shape),
        water_level_m=water_surface.reshape(shape),
        drainage_level_m=level.reshape(shape), receiver=receiver.reshape(shape),
        is_trunk=is_trunk.reshape(shape), is_water=is_water.reshape(shape),
        hydraulic_water=hydraulic_water.reshape(shape), water_kind_code=water_kinds.reshape(shape),
        fill_m=fill.reshape(shape),
        seasonal_volume_m3=volume.reshape(4, size, size) if volume is not None else None,
        discharge_m3_s=discharge.reshape(shape) if discharge is not None else None,
        outlet_cell=outlet_cell, body_name=body[0] if shore else None,
        body_level_m=float(body[1]) if shore else None, shore_sides=shore_sides,
        inlet_cells=tuple((cell % size, cell // size) for cell, _ in contacts),
        inlet_water_cells=tuple((water_cell % size, water_cell // size)
                                if water_cell is not None else None
                                for _, water_cell in contacts))


def validate_tile(tiles: TileParent, tile: Tile, tolerance: float = 1e-9) -> dict:
    """Count violations of the invariants every tile must satisfy."""
    size = tile.size
    cells = size * size
    receiver = tile.receiver.ravel()
    level = tile.drainage_level_m.ravel()
    is_trunk = tile.is_trunk.ravel()
    is_water = tile.is_water.ravel()
    passive_water = is_water & ~tile.hydraulic_water.ravel()
    surface = tile.surface_m.ravel()
    water = tile.water_level_m.ravel()
    leaves = tile.leaves_tile.ravel()
    has_receiver = receiver >= 0
    target = np.where(has_receiver, receiver, 0)

    columns, rows = np.arange(cells) % size, np.arange(cells) // size
    adjacent = (np.maximum(np.abs(columns - columns[target]), np.abs(rows - rows[target])) == 1)
    edge_adjacent = (np.abs(columns - columns[target])
                     + np.abs(rows - rows[target]) == 1)
    drop = level - level[target]

    reaches = leaves.copy()
    for cell in np.argsort(level, kind="stable"):
        if has_receiver[cell] and reaches[receiver[cell]]:
            reaches[cell] = True

    wet = is_trunk | is_water
    inlets = tile.interface.inlets
    report = {
        "cells_without_receiver": int((~has_receiver & ~leaves & ~passive_water).sum()),
        "receivers_not_adjacent": int((has_receiver & ~adjacent).sum()),
        "open_water_entries_not_edge_adjacent": int(
            (has_receiver & ~is_water & is_water[target] & ~edge_adjacent).sum()),
        "cells_not_reaching_outlet": int((~reaches & ~passive_water).sum()),
        "level_not_falling": int((has_receiver & (drop <= 0)).sum()),
        "dry_cells_below_clearance": int(
            (has_receiver & ~wet & is_trunk[target] & (drop < BANK_M - 1e-9)).sum()),
        "beds_not_below_water": int((wet & ~(surface < water)).sum()),
        "outlet_level_mismatch": 0,
        "inlets_entering_above_portal": int(sum(
            level[cell[1] * size + cell[0]] > inlet.level_m + 1e-9
            for cell, inlet in zip(tile.inlet_cells, inlets))),
        "budget_mismatch": 0,
        "open_water_not_at_body_level": 0,
        "open_water_not_joined_to_its_edge": 0,
        "dry_cells_not_above_body_level": 0,
    }
    if tile.mode == SHORE:
        if tile.shore_sides:
            seeds = np.unique(np.concatenate([_side_cells(side, size)
                                              for side in tile.shore_sides]))
            interior_edge = np.unique(np.concatenate(
                [_side_cells(side, size)[1:-1] for side in tile.shore_sides]))
        else:
            border = np.zeros((size, size), dtype=bool)
            border[0, :] = border[-1, :] = True
            border[:, 0] = border[:, -1] = True
            seeds = np.flatnonzero(border.ravel() & tile.hydraulic_water.ravel())
            interior_edge = np.empty(0, dtype=int)
        joined = _connected(seeds, is_water, size)
        report["open_water_not_at_body_level"] = int(
            (tile.hydraulic_water.ravel() & (level != tile.body_level_m)).sum()
            + (~tile.hydraulic_water.ravel()[interior_edge]).sum())
        report["open_water_not_joined_to_its_edge"] = int(
            (tile.hydraulic_water.ravel() & ~joined).sum())
        report["dry_cells_not_above_body_level"] = int(
            (~is_water & ~(level > tile.body_level_m)).sum())
    else:
        outlet = tile.outlet_cell[1] * size + tile.outlet_cell[0]
        report["outlet_level_mismatch"] = int(
            abs(level[outlet] - tile.interface.outlet.level_m) > 1e-9)
    if tile.seasonal_volume_m3 is not None:
        x, y = tile.parent
        expected = tiles.seasonal_outflow_m3[:, y, x]
        produced = tile.seasonal_volume_m3.reshape(4, cells)[:, leaves].sum(axis=1)
        scale = np.maximum(np.abs(expected), 1.0)
        report["budget_mismatch"] = int((np.abs(produced - expected) / scale > tolerance).sum())
    return report


def tile_quality(tile: Tile) -> dict:
    """Soft measures: how far the flood had to move the target terrain."""
    dry = ~tile.is_trunk & ~tile.is_water
    fill = tile.fill_m[dry] if dry.any() else np.zeros(1)
    padded = np.pad(np.where(tile.is_trunk, tile.water_level_m, -np.inf), 1,
                    constant_values=-np.inf)
    size = tile.size
    highest_trunk = np.full((size, size), -np.inf)
    for dx, dy in _STEPS:
        highest_trunk = np.maximum(highest_trunk, padded[1 + dy:1 + dy + size, 1 + dx:1 + dx + size])
    return {
        "trunk_cells": int(tile.is_trunk.sum()),
        "stream_cells": int(tile.is_stream.sum()),
        "open_water_share": float(tile.is_water.mean()),
        "filled_over_1m_share": float((fill > 1.0).mean()),
        "mean_fill_m": float(fill.mean()),
        "max_fill_m": float(fill.max()),
        "cells_below_adjacent_trunk_share": float((dry & (tile.surface_m < highest_trunk)).mean()),
        "relief_m": float(tile.surface_m.max() - tile.surface_m.min()),
    }
