"""Species-neutral present-day occupation of canonical candidate centres."""
from __future__ import annotations

from dataclasses import dataclass
from math import isclose, log1p

import numpy as np

from .generation_result import RuleParameter, StageContract, timed_generation
from .randomness import derive_seed
from .world import SettlementSnapshotConfig


MINIMUM_LOCAL_SUPPORT = 100.0
COMPETITION_RADIUS_KM = 700.0
LOCAL_COMPETITION_RADIUS_KM = 150.0
CITY_POPULATION = 250_000.0
TOWN_POPULATION = 20_000.0
RURAL_VILLAGE_FRACTION = 0.6
RURAL_HAMLET_FRACTION = 0.25
REFERENCE_VILLAGE_POPULATION = 700.0
REFERENCE_HAMLET_POPULATION = 120.0

RULE_PARAMETERS = (
    RuleParameter("settlement.minimum_local_support", "backend.settlement_snapshot.MINIMUM_LOCAL_SUPPORT", "reference people", "Minimum assigned support at an occupied candidate."),
    RuleParameter("settlement.competition_radius_km", "backend.settlement_snapshot.COMPETITION_RADIUS_KM", "km", "Maximum radius of competition between similar centres."),
    RuleParameter("settlement.local_competition_radius_km", "backend.settlement_snapshot.LOCAL_COMPETITION_RADIUS_KM", "km", "Maximum radius of competition between local centres."),
    RuleParameter("settlement.city_population", "backend.settlement_snapshot.CITY_POPULATION", "reference people", "City display threshold."),
    RuleParameter("settlement.town_population", "backend.settlement_snapshot.TOWN_POPULATION", "reference people", "Town display threshold."),
    RuleParameter("settlement.rural_village_fraction", "backend.settlement_snapshot.RURAL_VILLAGE_FRACTION", "fraction", "Provisional share of dispersed population used to estimate village counts."),
    RuleParameter("settlement.rural_hamlet_fraction", "backend.settlement_snapshot.RURAL_HAMLET_FRACTION", "fraction", "Provisional share of dispersed population used to estimate hamlet counts."),
    RuleParameter("settlement.reference_village_population", "backend.settlement_snapshot.REFERENCE_VILLAGE_POPULATION", "reference people", "Reference size used only for aggregate village-count estimates."),
    RuleParameter("settlement.reference_hamlet_population", "backend.settlement_snapshot.REFERENCE_HAMLET_POPULATION", "reference people", "Reference size used only for aggregate hamlet-count estimates."),
)


