"""Generate the fixed landscape before climate and hydrology act on it.

This module owns the composition of tectonics, elevation, and bedrock. Surface
sediment and soil are generated later because they consume hydrology and climate.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import heapq
from time import perf_counter

import numpy as np

from .generation_result import RuleParameter, StageContract
from .elevation import generate_elevation
from .plates import PlateGeometry, generate_tectonics
from .topology import CylindricalTopology
from .world import (
    BedrockLayer, BedrockProvince, Boundary, GeologicEpisode,
    LandscapeFoundationLayer, Plate, TectonicZone, LandscapeFoundationConfig,
)


LITHOLOGY_NAMES = (
    "felsic_intrusive",
    "mafic_intrusive",
    "felsic_volcanic",
    "mafic_volcanic",
    "ultramafic",
    "clastic_sedimentary",
    "carbonate_sedimentary",
    "low_grade_metamorphic",
    "high_grade_metamorphic",
)
LITHOLOGY = {name: index for index, name in enumerate(LITHOLOGY_NAMES)}

# hardness, weatherability, fracture permeability, base cations, carbonate,
# clay yield, silica, sand/silt/clay texture of locally weathered material.
_LITHOLOGY_PROPERTIES = {
    "felsic_intrusive": (0.88, 0.28, 0.22, 0.30, 0.00, 0.28, 0.82, 0.62, 0.25, 0.13),
    "mafic_intrusive": (0.84, 0.58, 0.20, 0.82, 0.00, 0.48, 0.35, 0.38, 0.29, 0.33),
    "felsic_volcanic": (0.64, 0.52, 0.45, 0.46, 0.00, 0.42, 0.76, 0.44, 0.34, 0.22),
    "mafic_volcanic": (0.68, 0.78, 0.52, 0.92, 0.00, 0.62, 0.30, 0.30, 0.30, 0.40),
    "ultramafic": (0.78, 0.72, 0.42, 0.70, 0.00, 0.58, 0.12, 0.34, 0.28, 0.38),
    "clastic_sedimentary": (0.42, 0.62, 0.34, 0.48, 0.04, 0.55, 0.58, 0.42, 0.37, 0.21),
    "carbonate_sedimentary": (0.48, 0.86, 0.58, 0.88, 0.92, 0.24, 0.08, 0.28, 0.48, 0.24),
    "low_grade_metamorphic": (0.74, 0.38, 0.32, 0.44, 0.02, 0.40, 0.66, 0.45, 0.32, 0.23),
    "high_grade_metamorphic": (0.90, 0.24, 0.28, 0.38, 0.01, 0.25, 0.70, 0.58, 0.27, 0.15),
}
LITHOLOGY_TEXTURES = {name: properties[-3:] for name, properties in _LITHOLOGY_PROPERTIES.items()}


def _zone_setting(boundary_type: str, crust_a: str, crust_b: str) -> str:
    if boundary_type == "convergent":
        if crust_a == crust_b == "continental":
            return "continental_collision"
        if crust_a == crust_b == "oceanic":
            return "island_arc"
        return "continental_arc"
    if boundary_type == "divergent":
        return "oceanic_spreading_ridge" if crust_a == crust_b == "oceanic" else "continental_rift"
    if boundary_type == "transform":
        return "transform_zone"
    return "passive_or_weak_margin"


def _zone_roles(setting: str, a: Plate, b: Plate) -> tuple[str, str]:
    if setting == "continental_arc":
        return (
            ("overriding_arc" if a.crust == "continental" else "subducting"),
            ("overriding_arc" if b.crust == "continental" else "subducting"),
        )
    if setting == "continental_collision":
        return "colliding", "colliding"
    if setting == "island_arc":
        return ("overriding_arc", "subducting") if a.id < b.id else ("subducting", "overriding_arc")
    if setting in {"oceanic_spreading_ridge", "continental_rift"}:
        return "diverging", "diverging"
    if setting == "transform_zone":
        return "shearing", "shearing"
    return "stable_margin", "stable_margin"


def build_tectonic_zones(
    config: LandscapeFoundationConfig,
    plates: list[Plate],
    boundaries: list[Boundary],
) -> tuple[list[TectonicZone], dict[int, int]]:
    grouped: dict[tuple[int, int, str], list[Boundary]] = defaultdict(list)
    for boundary in boundaries:
        a, b = sorted((boundary.plate_a, boundary.plate_b))
        grouped[(a, b, boundary.type)].append(boundary)

    zones: list[TectonicZone] = []
    boundary_to_zone: dict[int, int] = {}
    for a_id, b_id, boundary_type in sorted(grouped):
        members = sorted(grouped[(a_id, b_id, boundary_type)], key=lambda item: item.id)
        a, b = plates[a_id], plates[b_id]
        relative_speed = float(np.hypot(b.motion_x - a.motion_x, b.motion_y - a.motion_y))
        setting = _zone_setting(boundary_type, a.crust, b.crust)
        role_a, role_b = _zone_roles(setting, a, b)
        width_scale = {
            "continental_collision": 1.35,
            "continental_arc": 1.0,
            "island_arc": 0.85,
            "continental_rift": 0.9,
            "oceanic_spreading_ridge": 0.65,
            "transform_zone": 0.55,
            "passive_or_weak_margin": 0.45,
        }[setting]
        zone = TectonicZone(
            id=f"tz:{a_id}:{b_id}:{boundary_type}",
            plate_a_id=a_id,
            plate_b_id=b_id,
            boundary_type=boundary_type,
            setting=setting,
            activity=float(np.clip(relative_speed / 1.6, 0.0, 1.0)),
            deformation_width_km=config.boundary_zone_width_km * width_scale,
            side_a_role=role_a,
            side_b_role=role_b,
            boundary_ids=tuple(member.id for member in members),
        )
        zone_index = len(zones)
        zones.append(zone)
        for member in members:
            boundary_to_zone[member.id] = zone_index
    return zones, boundary_to_zone


def _nearest_tectonic_zone(
    topology: CylindricalTopology,
    boundaries: list[Boundary],
    boundary_to_zone: dict[int, int],
) -> tuple[np.ndarray, np.ndarray]:
    h, w = topology.grid_height, topology.grid_width
    distance = np.full((h, w), np.inf, dtype=float)
    zone_index = np.full((h, w), -1, dtype=np.int32)
    queue: list[tuple[float, int, int, int]] = []

    for boundary in boundaries:
        zone = boundary_to_zone[boundary.id]
        edge_x = int(np.floor(boundary.x_km / topology.cell_width_km)) % w
        edge_y = min(int(np.floor(boundary.y_km / topology.cell_height_km)), h - 1)
        candidates = ((edge_x, edge_y), ((edge_x - 1) % w, edge_y))
        if boundary.y_km % topology.cell_height_km < 1e-7 and edge_y > 0:
            candidates += ((edge_x, edge_y - 1), ((edge_x - 1) % w, edge_y - 1))
        for x, y in candidates:
            if 0.0 < distance[y, x] or (distance[y, x] == 0.0 and zone < zone_index[y, x]):
                distance[y, x] = 0.0
                zone_index[y, x] = zone
                heapq.heappush(queue, (0.0, zone, y, x))

    diagonal = float(np.hypot(topology.cell_width_km, topology.cell_height_km))
    steps = (
        (-1, 0, topology.cell_width_km), (1, 0, topology.cell_width_km),
        (0, -1, topology.cell_height_km), (0, 1, topology.cell_height_km),
        (-1, -1, diagonal), (1, -1, diagonal),
        (-1, 1, diagonal), (1, 1, diagonal),
    )
    while queue:
        value, zone, y, x = heapq.heappop(queue)
        if value != distance[y, x] or zone != zone_index[y, x]:
            continue
        for dx, dy, step in steps:
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            candidate = value + step
            if candidate < distance[ny, nx] or (
                candidate == distance[ny, nx] and zone < zone_index[ny, nx]
            ):
                distance[ny, nx] = candidate
                zone_index[ny, nx] = zone
                heapq.heappush(queue, (candidate, zone, ny, nx))
    distance[~np.isfinite(distance)] = float(np.hypot(topology.width_km, topology.height_km))
    return distance, zone_index


def _province_origin(crust: str, rng: np.random.Generator) -> tuple[str, str, str | None]:
    if crust == "oceanic":
        options = (
            ("oceanic_basement", "mafic_volcanic", "mafic_intrusive"),
            ("oceanic_intrusive_complex", "mafic_intrusive", "mafic_volcanic"),
            ("oceanic_transform_terrane", "low_grade_metamorphic", "mafic_volcanic"),
        )
        return options[int(rng.choice(len(options), p=(0.62, 0.28, 0.10)))]
    options = (
        ("cratonic_basement", "felsic_intrusive", "mixed_crystalline"),
        ("metamorphic_terrane", "high_grade_metamorphic", "felsic_intrusive"),
        ("volcanic_province", "felsic_volcanic", "mafic_volcanic"),
        ("clastic_basin", "clastic_sedimentary", "mixed_crystalline"),
        ("carbonate_platform", "carbonate_sedimentary", "clastic_sedimentary"),
        ("mafic_province", "mafic_intrusive", "mixed_crystalline"),
    )
    return options[int(rng.choice(len(options), p=(0.34, 0.18, 0.12, 0.18, 0.11, 0.07)))]


def _province_episode_kind(origin: str) -> str:
    return {
        "cratonic_basement": "basement_stabilization",
        "metamorphic_terrane": "collision_and_metamorphism",
        "volcanic_province": "volcanic_emplacement",
        "clastic_basin": "clastic_basin_deposition",
        "carbonate_platform": "carbonate_platform_deposition",
        "mafic_province": "mafic_intrusion",
        "oceanic_basement": "seafloor_formation",
        "oceanic_intrusive_complex": "oceanic_intrusion",
        "oceanic_transform_terrane": "oceanic_fault_reworking",
    }[origin]


def build_bedrock_provinces(
    config: LandscapeFoundationConfig,
    topology: CylindricalTopology,
    plates: list[Plate],
    plate_ids: np.ndarray,
    zones: list[TectonicZone],
    rng: np.random.Generator,
) -> tuple[list[BedrockProvince], list[GeologicEpisode], np.ndarray]:
    provinces: list[BedrockProvince] = []
    episodes: list[GeologicEpisode] = []
    by_plate: dict[int, list[int]] = defaultdict(list)

    geometry = PlateGeometry(topology, plates, config.tectonics)

    for plate in plates:
        for slot in range(config.provinces_per_plate):
            if slot == 0:
                sx, sy = plate.seed_x_km, plate.seed_y_km
            else:
                # Rejection sampling places stable continuous seeds inside the
                # plate's warped domain without making them grid-dependent.
                for _ in range(1000):
                    candidate_x = float(rng.uniform(0, topology.width_km))
                    candidate_y = float(rng.uniform(0, topology.height_km))
                    if int(geometry.owners(candidate_x, candidate_y)) == plate.id:
                        sx, sy = candidate_x, candidate_y
                        break
                else:
                    sx, sy = plate.seed_x_km, plate.seed_y_km
            origin, primary, secondary = _province_origin(plate.crust, rng)
            age = float(
                rng.uniform(4.0, 220.0)
                if plate.crust == "oceanic"
                else rng.uniform(280.0, config.maximum_geologic_age_myr)
            )
            province_id = f"gp:{plate.id}:{slot}"
            episode_id = f"ge:{province_id}:formation"
            end = float(rng.uniform(0.0, min(age * 0.35, 180.0)))
            episodes.append(GeologicEpisode(
                id=episode_id,
                scope_id=province_id,
                kind=_province_episode_kind(origin),
                start_myr_ago=age,
                end_myr_ago=end,
                intensity=float(rng.uniform(0.35, 1.0)),
            ))
            province = BedrockProvince(
                id=province_id,
                plate_id=plate.id,
                seed_x_km=sx,
                seed_y_km=sy,
                origin=origin,
                age_myr=age,
                primary_lithology=primary,
                secondary_lithology=secondary,
                episode_ids=(episode_id,),
            )
            by_plate[plate.id].append(len(provinces))
            provinces.append(province)

    for zone in zones:
        episodes.append(GeologicEpisode(
            id=f"ge:{zone.id}:activity",
            scope_id=zone.id,
            kind={
                "continental_collision": "collision_and_metamorphism",
                "continental_arc": "arc_magmatism",
                "island_arc": "island_arc_magmatism",
                "oceanic_spreading_ridge": "seafloor_formation",
                "continental_rift": "rifting_and_mafic_volcanism",
                "transform_zone": "fault_reworking",
                "passive_or_weak_margin": "tectonic_quiescence",
            }[zone.setting],
            start_myr_ago=float(8.0 + 90.0 * zone.activity),
            end_myr_ago=0.0,
            intensity=zone.activity,
        ))

    h, w = plate_ids.shape
    xs = (np.arange(w) + 0.5) * topology.cell_width_km
    ys = (np.arange(h) + 0.5) * topology.cell_height_km
    xx, yy = np.meshgrid(xs, ys)
    province_index = np.full((h, w), -1, dtype=np.int32)
    for plate in plates:
        mask = plate_ids == plate.id
        best = np.full((h, w), np.inf, dtype=float)
        for index in by_plate[plate.id]:
            province = provinces[index]
            dx = np.abs(xx - province.seed_x_km)
            dx = np.minimum(dx, topology.width_km - dx)
            distance_sq = dx * dx + (yy - province.seed_y_km) ** 2
            select = mask & (distance_sq < best)
            province_index[select] = index
            best[select] = distance_sq[select]
    return provinces, episodes, province_index


def _cell_lithology(
    provinces: list[BedrockProvince],
    province_index: np.ndarray,
    plates: list[Plate],
    plate_ids: np.ndarray,
    zones: list[TectonicZone],
    nearest_zone: np.ndarray,
    boundary_distance_km: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    result = np.array(
        [LITHOLOGY[provinces[index].primary_lithology] for index in province_index.ravel()],
        dtype=np.int16,
    ).reshape(province_index.shape)
    active_zone = np.full(nearest_zone.shape, -1, dtype=np.int32)
    for zone_index, zone in enumerate(zones):
        mask = (nearest_zone == zone_index) & (boundary_distance_km <= zone.deformation_width_km)
        active_zone[mask] = zone_index
        core = mask & (boundary_distance_km <= zone.deformation_width_km * 0.42)
        if zone.setting == "continental_collision":
            result[mask] = LITHOLOGY["low_grade_metamorphic"]
            result[core] = LITHOLOGY["high_grade_metamorphic"]
        elif zone.setting == "continental_arc":
            a, b = plates[zone.plate_a_id], plates[zone.plate_b_id]
            continental_id = a.id if a.crust == "continental" else b.id
            continental = mask & (plate_ids == continental_id)
            oceanic = mask & ~continental
            result[continental] = LITHOLOGY["felsic_volcanic"]
            result[core & continental] = LITHOLOGY["mafic_volcanic"]
            result[oceanic] = LITHOLOGY["low_grade_metamorphic"]
        elif zone.setting == "island_arc":
            result[mask] = LITHOLOGY["mafic_volcanic"]
        elif zone.setting in {"oceanic_spreading_ridge", "continental_rift"}:
            result[mask] = LITHOLOGY["mafic_volcanic"]
            if zone.setting == "continental_rift":
                result[mask & ~core] = LITHOLOGY["clastic_sedimentary"]
        elif zone.setting == "transform_zone":
            continental_ids = [plate.id for plate in plates if plate.crust == "continental"]
            continental = np.isin(plate_ids, continental_ids)
            result[core & continental] = LITHOLOGY["low_grade_metamorphic"]
            result[core & ~continental] = LITHOLOGY["ultramafic"]
    return result, active_zone


def generate_bedrock(
    config: LandscapeFoundationConfig,
    topology: CylindricalTopology,
    plates: list[Plate],
    boundaries: list[Boundary],
    plate_ids: np.ndarray,
    elevation_m: np.ndarray,
    rng: np.random.Generator,
) -> BedrockLayer:
    """Build the climate-independent rock foundation."""
    zones, boundary_to_zone = build_tectonic_zones(config, plates, boundaries)
    boundary_distance, nearest_zone = _nearest_tectonic_zone(topology, boundaries, boundary_to_zone)
    provinces, episodes, province_index = build_bedrock_provinces(
        config, topology, plates, plate_ids, zones, rng
    )
    lithology_code, active_zone = _cell_lithology(
        provinces, province_index, plates, plate_ids, zones, nearest_zone, boundary_distance
    )
    property_table = np.array([_LITHOLOGY_PROPERTIES[name][:-3] for name in LITHOLOGY_NAMES])
    hardness, weatherability, fracture, base_cations, carbonate, clay_yield, silica = (
        property_table[lithology_code, column] for column in range(7)
    )
    influence = np.zeros(elevation_m.shape, dtype=float)
    geothermal = np.zeros(elevation_m.shape, dtype=float)
    for zone_index, zone in enumerate(zones):
        mask = active_zone == zone_index
        influence[mask] = 1.0 - boundary_distance[mask] / zone.deformation_width_km
        heat = 0.9 if zone.setting in {
            "continental_arc", "island_arc", "oceanic_spreading_ridge", "continental_rift"
        } else 0.25
        geothermal[mask] = influence[mask] * zone.activity * heat
    fracture = np.clip(fracture + 0.42 * influence, 0.0, 1.0)
    return BedrockLayer(
        tectonic_zones=zones,
        episodes=episodes,
        provinces=provinces,
        province_index=province_index,
        tectonic_zone_index=active_zone,
        boundary_distance_km=boundary_distance,
        lithology_code=lithology_code,
        lithology_names=LITHOLOGY_NAMES,
        hardness=hardness,
        chemical_weatherability=weatherability,
        fracture_permeability=fracture,
        base_cation_supply=base_cations,
        carbonate_fraction=carbonate,
        clay_yield=clay_yield,
        silica_fraction=silica,
        geothermal_activity=geothermal,
    )


@dataclass(frozen=True)
class LandscapeFoundationGeneration:
    layer: LandscapeFoundationLayer
    tectonics_seconds: float
    elevation_seconds: float
    bedrock_seconds: float

    @property
    def timings(self) -> dict[str, float]:
        return {
            "tectonics_generation_seconds": self.tectonics_seconds,
            "elevation_generation_seconds": self.elevation_seconds,
            "bedrock_generation_seconds": self.bedrock_seconds,
        }


RULE_PARAMETERS = (
    RuleParameter(
        "elevation.minimum_m", "backend.elevation.MINIMUM_ELEVATION_M", "m",
        "Lower limit applied to the summed elevation components.",
    ),
    RuleParameter(
        "elevation.maximum_m", "backend.elevation.MAXIMUM_ELEVATION_M", "m",
        "Upper limit applied to the summed elevation components.",
    ),
)

# Upstream-free: tectonics, elevation and bedrock only read one another.
CONTRACT = StageContract(
    "landscape_foundation",
    produces=("tectonics", "elevation", "bedrock"),
    reads=(),
    source="backend.landscape_foundation.generate_landscape_foundation",
)


def generate_landscape_foundation(
    config: LandscapeFoundationConfig,
    topology: CylindricalTopology,
    tectonics_seed: int,
    elevation_seed: int,
    bedrock_seed: int,
) -> LandscapeFoundationGeneration:
    started = perf_counter()
    tectonics = generate_tectonics(
        config.tectonics, topology, np.random.default_rng(tectonics_seed)
    )
    tectonics_seconds = perf_counter() - started

    started = perf_counter()
    elevation = generate_elevation(
        config.elevation, topology, tectonics.plate_ids, tectonics.crust,
        tectonics.plates, tectonics.boundaries,
        np.random.default_rng(elevation_seed), tectonics_config=config.tectonics,
    )
    elevation_seconds = perf_counter() - started

    started = perf_counter()
    bedrock = generate_bedrock(
        config, topology, tectonics.plates, tectonics.boundaries,
        tectonics.plate_ids, elevation.elevation_m,
        np.random.default_rng(bedrock_seed),
    )
    bedrock_seconds = perf_counter() - started
    return LandscapeFoundationGeneration(
        LandscapeFoundationLayer(tectonics, elevation, bedrock),
        tectonics_seconds, elevation_seconds, bedrock_seconds,
    )
