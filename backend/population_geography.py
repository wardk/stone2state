"""Deterministic population-support and potential-connectivity geography.

Nothing in this module is a settlement, built road, bridge, port, canal, or
realized trade flow.  It derives opportunities from the physical world under a
named late-preindustrial reference package.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from heapq import heappop, heappush
from math import ceil, exp, hypot, log1p
from typing import TYPE_CHECKING

import numpy as np

from .food_catalog import PRODUCTION_SYSTEMS, REFERENCE_PORTFOLIOS, TECHNOLOGIES
from .generation_result import StageContract, timed_generation
from .catalogue_reference import catalogue_support
from .reference_food import ReferenceSupport
from .resource_potential import coastal_masks
from .surface_classes import SURFACE_LAND
from .world import FishingConfig, LandMovementMode

# Frozen after rec-4 sweep 2026-09-27 (elasticity < 0.005 on every outcome); see output/sensitivity/summary.md.
# Foot travel is cheaper than pack or wagon travel everywhere, so catchments and
# least-cost flows never use these shapes; only the pack and improved speeds matter.
_PACK_SHAPE = (135.0, 1.45, 0.75, 0.30)
_WAGON_IMPROVED_SHAPE = (80.0, 1.8, 1.0, 0.25)
_WAGON_UNIMPROVED = LandMovementMode(3.2, 55.0, 2.0, 2.2, 0.75)
_FRESHWATER_SOURCE_MIN_DISCHARGE_M3_S = 2.0
_FRESHWATER_SOURCE_MIN_PERENNIALITY = 0.20
_RELIABILITY_FLOOR = 0.2
_PERENNIAL_RELIABILITY_WEIGHT = 0.65
_HAZARD_INUNDATION_WEIGHT = 0.55
_COMPLEMENT_LOCAL_WEIGHT = 0.55
_COMPLEMENT_NEIGHBOR_WEIGHT = 0.45
_COMPLEMENT_RADIUS_CELLS = 2
_DENSE_FRESHWATER_SATURATION = 0.8
_DENSE_FUEL_OFFSET = 0.2
_INLAND_WATER_SLOPE_CAP = 2
_COASTAL_SAILING_SPEED_KMH = 8.0
_FORD_BASE = 1.2
_FORD_HIGH_FLOW_WEIGHT = 0.45
_BRIDGE_SLOPE_SCALE_M_PER_KM = 100
_MOVEMENT_RELIABILITY_FLOOR = 0.15
# Label-only thresholds: they add reasons, obstacles, transfers, or improvements
# to exported candidates and connections without changing any quantity.
_RESOURCE_INTERFACE_COMPLEMENT = 0.62
_MAJOR_RIVER_DISCHARGE_M3_S = 35  # duplicates hydrology's major-channel threshold
_FERRY_REASON_THRESHOLD = 0.25
_BARRIER_OBSTACLE_THRESHOLD = .25
_HIGH_RELIEF_M = 700
_CANAL_MAX_DISTANCE_KM = 250
_CANAL_MAX_RELIEF_M = 120
_FERRY_TRANSFER_THRESHOLD = .2
_BRIDGE_TRANSFER_THRESHOLD = .35
_CAPACITY_FOOT_OR_PACK = .08
_UPHILL_MULTIPLIER = 1.18
_DOWNHILL_MULTIPLIER = .82
_CATCHMENT_TIE_TOLERANCE = 1.35
_CATCHMENT_MIN_ASSIGNED_FRACTION = 0.25

if TYPE_CHECKING:
    from .world import PopulationGeographyConfig, ElevationLayer, ClimateLayer, HydrologyLayer
    from .world import SoilLayer, VegetationLayer, FoodProductionPotentialLayer
    from .resource_potential import ResourcePotentialLayer
    from .sailing import SailingLayer
    from .topology import CylindricalTopology


@dataclass(frozen=True)
class PopulationSupportLayer:
    terrestrial_food_people_conservative: np.ndarray
    terrestrial_food_people_attainable: np.ndarray
    aquatic_food_people: np.ndarray
    freshwater_access: np.ndarray
    reliable_freshwater_distance_km: np.ndarray
    freshwater_source_reliability: np.ndarray
    routed_freshwater_access: np.ndarray
    local_runoff_freshwater_access: np.ndarray
    thermal_habitability: np.ndarray
    useful_land_fraction: np.ndarray
    workable_terrain: np.ndarray
    seasonal_reliability: np.ndarray
    physical_hazard: np.ndarray
    fuel_availability: np.ndarray
    complementary_resource_access: np.ndarray
    conservative_support_people: np.ndarray
    attainable_support_people: np.ndarray
    concentrated_population_potential: np.ndarray
    known_omission_count: np.ndarray
    local_food: ReferenceSupport
    legacy_support_people: np.ndarray
    settlement_suitability: np.ndarray


@dataclass(frozen=True)
class MovementGeographyLayer:
    foot_hours_per_km: np.ndarray
    pack_hours_per_km: np.ndarray
    wagon_unimproved_hours_per_km: np.ndarray
    wagon_improved_potential_hours_per_km: np.ndarray
    inland_water_hours_per_km: np.ndarray
    coastal_sailing_hours_per_km: np.ndarray
    seasonal_reliability: np.ndarray
    river_barrier_strength: np.ndarray
    ford_suitability: np.ndarray
    ferry_suitability: np.ndarray
    bridge_feasibility: np.ndarray
    navigable_water: np.ndarray


@dataclass(frozen=True)
class CandidateCentre:
    id: str
    x_index: int
    y_index: int
    x_km: float
    y_km: float
    refinement_radius_km: float
    reasons: tuple[str, ...]
    conservative_local_support_people: float
    attainable_local_support_people: float
    concentrated_population_potential: float
    roles: tuple[str, ...]
    coastal_access: bool
    sheltered_harbour_score: float
    estuarine_access_score: float
    navigable_river_access: bool
    navigable_lake_access: bool
    lake_access_id: int | None


@dataclass(frozen=True)
class PotentialConnection:
    id: str
    origin_id: str
    destination_id: str
    eligible_modes: tuple[str, ...]
    distance_km: float
    coastal_route_distance_km: float | None
    cost_hours_by_mode: dict[str, float]
    directional_cost_multiplier: dict[str, tuple[float, float]]
    seasonal_reliability: float
    obstacles: tuple[str, ...]
    transfers: tuple[str, ...]
    bulk_capacity_index: float
    potential_improvements: tuple[str, ...]
    corridor_cells: tuple[tuple[int, int], ...]
    # Shares of the sampled corridor the eligibility rules tested, so explanations quote them.
    corridor_land_fraction: float
    corridor_navigable_fraction: float
    provenance: tuple[str, ...]
    omitted_constraints: tuple[str, ...]


@dataclass(frozen=True)
class EntitlementShare:
    centre_id: str
    fraction: float
    transport_mode: str
    generalized_cost_hours: float


@dataclass(frozen=True)
class ResourceEntitlement:
    source_id: str
    resource_id: str
    period_id: str
    available_quantity: float
    quantity_unit: str
    assignments: tuple[EntitlementShare, ...]
    unassigned_fraction: float
    unassigned_reason: str | None


@dataclass(frozen=True)
class PotentialFlowDiagnostic:
    connection_id: str
    potential_flow_index: float
    least_cost_mode: str


@dataclass(frozen=True)
class CentreNetworkDiagnostic:
    centre_id: str
    connection_degree: int
    transport_mode_diversity: int
    reachable_neighbor_support_people: float
    through_traffic_index: float
    route_redundancy: int
    chokepoint_importance: float


@dataclass(frozen=True)
class PopulationGeographyLayer:
    package_id: str
    package_version: str
    reference_portfolio_id: str
    support: PopulationSupportLayer
    movement: MovementGeographyLayer
    candidates: tuple[CandidateCentre, ...]
    connections: tuple[PotentialConnection, ...]
    entitlements: tuple[ResourceEntitlement, ...]
    potential_flows: tuple[PotentialFlowDiagnostic, ...]
    network_diagnostics: tuple[CentreNetworkDiagnostic, ...]
    local_catchment_centre_index: np.ndarray
    bulk_catchment_centre_index: np.ndarray
    primary_entitlement_fraction: np.ndarray
    unassigned_support_fraction: np.ndarray
    omitted_constraints: tuple[str, ...]


def _neighbor_max(values: np.ndarray, radius: int) -> np.ndarray:
    out = values.copy()
    for _ in range(radius):
        candidates = [out, np.roll(out, 1, 1), np.roll(out, -1, 1)]
        candidates += [np.vstack((out[:1], out[:-1])), np.vstack((out[1:], out[-1:]))]
        out = np.maximum.reduce(candidates)
    return out


def _freshwater_access(
    config: PopulationGeographyConfig,
    topology: CylindricalTopology,
    hydrology: HydrologyLayer,
    land: np.ndarray,
):
    """Return continuous access, winning-source distance, and reliability.

    A multi-source shortest-path calculation respects cylindrical topology and
    land continuity.  Seed strength represents dependable usable surface water;
    its equivalent path cost makes weaker sources decay sooner without turning
    every nominal channel into full access.
    """
    h, w = land.shape
    decay_km = config.freshwater_access_decay_km
    discharge_response = 1.0 - np.exp(
        -np.maximum(hydrology.discharge_m3_s, 0.0) / config.freshwater_discharge_response_m3_s
    )
    river_reliability = np.clip(hydrology.perenniality_index, 0, 1) * discharge_response
    source_strength = np.where(
        (hydrology.discharge_m3_s >= _FRESHWATER_SOURCE_MIN_DISCHARGE_M3_S)
        & (hydrology.perenniality_index >= _FRESHWATER_SOURCE_MIN_PERENNIALITY),
        river_reliability,
        0.0,
    )
    source_strength = np.where(hydrology.lake_id >= 0, 1.0, source_strength)
    source_strength = np.where(land, source_strength, 0.0)

    best_cost = np.full((h, w), np.inf, dtype=float)
    source_distance = np.full((h, w), np.inf, dtype=float)
    winning_reliability = np.zeros((h, w), dtype=float)
    queue: list[tuple[float, int, int, float, float]] = []
    for y, x in zip(*np.nonzero(source_strength > 0)):
        reliability = float(source_strength[y, x])
        cost = -decay_km * np.log(max(reliability, 1e-12))
        if cost < best_cost[y, x]:
            best_cost[y, x] = cost
            source_distance[y, x] = 0.0
            winning_reliability[y, x] = reliability
            heappush(queue, (cost, int(y), int(x), 0.0, reliability))

    neighbor_steps = (
        (-1, -1, hypot(topology.cell_width_km, topology.cell_height_km)),
        (0, -1, topology.cell_height_km),
        (1, -1, hypot(topology.cell_width_km, topology.cell_height_km)),
        (-1, 0, topology.cell_width_km),
        (1, 0, topology.cell_width_km),
        (-1, 1, hypot(topology.cell_width_km, topology.cell_height_km)),
        (0, 1, topology.cell_height_km),
        (1, 1, hypot(topology.cell_width_km, topology.cell_height_km)),
    )
    while queue:
        cost, y, x, distance, reliability = heappop(queue)
        if cost > best_cost[y, x] + 1e-12:
            continue
        for dx, dy, step_km in neighbor_steps:
            ny = y + dy
            nx = (x + dx) % w
            if ny < 0 or ny >= h or not land[ny, nx]:
                continue
            next_cost = cost + step_km
            if next_cost + 1e-12 < best_cost[ny, nx]:
                best_cost[ny, nx] = next_cost
                source_distance[ny, nx] = distance + step_km
                winning_reliability[ny, nx] = reliability
                heappush(queue, (next_cost, ny, nx, distance + step_km, reliability))

    routed_access = np.where(np.isfinite(best_cost), np.exp(-best_cost / decay_km), 0.0)
    runoff_amount = 1.0 - np.exp(-np.maximum(hydrology.local_runoff_mm, 0.0) / config.freshwater_runoff_scale_mm)
    floor = config.freshwater_runoff_reliability_floor
    runoff_reliability = np.clip(floor + (1 - floor) * hydrology.low_flow_ratio, floor, 1.0)
    local_runoff_access = np.clip(runoff_amount * runoff_reliability, 0, config.freshwater_local_runoff_cap)
    # Probabilistic union preserves both mechanisms without a hard maximum or
    # allowing two partial sources to sum above one.
    access = 1.0 - (1.0 - routed_access) * (1.0 - local_runoff_access)
    access = np.where(land, np.clip(access, 0, 1), 0.0)
    source_distance = np.where(land & np.isfinite(source_distance), source_distance, -1.0)
    return access, source_distance, winning_reliability, routed_access, local_runoff_access


def _support_fields(config, topology, elevation, climate, hydrology, soil, vegetation, food, resources,
                    production_systems=PRODUCTION_SYSTEMS, fishing=FishingConfig()):
    land = hydrology.surface_class_code == SURFACE_LAND
    caps = food.land_capability_fractions
    cell_ha = (topology.cell_width_km) * (topology.cell_height_km) * 100.0
    # Preserve the previous proxy for comparison during migration.
    portfolio = REFERENCE_PORTFOLIOS[config.reference_portfolio_id]
    technology = TECHNOLOGIES[config.food_technology_id]
    food_kg = np.zeros_like(elevation.elevation_m, dtype=float)
    for system_id, share in portfolio.system_shares.items():
        capability = portfolio.system_land_capability[system_id]
        yield_kg_ha = food.by_category[system_id].realized_yield_kg_per_ha_year * technology.yield_multiplier_by_system[system_id]
        food_kg += yield_kg_ha * caps[capability] * share * cell_ha
    stored_edible = food_kg * portfolio.stored_edible_fraction
    annual = portfolio.annual_food_equivalent_kg_per_person
    conservative_food = stored_edible * config.conservative_food_land_fraction / annual
    attainable_food = stored_edible * config.attainable_food_land_fraction / annual
    # Resource potential owns fishing: its conserved edible catch, not a local re-model.
    aquatic_food = resources.aquatic_edible_food_kg_year / annual
    (freshwater, freshwater_distance, freshwater_reliability,
     routed_freshwater, local_runoff_freshwater) = _freshwater_access(config, topology, hydrology, land)
    temperature = climate.annual_temperature_c
    c = config
    thermal = np.exp(-((temperature - c.support_thermal_optimum_c) / c.support_thermal_width_c) ** 2)
    thermal *= np.clip(vegetation.growing_season_fraction / c.support_growing_season_reference, 0, 1)
    useful = np.clip(1.0 - caps["unusable"], 0, 1)
    workable = 1.0 / (1.0 + (elevation.slope_m_per_km / c.support_workable_slope_scale_m_per_km) ** c.support_workable_slope_exponent)
    seasonal_cv = np.std(climate.seasonal_precipitation_mm, axis=0) / np.maximum(climate.annual_precipitation_mm / 4.0, 1.0)
    reliability = np.clip(1.0 - c.support_seasonal_cv_weight * seasonal_cv, _RELIABILITY_FLOOR, 1.0)
    reliability = np.maximum(reliability, _PERENNIAL_RELIABILITY_WEIGHT * hydrology.perenniality_index)
    hazard = np.clip(
        _HAZARD_INUNDATION_WEIGHT * hydrology.seasonally_inundated_fraction
        + c.support_hazard_waterlogging_weight * soil.waterlogging_fraction
        + c.support_hazard_erosion_weight * soil.erosion_risk, 0, 1,
    )
    fuel = resources.by_resource["fuelwood"]
    local_variety = np.maximum.reduce([
        caps["cultivable_fields"], caps["wet_ground"], caps["marginal_upland"], caps["orchard_ground"],
    ])
    complement = np.clip(
        _COMPLEMENT_LOCAL_WEIGHT * local_variety
        + _COMPLEMENT_NEIGHBOR_WEIGHT * _neighbor_max(local_variety, _COMPLEMENT_RADIUS_CELLS), 0, 1,
    )
    workable_floor = c.support_workable_floor
    base_constraint = (
        np.minimum(freshwater / c.support_freshwater_saturation, 1.0) * thermal
        * (workable_floor + (1 - workable_floor) * workable) * reliability
        * (1.0 - c.support_hazard_penalty * hazard)
    )
    legacy = np.where(land, (conservative_food + aquatic_food) * base_constraint, 0.0)
    # Reference calculations use the precision published in world.json so a
    # tile trace can be reproduced from the static export.
    reference = catalogue_support(
        cell_ha, elevation, climate, hydrology, soil, vegetation, food, resources,
        portfolio, technology, production_systems, fishing,
    )
    suitability = np.where(land, base_constraint, 0.0)
    conservative = np.where(land, reference.people, 0.0)
    dense = conservative * suitability * np.minimum.reduce((
        np.clip(freshwater / _DENSE_FRESHWATER_SATURATION, 0, 1),
        np.clip((fuel + _DENSE_FUEL_OFFSET) / c.support_dense_fuel_saturation, 0, 1),
        workable,
    )) * c.support_dense_factor
    omissions = np.where(land, 4, 0).astype(np.int8)  # groundwater, fuel harvest, storms, disease
    return PopulationSupportLayer(
        conservative_food, attainable_food, aquatic_food, freshwater, freshwater_distance,
        freshwater_reliability, routed_freshwater, local_runoff_freshwater, thermal, useful,
        workable, reliability, hazard, fuel, complement, conservative, reference.nutrient_ceiling_people,
        dense, omissions, reference, legacy, suitability,
    )


def _land_hours_per_km(mode, slope, wet, obstruction):
    return (1 / mode.speed_kmh) * (
        1 + (slope / mode.slope_scale_m_per_km) ** mode.slope_exponent
        + mode.wet_penalty * wet + mode.obstruction_penalty * obstruction
    )


def _movement_fields(config, elevation, hydrology, soil, vegetation, resources):
    c = config
    land = hydrology.surface_class_code == SURFACE_LAND
    slope = np.maximum(0, elevation.slope_m_per_km)
    wet = np.clip(soil.waterlogging_fraction + hydrology.seasonally_inundated_fraction, 0, 1)
    obstruction = np.clip(vegetation.tree_cover_fraction + c.movement_shrub_obstruction_weight * vegetation.shrub_cover_fraction, 0, 1)
    foot = _land_hours_per_km(c.movement_foot, slope, wet, obstruction)
    pack = _land_hours_per_km(LandMovementMode(c.movement_pack_speed_kmh, *_PACK_SHAPE), slope, wet, obstruction)
    wagon = _land_hours_per_km(_WAGON_UNIMPROVED, slope, wet, obstruction)
    improved = _land_hours_per_km(
        LandMovementMode(c.movement_wagon_improved_potential_speed_kmh, *_WAGON_IMPROVED_SHAPE), slope, wet, obstruction,
    )
    for arr in (foot, pack, wagon, improved):
        arr[~land] = np.inf
    # Lakes stay navigable outright; resource potential scores lake access only partially.
    navigable = (resources.by_resource["navigability"] >= config.navigable_water_threshold) | (hydrology.lake_id >= 0)
    inland = np.where(navigable, (1 / c.movement_inland_water_speed_kmh) * (1 + np.clip(
        slope / c.movement_inland_water_slope_scale_m_per_km, 0, _INLAND_WATER_SLOPE_CAP
    )), np.inf)
    _, _, coast = coastal_masks(hydrology.surface_class_code)
    coastal = np.where(coast, 1 / _COASTAL_SAILING_SPEED_KMH, np.inf)
    barrier = np.clip(
        np.log1p(hydrology.discharge_m3_s) / np.log(1 + c.movement_barrier_reference_discharge_m3_s), 0, 1
    ) * land
    ford = np.where(land, np.clip(_FORD_BASE - barrier - _FORD_HIGH_FLOW_WEIGHT * hydrology.high_flow_ratio, 0, 1), 0)
    ferry = np.where(land, np.clip(barrier * hydrology.perenniality_index * (1 - c.movement_ferry_high_flow_weight * hydrology.high_flow_ratio), 0, 1), 0)
    bridge = np.where(land, np.clip((1 - barrier) * (1 - hydrology.seasonally_inundated_fraction) * (1 / (1 + slope / _BRIDGE_SLOPE_SCALE_M_PER_KM)), 0, 1), 0)
    reliability = np.clip(
        1 - c.movement_reliability_high_flow_weight * hydrology.high_flow_ratio
        - c.movement_reliability_wet_weight * wet, _MOVEMENT_RELIABILITY_FLOOR, 1,
    )
    return MovementGeographyLayer(foot, pack, wagon, improved, inland, coastal, reliability, barrier, ford, ferry, bridge, navigable)


def _candidate_reason(
    x, y, support, movement, hydrology, coastal_land, harbour, lake_access_id,
    config,
) -> tuple[str, ...]:
    reasons: list[str] = []
    if support.conservative_support_people[y, x] >= config.candidate_productive_district_people:
        reasons.append("productive district centre")
    if support.complementary_resource_access[y, x] >= _RESOURCE_INTERFACE_COMPLEMENT:
        reasons.append("resource-zone interface")
    if hydrology.estuary_id[y, x] >= 0:
        reasons.extend(("river mouth or estuary", "land-water transshipment opportunity"))
    if hydrology.discharge_m3_s[y, x] >= _MAJOR_RIVER_DISCHARGE_M3_S:
        reasons.append("major river corridor")
        if movement.ferry_suitability[y, x] >= _FERRY_REASON_THRESHOLD:
            reasons.append("ferry crossing opportunity")
    if lake_access_id is not None:
        reasons.extend(("productive lake district", "lake-shore access"))
    if coastal_land[y, x]:
        reasons.append("coastal access")
    if harbour[y, x] >= config.harbour_role_threshold:
        reasons.append("sheltered harbour opportunity")
    return tuple(dict.fromkeys(reasons))


def _adjacent_lake_id(x, y, hydrology, topology) -> int | None:
    lake_ids = []
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        neighbor = topology.neighbor_cell(x, y, dx, dy)
        if neighbor is None:
            continue
        lake_id = int(hydrology.lake_id[neighbor[1], neighbor[0]])
        if lake_id >= 0:
            lake_ids.append(lake_id)
    return min(lake_ids) if lake_ids else None


def _resource_attraction(config, resources, shape):
    """Multiplier above one where configured resources pull centres towards them."""
    attraction = np.zeros(shape, dtype=float)
    for resource_id, weight in config.resource_attraction_weights.items():
        if resource_id not in resources.by_resource:
            raise ValueError(f"resource_attraction_weights names unknown resource {resource_id!r}")
        attraction += weight * resources.by_resource[resource_id]
    return 1.0 + attraction


def _detect_candidates(
    config, topology, elevation, hydrology, support, movement,
    coastal_land, harbour, estuarine_access, attraction, seed,
):
    land = hydrology.surface_class_code == SURFACE_LAND
    cell_scale = min(topology.cell_width_km, topology.cell_height_km)
    radius = max(1, int(ceil(config.candidate_service_radius_km / cell_scale)))
    score = (
        support.conservative_support_people * support.settlement_suitability
        + config.candidate_concentrated_weight * support.concentrated_population_potential
    ) * attraction
    maxima = _neighbor_max(score, radius)
    cell_area = topology.cell_width_km * topology.cell_height_km
    resource_mask = land & (score >= maxima - 1e-8) & (support.conservative_support_people / cell_area >= config.candidate_min_density_people_km2)
    harbour_candidate = (
        coastal_land
        & (harbour >= config.harbour_candidate_threshold)
        & (support.conservative_support_people >= config.harbour_candidate_min_support_people)
    )
    lake_shore = land & (_neighbor_max((hydrology.lake_id >= 0).astype(float), 1) > 0)
    lake_shore_candidate = (
        lake_shore
        & (support.conservative_support_people >= config.harbour_candidate_min_support_people)
    )
    strategic = land & (
        (hydrology.estuary_id >= 0)
        | (
            (hydrology.discharge_m3_s >= config.candidate_strategic_min_discharge_m3_s)
            & (movement.ferry_suitability >= config.candidate_strategic_min_ferry)
        )
        | harbour_candidate
        | lake_shore_candidate
    )
    supported_centre = (
        support.conservative_support_people
        >= config.candidate_min_support_people
    )
    raw = list(zip(*np.nonzero((resource_mask | strategic) & supported_centre)))
    raw.sort(key=lambda p: (-score[p], p[0], p[1]))
    kept: list[tuple[int, int]] = []
    for y, x in raw:
        pos = topology.cell_center(x, y)
        if any(topology.distance(pos, topology.cell_center(kx, ky)) < config.candidate_service_radius_km for ky, kx in kept):
            continue
        kept.append((y, x))
    candidates = []
    for y, x in sorted(kept):
        x, y = int(x), int(y)
        lake_access_id = _adjacent_lake_id(x, y, hydrology, topology)
        reasons = _candidate_reason(
            x, y, support, movement, hydrology, coastal_land, harbour,
            lake_access_id, config,
        )
        if not reasons:
            continue
        digest = sha1(f"{seed}:{x}:{y}:{'|'.join(reasons)}".encode()).hexdigest()[:10]
        roles = []
        if "productive district centre" in reasons: roles.append("local agricultural market")
        navigable_river = bool(
            movement.navigable_water[y, x] and hydrology.lake_id[y, x] < 0
        )
        if navigable_river: roles.append("river-port opportunity")
        if hydrology.estuary_id[y, x] >= 0 or harbour[y, x] >= config.port_role_threshold:
            roles.append("port opportunity")
        if hydrology.estuary_id[y, x] >= 0:
            roles.append("transshipment centre")
        if lake_access_id is not None:
            roles.append("lake-port or ferry opportunity")
        if "ferry crossing opportunity" in reasons: roles.append("ferry or crossing centre")
        centre_x_km, centre_y_km = topology.cell_center(x, y)
        candidates.append(CandidateCentre(
            f"candidate.{x}.{y}.{digest}", x, y, float(centre_x_km), float(centre_y_km), max(topology.cell_width_km, topology.cell_height_km),
            reasons, float(support.conservative_support_people[y, x]), float(support.attainable_support_people[y, x]),
            float(support.concentrated_population_potential[y, x]), tuple(dict.fromkeys(roles)),
            bool(coastal_land[y, x]), float(harbour[y, x]), float(estuarine_access[y, x]),
            navigable_river, lake_access_id is not None, lake_access_id,
        ))
    return tuple(candidates)


def _straight_corridor(a, b, topology):
    dx = topology.delta_x(a.x_km, b.x_km)
    dy = b.y_km - a.y_km
    steps = max(1, int(ceil(max(abs(dx) / topology.cell_width_km, abs(dy) / topology.cell_height_km))))
    cells = []
    for i in range(steps + 1):
        t = i / steps
        x = int(topology.wrap_x(a.x_km + dx * t) / topology.cell_width_km) % topology.grid_width
        y = min(topology.grid_height - 1, max(0, int((a.y_km + dy * t) / topology.cell_height_km)))
        if not cells or cells[-1] != (x, y): cells.append((x, y))
    return tuple(cells)


def _build_connections(config, topology, candidates, movement, hydrology, elevation, sailing):
    pairs: set[tuple[int, int]] = set()
    cfg = config
    centre_x = np.array([candidate.x_km for candidate in candidates])
    centre_y = np.array([candidate.y_km for candidate in candidates])
    inland_access = np.array([candidate.navigable_river_access or candidate.navigable_lake_access
                              for candidate in candidates], dtype=bool)
    for i, a in enumerate(candidates):
        # Sort numeric arrays rather than constructing and sorting one Python
        # tuple per candidate pair. Stable sorting keeps the index tie break.
        dx = (centre_x - a.x_km + topology.width_km / 2) % topology.width_km - topology.width_km / 2
        distances = np.hypot(dx, centre_y - a.y_km)
        distances[i] = np.inf
        ordered = np.argsort(distances, kind="stable")
        ordered = ordered[ordered != i]
        proposed = ordered[:cfg.general_neighbor_count].tolist()
        if a.coastal_access:
            proposed += [int(j) for j in ordered if candidates[j].coastal_access][:cfg.mode_neighbor_count]
        if a.navigable_river_access or a.navigable_lake_access:
            watershed = hydrology.watershed_id[a.y_index, a.x_index]
            proposed += [int(j) for j in ordered
                if inland_access[j]
                and (
                    hydrology.watershed_id[candidates[j].y_index, candidates[j].x_index] == watershed
                    or (
                        a.lake_access_id is not None
                        and a.lake_access_id == candidates[j].lake_access_id
                    )
                )
            ][:cfg.mode_neighbor_count]
        for j in proposed:
            distance = topology.distance((a.x_km, a.y_km), (candidates[j].x_km, candidates[j].y_km))
            if distance <= cfg.maximum_water_link_km:
                pairs.add(tuple(sorted((i, j))))
    edges = []
    for i, j in sorted(pairs):
        a, b = candidates[i], candidates[j]
        distance = topology.distance((a.x_km, a.y_km), (b.x_km, b.y_km))
        corridor = _straight_corridor(a, b, topology)
        ys = np.array([p[1] for p in corridor]); xs = np.array([p[0] for p in corridor])
        land_fraction = float(np.mean(np.isfinite(movement.foot_hours_per_km[ys, xs])))
        modes: list[str] = []
        costs: dict[str, float] = {}
        if land_fraction >= cfg.connection_min_land_fraction and distance <= config.maximum_land_link_km:
            for name, field in (("foot", movement.foot_hours_per_km), ("pack", movement.pack_hours_per_km), ("wagon_unimproved", movement.wagon_unimproved_hours_per_km), ("wagon_improved_potential", movement.wagon_improved_potential_hours_per_km)):
                finite = field[ys, xs][np.isfinite(field[ys, xs])]
                if finite.size:
                    modes.append(name); costs[name] = float(distance * np.mean(finite))
        same_watershed = hydrology.watershed_id[a.y_index, a.x_index] == hydrology.watershed_id[b.y_index, b.x_index]
        same_lake = a.lake_access_id is not None and a.lake_access_id == b.lake_access_id
        shared_inland_water = same_watershed or same_lake
        endpoint_water = (
            (a.navigable_river_access or a.navigable_lake_access)
            and (b.navigable_river_access or b.navigable_lake_access)
        )
        navigable_fraction = float(np.mean(movement.navigable_water[ys, xs]))
        if shared_inland_water and endpoint_water and navigable_fraction >= cfg.connection_min_navigable_fraction:
            modes.append("river_or_lake"); costs["river_or_lake"] = distance / cfg.connection_river_speed_kmh
        coastal_route = None
        if a.coastal_access and b.coastal_access and distance <= cfg.maximum_water_link_km:
            route = sailing.route(
                (a.x_index, a.y_index), (b.x_index, b.y_index),
                wind_aware=False, include_path=True,
                max_difficulty=cfg.maximum_water_link_km,
            )
            if route.status == "found":
                route_distance = (route.departure_access_km + route.open_water_distance_km
                                  + route.arrival_access_km)
                if route_distance <= cfg.maximum_water_link_km:
                    coastal_route = (
                        ((a.x_index, a.y_index), *route.path, (b.x_index, b.y_index)),
                        route_distance,
                    )
        if coastal_route is not None:
            modes.append("coastal_sailing")
            costs["coastal_sailing"] = coastal_route[1] / cfg.connection_coastal_speed_kmh
        if not modes: continue
        if coastal_route is not None:
            corridor = coastal_route[0]
            ys = np.array([p[1] for p in corridor]); xs = np.array([p[0] for p in corridor])
        barrier = float(np.max(movement.river_barrier_strength[ys, xs]))
        obstacles = []
        improvements = []
        if barrier > _BARRIER_OBSTACLE_THRESHOLD:
            obstacles.append("major river crossing")
            improvements.append("ferry or technically feasible fixed crossing")
        if float(np.max(elevation.elevation_m[ys, xs]) - max(elevation.elevation_m[a.y_index, a.x_index], elevation.elevation_m[b.y_index, b.x_index])) > _HIGH_RELIEF_M:
            obstacles.append("high relief")
        if "wagon_improved_potential" in modes: improvements.append("constructed road")
        if "river_or_lake" in modes and "foot" in modes: improvements.append("managed transshipment")
        endpoint_navigation = movement.navigable_water[a.y_index, a.x_index] and movement.navigable_water[b.y_index, b.x_index]
        relief_range = float(np.max(elevation.elevation_m[ys, xs]) - np.min(elevation.elevation_m[ys, xs]))
        if (
            endpoint_navigation and not shared_inland_water
            and distance <= _CANAL_MAX_DISTANCE_KM
            and relief_range <= _CANAL_MAX_RELIEF_M
        ):
            improvements.append("canal opportunity (not constructed)")
        reliability = float(np.mean(movement.seasonal_reliability[ys, xs]))
        capacity = max((
            cfg.connection_capacity_coastal if m == "coastal_sailing"
            else cfg.connection_capacity_river_or_lake if m == "river_or_lake"
            else cfg.connection_capacity_wagon if "wagon" in m
            else _CAPACITY_FOOT_OR_PACK
        ) for m in modes) * reliability
        digest = sha1(f"{a.id}|{b.id}".encode()).hexdigest()[:10]
        direction = {m: (1.0, 1.0) for m in modes}
        if "river_or_lake" in modes:
            downhill = 0 if elevation.elevation_m[a.y_index, a.x_index] <= elevation.elevation_m[b.y_index, b.x_index] else 1
            direction["river_or_lake"] = (
                (_UPHILL_MULTIPLIER, _DOWNHILL_MULTIPLIER) if downhill == 1
                else (_DOWNHILL_MULTIPLIER, _UPHILL_MULTIPLIER)
            )
        transfers = []
        if barrier > _BARRIER_OBSTACLE_THRESHOLD:
            if float(np.max(movement.ferry_suitability[ys, xs])) >= _FERRY_TRANSFER_THRESHOLD: transfers.append("ferry opportunity")
            if float(np.max(movement.bridge_feasibility[ys, xs])) >= _BRIDGE_TRANSFER_THRESHOLD: transfers.append("fixed-crossing opportunity")
        if len(set(modes) & {"river_or_lake", "coastal_sailing"}) and any("wagon" in mode or mode in {"foot", "pack"} for mode in modes):
            transfers.append("land-water transshipment")
        provenance = ["shared cylindrical topology", "derived physical movement fields"]
        if coastal_route is not None:
            provenance.append("routed coastal-water corridor")
        edges.append(PotentialConnection(
            f"connection.{digest}", a.id, b.id, tuple(modes), distance,
            None if coastal_route is None else float(coastal_route[1]),
            costs, direction, reliability,
            tuple(obstacles), tuple(transfers), capacity, tuple(dict.fromkeys(improvements)), corridor,
            land_fraction, navigable_fraction, tuple(provenance),
            ("surface condition and maintained infrastructure", "security and political access", "wind speed, seasonality, and sea state"),
        ))
    return tuple(edges)


def _network_diagnostics(config, candidates, connections):
    by_id = {candidate.id: candidate for candidate in candidates}
    incident: dict[str, list[tuple[PotentialConnection, str]]] = {candidate.id: [] for candidate in candidates}
    flows = []
    for edge in connections:
        least_mode, least_cost = min(edge.cost_hours_by_mode.items(), key=lambda item: (item[1], item[0]))
        a = by_id[edge.origin_id]; b = by_id[edge.destination_id]
        mass = (max(a.conservative_local_support_people, 0) * max(b.conservative_local_support_people, 0)) ** 0.5
        flow = mass * edge.bulk_capacity_index / (1 + least_cost / config.connection_flow_cost_scale_hours)
        flows.append(PotentialFlowDiagnostic(edge.id, float(flow), least_mode))
        incident[a.id].append((edge, b.id)); incident[b.id].append((edge, a.id))
    flow_by_edge = {item.connection_id: item.potential_flow_index for item in flows}
    diagnostics = []
    for candidate in candidates:
        links = incident[candidate.id]
        modes = {mode for edge, _ in links for mode in edge.eligible_modes}
        reachable = sum(by_id[other].conservative_local_support_people for _, other in links)
        traffic = sum(flow_by_edge[edge.id] for edge, _ in links)
        redundancy = max(0, len(links) - 1)
        chokepoint = traffic / (1 + redundancy) if links else 0.0
        diagnostics.append(CentreNetworkDiagnostic(
            candidate.id, len(links), len(modes), float(reachable), float(traffic),
            redundancy, float(chokepoint),
        ))
    return tuple(flows), tuple(diagnostics)


def _assign_catchments(config, topology, candidates, support, movement, elevation):
    h, w = elevation.elevation_m.shape
    local = np.full((h, w), -1, dtype=np.int32)
    bulk = np.full((h, w), -1, dtype=np.int32)
    primary_fraction = np.zeros((h, w), dtype=float)
    unassigned = np.ones((h, w), dtype=float)
    entitlements = []
    land = np.isfinite(movement.foot_hours_per_km)
    # Both travel rates belong to the source cell, so they multiply every
    # centre distance by the same value. Only the two nearest centres can
    # receive a share, and the nearest is also the local-foot winner.
    nearest = np.full((h, w), -1, dtype=np.int32)
    second = np.full((h, w), -1, dtype=np.int32)
    if candidates:
        centre_x = np.array([centre.x_km for centre in candidates])
        centre_y = np.array([centre.y_km for centre in candidates])
        ys, xs = np.nonzero(land & (support.conservative_support_people > 0))
        for start in range(0, len(xs), 1024):
            stop = min(start + 1024, len(xs))
            block_x = (xs[start:stop] + 0.5) * topology.cell_width_km
            block_y = (ys[start:stop] + 0.5) * topology.cell_height_km
            dx = (centre_x[None, :] - block_x[:, None] + topology.width_km / 2) % topology.width_km - topology.width_km / 2
            distances = np.hypot(dx, centre_y[None, :] - block_y[:, None])
            rows = np.arange(stop - start)
            first = np.argmin(distances, axis=1)
            nearest[ys[start:stop], xs[start:stop]] = first
            if len(candidates) > 1:
                distances[rows, first] = np.inf
                second[ys[start:stop], xs[start:stop]] = np.argmin(distances, axis=1)
    for y in range(h):
        for x in range(w):
            available = float(support.conservative_support_people[y, x])
            if not land[y, x] or available <= 0: continue
            position = topology.cell_center(x, y)
            ranked = []
            land_rate = min(float(movement.wagon_unimproved_hours_per_km[y, x]), float(movement.foot_hours_per_km[y, x]))
            water_rate = float(movement.inland_water_hours_per_km[y, x])
            rate = min(land_rate, water_rate) if np.isfinite(water_rate) else land_rate
            for idx in (nearest[y, x], second[y, x]):
                if idx < 0: continue
                centre = candidates[idx]
                distance = topology.distance(position, (centre.x_km, centre.y_km))
                ranked.append((distance * rate, idx))
            ranked.sort()
            assignments = []
            if ranked and ranked[0][0] <= config.bulk_catchment_budget_hours:
                eligible = ranked[:2]
                eligible = [
                    item for item in eligible
                    if item[0] <= config.bulk_catchment_budget_hours
                    and item[0] <= ranked[0][0] * _CATCHMENT_TIE_TOLERANCE + 1e-9
                ]
                weights = np.array([1 / (1 + cost) for cost, _ in eligible]); weights /= weights.sum()
                # Remote support retains a growing unassigned/dispersed share.
                assigned_total = max(
                    _CATCHMENT_MIN_ASSIGNED_FRACTION,
                    1 - ranked[0][0] / (config.bulk_catchment_budget_hours * config.catchment_remote_tail),
                )
                for weight, (cost, idx) in zip(weights, eligible):
                    assignments.append(EntitlementShare(candidates[idx].id, float(weight * assigned_total), "wagon_or_foot", float(cost)))
                bulk[y, x] = ranked[0][1]
                primary_fraction[y, x] = assignments[0].fraction
                unassigned[y, x] = 1 - sum(item.fraction for item in assignments)
                if nearest[y, x] >= 0 and topology.distance(position, (candidates[nearest[y, x]].x_km, candidates[nearest[y, x]].y_km)) * float(movement.foot_hours_per_km[y, x]) <= config.local_catchment_budget_hours:
                    local[y, x] = nearest[y, x]
            entitlements.append(ResourceEntitlement(
                f"cell.{x}.{y}", "support.reference_food_person_equivalent", "period.annual", available, "people",
                tuple(assignments), float(unassigned[y, x]), None if assignments else "outside economical major-centre catchment",
            ))
    return local, bulk, primary_fraction, unassigned, tuple(entitlements)


CONTRACT = StageContract(
    "population_geography",
    produces=("population_geography",),
    reads=(
        "elevation.slope_m_per_km",
        "climate.annual_precipitation_mm", "climate.annual_temperature_c",
        "climate.seasonal_precipitation_mm",
        "climate.seasonal_temperature_amplitude_c",
        "elevation.elevation_m",
        "food.by_category", "food.land_capability_fractions", "food.dry_land_fraction",
        "hydrology.discharge_m3_s", "hydrology.estuary_id", "hydrology.high_flow_ratio", "hydrology.lake_id",
        "hydrology.local_runoff_mm", "hydrology.low_flow_ratio", "hydrology.perenniality_index",
        "hydrology.seasonally_inundated_fraction",
        "hydrology.surface_class_code", "hydrology.watershed_id",
        "hydrology.geomorphic_floodplain_fraction", "hydrology.river_segment_id",
        # Fishing, fuelwood, navigability, and coastal transport are owned by resource potential.
        "resource_potential.aquatic_edible_food_kg_year", "resource_potential.by_resource",
        "resource_potential.fishing_entitlement_kg_year",
        "sailing.route",
        "soil.erosion_risk", "soil.waterlogging_fraction", "soil.mineral_nutrient_supply", "soil.salinity", "soil.clay_fraction",
        "vegetation.growing_season_fraction",
        "vegetation.moisture_availability",
        "vegetation.shrub_cover_fraction", "vegetation.tree_cover_fraction",
    ),
    source="backend.population_geography.generate_population_geography",
)


def generate_population_geography(
    config: PopulationGeographyConfig,
    topology: CylindricalTopology,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    soil: SoilLayer,
    vegetation: VegetationLayer,
    food: FoodProductionPotentialLayer,
    resources: ResourcePotentialLayer,
    sailing: SailingLayer,
    *,
    seed: int,
    production_systems=PRODUCTION_SYSTEMS,
    fishing=FishingConfig(),
) -> PopulationGeographyLayer:
    support = _support_fields(
        config, topology, elevation, climate, hydrology, soil, vegetation, food, resources,
        production_systems, fishing,
    )
    movement = _movement_fields(config, elevation, hydrology, soil, vegetation, resources)
    _, coastal_land, _ = coastal_masks(hydrology.surface_class_code)
    harbour = resources.by_resource["sheltered_harbour"]
    estuarine_access = resources.by_resource["estuarine_access"]
    attraction = _resource_attraction(config, resources, coastal_land.shape)
    candidates = _detect_candidates(
        config, topology, elevation, hydrology, support, movement,
        coastal_land, harbour, estuarine_access, attraction, seed,
    )
    connections = _build_connections(config, topology, candidates, movement, hydrology, elevation, sailing)
    potential_flows, network_diagnostics = _network_diagnostics(config, candidates, connections)
    local, bulk, primary, unassigned, entitlements = _assign_catchments(config, topology, candidates, support, movement, elevation)
    c = config
    return PopulationGeographyLayer(
        c.package_id, c.version, c.reference_portfolio_id, support, movement, candidates, connections,
        entitlements, potential_flows, network_diagnostics, local, bulk, primary, unassigned,
        ("groundwater and springs", "sustainable harvested fuel", "detailed storminess and sea state", "disease and sanitation", "survey-scale passes, channels, and harbors"),
    )


build_population_geography = timed_generation("population_geography_generation_seconds")(
    generate_population_geography,
)
