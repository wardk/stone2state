from __future__ import annotations

import numpy as np

from .topology import CylindricalTopology
from .world import Boundary, Plate, TectonicsLayer, TectonicsConfig


def create_plate_seeds(
    config: TectonicsConfig,
    topology: CylindricalTopology,
    rng: np.random.Generator,
) -> list[Plate]:
    plate_count = config.plate_count
    xs = rng.uniform(0, topology.width_km, plate_count)
    ys = rng.uniform(0, topology.height_km, plate_count)
    angles = rng.uniform(0, 2 * np.pi, plate_count)
    speeds = rng.uniform(0.2, 1.0, plate_count)
    return [
        Plate(i, float(xs[i]), float(ys[i]), float(np.cos(angles[i]) * speeds[i]),
              float(np.sin(angles[i]) * speeds[i]), "unassigned")
        for i in range(plate_count)
    ]


class PlateGeometry:
    """One continuous ownership field for raster cells and geological samples.

    Two gentle shears bend the Voronoi domains without folding the cylinder.
    The second fixes the north/south edges and is strictly monotone in y;
    consequently the continuous deformation cannot split a plate. Raster
    sampling can still lose features smaller than a cell.
    """

    def __init__(self, topology: CylindricalTopology, plates: list[Plate],
                 config: TectonicsConfig | None = None):
        self.topology = topology
        self.plates = plates
        strength = (config or TectonicsConfig()).plate_warp_strength
        spacing = np.sqrt(topology.width_km * topology.height_km / len(plates))
        self.amplitude = strength * min(spacing, topology.height_km)
        wavelength = 2.5 * spacing
        self.kx = 2 * np.pi * max(1, round(topology.width_km / wavelength)) / topology.width_km
        self.ky = 2 * np.pi * max(1, round(topology.height_km / wavelength)) / topology.height_km
        # Seed-dependent phases do not consume RNG or depend on raster size.
        self.phase_x = 2 * np.pi * plates[0].seed_x_km / topology.width_km
        self.phase_y = 2 * np.pi * plates[0].seed_y_km / topology.height_km
        self.sites = [self.coordinates(p.seed_x_km, p.seed_y_km) for p in plates]
        self.site_x, self.site_y = np.asarray(self.sites).T

    def coordinates(self, x, y):
        shifted_x = x + self.amplitude * np.sin(self.ky * y + self.phase_x)
        shifted_y = y + self.amplitude * np.sin(np.pi * y / self.topology.height_km) * np.sin(
            self.kx * shifted_x + self.phase_y)
        return shifted_x % self.topology.width_km, shifted_y

    def owners(self, x, y) -> np.ndarray:
        xx, yy = self.coordinates(np.asarray(x), np.asarray(y))
        if np.ndim(xx) == 0 and np.ndim(yy) == 0:
            dx = self.topology.delta_x(self.site_x, xx)
            index = int(np.argmin(dx * dx + (yy - self.site_y) ** 2))
            return np.asarray(self.plates[index].id, dtype=np.int16)
        best = np.full(np.broadcast_shapes(np.shape(xx), np.shape(yy)), np.inf)
        result = np.zeros(best.shape, dtype=np.int16)
        for plate, (sx, sy) in zip(self.plates, self.sites):
            dx = self.topology.delta_x(sx, xx)
            distance_sq = dx * dx + (yy - sy) ** 2
            mask = distance_sq < best
            result[mask] = plate.id
            best[mask] = distance_sq[mask]
        return result

    def frame(self, plate_a: int, plate_b: int, x: float, y: float):
        """Pull the distance-difference gradient back into physical coordinates."""
        u, _ = self.coordinates(x, y)
        ax, ay = self.sites[plate_a]
        bx, by = self.sites[plate_b]
        # Use each site's local periodic image, including antipodal boundaries.
        nx = self.topology.delta_x(u, bx) - self.topology.delta_x(u, ax)
        ny = by - ay
        du_dy = self.amplitude * self.ky * np.cos(self.ky * y + self.phase_x)
        envelope = np.sin(np.pi * y / self.topology.height_km)
        dv_du = self.amplitude * envelope * self.kx * np.cos(self.kx * u + self.phase_y)
        dv_dy = 1 + self.amplitude * np.pi / self.topology.height_km * np.cos(
            np.pi * y / self.topology.height_km) * np.sin(self.kx * u + self.phase_y)
        physical_x = nx + dv_du * ny
        physical_y = du_dy * nx + (dv_dy + dv_du * du_dy) * ny
        length = float(np.hypot(physical_x, physical_y))
        nx, ny = physical_x / length, physical_y / length
        return nx, ny, -ny, nx


