"""Regional network selection from canonical population geography.

All exchange figures are opportunity indices. Development strength is a bounded
share of already assigned support, never an estimate of historical population.
"""
from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from math import exp, isfinite, log, sqrt

import numpy as np

from .generation_result import RuleParameter, StageContract, timed_generation
from .randomness import derive_seed
from .world import NetworkDevelopmentConfig


# Fixed explanatory conversions. Improved-wagon potential requires constructed
# infrastructure and is therefore excluded from available freight modes.
FREIGHT_FOOT_FACTOR = 2.8
FREIGHT_PACK_FACTOR = 2.0
FREIGHT_WAGON_FACTOR = 1.5
FREIGHT_RIVER_FACTOR = 0.65
FREIGHT_COASTAL_FACTOR = 0.45
CAPACITY_FOOT = 0.08
CAPACITY_PACK = 0.15
CAPACITY_WAGON = 0.28
CAPACITY_RIVER = 0.8
CAPACITY_COASTAL = 1.0
FREIGHT_MODE_FACTORS = {"foot": FREIGHT_FOOT_FACTOR, "pack": FREIGHT_PACK_FACTOR,
                        "wagon_unimproved": FREIGHT_WAGON_FACTOR,
                        "river_or_lake": FREIGHT_RIVER_FACTOR, "coastal_sailing": FREIGHT_COASTAL_FACTOR}
FREIGHT_MODE_CAPACITY = {"foot": CAPACITY_FOOT, "pack": CAPACITY_PACK,
                         "wagon_unimproved": CAPACITY_WAGON,
                         "river_or_lake": CAPACITY_RIVER, "coastal_sailing": CAPACITY_COASTAL}
TRANSFER_HOURS = 4.0
RELIABILITY_FLOOR = 0.2
LOCAL_ACCESS_SCALE_HOURS = 12.0
BASE_DEVELOPMENT = 0.08
SELF_SERVICE_RANGE = 0.32
LOCAL_DEVELOPMENT_RANGE = 0.18
EXCHANGE_DEVELOPMENT_RANGE = 0.28
JUNCTION_GAIN = 0.02
TRANSFER_GAIN = 0.08
MARKET_INTEGRATION_BASE = 0.2
MINIMUM_CLUSTER_SUPPORT_MULTIPLE = 0.15
PRESSURE_SUPPORT_FRACTION = 0.08
STRENGTH_RELAXATION = 0.35
FRICTION_RELAXATION = 0.25
LINK_ACTIVITY_SUPPORT_FRACTION = 0.10
LINK_ACTIVITY_MEDIAN_FRACTION = 0.02

