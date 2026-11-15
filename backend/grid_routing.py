"""Shared cost-grid routing for network experiments and comparisons."""

from heapq import heappop, heappush
from math import hypot

import numpy as np


def grid_search(topology, rates, starts, max_hours, targets=None):
    """Dijkstra on feasible cells, with no diagonal corner cutting or N/S wrap."""
    distances, parents, owners = {}, {}, {}
    queue = []
    for cell, owner in starts:
        if np.isfinite(rates[cell[1], cell[0]]) and cell not in distances:
            distances[cell] = 0.0
            parents[cell] = None
            owners[cell] = owner
            heappush(queue, (0.0, owner, cell))
    remaining = None if targets is None else set(targets)
    while queue:
        cost, owner, cell = heappop(queue)
        if cost != distances.get(cell) or owner != owners[cell]:
            continue
        if remaining is not None:
            remaining.discard(cell)
            if not remaining:
                break
        x, y = cell
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1),
                       (-1, -1), (-1, 1), (1, -1), (1, 1)):
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None or not np.isfinite(rates[neighbor[1], neighbor[0]]):
                continue
            if dx and dy:
                side_a = topology.neighbor_cell(x, y, dx, 0)
                side_b = topology.neighbor_cell(x, y, 0, dy)
                if side_a is None or side_b is None or not (
                    np.isfinite(rates[side_a[1], side_a[0]])
                    and np.isfinite(rates[side_b[1], side_b[0]])
                ):
                    continue
            length = hypot(dx * topology.cell_width_km, dy * topology.cell_height_km)
            next_cost = cost + length * (rates[y, x] + rates[neighbor[1], neighbor[0]]) / 2
            if next_cost > max_hours or next_cost >= distances.get(neighbor, np.inf) - 1e-9:
                continue
            distances[neighbor], parents[neighbor], owners[neighbor] = next_cost, cell, owner
            heappush(queue, (next_cost, owner, neighbor))
    return distances, parents, owners
