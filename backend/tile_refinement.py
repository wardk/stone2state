"""Shared corner, edge, and link records for tile-local refinement (phase 1).

Every 25 km parent cell is one tile of ``tile_size`` x ``tile_size`` cells at
1 km. Before any interior exists, the geometry that two or more tiles share is
fixed here as pure functions of the world seed, the record's own address, and
the facts of the parents that touch it:

* a **corner** is touched by up to four parents;
* an **edge** runs between two corners and separates two parents;
* a **link** is one parent drainage link. It crosses an edge at a hashed
  segment, or passes through a corner when the parent link is diagonal.

Both neighbours of an edge read the same record, so they agree without a halo
or a comparison step. Ocean and lake parents are entirely water: their shores
lie inside the neighbouring land tiles, and every edge or corner that touches
them is open water at the body's level.

See ``docs/tile_local_refinement_plan.md``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .tile_parent_contract import (
    SECONDS_PER_DAY, TILE_LAKE, TILE_OCEAN, TileParentContract, _graph, _season_days,
    build_tile_parent_contract,
)

RULE_VERSION = "tile-skeleton-2"

# Shared edges and corners stand at least this far above the outlet levels
# beside them. It is kept small: a larger value draws a levee along every
# tile boundary in flat country.
EDGE_CLEARANCE_M = 0.1
# A portal level sits this fraction of the way from receiver to source level.
PORTAL_FRACTION_RANGE = (0.35, 0.65)
# Edge portals keep this many segments away from the corners.
PORTAL_MARGIN = 3
# Share of the neighbouring relief that corners and edge detail may add.
CORNER_RELIEF_SHARE = 0.25
EDGE_RELIEF_SHARE = 0.25
# Valley sides near a portal climb the mean relief over this share of an edge.
VALLEY_WIDTH_SHARE = 0.4
MIN_VALLEY_SLOPE_M_PER_KM = 1.0

_MASK = 0xFFFFFFFF
_TAG_LEVEL, _TAG_POSITION, _TAG_CORNER, _TAG_EDGE = 1, 2, 3, 4

RIVER, MOUTH, LAKE_OUTLET = "river", "mouth", "lake_outlet"


def _hash(*values):
    """Mix integers (or equal-shaped uint64 arrays) into 32 well-spread bits."""
    if any(isinstance(value, np.ndarray) for value in values):
        # NumPy scalars cannot reliably mix with Python ints in bitwise ufuncs.
        mask = np.uint64(_MASK)
        result = np.uint64(0x9E3779B9)
        for value in values:
            value = np.asarray(value, dtype=np.uint64)
            result = ((result ^ (value & mask)) * np.uint64(0x85EBCA6B)) & mask
            result = result ^ (result >> np.uint64(13))
            result = (result * np.uint64(0xC2B2AE35)) & mask
            result = result ^ (result >> np.uint64(16))
        return result
    result = 0x9E3779B9
    for value in values:
        result = ((result ^ (int(value) & _MASK)) * 0x85EBCA6B) & _MASK
        result = result ^ (result >> 13)
        result = (result * 0xC2B2AE35) & _MASK
        result = result ^ (result >> 16)
    return result


def _unit(*values):
    return _hash(*values) / 4294967296.0


@dataclass(frozen=True)
class Link:
    """One parent drainage link as the two tiles it joins see it."""
    source: tuple[int, int]
    receiver: tuple[int, int]
    kind: str
    level_m: float
    diagonal: bool
    # ("edge", orientation, x, y) or ("corner", x, y).
    location: tuple
    # Segment along the edge; None at corners and for mouths, whose position
    # the land tile chooses on its own shore.
    segment: int | None
    # Facing 1 km cells (column, row) inside the source and receiver tiles.
    source_cell: tuple[int, int] | None
    receiver_cell: tuple[int, int] | None
    seasonal_volume_m3: tuple[float, float, float, float] | None


@dataclass(frozen=True)
class Corner:
    x: int
    y: int
    parents: tuple[tuple[int, int], ...]
    height_m: float
    # Level and identity of an adjacent water body, if any.
    water_level_m: float | None
    water_body: str | None
    links: tuple[Link, ...]
    # Two different water bodies meet here.
    water_conflict: bool
    # One lake is joined only diagonally through this corner.
    lake_diagonal_join: bool


@dataclass(frozen=True)
class Edge:
    orientation: str
    x: int
    y: int
    parents: tuple[tuple[int, int] | None, tuple[int, int] | None]
    kind: str
    heights_m: tuple[float, ...]
    lower_bound_m: float
    water_level_m: float | None
    link: Link | None
    water_conflict: bool


@dataclass(frozen=True)
class TileInterface:
    parent: tuple[int, int]
    corners: dict[str, Corner]
    edges: dict[str, Edge]
    inlets: tuple[Link, ...]
    outlet: Link | None


@dataclass
class TileParent:
    """Parent arrays every shared record is derived from."""
    seed: int
    width: int
    height: int
    tile_size: int
    contract: TileParentContract
    lake_id: np.ndarray
    receiver_x: np.ndarray
    receiver_y: np.ndarray
    has_link: np.ndarray
    outlet_level_m: np.ndarray
    seasonal_outflow_m3: np.ndarray | None
    # Runoff generated inside each parent cell, per season; zero in ocean.
    seasonal_local_runoff_m3: np.ndarray | None
    year_seconds: float
    _corners: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_parent(cls, parent, contract: TileParentContract | None = None) -> "TileParent":
        topology = parent.topology
        size = round(topology.cell_width_km)
        if (abs(topology.cell_width_km - size) > 1e-9 or size < 2
                or abs(topology.cell_height_km - topology.cell_width_km) > 1e-9):
            raise ValueError("tile-local refinement needs square parent cells of whole kilometres")
        contract = contract or build_tile_parent_contract(parent)
        graph = _graph(parent)
        width, height = graph["width"], graph["height"]
        config = parent.config
        seed = int(config["seed"] if isinstance(config, dict) else config.seed)

        water = contract.water_level_m.ravel()
        is_water = (contract.tile_kind.ravel() == TILE_OCEAN) | (contract.tile_kind.ravel() == TILE_LAKE)
        receiver = graph["receiver_cell"]
        linked = graph["link"]
        safe = np.where(linked, receiver, 0)
        index = np.arange(graph["cells"], dtype=np.uint64)
        low, high = PORTAL_FRACTION_RANGE
        fraction = low + (high - low) * _unit(np.uint64(seed & _MASK), np.uint64(_TAG_LEVEL), index)
        between = water[safe] + fraction * (water - water[safe])
        outlet = np.where(linked & ~is_water, np.where(is_water[safe], water[safe], between), water)

        seasonal = getattr(parent.hydrology, "seasonal_discharge_m3_s", None)
        if seasonal is not None:
            seasonal = (np.asarray(seasonal, dtype=float)
                        * (_season_days(parent) * SECONDS_PER_DAY)[:, None, None])
        shape = (height, width)
        local = getattr(parent.hydrology, "seasonal_local_runoff_mm", None)
        if local is not None:
            area_km2 = topology.cell_width_km * topology.cell_height_km
            local = np.where((contract.tile_kind == TILE_OCEAN)[None, :, :], 0.0,
                             np.asarray(local, dtype=float) * area_km2 * 1000.0)
        return cls(
            seed=seed, width=width, height=height, tile_size=size, contract=contract,
            lake_id=graph["lake_id"].reshape(shape),
            receiver_x=np.where(linked, receiver % width, -1).reshape(shape),
            receiver_y=np.where(linked, receiver // width, -1).reshape(shape),
            has_link=linked.reshape(shape), outlet_level_m=outlet.reshape(shape),
            seasonal_outflow_m3=seasonal, seasonal_local_runoff_m3=local,
            year_seconds=float(_season_days(parent).sum() * SECONDS_PER_DAY),
        )

    # -- parent facts -------------------------------------------------------

    def exists(self, cell) -> bool:
        return cell is not None and 0 <= cell[1] < self.height

    def wrap(self, x: int, y: int) -> tuple[int, int]:
        return (x % self.width, y)

    def water_body(self, cell) -> tuple[str, float] | None:
        x, y = cell
        kind = int(self.contract.tile_kind[y, x])
        if kind == TILE_OCEAN:
            return ("ocean", self.contract.sea_level_m)
        if kind == TILE_LAKE:
            return (f"lake:{int(self.lake_id[y, x])}", float(self.contract.water_level_m[y, x]))
        return None

    def _bodies(self, cells) -> tuple[float | None, str | None, bool]:
        bodies = {body for body in (self.water_body(cell) for cell in cells) if body}
        if not bodies:
            return None, None, False
        name, level = max(bodies, key=lambda body: (body[1], body[0]))
        return level, name, len(bodies) > 1

    # -- links --------------------------------------------------------------

    def link(self, x: int, y: int) -> Link | None:
        """The drainage link leaving parent cell ``(x, y)``, if it has one."""
        if not self.has_link[y, x]:
            return None
        size, last = self.tile_size, self.tile_size - 1
        receiver = (int(self.receiver_x[y, x]), int(self.receiver_y[y, x]))
        step_x = (receiver[0] - x + self.width // 2) % self.width - self.width // 2
        step_y = receiver[1] - y
        source_body, receiver_body = self.water_body((x, y)), self.water_body(receiver)
        if source_body:
            kind, level = LAKE_OUTLET, source_body[1]
        elif receiver_body:
            kind, level = MOUTH, receiver_body[1]
        else:
            kind, level = RIVER, float(self.outlet_level_m[y, x])
        volume = (tuple(float(value) for value in self.seasonal_outflow_m3[:, y, x])
                  if self.seasonal_outflow_m3 is not None else None)

        if step_x and step_y:
            location = ("corner", (x + (step_x > 0)) % self.width, y + (step_y > 0))
            segment = None
            source_cell = (last if step_x > 0 else 0, last if step_y > 0 else 0)
            receiver_cell = (0 if step_x > 0 else last, 0 if step_y > 0 else last)
        else:
            margin = min(PORTAL_MARGIN, (size - 1) // 2)
            segment = margin + _hash(self.seed, _TAG_POSITION, y * self.width + x) % (size - 2 * margin)
            if step_x:
                location = ("edge", "v", (x + 1) % self.width if step_x > 0 else x, y)
                source_cell = (last if step_x > 0 else 0, segment)
                receiver_cell = (0 if step_x > 0 else last, segment)
            else:
                location = ("edge", "h", x, y + 1 if step_y > 0 else y)
                source_cell = (segment, last if step_y > 0 else 0)
                receiver_cell = (segment, 0 if step_y > 0 else last)
            if kind == MOUTH:
                segment = source_cell = receiver_cell = None
        return Link(source=(x, y), receiver=receiver, kind=kind, level_m=float(level),
                    diagonal=bool(step_x and step_y), location=location, segment=segment,
                    source_cell=source_cell, receiver_cell=receiver_cell,
                    seasonal_volume_m3=volume)

    # -- corners ------------------------------------------------------------

    def corner(self, x: int, y: int) -> Corner:
        """The corner at the north-west of parent cell ``(x, y)``."""
        x %= self.width
        if not 0 <= y <= self.height:
            raise ValueError("corner row outside the world")
        cached = self._corners.get((x, y))
        if cached is not None:
            return cached
        north_west, north_east = self.wrap(x - 1, y - 1), self.wrap(x, y - 1)
        south_west, south_east = self.wrap(x - 1, y), self.wrap(x, y)
        parents = tuple(cell for cell in (north_west, north_east, south_west, south_east)
                        if self.exists(cell))
        links = []
        lake_join = False
        for one, other in ((north_west, south_east), (north_east, south_west)):
            if not (self.exists(one) and self.exists(other)):
                continue
            for source, target in ((one, other), (other, one)):
                found = self.link(*source)
                if found is not None and found.receiver == target:
                    links.append(found)
            lake = int(self.lake_id[one[1], one[0]])
            if lake >= 0 and lake == int(self.lake_id[other[1], other[0]]):
                lake_join = lake_join or not any(
                    int(self.lake_id[cell[1], cell[0]]) == lake
                    for cell in parents if cell not in (one, other))
        level, body, conflict = self._bodies(parents)
        if links:
            height = min(found.level_m for found in links)
        elif level is not None:
            height = level
        else:
            relief = float(np.mean([self.contract.relief_m[cy, cx] for cx, cy in parents]))
            bound = max(float(self.outlet_level_m[cy, cx]) for cx, cy in parents)
            height = (bound + EDGE_CLEARANCE_M
                      + CORNER_RELIEF_SHARE * relief * _unit(self.seed, _TAG_CORNER, x, y))
        result = Corner(x=x, y=y, parents=parents, height_m=float(height), water_level_m=level,
                        water_body=body, links=tuple(links), water_conflict=conflict,
                        lake_diagonal_join=lake_join)
        if len(self._corners) > 50_000:
            self._corners.clear()
        self._corners[(x, y)] = result
        return result

    # -- edges --------------------------------------------------------------

    def edge(self, orientation: str, x: int, y: int) -> Edge:
        """``("v", x, y)`` is the west edge of cell ``(x, y)``; ``("h", x, y)`` its north edge."""
        x %= self.width
        if orientation == "v":
            if not 0 <= y < self.height:
                raise ValueError("vertical edge row outside the world")
            first, second = self.wrap(x - 1, y), (x, y)
            start, end = self.corner(x, y), self.corner(x, y + 1)
        elif orientation == "h":
            if not 0 <= y <= self.height:
                raise ValueError("horizontal edge row outside the world")
            first, second = (x, y - 1), (x, y)
            start, end = self.corner(x, y), self.corner(x + 1, y)
        else:
            raise ValueError("orientation must be 'v' or 'h'")
        first = first if self.exists(first) else None
        second = second if self.exists(second) else None
        present = [cell for cell in (first, second) if cell is not None]
        size = self.tile_size

        link = None
        for source, target in ((first, second), (second, first)):
            if source is None or target is None:
                continue
            found = self.link(*source)
            if found is not None and found.receiver == target:
                link = found
        level, _, conflict = self._bodies(present)
        bound = max(float(self.outlet_level_m[cy, cx]) for cx, cy in present)
        if level is not None:
            return Edge(orientation=orientation, x=x, y=y, parents=(first, second),
                        kind="open_water", heights_m=(float(level),) * size,
                        lower_bound_m=float(level), water_level_m=float(level), link=link,
                        water_conflict=conflict)

        relief = float(np.mean([self.contract.relief_m[cy, cx] for cx, cy in present]))
        position = (np.arange(size) + 0.5) / size
        knots = max(size // 5, 1)
        tag = 0 if orientation == "v" else 1
        control = np.zeros(knots + 1)
        for knot in range(1, knots):
            control[knot] = 2.0 * _unit(self.seed, _TAG_EDGE, tag, x, y, knot) - 1.0
        detail = np.interp(position * knots, np.arange(knots + 1), control)
        heights = (start.height_m + (end.height_m - start.height_m) * position
                   + EDGE_RELIEF_SHARE * relief * detail)

        if link is not None:
            # A valley around the portal, wide enough to climb to the corners.
            climb = max(start.height_m, end.height_m) - link.level_m
            slope = max(MIN_VALLEY_SLOPE_M_PER_KM, relief / (VALLEY_WIDTH_SHARE * size),
                        climb / (VALLEY_WIDTH_SHARE * size))
            heights = np.minimum(
                heights, link.level_m + EDGE_CLEARANCE_M + slope * np.abs(np.arange(size) - link.segment))
        heights = np.maximum(heights, bound + EDGE_CLEARANCE_M)
        if link is not None:
            heights[link.segment] = link.level_m
        return Edge(orientation=orientation, x=x, y=y, parents=(first, second),
                    kind="divide" if len(present) == 2 else "boundary",
                    heights_m=tuple(float(value) for value in heights),
                    lower_bound_m=float(bound), water_level_m=None, link=link,
                    water_conflict=False)

    # -- tiles --------------------------------------------------------------

    def tile_interface(self, x: int, y: int) -> TileInterface:
        """Everything tile ``(x, y)`` shares with its neighbours."""
        x %= self.width
        if not 0 <= y < self.height:
            raise ValueError("tile row outside the world")
        inlets = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                neighbour = self.wrap(x + dx, y + dy)
                if (dx or dy) and self.exists(neighbour):
                    found = self.link(*neighbour)
                    if found is not None and found.receiver == (x, y):
                        inlets.append(found)
        return TileInterface(
            parent=(x, y),
            corners={"nw": self.corner(x, y), "ne": self.corner(x + 1, y),
                     "sw": self.corner(x, y + 1), "se": self.corner(x + 1, y + 1)},
            edges={"w": self.edge("v", x, y), "e": self.edge("v", x + 1, y),
                   "n": self.edge("h", x, y), "s": self.edge("h", x, y + 1)},
            inlets=tuple(inlets), outlet=self.link(x, y))


def record_for_link(tiles: TileParent, link: Link):
    """Return the shared corner or edge record that carries ``link``."""
    if link.location[0] == "corner":
        return tiles.corner(link.location[1], link.location[2])
    return tiles.edge(link.location[1], link.location[2], link.location[3])


def scan_tile_skeleton(tiles: TileParent) -> dict:
    """Build every corner, edge, and link that touches land and check them."""
    water_levels = tiles.contract.water_level_m
    kinds = tiles.contract.tile_kind
    land = (kinds != TILE_OCEAN) & (kinds != TILE_LAKE)
    report = {
        "rule_version": RULE_VERSION, "tile_size_km": tiles.tile_size,
        "links": {RIVER: 0, MOUTH: 0, LAKE_OUTLET: 0},
        "diagonal_links": 0, "links_missing_from_their_record": 0,
        "river_levels_not_strictly_between": 0, "water_links_not_at_body_level": 0,
        "corners": 0, "corners_with_a_link": 0, "corners_with_crossing_links": 0,
        "corners_with_two_water_bodies": 0, "corners_joining_a_lake_diagonally": 0,
        "river_links_through_a_water_corner": 0,
        "edges": {"divide": 0, "open_water": 0, "boundary": 0},
        "edges_with_a_portal": 0, "edges_with_two_water_bodies": 0,
        "edge_segments_below_bound": 0, "edge_heights_not_finite": 0,
        "max_step_between_edge_segments_m": 0.0,
    }
    for y in range(tiles.height):
        for x in range(tiles.width):
            link = tiles.link(x, y)
            if link is None:
                continue
            report["links"][link.kind] += 1
            report["diagonal_links"] += link.diagonal
            record = record_for_link(tiles, link)
            carried = record.links if isinstance(record, Corner) else (record.link,)
            report["links_missing_from_their_record"] += link not in carried
            source_level = float(water_levels[y, x])
            receiver_level = float(water_levels[link.receiver[1], link.receiver[0]])
            if link.kind == RIVER:
                report["river_levels_not_strictly_between"] += not (
                    receiver_level < link.level_m < source_level)
                if isinstance(record, Corner) and record.water_level_m is not None:
                    report["river_links_through_a_water_corner"] += 1
            else:
                body_level = source_level if link.kind == LAKE_OUTLET else receiver_level
                report["water_links_not_at_body_level"] += link.level_m != body_level

    touches_land = np.zeros((tiles.height + 1, tiles.width), dtype=bool)
    for dy in (0, 1):
        for dx in (0, 1):
            touches_land[dy:tiles.height + dy] |= np.roll(land, dx, axis=1)
    for y, x in np.argwhere(touches_land):
        corner = tiles.corner(int(x), int(y))
        report["corners"] += 1
        report["corners_with_a_link"] += bool(corner.links)
        report["corners_with_crossing_links"] += len(corner.links) > 1
        report["corners_with_two_water_bodies"] += corner.water_conflict
        report["corners_joining_a_lake_diagonally"] += corner.lake_diagonal_join

    def check(edge: Edge) -> None:
        report["edges"][edge.kind] += 1
        report["edges_with_two_water_bodies"] += edge.water_conflict
        heights = np.asarray(edge.heights_m)
        report["edge_heights_not_finite"] += not np.all(np.isfinite(heights))
        if edge.kind == "open_water":
            return
        report["edges_with_a_portal"] += edge.link is not None
        dry = np.ones(heights.size, dtype=bool)
        if edge.link is not None:
            dry[edge.link.segment] = False
        report["edge_segments_below_bound"] += int(
            (heights[dry] < edge.lower_bound_m + EDGE_CLEARANCE_M - 1e-9).sum())
        report["max_step_between_edge_segments_m"] = max(
            report["max_step_between_edge_segments_m"], float(np.abs(np.diff(heights)).max()))

    west_land = np.roll(land, 1, axis=1)
    for y, x in np.argwhere(land | west_land):
        check(tiles.edge("v", int(x), int(y)))
    horizontal = np.zeros((tiles.height + 1, tiles.width), dtype=bool)
    horizontal[:tiles.height] |= land
    horizontal[1:] |= land
    for y, x in np.argwhere(horizontal):
        check(tiles.edge("h", int(x), int(y)))
    return report
