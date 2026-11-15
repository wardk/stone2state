"""Coarse volcanic systems and hydrothermal opportunities, not dated events."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import numpy as np

from .generation_result import StageContract, timed_generation
from .surface_classes import SURFACE_LAND


@dataclass(frozen=True)
class VolcanismConfig:
    enabled: bool = True
    arc_activity_threshold: float = 0.35
    rift_activity_threshold: float = 0.45
    volcanic_spacing_km: float = 75.0
    volcanic_arc_interval_km: float = 200.0
    volcanic_corridor_km: float = 100.0
    hydrothermal_spacing_km: float = 35.0
    fault_corridor_km: float = 40.0
    hydrothermal_threshold: float = 0.55
    magmatic_heat_threshold: float = 0.45
    fault_heat_threshold: float = 0.25
    fault_circulation_threshold: float = 0.70
    fault_heat_scale: float = 0.32
    recharge_threshold: float = 0.30
    permeability_threshold: float = 0.45

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("volcanism enabled must be boolean")
        for name in ("arc_activity_threshold", "rift_activity_threshold", "hydrothermal_threshold",
                     "magmatic_heat_threshold", "fault_heat_threshold", "fault_circulation_threshold",
                     "fault_heat_scale", "recharge_threshold", "permeability_threshold"):
            value = getattr(self, name)
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        for name in ("volcanic_spacing_km", "volcanic_arc_interval_km", "volcanic_corridor_km",
                     "hydrothermal_spacing_km", "fault_corridor_km"):
            value = getattr(self, name)
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive")


@dataclass(frozen=True)
class GeologicalSite:
    id: str
    kind: str
    x_index: int
    y_index: int
    x_km: float
    y_km: float
    source_id: str
    setting: str
    strength: float
    explanation: str


@dataclass(frozen=True)
class VolcanismLayer:
    volcanic_potential: np.ndarray
    hydrothermal_potential: np.ndarray
    hydrothermal_heat: np.ndarray
    hydrothermal_recharge: np.ndarray
    hydrothermal_circulation: np.ndarray
    volcanic_systems: tuple[GeologicalSite, ...]
    hydrothermal_complexes: tuple[GeologicalSite, ...]
    package_version: str = "1.0.0"
    interpretation: str = "Static candidate systems and districts; no dated eruption, surveyed spring or groundwater flow."


CONTRACT = StageContract(
    "volcanism", produces=("volcanism",), reads=(
        "bedrock.tectonic_zones", "bedrock.tectonic_zone_index", "bedrock.boundary_distance_km",
        "bedrock.geothermal_activity", "bedrock.fracture_permeability", "bedrock.lithology_code",
        "bedrock.lithology_names", "elevation.elevation_m", "hydrology.surface_class_code",
        "hydrology.local_runoff_mm", "climate.annual_precipitation_mm",
    ), source="backend.volcanism.build_volcanism",
)


def _ramp(value: np.ndarray, low: float, high: float) -> np.ndarray:
    return np.clip((value - low) / (high - low), 0, 1)


def _nearby_max(value: np.ndarray) -> np.ndarray:
    return np.maximum.reduce((value, np.roll(value, 1, axis=1), np.roll(value, -1, axis=1),
                              np.pad(value[:-1], ((1, 0), (0, 0))),
                              np.pad(value[1:], ((0, 1), (0, 0)))))


def _pick(candidates: list[tuple[float, int]], count: int, spacing: float, topology,
          existing: list[tuple[float, float]] | None = None) -> list[int]:
    chosen: list[int] = []
    locations: list[tuple[float, float]] = list(existing or ())
    for _score, index in sorted(candidates, key=lambda item: (-item[0], item[1])):
        y, x = divmod(index, topology.grid_width)
        position = topology.cell_center(x, y)
        if any(topology.distance(position, other) < spacing for other in locations):
            continue
        chosen.append(index)
        locations.append(position)
        if len(chosen) >= count:
            break
    return chosen


@timed_generation("volcanism_generation_seconds")
def build_volcanism(config: VolcanismConfig, topology, bedrock, elevation, hydrology, climate,
                    seed: int) -> VolcanismLayer:
    shape = bedrock.geothermal_activity.shape
    zone_index = bedrock.tectonic_zone_index
    distance = bedrock.boundary_distance_km
    heat = bedrock.geothermal_activity
    fracture = bedrock.fracture_permeability
    lithology = bedrock.lithology_code
    lithology_names = bedrock.lithology_names
    height = elevation.elevation_m
    surface = hydrology.surface_class_code
    runoff = hydrology.local_runoff_mm
    rainfall = climate.annual_precipitation_mm
    land = surface == SURFACE_LAND
    volcanic = np.zeros(shape, dtype=float)
    rng = np.random.default_rng(seed)
    systems: list[GeologicalSite] = []
    # A system represents one magma source; the existing volcanic bedrock can be much older.
    for zi, zone in enumerate(bedrock.tectonic_zones):
        if zone.setting in {"continental_arc", "island_arc"}:
            threshold, factor = config.arc_activity_threshold, 1.0
        elif zone.setting == "continental_rift":
            threshold, factor = config.rift_activity_threshold, 0.48
        else:
            continue
        if zone.activity < threshold:
            continue
        mask = (zone_index == zi) & (distance <= config.volcanic_corridor_km) & (land | (height >= -250))
        # Select near an existing volcanic lithology or a locally high volcanic peak.
        volcanic_rock = np.isin(lithology, [i for i, name in enumerate(lithology_names) if "volcanic" in name])
        proximity = 1 - np.clip(distance / config.volcanic_corridor_km, 0, 1)
        score = np.clip((0.35 + 0.45 * proximity + 0.20 * volcanic_rock) * zone.activity * factor, 0, 1)
        volcanic = np.maximum(volcanic, np.where(mask, score, 0))
        indices = np.flatnonzero(mask)
        if not len(indices):
            continue
        # One candidate per characteristic arc length, estimated from occupied axis cells.
        axis_cells = np.count_nonzero(mask & (distance <= max(topology.cell_width_km, topology.cell_height_km)))
        axis_length = axis_cells * min(topology.cell_width_km, topology.cell_height_km) * 0.75
        target = min(len(indices), max(1, ceil(axis_length / config.volcanic_arc_interval_km * factor)))
        noise = rng.random(len(indices))
        candidates = [(float(score.flat[int(i)] * (0.55 + 0.45 * noise[j]) +
                             0.05 * _ramp(height.flat[int(i)], 0, 2500)), int(i))
                      for j, i in enumerate(indices)]
        for index in _pick(candidates, target, config.volcanic_spacing_km, topology,
                           [(site.x_km, site.y_km) for site in systems]):
            y, x = divmod(index, topology.grid_width)
            px, py = topology.cell_center(x, y)
            systems.append(GeologicalSite(
                f"volcano.{zone.id}.{index}", "volcanic_system", x, y, px, py, zone.id,
                zone.setting, float(score[y, x]),
                f"Recent-capable volcanic system in the {zone.setting.replace('_', ' ')} setting; location is provisional within this world cell.",
            ))

    recharge = np.clip(0.60 * _ramp(_nearby_max(rainfall), 150, 1500) +
                       0.40 * _ramp(_nearby_max(runoff), 25, 600), 0, 1)
    circulation = np.clip(fracture, 0, 1)
    magmatic_heat = _nearby_max(volcanic)
    fault_zone = np.zeros(shape, dtype=bool)
    for zi, zone in enumerate(bedrock.tectonic_zones):
        if zone.setting in {"transform_zone", "continental_collision"}:
            fault_zone |= (zone_index == zi) & (distance <= config.fault_corridor_km)
    fault_heat = np.maximum(heat * 0.75, np.where(fault_zone, config.fault_heat_scale * fracture, 0))
    effective_heat = np.maximum(magmatic_heat, fault_heat)
    suitability = np.cbrt(effective_heat * recharge * circulation)
    eligible = land & (recharge >= config.recharge_threshold) & (circulation >= config.permeability_threshold) & (
        (magmatic_heat >= config.magmatic_heat_threshold) | (
            (fault_heat >= config.fault_heat_threshold) &
            (circulation >= config.fault_circulation_threshold))
    )
    hydro = np.where(eligible, suitability, 0.0)
    complexes: list[GeologicalSite] = []
    for zi, zone in enumerate(bedrock.tectonic_zones):
        mask = eligible & (zone_index == zi) & (hydro >= config.hydrothermal_threshold)
        indices = np.flatnonzero(mask)
        if not len(indices):
            continue
        # A few named complexes per system or long fault reach; vents are subcell details.
        near_systems = sum(site.source_id == zone.id for site in systems)
        target = max(1, min(ceil(len(indices) / 35), near_systems * 2 + 2))
        noise = rng.random(len(indices))
        candidates = [(float(hydro.flat[int(i)] * (0.75 + 0.25 * noise[j])), int(i)) for j, i in enumerate(indices)]
        for index in _pick(candidates, target, config.hydrothermal_spacing_km, topology,
                           [(site.x_km, site.y_km) for site in complexes]):
            y, x = divmod(index, topology.grid_width)
            px, py = topology.cell_center(x, y)
            source = "volcanic" if magmatic_heat[y, x] >= config.magmatic_heat_threshold else "deep_fault"
            complexes.append(GeologicalSite(
                f"hydrothermal.{zone.id}.{index}", "hydrothermal_complex", x, y, px, py,
                zone.id, source, float(hydro[y, x]),
                f"Possible {source.replace('_', ' ')} hydrothermal circulation: heat, recharge and fractured rock coincide; no spring or flow is surveyed.",
            ))
    if not config.enabled:
        volcanic[:] = 0
        hydro[:] = 0
        effective_heat[:] = 0
        recharge[:] = 0
        circulation[:] = 0
        systems.clear()
        complexes.clear()
    return VolcanismLayer(volcanic, hydro, effective_heat, recharge, circulation, tuple(systems), tuple(complexes))
