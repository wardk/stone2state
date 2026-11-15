from __future__ import annotations

from dataclasses import dataclass
from math import hypot, nextafter


@dataclass(frozen=True)
class CylindricalTopology:
    width_km: float
    height_km: float
    grid_width: int
    grid_height: int

    def wrap_x(self, x: float) -> float:
        return x % self.width_km

    def delta_x(self, x1: float, x2: float) -> float:
        """Shortest signed displacement from x1 to x2."""
        return (x2 - x1 + self.width_km / 2) % self.width_km - self.width_km / 2

    def distance(self, a: tuple[float, float], b: tuple[float, float]) -> float:
        return hypot(self.delta_x(a[0], b[0]), b[1] - a[1])

    def neighbor_cell(self, x: int, y: int, dx: int, dy: int) -> tuple[int, int] | None:
        ny = y + dy
        if ny < 0 or ny >= self.grid_height:
            return None
        return ((x + dx) % self.grid_width, ny)

    @property
    def cell_width_km(self) -> float:
        return self.width_km / self.grid_width

    @property
    def cell_height_km(self) -> float:
        return self.height_km / self.grid_height

    def cell_center(self, x: int, y: int) -> tuple[float, float]:
        return ((x + 0.5) * self.cell_width_km, (y + 0.5) * self.cell_height_km)

    def cell_at(self, x_km: float, y_km: float) -> tuple[int, int]:
        """Map stable world coordinates to a coarse cell, wrapping only east–west."""
        x = self.wrap_x(x_km)
        y = min(max(y_km, 0), nextafter(self.height_km, 0.0))
        return (
            min(int(x / self.cell_width_km), self.grid_width - 1),
            min(int(y / self.cell_height_km), self.grid_height - 1),
        )

    def cell_bounds(self, x: int, y: int) -> tuple[float, float, float, float]:
        """Return half-open world bounds (min_x, min_y, max_x, max_y)."""
        if not (0 <= x < self.grid_width and 0 <= y < self.grid_height):
            raise IndexError((x, y))
        min_x = x * self.cell_width_km
        min_y = y * self.cell_height_km
        return min_x, min_y, min_x + self.cell_width_km, min_y + self.cell_height_km