RULE_PARAMETERS = (
    RuleParameter("network.freight_transfer_hours", "backend.network_development.TRANSFER_HOURS", "hours", "Mode transfer burden."),
    RuleParameter("network.reliability_floor", "backend.network_development.RELIABILITY_FLOOR", "fraction", "Lowest reliability divisor."),
    RuleParameter("network.base_development", "backend.network_development.BASE_DEVELOPMENT", "fraction", "Local development baseline."),
    RuleParameter("network.self_service_range", "backend.network_development.SELF_SERVICE_RANGE", "fraction", "Own-support contribution to local development."),
    RuleParameter("network.local_development_range", "backend.network_development.LOCAL_DEVELOPMENT_RANGE", "fraction", "Maximum local-access addition."),
    RuleParameter("network.exchange_development_range", "backend.network_development.EXCHANGE_DEVELOPMENT_RANGE", "fraction", "Maximum exchange addition."),
    *(RuleParameter(f"network.freight_{mode}_factor", f"backend.network_development.{name}", "multiplier", "Mode-specific conversion from travel hours to generalized freight hours.")
      for mode, name in (("foot", "FREIGHT_FOOT_FACTOR"), ("pack", "FREIGHT_PACK_FACTOR"),
                         ("wagon", "FREIGHT_WAGON_FACTOR"), ("river", "FREIGHT_RIVER_FACTOR"),
                         ("coastal", "FREIGHT_COASTAL_FACTOR"))),
    *(RuleParameter(f"network.capacity_{mode}", f"backend.network_development.{name}", "index", "Mode-specific ceiling before seasonal reliability.")
      for mode, name in (("foot", "CAPACITY_FOOT"), ("pack", "CAPACITY_PACK"),
                         ("wagon", "CAPACITY_WAGON"), ("river", "CAPACITY_RIVER"),
                         ("coastal", "CAPACITY_COASTAL"))),
    *(RuleParameter(f"network.{key}", f"backend.network_development.{name}", unit, description)
      for key, name, unit, description in (
          ("local_access_scale_hours", "LOCAL_ACCESS_SCALE_HOURS", "hours", "Scale for neighbouring local access."),
          ("junction_gain", "JUNCTION_GAIN", "fraction", "Service credit for a real graph junction."),
          ("transfer_gain", "TRANSFER_GAIN", "fraction", "Service credit for a mode transfer."),
          ("market_integration_base", "MARKET_INTEGRATION_BASE", "index", "Benefit for similar markets."),
          ("minimum_cluster_support_multiple", "MINIMUM_CLUSTER_SUPPORT_MULTIPLE", "multiple", "Minimum endpoint support for a cluster join."),
          ("pressure_support_fraction", "PRESSURE_SUPPORT_FRACTION", "fraction", "Assigned support scaling exchange pressure."),
          ("strength_relaxation", "STRENGTH_RELAXATION", "fraction", "Per-round movement toward target strength."),
          ("friction_relaxation", "FRICTION_RELAXATION", "fraction", "Per-round movement toward target friction reduction."),
          ("link_activity_support_fraction", "LINK_ACTIVITY_SUPPORT_FRACTION", "fraction", "Endpoint support contribution to link use scale."),
          ("link_activity_median_fraction", "LINK_ACTIVITY_MEDIAN_FRACTION", "fraction", "Median support floor in link use scale."))),
)


@dataclass(frozen=True)
class DevelopedCentre:
    candidate_id: str
    cluster_id: str
    assigned_support_people: float
    resource_opportunity: dict[str, float]
    self_service_index: float
    local_access_index: float
    baseline_strength: float
    development_strength: float
    developed_support_people: float
    sustained_activity_index: float


@dataclass(frozen=True)
class DevelopedLink:
    connection_id: str
    selected: bool
    used_mode: str | None
    sustained_activity_index: float
    effective_freight_hours_by_direction: tuple[float, float] | None
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class LocalCluster:
    id: str
    centre_ids: tuple[str, ...]
    anchor_id: str
    assigned_support_people: float
    resource_opportunity: dict[str, float]
    local_connection_ids: tuple[str, ...]


@dataclass(frozen=True)
class ExchangeLeg:
    connection_id: str
    origin_id: str
    destination_id: str
    mode: str
    effective_freight_hours: float


@dataclass(frozen=True)
class SelectedExchange:
    round_index: int
    origin_cluster_id: str
    destination_cluster_id: str
    path: tuple[ExchangeLeg, ...]
    market_index: float
    resource_contrast: float
    freight_hours: float
    bottleneck_capacity_index: float
    gross_score: float
    participation_burden: float
    realized_activity_index: float
    junction_centre_ids: tuple[str, ...]
    transfer_centre_ids: tuple[str, ...]


@dataclass(frozen=True)
class NetworkDevelopmentLayer:
    package_version: str
    resource_ids: tuple[str, ...]
    centres: tuple[DevelopedCentre, ...]
    links: tuple[DevelopedLink, ...]
    clusters: tuple[LocalCluster, ...]
    exchanges: tuple[SelectedExchange, ...]
    assigned_support_people: float
    unassigned_support_people: float
    dispersed_support_people: float
    developed_support_people: float
    round_strengths: tuple[tuple[float, ...], ...]
    omitted_constraints: tuple[str, ...]


CONTRACT = StageContract(
    "network_development", ("network_development",),
    ("population_geography.candidates", "population_geography.connections",
     "population_geography.entitlements", "population_geography.support",
     "resource_potential.by_resource"),
    "backend.network_development.generate_network_development",
)


