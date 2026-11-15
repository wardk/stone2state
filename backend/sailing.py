"""Physical, directional opportunity to traverse the coarse ocean-cell graph.

Routes are calculated from existing cell fields; no all-pairs or eight-direction
cost field is materialized. Costs are relative km-equivalent difficulty, not time.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from heapq import heappop, heappush
from math import hypot, isfinite
from typing import TYPE_CHECKING, Iterable

import numpy as np

from .generation_result import StageContract, timed_generation
from .surface_classes import SURFACE_LAND, SURFACE_OCEAN
from .topology import CylindricalTopology

if TYPE_CHECKING:
    from .resource_potential import ResourcePotentialLayer
    from .world import ClimateLayer, HydrologyLayer


_STEPS = ((-1, 0), (1, 0), (0, -1), (0, 1),
          (-1, -1), (1, -1), (-1, 1), (1, 1))
_CARDINAL = _STEPS[:4]
_TOLERANCE = 1e-9


@dataclass(frozen=True)
class SailingConfig:
    wind_influence: float = 0.3

    def validate(self) -> None:
        if not isfinite(self.wind_influence) or not 0 <= self.wind_influence < 1:
            raise ValueError("wind_influence must be finite and in [0, 1)")


@dataclass(frozen=True)
class SailingMove:
    origin: tuple[int, int]
    destination: tuple[int, int]
    distance_km: float
    wind_alignment: float
    multiplier: float
    difficulty_km_equivalent: float


@dataclass(frozen=True)
class SailingRoute:
    status: str  # found, invalid_endpoint, disconnected, or limit_exceeded
    origin: tuple[int, int]
    destination: tuple[int, int]
    wind_aware: bool
    departure_ocean_cell: tuple[int, int] | None = None
    arrival_ocean_cell: tuple[int, int] | None = None
    departure_access_km: float | None = None
    arrival_access_km: float | None = None
    departure_harbour_index: float | None = None
    arrival_harbour_index: float | None = None
    open_water_distance_km: float | None = None
    open_water_difficulty_km_equivalent: float | None = None
    path: tuple[tuple[int, int], ...] | None = None
    moves: tuple[SailingMove, ...] | None = None


@dataclass(frozen=True)
class SailingLayer:
    """Lean generated cell layer backed by read-only views of upstream arrays."""

    topology: CylindricalTopology
    config: SailingConfig
    ocean_mask: np.ndarray
    land_mask: np.ndarray
    wind_x: np.ndarray
    wind_y: np.ndarray
    sheltered_harbour: np.ndarray
    ocean_component: np.ndarray

    @cached_property
    def _bulk_move_costs(self) -> np.ndarray:
        """On-demand vectorized cache for many-target searches, absent in ordinary generation."""
        ocean, topology = self.ocean_mask, self.topology
        costs = np.empty((len(_STEPS), *ocean.shape), dtype=np.float64)
        for index, (dx, dy) in enumerate(_STEPS):
            rolled = np.roll(ocean, (-dy, -dx), axis=(0, 1))
            valid = ocean & rolled
            if dy > 0:
                valid[-dy:, :] = False
            elif dy < 0:
                valid[:-dy, :] = False
            if dx and dy:
                valid &= np.roll(ocean, -dx, axis=1)
                valid &= np.roll(ocean, -dy, axis=0)
            length = hypot(dx * topology.cell_width_km, dy * topology.cell_height_km)
            wx = (self.wind_x + np.roll(self.wind_x, (-dy, -dx), axis=(0, 1))) / 2
            wy = (self.wind_y + np.roll(self.wind_y, (-dy, -dx), axis=(0, 1))) / 2
            magnitude = np.hypot(wx, wy)
            numerator = dx * topology.cell_width_km * wx + dy * topology.cell_height_km * wy
            alignment = np.divide(numerator, length * magnitude,
                                  out=np.zeros_like(magnitude), where=magnitude > _TOLERANCE)
            costs[index] = np.where(valid, length * (1 - self.config.wind_influence
                                                    * np.clip(alignment, -1, 1)), np.inf)
        costs.flags.writeable = False
        return costs

    def coastal_access(self, coast: tuple[int, int]) -> tuple[tuple[tuple[int, int], float], ...]:
        x, y = coast
        if not (0 <= x < self.topology.grid_width and 0 <= y < self.topology.grid_height):
            return ()
        if not self.land_mask[y, x]:
            return ()
        access = []
        for dx, dy in _CARDINAL:
            cell = self.topology.neighbor_cell(x, y, dx, dy)
            if cell is not None and self.ocean_mask[cell[1], cell[0]]:
                access.append((cell, hypot(dx * self.topology.cell_width_km,
                                            dy * self.topology.cell_height_km)))
        return tuple(sorted(access))

    def _valid_neighbor(self, x: int, y: int, dx: int, dy: int) -> tuple[int, int] | None:
        cell = self.topology.neighbor_cell(x, y, dx, dy)
        if cell is None or not self.ocean_mask[cell[1], cell[0]]:
            return None
        if dx and dy:
            a = self.topology.neighbor_cell(x, y, dx, 0)
            b = self.topology.neighbor_cell(x, y, 0, dy)
            if (a is None or b is None or not self.ocean_mask[a[1], a[0]]
                    or not self.ocean_mask[b[1], b[0]]):
                return None
        return cell

    def move(self, origin: tuple[int, int], dx: int, dy: int, *, wind_aware: bool = True) -> SailingMove | None:
        x, y = origin
        if not self.ocean_mask[y, x]:
            return None
        destination = self._valid_neighbor(x, y, dx, dy)
        if destination is None:
            return None
        length = hypot(dx * self.topology.cell_width_km, dy * self.topology.cell_height_km)
        if wind_aware:
            wx = float(self.wind_x[y, x] + self.wind_x[destination[1], destination[0]]) / 2
            wy = float(self.wind_y[y, x] + self.wind_y[destination[1], destination[0]]) / 2
            magnitude = hypot(wx, wy)
            alignment = 0.0 if magnitude <= _TOLERANCE else max(-1.0, min(1.0, (
                (dx * self.topology.cell_width_km * wx + dy * self.topology.cell_height_km * wy)
                / (length * magnitude)
            )))
        else:
            alignment = 0.0
        multiplier = 1 - self.config.wind_influence * alignment if wind_aware else 1.0
        return SailingMove(origin, destination, length, alignment, multiplier, length * multiplier)

    def _search(self, origin: tuple[int, int], destinations: Iterable[tuple[int, int]], *,
                wind_aware: bool, max_difficulty: float | None = None):
        starts = self.coastal_access(origin)
        targets = {coast: self.coastal_access(coast) for coast in destinations}
        target_cells = {cell for accesses in targets.values() for cell, _ in accesses}
        bulk_costs = self._bulk_move_costs if len(targets) > 20 else None
        distance: dict[tuple[int, int], float] = {}
        length: dict[tuple[int, int], float] = {}
        parents: dict[tuple[int, int], tuple[tuple[int, int], SailingMove] | None] = {}
        source: dict[tuple[int, int], tuple[int, int]] = {}
        queue = []
        for cell, access_km in starts:
            distance[cell], length[cell], parents[cell], source[cell] = access_km, 0.0, None, cell
            heappush(queue, (access_km, 0.0, cell))
        settled = set()
        while queue and target_cells:
            cost, path_length, cell = heappop(queue)
            if (cell in settled or cost > distance.get(cell, float("inf")) + _TOLERANCE
                    or path_length > length.get(cell, float("inf")) + _TOLERANCE):
                continue
            if max_difficulty is not None and cost > max_difficulty + _TOLERANCE:
                break
            settled.add(cell)
            target_cells.discard(cell)
            for index, (dx, dy) in enumerate(_STEPS):
                if bulk_costs is None:
                    move = self.move(cell, dx, dy, wind_aware=wind_aware)
                    if move is None:
                        continue
                    neighbor = move.destination
                    step_cost = move.difficulty_km_equivalent
                    step_length = move.distance_km
                else:
                    step_cost = float(bulk_costs[index, cell[1], cell[0]])
                    if not isfinite(step_cost):
                        continue
                    neighbor = self.topology.neighbor_cell(cell[0], cell[1], dx, dy)
                    step_length = hypot(dx * self.topology.cell_width_km, dy * self.topology.cell_height_km)
                    if not wind_aware:
                        step_cost = step_length
                    move = None
                if neighbor in settled:
                    continue
                next_cost = cost + step_cost
                next_length = path_length + step_length
                if max_difficulty is not None and next_cost > max_difficulty + _TOLERANCE:
                    continue
                old = distance.get(neighbor, float("inf"))
                if next_cost < old - _TOLERANCE or (
                    abs(next_cost - old) <= _TOLERANCE and
                    (next_length, source[cell], cell) <
                    (length.get(neighbor, float("inf")),
                     source.get(neighbor, (float("inf"), float("inf"))),
                     parents[neighbor][0] if parents.get(neighbor) else (float("inf"), float("inf")))
                ):
                    if move is None:
                        move = self.move(cell, dx, dy, wind_aware=wind_aware)
                    distance[neighbor] = next_cost
                    length[neighbor] = next_length
                    parents[neighbor] = (cell, move)
                    source[neighbor] = source[cell]
                    heappush(queue, (next_cost, next_length, neighbor))
        return starts, targets, settled, distance, length, parents, source

    def routes_from(self, origin: tuple[int, int], destinations: Iterable[tuple[int, int]], *,
                    wind_aware: bool = True, include_path: bool = False,
                    include_moves: bool = False, max_difficulty: float | None = None
                    ) -> dict[tuple[int, int], SailingRoute]:
        destinations = tuple(dict.fromkeys(destinations))
        starts, targets, settled, distance, length, parents, source = self._search(
            origin, destinations, wind_aware=wind_aware, max_difficulty=max_difficulty)
        result = {}
        origin_valid = bool(starts)
        start_components = {int(self.ocean_component[y, x]) for (x, y), _ in starts}
        for coast in destinations:
            access = targets[coast]
            kwargs = dict(origin=origin, destination=coast, wind_aware=wind_aware)
            if not origin_valid or not access:
                result[coast] = SailingRoute("invalid_endpoint", **kwargs)
                continue
            reached = [
                (distance[cell] + km, length[cell], cell, km)
                for cell, km in access if cell in settled
                and (max_difficulty is None or distance[cell] + km <= max_difficulty + _TOLERANCE)
            ]
            if not reached:
                connected = any(int(self.ocean_component[y, x]) in start_components for (x, y), _ in access)
                result[coast] = SailingRoute("limit_exceeded" if connected else "disconnected", **kwargs)
                continue
            _, _, goal, arrival_km = min(reached)
            ocean_path = [goal]
            moves = []
            cursor = goal
            while parents[cursor] is not None:
                previous, move = parents[cursor]
                moves.append(move)
                ocean_path.append(previous)
                cursor = previous
            ocean_path.reverse()
            moves.reverse()
            departure_km = dict(starts)[source[goal]]
            result[coast] = SailingRoute(
                "found", **kwargs, departure_ocean_cell=source[goal], arrival_ocean_cell=goal,
                departure_access_km=departure_km, arrival_access_km=arrival_km,
                departure_harbour_index=float(self.sheltered_harbour[origin[1], origin[0]]),
                arrival_harbour_index=float(self.sheltered_harbour[coast[1], coast[0]]),
                open_water_distance_km=length[goal],
                open_water_difficulty_km_equivalent=distance[goal] - departure_km,
                path=tuple(ocean_path) if include_path else None,
                moves=tuple(moves) if include_moves else None,
            )
        return result

    def route(self, origin: tuple[int, int], destination: tuple[int, int], *,
              wind_aware: bool = True, include_path: bool = False,
              include_moves: bool = False, max_difficulty: float | None = None) -> SailingRoute:
        return self.routes_from(origin, (destination,), wind_aware=wind_aware,
                                include_path=include_path, include_moves=include_moves,
                                max_difficulty=max_difficulty)[destination]


def _components(ocean: np.ndarray, topology: CylindricalTopology) -> np.ndarray:
    labels = np.full(ocean.shape, -1, dtype=np.int32)
    next_id = 0
    for y, x in np.argwhere(ocean):
        x, y = int(x), int(y)
        if labels[y, x] >= 0:
            continue
        labels[y, x] = next_id
        queue = [(x, y)]
        for cx, cy in queue:
            for dx, dy in _STEPS:
                neighbor = topology.neighbor_cell(cx, cy, dx, dy)
                if neighbor is None or not ocean[neighbor[1], neighbor[0]] or labels[neighbor[1], neighbor[0]] >= 0:
                    continue
                if dx and dy:
                    a = topology.neighbor_cell(cx, cy, dx, 0)
                    b = topology.neighbor_cell(cx, cy, 0, dy)
                    if not ocean[a[1], a[0]] or not ocean[b[1], b[0]]:
                        continue
                labels[neighbor[1], neighbor[0]] = next_id
                queue.append(neighbor)
        next_id += 1
    labels.flags.writeable = False
    return labels


CONTRACT = StageContract(
    "sailing", produces=("sailing",),
    reads=("hydrology.surface_class_code", "climate.wind_x", "climate.wind_y",
           "resource_potential.by_resource"),
    source="backend.sailing.generate_sailing",
)


def generate_sailing(config: SailingConfig, topology: CylindricalTopology,
                     hydrology: HydrologyLayer, climate: ClimateLayer,
                     resources: ResourcePotentialLayer) -> SailingLayer:
    config.validate()
    surface = hydrology.surface_class_code
    ocean = surface == SURFACE_OCEAN
    land = surface == SURFACE_LAND
    wx, wy = climate.wind_x, climate.wind_y
    harbour = resources.by_resource["sheltered_harbour"]
    for values in (ocean, land, wx, wy, harbour):
        if values.shape != ocean.shape:
            raise ValueError("sailing inputs must have the same cell shape")
    if not np.all(np.isfinite(wx)) or not np.all(np.isfinite(wy)):
        raise ValueError("wind vectors must be finite")
    # Read-only views avoid duplicating large upstream fields while preventing
    # mutation through the sailing layer.
    readonly = []
    for values in (ocean, land, wx, wy, harbour):
        view = values.view()
        view.flags.writeable = False
        readonly.append(view)
    return SailingLayer(topology, config, *readonly, _components(ocean, topology))


build_sailing = timed_generation("sailing_generation_seconds")(generate_sailing)
