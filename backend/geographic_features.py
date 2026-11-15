"""Deterministic overworld feature identities derived from the coarse physical grid."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from heapq import heappop, heappush

import numpy as np

from .surface_classes import SURFACE_LAND, SURFACE_OCEAN
from .topology import CylindricalTopology


CATALOGUE_VERSION = "2.2.0"
CONTINENT_MIN_AREA_KM2 = 1_000_000


@dataclass(frozen=True)
class GeographicFeature:
    id: str
    kind: str
    x_index: int
    y_index: int
    area_km2: float | None = None
    length_km: float | None = None
    cell_count: int = 0
    source_ids: tuple[int, ...] = ()
    parent_id: str | None = None

    def export(self) -> dict:
        return asdict(self)


@dataclass
class FeatureCatalogue:
    features: list[GeographicFeature]
    landmass_index: np.ndarray
    ocean_index: np.ndarray
    sea_index: np.ndarray
    mountain_index: np.ndarray
    region_index: np.ndarray
    landmass_ids: list[str]
    ocean_ids: list[str | None]
    sea_ids: list[str | None]
    mountain_ids: list[str | None]
    region_ids: list[str]
    river_by_segment: dict[int, str]

    def export(self) -> dict:
        return {
            "version": CATALOGUE_VERSION,
            "features": [feature.export() for feature in self.features],
            "landmass_ids": self.landmass_ids,
            "ocean_ids": self.ocean_ids,
            "sea_ids": self.sea_ids,
            "mountain_ids": self.mountain_ids,
            "region_ids": self.region_ids,
            "river_by_segment": {str(k): v for k, v in self.river_by_segment.items()},
        }


def _components(mask: np.ndarray, topology: CylindricalTopology) -> tuple[np.ndarray, list[list[int]]]:
    """Four-connected components, including the cylindrical east-west seam."""
    h, w = mask.shape
    labels = np.full((h, w), -1, dtype=np.int32)
    groups: list[list[int]] = []
    for start in np.flatnonzero(mask.ravel()):
        start = int(start)
        sy, sx = divmod(start, w)
        if labels[sy, sx] >= 0:
            continue
        number = len(groups)
        labels[sy, sx] = number
        cells = []
        queue = deque([start])
        while queue:
            index = queue.popleft()
            cells.append(index)
            y, x = divmod(index, w)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if mask[ny, nx] and labels[ny, nx] < 0:
                    labels[ny, nx] = number
                    queue.append(ny * w + nx)
        groups.append(cells)
    return labels, groups


def _representative(cells: list[int], width: int) -> tuple[int, int]:
    # A member cell is preferable to a centroid that can fall in water or on
    # the wrong side of the cylindrical seam.
    y, x = divmod(sorted(cells)[len(cells) // 2], width)
    return x, y


def _whole_rivers(segments) -> tuple[dict[int, str], list[GeographicFeature]]:
    """Continue a river through the strongest incoming branch at each junction."""
    by_id = {segment.id: segment for segment in segments}
    incoming: dict[int, list] = defaultdict(list)
    outgoing: dict[int, list] = defaultdict(list)
    for segment in segments:
        incoming[segment.downstream_node_id].append(segment)
        outgoing[segment.upstream_node_id].append(segment)
    parent = {segment.id: segment.id for segment in segments}

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    for node, upstream in incoming.items():
        downstream = outgoing.get(node, [])
        if len(downstream) != 1:
            continue
        main = max(upstream, key=lambda s: (s.max_discharge_m3_s, s.length_km, -s.id))
        parent[find(main.id)] = find(downstream[0].id)

    groups: dict[int, list] = defaultdict(list)
    for segment in segments:
        groups[find(segment.id)].append(segment)
    mapping = {}
    features = []
    for group in sorted(groups.values(), key=lambda g: min(s.id for s in g)):
        anchor = min(s.id for s in group)
        feature_id = f"river:{anchor}"
        for segment in group:
            mapping[segment.id] = feature_id
        all_cells = [cell for segment in group for cell in segment.cells]
        if not all_cells:
            continue
        x, y = all_cells[len(all_cells) // 2]
        features.append(GeographicFeature(
            feature_id, "river", x, y,
            length_km=sum(s.length_km for s in group),
            cell_count=len(set(all_cells)), source_ids=tuple(sorted(s.id for s in group)),
        ))
    return mapping, features


def _physical_regions(
    land_labels: np.ndarray, land_groups: list[list[int]], elevation: np.ndarray,
    topology: CylindricalTopology, landmass_ids: list[str], cell_area: float,
) -> tuple[np.ndarray, list[str], list[GeographicFeature]]:
    """Partition broad connected landmasses along terrain-sensitive land paths."""
    h, w = land_labels.shape
    labels = np.full((h, w), -1, dtype=np.int32)
    best = np.full((h, w), np.inf, dtype=np.float64)
    ids: list[str] = []
    seeds: list[tuple[int, int, str]] = []
    for landmass, cells in enumerate(land_groups):
        area = len(cells) * cell_area
        count = min(10, max(1, round(area / 2_000_000)))
        if count < 2:
            continue
        flat = np.asarray(cells, dtype=np.int32)
        xs, ys = flat % w, flat // w
        chosen = [int(flat[len(flat) // 2])]
        nearest = np.full(len(flat), np.inf)
        for _ in range(1, min(count, len(flat))):
            sy, sx = divmod(chosen[-1], w)
            dx = np.abs(xs - sx)
            dx = np.minimum(dx, w - dx) * topology.cell_width_km
            dy = (ys - sy) * topology.cell_height_km
            nearest = np.minimum(nearest, dx * dx + dy * dy)
            chosen.append(int(flat[int(np.argmax(nearest))]))
        queue: list[tuple[float, int, int]] = []
        for seed in chosen:
            number = len(ids)
            feature_id = f"region:{seed}"
            ids.append(feature_id)
            seeds.append((seed, landmass, feature_id))
            y, x = divmod(seed, w)
            best[y, x] = 0.0
            heappush(queue, (0.0, number, seed))
        while queue:
            cost, number, index = heappop(queue)
            y, x = divmod(index, w)
            if cost > best[y, x] or labels[y, x] >= 0:
                continue
            labels[y, x] = number
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if land_labels[ny, nx] != landmass or labels[ny, nx] >= 0:
                    continue
                relief = abs(float(elevation[y, x]) - float(elevation[ny, nx]))
                distance = topology.cell_width_km if dx else topology.cell_height_km
                next_cost = cost + distance * (1 + min(3.0, relief / 600.0))
                if next_cost < best[ny, nx]:
                    best[ny, nx] = next_cost
                    heappush(queue, (next_cost, number, ny * w + nx))
    counts = np.bincount(labels[labels >= 0], minlength=len(ids))
    features = []
    for number, (seed, landmass, feature_id) in enumerate(seeds):
        y, x = divmod(seed, w)
        features.append(GeographicFeature(
            feature_id, "region", x, y, area_km2=int(counts[number]) * cell_area,
            cell_count=int(counts[number]), parent_id=landmass_ids[landmass],
        ))
    return labels, ids, features


def _marine_clearance(surface: np.ndarray, topology: CylindricalTopology) -> np.ndarray:
    """Water-cell distance from the nearest land or lake, across water."""
    h, w = surface.shape
    distance = np.full((h, w), h + w, dtype=np.int32)
    queue = deque()
    for index in np.flatnonzero(surface.ravel() != SURFACE_OCEAN):
        y, x = divmod(int(index), w)
        distance[y, x] = 0
        queue.append(int(index))
    while queue:
        index = queue.popleft()
        y, x = divmod(index, w)
        next_distance = distance[y, x] + 1
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            if next_distance < distance[ny, nx]:
                distance[ny, nx] = next_distance
                queue.append(ny * w + nx)
    return distance


def _deep_cores(
    core: list[int], elevation: np.ndarray, topology: CylindricalTopology,
    cell_area: float, sea_level_m: float,
) -> list[list[int]]:
    """Find substantial deep areas within one broad-water core."""
    area = len(core) * cell_area
    if area < 2_000_000:
        return [core]
    h, w = elevation.shape
    flat = np.asarray(core, dtype=np.int32)
    depth = sea_level_m - elevation.ravel()[flat]
    minimum_area = max(100_000, min(500_000, area * .012))
    shallow_depth = float(np.quantile(depth, .25))
    for quantile in (.55, .68, .8):
        threshold = float(np.quantile(depth, quantile))
        if threshold < max(500, shallow_depth + 300):
            continue
        mask = np.zeros((h, w), dtype=bool)
        mask.ravel()[flat[depth >= threshold]] = True
        _, found = _components(mask, topology)
        eligible = [group for group in found if len(group) * cell_area >= minimum_area]
        eligible.sort(key=lambda group: (-len(group), min(group)))
        if len(eligible) >= 2:
            return eligible[:6]
    return [core]


def _water_basins(
    surface: np.ndarray, elevation: np.ndarray, topology: CylindricalTopology,
    cell_area: float, sea_level_m: float,
) -> tuple[np.ndarray, list[list[int]], np.ndarray]:
    """Partition marine water from broad cores, deep floors, and narrow necks."""
    h, w = surface.shape
    water = surface == SURFACE_OCEAN
    components, groups = _components(water, topology)
    clearance = _marine_clearance(surface, topology)
    core_clearance = max(2, round(100 / min(topology.cell_width_km, topology.cell_height_km)))
    _, wide_cores = _components(water & (clearance >= core_clearance), topology)
    core_members: dict[int, list[list[int]]] = defaultdict(list)
    minimum_core_cells = max(4, int(np.ceil(7_500 / cell_area)))
    for core in wide_cores:
        if len(core) >= minimum_core_cells:
            core_members[int(components.ravel()[core[0]])].append(core)

    labels = np.full((h, w), -1, dtype=np.int32)
    next_basin = 0
    for component, cells in enumerate(groups):
        broad = core_members[component]
        if not broad:
            broad = [cells]
        seeds = [seed for core in broad for seed in _deep_cores(
            core, elevation, topology, cell_area, sea_level_m,
        )]
        if len(seeds) == 1:
            labels.ravel()[cells] = next_basin
            next_basin += 1
            continue
        best = np.full((h, w), np.inf, dtype=np.float64)
        owner = np.full((h, w), -1, dtype=np.int32)
        queue: list[tuple[float, int, int]] = []
        for number, seed in enumerate(seeds):
            for index in seed:
                y, x = divmod(index, w)
                best[y, x] = 0.0
                heappush(queue, (0.0, number, index))
        while queue:
            cost, number, index = heappop(queue)
            y, x = divmod(index, w)
            if cost > best[y, x] or owner[y, x] >= 0:
                continue
            owner[y, x] = number
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if components[ny, nx] != component or owner[ny, nx] >= 0:
                    continue
                distance = topology.cell_width_km if dx else topology.cell_height_km
                seabed = max(float(elevation[y, x]), float(elevation[ny, nx]))
                shallow = max(0.0, (seabed - sea_level_m + 3500.0) / 2500.0)
                neck = max(0.0, (core_clearance - min(clearance[y, x], clearance[ny, nx])) / core_clearance)
                next_cost = cost + distance * (1.0 + 2.5 * shallow + 2.0 * neck)
                if next_cost < best[ny, nx]:
                    best[ny, nx] = next_cost
                    heappush(queue, (next_cost, number, ny * w + nx))
        for number in range(len(seeds)):
            basin_cells = [index for index in cells if owner.ravel()[index] == number]
            if basin_cells:
                labels.ravel()[basin_cells] = next_basin
                next_basin += 1

    # Drop divisions too small to support a geographic name by joining them
    # across their longest shared water boundary. Isolated waters stay intact.
    minimum_basin_area = max(50_000, min(250_000, water.sum() * cell_area * .001))
    while True:
        counts = np.bincount(labels[labels >= 0])
        small = [int(number) for number in np.flatnonzero(counts)
                 if counts[number] * cell_area < minimum_basin_area]
        changed = False
        for number in small:
            cells = np.flatnonzero(labels.ravel() == number)
            neighbors: dict[int, int] = defaultdict(int)
            for index in cells:
                y, x = divmod(int(index), w)
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    neighbor = topology.neighbor_cell(x, y, dx, dy)
                    if neighbor is not None:
                        nx, ny = neighbor
                        other = int(labels[ny, nx])
                        if other >= 0 and other != number:
                            neighbors[other] += 1
            if neighbors:
                target = max(neighbors, key=lambda other: (neighbors[other], counts[other], -other))
                labels.ravel()[cells] = target
                changed = True
        if not changed:
            break
    basins = [group for _, group in sorted(
        ((int(number), np.flatnonzero(labels.ravel() == number).tolist())
         for number in np.unique(labels[labels >= 0])), key=lambda pair: pair[0],
    )]
    for number, cells in enumerate(basins):
        labels.ravel()[cells] = number
    return labels, basins, clearance


def _basin_kinds(
    labels: np.ndarray, basins: list[list[int]], clearance: np.ndarray,
    topology: CylindricalTopology, cell_area: float,
) -> list[str | None]:
    """Call broad open basins oceans and smaller or neck-enclosed ones seas."""
    if not basins:
        return []
    h, w = labels.shape
    total_area = sum(map(len, basins)) * cell_area
    ocean_minimum = max(2_000_000, total_area * .06)
    largest = max(range(len(basins)), key=lambda number: len(basins[number]))
    kinds: list[str | None] = []
    for number, cells in enumerate(basins):
        area = len(cells) * cell_area
        border_width = 0
        has_neighbor = False
        for index in cells:
            y, x = divmod(index, w)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                other = int(labels[ny, nx])
                if other >= 0 and other != number:
                    has_neighbor = True
                    border_width = max(border_width, min(int(clearance[y, x]), int(clearance[ny, nx])))
        narrow_border = has_neighbor and 2 * border_width * min(
            topology.cell_width_km, topology.cell_height_km,
        ) <= 200
        if area < 25_000:
            kinds.append(None)
        elif len(basins) == 1 and area >= ocean_minimum:
            kinds.append(None)  # The connected world ocean is only a parent concept.
        elif area >= ocean_minimum and (area >= 2 * ocean_minimum or not narrow_border):
            kinds.append("ocean")
        elif number == largest and area >= ocean_minimum:
            kinds.append("ocean")
        else:
            kinds.append("sea")
    return kinds


def extract_geographic_features(world) -> FeatureCatalogue:
    topology = world.topology
    surface = world.hydrology.surface_class_code
    h, w = surface.shape
    cell_area = topology.cell_width_km * topology.cell_height_km
    features: list[GeographicFeature] = []
    landmass_ids = []
    ocean_ids = []
    sea_ids: list[str | None] = []
    mountain_ids: list[str | None] = []

    land_labels, land_groups = _components(surface == SURFACE_LAND, topology)
    for number, cells in enumerate(land_groups):
        x, y = _representative(cells, w)
        area = len(cells) * cell_area
        kind = "continent" if area >= CONTINENT_MIN_AREA_KM2 else "island"
        feature_id = f"landmass:{min(cells)}"
        landmass_ids.append(feature_id)
        features.append(GeographicFeature(feature_id, kind, x, y, area_km2=area, cell_count=len(cells)))

    region_labels, region_ids, regions = _physical_regions(
        land_labels, land_groups, world.elevation.elevation_m,
        topology, landmass_ids, cell_area,
    )
    features.extend(regions)

    basin_labels, basin_groups, clearance = _water_basins(
        surface, world.elevation.elevation_m, topology, cell_area,
        world.config.landscape_foundation.elevation.sea_level_m,
    )
    kinds = _basin_kinds(basin_labels, basin_groups, clearance, topology, cell_area)
    ocean_labels = np.full((h, w), -1, dtype=np.int32)
    sea_labels = np.full((h, w), -1, dtype=np.int32)
    retained_seas = []
    for cells, kind in zip(basin_groups, kinds):
        if kind is None:
            # Keep a lookup index for unnamed water so every cell is covered.
            number = len(ocean_ids)
            ocean_ids.append(None)
            ocean_labels.ravel()[cells] = number
            continue
        x, y = _representative(cells, w)
        feature_id = f"{kind}:{min(cells)}"
        if kind == "ocean":
            number = len(ocean_ids)
            ocean_ids.append(feature_id)
            ocean_labels.ravel()[cells] = number
            features.append(GeographicFeature(
                feature_id, kind, x, y,
                area_km2=len(cells) * cell_area, cell_count=len(cells),
            ))
        else:
            number = len(sea_ids)
            sea_ids.append(feature_id)
            sea_labels.ravel()[cells] = number
            retained_seas.append((feature_id, x, y, len(cells), cells))
    for feature_id, x, y, count, cells in retained_seas:
        neighbors: dict[int, int] = defaultdict(int)
        for index in cells:
            cy, cx = divmod(index, w)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                neighbor = topology.neighbor_cell(cx, cy, dx, dy)
                if neighbor is not None:
                    nx, ny = neighbor
                    basin = int(ocean_labels[ny, nx])
                    if basin >= 0:
                        neighbors[basin] += 1
        parent = ocean_ids[max(neighbors, key=lambda number: (neighbors[number], -number))] if neighbors else None
        features.append(GeographicFeature(
            feature_id, "sea", x, y, area_km2=count * cell_area,
            cell_count=count, parent_id=parent,
        ))

    for lake in world.hydrology.lakes:
        cells = np.flatnonzero(world.hydrology.lake_id.ravel() == lake.id)
        if len(cells) == 0:
            continue
        x, y = _representative(cells.tolist(), w)
        features.append(GeographicFeature(
            f"lake:{lake.id}", "lake", x, y,
            area_km2=lake.area_km2, cell_count=len(cells), source_ids=(lake.id,),
        ))

    river_mapping, rivers = _whole_rivers(world.hydrology.river_segments)
    features.extend(rivers)

    # A high-elevation connected component is a coarse range candidate. The
    # threshold is deliberately simple and the exported kind says "range" only
    # when several cells form a continuous highland.
    highland = (surface == SURFACE_LAND) & (world.elevation.elevation_m >= 1500)
    mountain_labels, mountain_groups = _components(highland, topology)
    for number, cells in enumerate(mountain_groups):
        if len(cells) < 3:
            mountain_labels.ravel()[cells] = -1
            mountain_ids.append(None)
            continue
        x, y = _representative(cells, w)
        feature_id = f"range:{min(cells)}"
        mountain_ids.append(feature_id)
        features.append(GeographicFeature(
            feature_id, "mountain_range", x, y,
            area_km2=len(cells) * cell_area, cell_count=len(cells),
        ))

    return FeatureCatalogue(features, land_labels, ocean_labels, sea_labels, mountain_labels,
                            region_labels, landmass_ids, ocean_ids, sea_ids, mountain_ids,
                            region_ids, river_mapping)