def _edge_options(connection):
    reliability = max(RELIABILITY_FLOOR, connection.seasonal_reliability)
    for mode in connection.eligible_modes:
        if mode not in FREIGHT_MODE_FACTORS:
            continue
        hours = connection.cost_hours_by_mode.get(mode)
        direction = connection.directional_cost_multiplier.get(mode, (1.0, 1.0))
        if hours is None or not isfinite(hours) or hours <= 0 or len(direction) != 2:
            continue
        capacity = min(connection.bulk_capacity_index, FREIGHT_MODE_CAPACITY[mode] * reliability)
        if capacity <= 0:
            continue
        for forward, multiplier in enumerate(direction):
            cost = hours * multiplier * FREIGHT_MODE_FACTORS[mode] / reliability
            if isfinite(cost) and cost > 0:
                yield forward, mode, cost, capacity


def _shortest_paths(origin, adjacency, friction, max_cost=float("inf")):
    # A state retains the arriving mode so actual transfers carry their burden.
    start = (origin, None)
    distances = {start: 0.0}
    parents = {}
    queue = [(0.0, 0, start)]
    serial = 0
    while queue:
        cost, _, state = heappop(queue)
        if cost != distances[state]:
            continue
        if cost >= max_cost:
            break
        node, previous_mode = state
        for neighbor, edge_index, forward, mode, base_cost in adjacency[node]:
            transfer = TRANSFER_HOURS if previous_mode is not None and mode != previous_mode else 0.0
            next_cost = cost + base_cost / (1 + friction[edge_index]) + transfer
            target = (neighbor, mode)
            if next_cost < max_cost and next_cost + 1e-10 < distances.get(target, float("inf")):
                distances[target] = next_cost
                parents[target] = (state, edge_index, mode, base_cost / (1 + friction[edge_index]) + transfer)
                serial += 1
                heappush(queue, (next_cost, serial, target))
    # Preserve the insertion-order tie break used by min() in the old _path.
    best_state = {}
    for state, cost in distances.items():
        if state[0] not in best_state or cost < distances[best_state[state[0]]]:
            best_state[state[0]] = state
    return distances, parents, best_state


def _path(origin, destination, best_state, parents, connections, candidates):
    target = best_state.get(destination)
    if target is None:
        return None
    legs = []
    while target[0] != origin or target[1] is not None:
        previous, edge_index, mode, hours = parents[target]
        legs.append(ExchangeLeg(connections[edge_index].id, candidates[previous[0]].id,
                                candidates[target[0]].id, mode, hours))
        target = previous
    legs.reverse()
    return tuple(legs)