def assign_cells(topology: CylindricalTopology, plates: list[Plate],
                 config: TectonicsConfig | None = None) -> np.ndarray:
    xs = (np.arange(topology.grid_width) + 0.5) * topology.cell_width_km
    ys = (np.arange(topology.grid_height) + 0.5) * topology.cell_height_km
    xx, yy = np.meshgrid(xs, ys)
    return PlateGeometry(topology, plates, config).owners(xx, yy)


def assign_crust(
    config: TectonicsConfig, plates: list[Plate], plate_ids: np.ndarray, rng: np.random.Generator
) -> tuple[list[Plate], np.ndarray]:
    areas = np.bincount(plate_ids.ravel(), minlength=len(plates))
    order = rng.permutation(len(plates))
    continental: set[int] = set()
    cells = 0
    target = plate_ids.size * config.target_continental_fraction
    for pid in order:
        candidate = cells + int(areas[pid])
        if abs(candidate - target) < abs(cells - target):
            continental.add(int(pid))
            cells = candidate
    if not continental:
        continental.add(int(order[0]))
    typed = [
        Plate(p.id, p.seed_x_km, p.seed_y_km, p.motion_x, p.motion_y,
              "continental" if p.id in continental else "oceanic")
        for p in plates
    ]
    crust = np.where(np.isin(plate_ids, list(continental)), "continental", "oceanic")
    return typed, crust


def _classify(a: Plate, b: Plate, nx: float, ny: float, tx: float, ty: float) -> str:
    rvx, rvy = b.motion_x - a.motion_x, b.motion_y - a.motion_y
    normal_rate = rvx * nx + rvy * ny
    tangent_rate = abs(rvx * tx + rvy * ty)
    if abs(normal_rate) < 0.12 and tangent_rate < 0.12:
        return "weak"
    if normal_rate < -0.16:
        return "convergent"
    if normal_rate > 0.16:
        return "divergent"
    if tangent_rate >= 0.12:
        return "transform"
    return "weak"


def detect_boundaries(
    topology: CylindricalTopology, plate_ids: np.ndarray, plates: list[Plate],
    config: TectonicsConfig | None = None,
) -> list[Boundary]:
    boundaries: list[Boundary] = []
    h, w = plate_ids.shape

    geometry = PlateGeometry(topology, plates, config)

    for y in range(h):
        for x in range(w):
            a = int(plate_ids[y, x])
            # East neighbor wraps; its shared edge is north-south.
            bx = (x + 1) % w
            b = int(plate_ids[y, bx])
            if a != b:
                nx, ny, tx, ty = geometry.frame(
                    a, b, ((x + 1) * topology.cell_width_km) % topology.width_km,
                    (y + 0.5) * topology.cell_height_km)
                boundaries.append(Boundary(
                    len(boundaries), a, b, ((x + 1) * topology.cell_width_km) % topology.width_km,
                    (y + 0.5) * topology.cell_height_km, tx, ty, nx, ny,
                    _classify(plates[a], plates[b], nx, ny, tx, ty)))
            # South neighbor is bounded; no artificial edge boundary.
            if y + 1 < h:
                b = int(plate_ids[y + 1, x])
                if a != b:
                    nx, ny, tx, ty = geometry.frame(
                        a, b, (x + 0.5) * topology.cell_width_km,
                        (y + 1) * topology.cell_height_km)
                    boundaries.append(Boundary(
                        len(boundaries), a, b, (x + 0.5) * topology.cell_width_km,
                        (y + 1) * topology.cell_height_km, tx, ty, nx, ny,
                        _classify(plates[a], plates[b], nx, ny, tx, ty)))
    return boundaries


def generate_tectonics(
    config: TectonicsConfig,
    topology: CylindricalTopology,
    rng: np.random.Generator,
) -> TectonicsLayer:
    plates = create_plate_seeds(config, topology, rng)
    plate_ids = assign_cells(topology, plates, config)
    plates, crust = assign_crust(config, plates, plate_ids, rng)
    boundaries = detect_boundaries(topology, plate_ids, plates, config)
    return TectonicsLayer(plates, boundaries, plate_ids, crust)
