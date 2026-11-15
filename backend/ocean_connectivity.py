"""Ocean components on the cylindrical world grid."""
from __future__ import annotations

from collections import deque

import numpy as np

from .topology import CylindricalTopology


_NEIGHBORS = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0),
              (-1, 1), (0, 1), (1, 1))


def connected_ocean(
    topology: CylindricalTopology, elevation_m: np.ndarray, sea_level_m: float,
) -> np.ndarray:
    """Return below-sea cells connected to an open polar boundary.

    East and west wrap. Enclosed low components are deliberately excluded; a
    world with no low polar cells has no declared ocean source.
    """
    below_sea = elevation_m < sea_level_m
    height, width = below_sea.shape
    ocean = np.zeros_like(below_sea)
    queue = deque()
    for y in (0, height - 1):
        for x in range(width):
            if below_sea[y, x] and not ocean[y, x]:
                ocean[y, x] = True
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for dx, dy in _NEIGHBORS:
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            if below_sea[ny, nx] and not ocean[ny, nx]:
                ocean[ny, nx] = True
                queue.append((nx, ny))
    return ocean