def generate_network_development(config: NetworkDevelopmentConfig, topology, geography, resources):
    config.validate()
    candidates = geography.candidates
    connections = geography.connections
    entitlements = geography.entitlements
    support_field = geography.support.conservative_support_people
    resource_fields = resources.by_resource
    missing = set(config.profile_resources) - set(resource_fields)
    if missing:
        raise ValueError(f"unknown network resource opportunities: {sorted(missing)}")
    n = len(candidates)
    by_id = {centre.id: i for i, centre in enumerate(candidates)}
    if len(by_id) != n:
        raise ValueError("candidate ids must be unique")
    assigned = np.zeros(n)
    resource_sums = np.zeros((n, len(config.profile_resources)))
    unassigned = 0.0
    for entitlement in entitlements:
        if entitlement.resource_id != "support.reference_food_person_equivalent":
            continue
        x, y = map(int, entitlement.source_id.split(".")[1:])
        available = float(entitlement.available_quantity)
        if (not isfinite(available) or available < 0 or not 0 <= entitlement.unassigned_fraction <= 1
            or any(not 0 <= share.fraction <= 1 for share in entitlement.assignments)
            or abs(sum(share.fraction for share in entitlement.assignments) + entitlement.unassigned_fraction - 1) > 1e-5):
            raise ValueError("entitlement shares must conserve source support")
        for share in entitlement.assignments:
            j = by_id[share.centre_id]
            quantity = available * share.fraction
            assigned[j] += quantity
            resource_sums[j] += quantity * np.array([resource_fields[key][y, x] for key in config.profile_resources])
        unassigned += available * entitlement.unassigned_fraction
    total = float(np.sum(support_field))
    if abs(float(assigned.sum()) + unassigned - total) > max(1e-3, total * 1e-7):
        raise ValueError("network support does not reconcile with source support")
    profiles = resource_sums / np.maximum(assigned[:, None], 1)
    typical = max(float(np.median(assigned[assigned > 0])) if np.any(assigned > 0) else 1.0, 1.0)
    edge_index = {edge.id: j for j, edge in enumerate(connections)}
    if len(edge_index) != len(connections):
        raise ValueError("connection ids must be unique")
    adjacency = [[] for _ in candidates]
    local = []
    mode_capacity = {}
    for e, edge in enumerate(connections):
        a, b = by_id[edge.origin_id], by_id[edge.destination_id]
        options = list(_edge_options(edge))
        for forward, mode, cost, capacity in options:
            mode_capacity[e, mode] = capacity
            origin, destination = (a, b) if forward == 0 else (b, a)
            adjacency[origin].append((destination, e, forward, mode, cost))
        # Local joining needs two-way access; one favourable direction is insufficient.
        pairs = [(forward, mode, cost) for forward, mode, cost, _ in options]
        local_hours = min((max(x[2], y[2]) for x in pairs for y in pairs
                           if x[0] == 0 and y[0] == 1 and x[1] == y[1]), default=float("inf"))
        if local_hours <= config.local_link_budget_hours:
            local.append((a, b, e, local_hours))
    for row in adjacency:
        row.sort(key=lambda item: (item[0], item[1], item[3]))
    luck = np.array([np.random.default_rng(derive_seed(config.development_seed, "network-development", centre.id)).uniform(
        1 - config.variation_fraction, 1 + config.variation_fraction) for centre in candidates])
    groups = {i: [i] for i in range(n)}
    membership = list(range(n))
    ranked = sorted(local, key=lambda item: (-sqrt(assigned[item[0]] * assigned[item[1]]) * luck[item[0]] * luck[item[1]] / (1 + item[3]), connections[item[2]].id))
    for a, b, _, hours in ranked:
        ga, gb = membership[a], membership[b]
        if ga == gb or min(assigned[a], assigned[b]) < typical * MINIMUM_CLUSTER_SUPPORT_MULTIPLE:
            continue
        members = groups[ga] + groups[gb]
        if len(members) > config.max_cluster_members or any(topology.distance(
            (candidates[i].x_km, candidates[i].y_km), (candidates[j].x_km, candidates[j].y_km)) > config.max_cluster_span_km
            for i in members for j in members):
            continue
        groups[ga] = members
        del groups[gb]
        for member in members:
            membership[member] = ga
    ordered_groups = sorted(groups.values(), key=lambda members: min(candidates[i].id for i in members))
    cluster_of = np.zeros(n, dtype=int)
    clusters = []
    for k, members in enumerate(ordered_groups):
        for member in members:
            cluster_of[member] = k
        ids = tuple(sorted(candidates[i].id for i in members))
        anchor = max(members, key=lambda i: (assigned[i], candidates[i].id))
        profile = np.sum(resource_sums[members], axis=0) / max(float(sum(assigned[members])), 1)
        local_edges = tuple(sorted(connections[e].id for a, b, e, _ in local if a in members and b in members))
        clusters.append(LocalCluster(f"cluster.{ids[0]}", ids, candidates[anchor].id,
                                     float(sum(assigned[members])), dict(zip(config.profile_resources, map(float, profile))), local_edges))
    local_access = np.zeros(n)
    local_neighbors = [dict() for _ in candidates]
    for a, b, _, hours in local:
        if cluster_of[a] == cluster_of[b]:
            local_neighbors[a][b] = min(hours, local_neighbors[a].get(b, float("inf")))
            local_neighbors[b][a] = min(hours, local_neighbors[b].get(a, float("inf")))
    for i, neighbors in enumerate(local_neighbors):
        local_access[i] = sum(assigned[j] / (1 + hours / LOCAL_ACCESS_SCALE_HOURS) for j, hours in neighbors.items())
    cohesion = local_access / (local_access + np.maximum(assigned, typical * 0.2))
    self_service = assigned / (assigned + typical)
    baseline = BASE_DEVELOPMENT + SELF_SERVICE_RANGE * self_service + LOCAL_DEVELOPMENT_RANGE * cohesion
    # Even with the largest possible contrast and capacity in this world,
    # longer routes cannot beat the participation burden. Market mass cancels.
    max_capacity = max(mode_capacity.values(), default=0.0)
    cluster_profiles = np.array([list(c.resource_opportunity.values()) for c in clusters])
    max_contrast = float(np.mean(np.ptp(cluster_profiles, axis=0))) if len(clusters) else 0.0
    if config.participation_burden > 0 and config.exchange_strength > 0 and max_capacity > 0:
        maximum_ratio = ((MARKET_INTEGRATION_BASE + config.resource_complementarity * max_contrast)
                         * max_capacity * config.exchange_strength * max(luck, default=1.0) ** 2
                         / config.participation_burden)
        max_exchange_cost = (max(0.0, config.exchange_cost_scale_hours * log(maximum_ratio)) + 1e-9
                             if maximum_ratio >= 1 else 0.0)
    else:
        max_exchange_cost = float("inf")
    strength = baseline.copy()
    friction = np.zeros(len(connections))
    exchanges = []
    strength_history = [tuple(map(float, strength))]
    centre_history = []
    edge_history = []
    mode_history = []
    for round_index in range(1, config.rounds + 1):
        mass = np.array([sum(assigned[by_id[cid]] * strength[by_id[cid]] for cid in c.centre_ids) for c in clusters])
        offers = []
        for a, cluster in enumerate(clusters):
            origin = by_id[cluster.anchor_id]
            distances, parents, best_state = _shortest_paths(origin, adjacency, friction, max_exchange_cost)
            for b in range(a + 1, len(clusters)):
                destination = by_id[clusters[b].anchor_id]
                if mass[a] <= 0 or mass[b] <= 0:
                    continue
                target = best_state.get(destination)
                if target is None:
                    continue
                contrast = float(np.mean(np.abs(np.asarray(list(cluster.resource_opportunity.values())) -
                                                np.asarray(list(clusters[b].resource_opportunity.values())))))
                market = sqrt(mass[a] * mass[b])
                # This is an upper bound: a route's bottleneck cannot exceed
                # the largest capacity in the graph.
                gross_bound = (market * (MARKET_INTEGRATION_BASE + config.resource_complementarity * contrast)
                               * max_capacity * exp(-distances[target] / config.exchange_cost_scale_hours)
                               * config.exchange_strength * sqrt(luck[origin] * luck[destination]))
                burden = config.participation_burden * market
                if gross_bound < burden * (1 - 1e-12):
                    continue
                path = _path(origin, destination, best_state, parents, connections, candidates)
                if not path:
                    continue
                cost = sum(leg.effective_freight_hours for leg in path)
                capacities = []
                for leg in path:
                    capacities.append(mode_capacity[edge_index[leg.connection_id], leg.mode])
                capacity = min(capacities)
                gross = market * (MARKET_INTEGRATION_BASE + config.resource_complementarity * contrast) * capacity * exp(-cost / config.exchange_cost_scale_hours)
                gross *= config.exchange_strength * sqrt(luck[origin] * luck[destination])
                if gross > burden:
                    offers.append((gross - burden, a, b, path, market, contrast, cost, capacity, gross, burden))
        remaining = mass * config.participation_fraction
        partners = np.zeros(len(clusters), dtype=int)
        activity = np.zeros(n)
        edge_activity = np.zeros(len(connections))
        modes = [dict() for _ in connections]
        for score, a, b, path, market, contrast, cost, capacity, gross, burden in sorted(offers, key=lambda item: (-item[0], item[1], item[2])):
            if partners[a] >= config.max_partners or partners[b] >= config.max_partners:
                continue
            realized = min(score, remaining[a], remaining[b])
            if realized <= 0:
                continue
            for k in (a, b):
                remaining[k] -= realized
                partners[k] += 1
                for cid in clusters[k].centre_ids:
                    i = by_id[cid]
                    activity[i] += realized * assigned[i] / max(clusters[k].assigned_support_people, 1)
            junctions, transfers = [], []
            for leg in path:
                e = edge_index[leg.connection_id]
                edge_activity[e] += realized
                modes[e][leg.mode] = modes[e].get(leg.mode, 0) + realized
            for previous, following in zip(path, path[1:]):
                node = previous.destination_id
                if int(cluster_of[by_id[node]]) in (a, b):
                    continue
                transfer = previous.mode != following.mode
                activity[by_id[node]] += realized * (TRANSFER_GAIN if transfer else JUNCTION_GAIN)
                (transfers if transfer else junctions).append(node)
            exchanges.append(SelectedExchange(round_index, clusters[a].id, clusters[b].id, path,
                float(market), contrast, float(cost), float(capacity), float(gross), float(burden),
                float(realized), tuple(junctions), tuple(transfers)))
        pressure = activity / np.maximum(assigned * PRESSURE_SUPPORT_FRACTION, 1)
        target = baseline + EXCHANGE_DEVELOPMENT_RANGE * pressure / (1 + pressure)
        strength = np.minimum(1, (1 - STRENGTH_RELAXATION) * strength + STRENGTH_RELAXATION * target)
        edge_scale = np.array([sqrt(assigned[by_id[e.origin_id]] * assigned[by_id[e.destination_id]]) * LINK_ACTIVITY_SUPPORT_FRACTION + typical * LINK_ACTIVITY_MEDIAN_FRACTION for e in connections])
        utilization = edge_activity / np.maximum(edge_scale, 1)
        friction = (1 - FRICTION_RELAXATION) * friction + FRICTION_RELAXATION * config.friction_reduction * utilization / (1 + utilization)
        centre_history.append(activity)
        edge_history.append(edge_activity)
        mode_history.append(modes)
        strength_history.append(tuple(map(float, strength)))
    recent_centres = np.minimum.reduce(centre_history[-min(2, len(centre_history)):])
    recent_edges = np.minimum.reduce(edge_history[-min(2, len(edge_history)):])
    developed_centres = []
    for i, centre in enumerate(candidates):
        sustained = float(recent_centres[i] / max(assigned[i], 1))
        developed_centres.append(DevelopedCentre(centre.id, clusters[int(cluster_of[i])].id,
            float(assigned[i]), dict(zip(config.profile_resources, map(float, profiles[i]))),
            float(self_service[i]), float(cohesion[i]), float(baseline[i]), float(strength[i]), float(assigned[i] * strength[i]),
            sustained))
    developed_links = []
    for e, edge in enumerate(connections):
        scale = max(min(assigned[by_id[edge.origin_id]], assigned[by_id[edge.destination_id]]), 1)
        sustained = float(recent_edges[e] / scale)
        selected = sustained >= config.sustained_activity_fraction
        totals = {}
        for modes in mode_history[-min(2, len(mode_history)):]:
            for mode, amount in modes[e].items():
                totals[mode] = totals.get(mode, 0) + amount
        used_mode = max(totals, key=totals.get) if totals else None
        directional = {direction: cost / (1 + friction[e]) for direction, mode, cost, _ in _edge_options(edge)
                       if mode == used_mode}
        effective = (float(directional[0]), float(directional[1])) if len(directional) == 2 else None
        developed_links.append(DevelopedLink(edge.id, bool(selected), used_mode, sustained,
            effective,
            ("sustained selected exchange path",) if selected else ("below sustained-use threshold",)))
    developed_total = float(sum(item.developed_support_people for item in developed_centres))
    return NetworkDevelopmentLayer("2.1.0", config.profile_resources, tuple(developed_centres),
        tuple(developed_links), tuple(clusters), tuple(exchanges), float(assigned.sum()), float(unassigned),
        float(assigned.sum() - developed_total), developed_total, tuple(strength_history),
        ("opportunity exchange, not actual shipments", "no construction, prices, institutions, or dated history",
         "coarse potential connections, not surveyed transport routes"))


build_network_development = timed_generation("network_development_generation_seconds")(
    generate_network_development)