@dataclass(frozen=True)
class CandidateOccupation:
    candidate_id: str
    occupied: bool
    accessible_target_people: float
    site_score: float
    network_strength: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Settlement:
    id: str
    candidate_id: str
    x_km: float
    y_km: float
    refinement_radius_km: float
    population_reference_people: float
    tier: str
    size_class: str
    roles: tuple[str, ...]
    potential_connection_ids: tuple[str, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class SourceAllocation:
    source_id: str
    target_reference_people: float
    settlement_allocations: tuple[tuple[str, float], ...]
    dispersed_reference_people: float
    unplaced_reference_people: float


@dataclass(frozen=True)
class RuralPlaceEstimate:
    source_id: str
    rural_reference_people: float
    estimated_villages: int
    estimated_hamlets: int


@dataclass(frozen=True)
class SettlementSnapshotLayer:
    package_version: str
    population_unit: str
    settlements: tuple[Settlement, ...]
    candidate_decisions: tuple[CandidateOccupation, ...]
    source_allocations: tuple[SourceAllocation, ...]
    rural_place_estimates: tuple[RuralPlaceEstimate, ...]
    dispersed_population: np.ndarray
    target_reference_people: float
    settled_reference_people: float
    urban_reference_people: float
    rural_centre_reference_people: float
    dispersed_reference_people: float
    unplaced_reference_people: float
    omitted_constraints: tuple[str, ...]


CONTRACT = StageContract(
    "settlement_snapshot", ("settlement_snapshot",),
    ("population_geography.candidates", "population_geography.connections",
     "population_geography.entitlements", "population_geography.support",
     "network_development.centres"),
    "backend.settlement_snapshot.generate_settlement_snapshot",
)


def generate_settlement_snapshot(config: SettlementSnapshotConfig, topology, geography, network):
    config.validate()
    candidates = geography.candidates
    centres = {item.candidate_id: item for item in network.centres}
    if {item.id for item in candidates} != set(centres):
        raise ValueError("network centre IDs must match canonical candidates")
    entitled = sorted((item for item in geography.entitlements
                       if item.resource_id == "support.reference_food_person_equivalent"),
                      key=lambda item: item.source_id)
    if len({item.source_id for item in entitled}) != len(entitled):
        raise ValueError("support source IDs must be unique")
    available_total = sum(item.available_quantity for item in entitled)
    source_total = float(np.sum(geography.support.conservative_support_people))
    if not isclose(available_total, source_total, rel_tol=1e-7, abs_tol=1e-3):
        raise ValueError("source entitlements must reconcile with conservative support")
    # Each entitlement is a source-cell total. Shares only govern which centre
    # can receive its settled fraction; the remainder stays at its source.
    accessible = {item.id: 0.0 for item in candidates}
    for item in entitled:
        target = item.available_quantity * config.population_fraction_of_support
        if target < 0 or not np.isfinite(target):
            raise ValueError("source support must be finite and nonnegative")
        if not 0 <= item.unassigned_fraction <= 1 or any(not 0 <= share.fraction <= 1 for share in item.assignments):
            raise ValueError("entitlement fractions must be in [0, 1]")
        if not isclose(sum(share.fraction for share in item.assignments) + item.unassigned_fraction,
                       1.0, abs_tol=1e-6):
            raise ValueError("source entitlement does not conserve support")
        for share in sorted(item.assignments, key=lambda share: share.centre_id):
            accessible[share.centre_id] += target * share.fraction

    ranked = []
    for candidate in candidates:
        centre = centres[candidate.id]
        # A broad periodic field gives nearby sites a related inherited-looking
        # advantage, with a smaller stable site-level tie break.
        scale = COMPETITION_RADIUS_KM * 2
        width = max(1, round(topology.width_km / scale))
        px, py = candidate.x_km / topology.width_km * width, candidate.y_km / scale
        ix, iy = int(px), int(py)
        fx, fy = px - ix, py - iy
        def lattice(dx, dy):
            return np.random.default_rng(derive_seed(config.snapshot_seed, "settlement-region",
                                                     f"{(ix + dx) % width}.{iy + dy}")).uniform(-1, 1)
        persistence = ((1 - fx) * (1 - fy) * lattice(0, 0) + fx * (1 - fy) * lattice(1, 0)
                       + (1 - fx) * fy * lattice(0, 1) + fx * fy * lattice(1, 1))
        persistence += 0.25 * np.random.default_rng(derive_seed(config.snapshot_seed, "settlement-site", candidate.id)).uniform(-1, 1)
        strategic = 0.25 if any(role in candidate.roles for role in
                                ("port opportunity", "river-port opportunity", "ferry or crossing centre")) else 0.0
        score = (log1p(accessible[candidate.id]) * (0.5 + centre.development_strength)
                 + strategic + config.persistence_strength * persistence)
        ranked.append((candidate, score))
    ranked.sort(key=lambda row: (-row[1], row[0].id))
    urban_sites = set()
    local_sites = set()
    decision_reason = {}
    for candidate, score in ranked:
        support = accessible[candidate.id]
        if support < MINIMUM_LOCAL_SUPPORT or (config.urban_share == 0 and config.rural_centre_share == 0):
            decision_reason[candidate.id] = "insufficient accessible support for an explicit settlement"
            continue
        nearby_urban = min(((topology.distance((candidate.x_km, candidate.y_km),
                                               (other.x_km, other.y_km)), other.id)
                            for other in candidates if other.id in urban_sites
                            and topology.distance((candidate.x_km, candidate.y_km),
                                                  (other.x_km, other.y_km)) < COMPETITION_RADIUS_KM * config.centre_concentration),
                           default=None)
        if config.urban_share > 0 and nearby_urban is None:
            urban_sites.add(candidate.id)
            decision_reason[candidate.id] = "regional centre with accessible support"
            continue
        nearby_local = min(((topology.distance((candidate.x_km, candidate.y_km),
                                               (other.x_km, other.y_km)), other.id)
                            for other in candidates if other.id in local_sites
                            and topology.distance((candidate.x_km, candidate.y_km),
                                                  (other.x_km, other.y_km)) < LOCAL_COMPETITION_RADIUS_KM * config.centre_concentration),
                           default=None)
        if config.rural_centre_share > 0 and nearby_local is None:
            local_sites.add(candidate.id)
            decision_reason[candidate.id] = "local rural service centre with accessible support"
        else:
            stronger = nearby_local or nearby_urban
            decision_reason[candidate.id] = (f"local service concentrated at {stronger[1]}"
                                             if stronger else "insufficient local-centre budget")

    urban_coverable = sum(item.available_quantity * config.population_fraction_of_support for item in entitled
                          if any(share.centre_id in urban_sites for share in item.assignments))
    rural_coverable = sum(item.available_quantity * config.population_fraction_of_support for item in entitled
                          if any(share.centre_id in local_sites for share in item.assignments))
    world_target = sum(item.available_quantity * config.population_fraction_of_support for item in entitled)
    urban_fraction = min(1.0, config.urban_share * world_target / urban_coverable) if urban_coverable > 0 else 0.0
    rural_centre_fraction = (min(1.0, config.rural_centre_share * world_target / rural_coverable)
                             if rural_coverable > 0 else 0.0)
    source_rows = []
    dispersed = np.zeros_like(geography.support.conservative_support_people, dtype=float)
    population = {candidate.id: 0.0 for candidate in candidates}
    for item in sorted(entitled, key=lambda row: row.source_id):
        _, sx, sy = item.source_id.split(".")
        x, y = int(sx), int(sy)
        target = float(item.available_quantity * config.population_fraction_of_support)
        urban_shares = sorted((share.centre_id, share.fraction) for share in item.assignments
                              if share.centre_id in urban_sites)
        local_shares = sorted((share.centre_id, share.fraction) for share in item.assignments
                              if share.centre_id in local_sites)
        allocations_list = []
        for shares, fraction in ((urban_shares, urban_fraction), (local_shares, rural_centre_fraction)):
            weight = sum(share for _, share in shares)
            settled_here = min(target * fraction, target * weight) if weight > 0 else 0.0
            allocations_list.extend((cid, settled_here * share / weight) for cid, share in shares)
        allocations = tuple(sorted(allocations_list))
        for cid, amount in allocations:
            population[cid] += amount
        rural = max(0.0, target - sum(amount for _, amount in allocations))
        dispersed[y, x] += rural
        source_rows.append(SourceAllocation(item.source_id, target, allocations, rural, 0.0))

    connections = geography.connections
    settlements = []
    decisions = []
    for candidate, score in sorted(ranked, key=lambda row: row[0].id):
        cid = candidate.id
        amount = population[cid]
        is_occupied = cid in urban_sites | local_sites and amount >= config.minimum_mapped_population - 1e-6
        if cid in urban_sites | local_sites and not is_occupied:
            decision_reason[cid] = "allocated population below explicit-settlement minimum"
        centre = centres[cid]
        decisions.append(CandidateOccupation(cid, is_occupied, accessible[cid], score,
                                             centre.development_strength, (decision_reason[cid],)))
        if not is_occupied:
            continue
        size = "city" if amount >= CITY_POPULATION else "town" if amount >= TOWN_POPULATION else "local centre"
        roles = tuple(role for role in candidate.roles if role in
                      ("local agricultural market", "transshipment centre", "port opportunity",
                       "river-port opportunity", "ferry or crossing centre"))
        service = tuple(sorted(edge.id for edge in connections if edge.origin_id == cid or edge.destination_id == cid))
        tier = "regional urban centre" if cid in urban_sites else "local rural centre"
        settlements.append(Settlement(f"settlement.{cid}", cid, candidate.x_km, candidate.y_km,
                                      candidate.refinement_radius_km, amount, tier, size, roles, service,
                                      (decision_reason[cid], "size from conserved source-cell allocation")))
    # A site that fell below the display minimum does not receive population.
    rejected = {cid for cid in urban_sites | local_sites
                if population[cid] < config.minimum_mapped_population - 1e-6}
    if rejected:
        revised = []
        for row in source_rows:
            kept = tuple((cid, amount) for cid, amount in row.settlement_allocations if cid not in rejected)
            returned = sum(amount for cid, amount in row.settlement_allocations if cid in rejected)
            _, sx, sy = row.source_id.split(".")
            dispersed[int(sy), int(sx)] += returned
            revised.append(SourceAllocation(row.source_id, row.target_reference_people, kept,
                                            row.dispersed_reference_people + returned, 0.0))
        source_rows = revised
    rural_places = tuple(RuralPlaceEstimate(
        row.source_id, row.dispersed_reference_people,
        round(row.dispersed_reference_people * RURAL_VILLAGE_FRACTION / REFERENCE_VILLAGE_POPULATION),
        round(row.dispersed_reference_people * RURAL_HAMLET_FRACTION / REFERENCE_HAMLET_POPULATION),
    ) for row in source_rows if row.dispersed_reference_people > 0)
    settled_total = sum(item.population_reference_people for item in settlements)
    urban_total = sum(item.population_reference_people for item in settlements
                      if item.tier == "regional urban centre")
    rural_centre_total = settled_total - urban_total
    dispersed_total = float(dispersed.sum())
    target_total = sum(item.target_reference_people for item in source_rows)
    if not isclose(settled_total + dispersed_total, target_total, rel_tol=1e-9, abs_tol=1e-3):
        raise ValueError("settlement population does not reconcile with source targets")
    return SettlementSnapshotLayer("2.0.0", "reference-person estimate", tuple(settlements),
                                   tuple(decisions), tuple(source_rows), rural_places, dispersed, target_total,
                                   settled_total, urban_total, rural_centre_total, dispersed_total, 0.0,
                                   ("species-neutral reference food basis", "no dated history or built infrastructure",
                                    "overworld site positions unresolved within candidate refinement radius",
                                    "rural village and hamlet counts are provisional aggregate estimates, not placed sites"))


build_settlement_snapshot = timed_generation("settlement_snapshot_generation_seconds")(
    generate_settlement_snapshot)
