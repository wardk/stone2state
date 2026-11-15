"""Isolated experiment: local clusters, exchange corridors, and network development.

Not part of generate_world. Supplies, prices, institutions and actual commodity
flows are not simulated. All exchange values are dimensionless opportunity
indices; occupation is a bounded scenario fraction of conserved support.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from heapq import heappop, heappush
import json
from math import exp, sqrt
from pathlib import Path
from time import perf_counter

import numpy as np

from .generation import generate_world
from .grid_routing import grid_search
from .population_geography import _build_connections, _detect_candidates, _resource_attraction
from .randomness import derive_seed
from .resource_potential import coastal_masks
from .world import WorldConfig


@dataclass(frozen=True)
class NetworkExperimentConfig:
    candidate_spacing_km: float = 75.0
    hinterland_hours: float = 40.0
    local_link_hours: float = 35.0
    max_cluster_members: int = 8
    max_cluster_span_km: float = 450.0
    rounds: int = 5
    trade_cost_scale_hours: float = 100.0
    exchange_partners: int = 3
    resource_complementarity: float = 3.0
    minimum_exchange_return: float = 0.02
    exchange_strength: float = 1.0
    investment_strength: float = 0.45
    historical_variation: float = 0.15
    development_seed: int = 1

    def validate(self):
        for name in ("candidate_spacing_km", "hinterland_hours", "local_link_hours",
                     "max_cluster_span_km", "trade_cost_scale_hours"):
            if not np.isfinite(getattr(self, name)) or getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive and finite")
        for name in ("rounds", "exchange_partners", "max_cluster_members"):
            value = getattr(self, name)
            if not isinstance(value, int) or value < (1 if name == "max_cluster_members" else 0):
                raise ValueError(f"{name} must be a valid nonnegative integer")
        for name in ("resource_complementarity", "minimum_exchange_return", "exchange_strength", "investment_strength"):
            if not np.isfinite(getattr(self, name)) or getattr(self, name) < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        if not 0 <= self.historical_variation <= 0.5:
            raise ValueError("historical_variation must be in [0, .5]")


# Deliberately simple freight assumptions, not person-travel speed comparisons.
# Foot/pack transport is accessible without a constructed wagon road. Costs are
# generalized freight-hours, with fixed loading/transfer overhead for water.
MODE_FACTORS = {"pack": 2.0, "river_or_lake": 0.65, "coastal_sailing": 0.45}
MODE_CAPACITY = {"pack": 0.15, "river_or_lake": 0.7, "coastal_sailing": 1.0}
PROFILE_RESOURCES = ("salt", "iron", "construction_timber", "fuelwood", "copper")


def _path(parents, cell):
    result = []
    while cell is not None:
        result.append(cell)
        cell = parents[cell]
    return list(reversed(result))


def _water_access(candidate, water, topology):
    cell = (candidate.x_index, candidate.y_index)
    cells = [cell]
    cells.extend(topology.neighbor_cell(*cell, dx, dy) for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))
    return [p for p in cells if p is not None and np.isfinite(water[p[1], p[0]])]


def prepare_geography(world, config):
    """Reuse physical opportunities; replace candidate spacing and distance proxies."""
    layer, topology = world.population_geography, world.topology
    settings = replace(world.config.population_geography,
                       candidate_service_radius_km=config.candidate_spacing_km,
                       general_neighbor_count=6, mode_neighbor_count=5)
    resources = world.resource_potential
    _, coast, _ = coastal_masks(world.hydrology.surface_class_code)
    candidates = _detect_candidates(
        settings, topology, world.elevation, world.hydrology, layer.support,
        layer.movement, coast, resources.by_resource["sheltered_harbour"],
        resources.by_resource["estuarine_access"],
        _resource_attraction(settings, resources, coast.shape), world.config.seed,
    )
    # Add a continuous cost for coarse crossing opportunities. This is a proxy
    # for crossings being possible, not evidence of a built bridge or ferry.
    land_rates = layer.movement.foot_hours_per_km * (1 + layer.movement.river_barrier_strength)
    starts = [((c.x_index, c.y_index), i) for i, c in enumerate(candidates)]
    distances, _, owners = grid_search(topology, land_rates, starts, config.hinterland_hours)
    owner_grid = np.full(coast.shape, -1, dtype=int)
    assigned_fraction = np.zeros(coast.shape)
    support = np.zeros(len(candidates))
    profiles = np.zeros((len(candidates), len(PROFILE_RESOURCES)))
    available = layer.support.conservative_support_people
    for (x, y), owner in owners.items():
        owner_grid[y, x] = owner
        fraction = max(0.25, 1 - distances[(x, y)] / (config.hinterland_hours * 1.25))
        assigned_fraction[y, x] = fraction
        quantity = float(available[y, x]) * fraction
        support[owner] += quantity
        profiles[owner] += quantity * np.array([resources.by_resource[r][y, x] for r in PROFILE_RESOURCES])
    profiles /= np.maximum(support[:, None], 1)

    # Existing proposals identify pairs and sea paths. Inland eligibility is
    # reconsidered with actual contiguous navigable-cell routes below.
    proposals = _build_connections(settings, topology, candidates, layer.movement,
                                   world.hydrology, world.elevation, world.sailing)
    indices = {c.id: i for i, c in enumerate(candidates)}
    pairs = {tuple(sorted((indices[e.origin_id], indices[e.destination_id]))): e for e in proposals}
    # Shore access / curved rivers can fail the production stage's straight
    # corridor test. Add proposals between nearby water-access candidates.
    water = layer.movement.inland_water_hours_per_km
    access = [_water_access(c, water, topology) for c in candidates]
    for i, a in enumerate(candidates):
        if not access[i]:
            continue
        nearby = sorted((topology.distance((a.x_km, a.y_km), (b.x_km, b.y_km)), j)
                        for j, b in enumerate(candidates) if j != i and access[j])
        for distance, j in nearby[:5]:
            if distance <= settings.maximum_water_link_km:
                pairs.setdefault(tuple(sorted((i, j))), None)
    links = []
    for i, a in enumerate(candidates):
        outgoing = [(j, edge) for (origin, j), edge in pairs.items() if origin == i]
        if not outgoing:
            continue
        land_targets = {(candidates[j].x_index, candidates[j].y_index) for j, _ in outgoing
                        if topology.distance((a.x_km, a.y_km), (candidates[j].x_km, candidates[j].y_km)) <= settings.maximum_land_link_km}
        land_d, land_p, _ = grid_search(topology, land_rates, [((a.x_index, a.y_index), i)], 240, land_targets)
        water_targets = {p for j, _ in outgoing for p in access[j]}
        water_d, water_p, _ = grid_search(topology, water, [(p, i) for p in access[i]], 240, water_targets) if access[i] and water_targets else ({}, {}, {})
        for j, proposal in outgoing:
            b = candidates[j]
            target = (b.x_index, b.y_index)
            alternatives = []
            if target in land_targets and target in land_d:
                alternatives.append(("pack", land_d[target], _path(land_p, target)))
            reachable = [p for p in access[j] if p in water_d]
            if reachable:
                goal = min(reachable, key=lambda p: (water_d[p], p))
                path = [(a.x_index, a.y_index), *_path(water_p, goal), target]
                alternatives.append(("river_or_lake", water_d[goal] + 6, path))
            if proposal is not None and "coastal_sailing" in proposal.eligible_modes:
                alternatives.append(("coastal_sailing", proposal.cost_hours_by_mode["coastal_sailing"] + 8,
                                     list(proposal.corridor_cells)))
            for mode, hours, path in alternatives:
                reliability = float(np.mean([layer.movement.seasonal_reliability[y, x] for x, y in path]))
                generalized = (hours * MODE_FACTORS[mode]) / max(reliability, .15)
                links.append({"a": i, "b": j, "mode": mode, "hours": generalized,
                              "local_hours": hours, "capacity": MODE_CAPACITY[mode] * reliability,
                              "path": path})
    return candidates, links, support, profiles, owner_grid, assigned_fraction


def _shortest_network(adjacency, origin, costs):
    distance, parent, queue = {origin: 0.0}, {}, [(0.0, origin)]
    while queue:
        cost, node = heappop(queue)
        if cost != distance[node]:
            continue
        for other, edge in adjacency[node]:
            next_cost = cost + costs[edge]
            if next_cost < distance.get(other, np.inf) - 1e-9:
                distance[other], parent[other] = next_cost, (node, edge)
                heappush(queue, (next_cost, other))
    return distance, parent


def develop_network(candidates, links, support, profiles, topology, config, *, fixed_members=None):
    """Cluster locally, then reinforce a bounded set of feasible exchange paths.

    Uses lagged state: prior occupation determines exchange, exchange determines
    next occupation and investment. No extra food/support is created.
    """
    config.validate()
    n = len(candidates)
    support, profiles = np.asarray(support), np.asarray(profiles)
    adjacency = [[] for _ in range(n)]
    for edge, link in enumerate(links):
        adjacency[link["a"]].append((link["b"], edge))
        adjacency[link["b"]].append((link["a"], edge))
    luck = np.array([np.random.default_rng(derive_seed(config.development_seed, "network-mvp", c.id)).uniform(
        1 - config.historical_variation, 1 + config.historical_variation) for c in candidates])
    groups = {i: [i] for i in range(n)}
    membership = list(range(n))
    if fixed_members is not None:
        flattened = [i for members in fixed_members for i in members]
        if any(not members for members in fixed_members) or sorted(flattened) != list(range(n)):
            raise ValueError("fixed_members must partition all candidates exactly once")
        groups = {min(members): list(members) for members in fixed_members}
        for group, members in groups.items():
            for node in members:
                membership[node] = group
    typical = max(float(np.median(support[support > 0])) if np.any(support > 0) else 1, 1)
    ranked = sorted(enumerate(links), key=lambda item: (
        -sqrt(support[item[1]["a"]] * support[item[1]["b"]])
        * luck[item[1]["a"]] * luck[item[1]["b"]]
        / (1 + item[1]["local_hours"]), item[0]))
    for _, link in ([] if fixed_members is not None else ranked):
        a, b = link["a"], link["b"]
        ga, gb = membership[a], membership[b]
        if ga == gb or link["local_hours"] > config.local_link_hours:
            continue
        if min(support[a], support[b]) < typical * .15:
            continue
        merged = groups[ga] + groups[gb]
        if len(merged) > config.max_cluster_members:
            continue
        if any(topology.distance((candidates[i].x_km, candidates[i].y_km),
                                 (candidates[j].x_km, candidates[j].y_km)) > config.max_cluster_span_km
               for i in merged for j in merged):
            continue
        groups[ga] = merged
        del groups[gb]
        for node in merged:
            membership[node] = ga
    clusters = []
    cluster_of = np.zeros(n, dtype=int)
    for k, members in enumerate(sorted(groups.values(), key=min)):
        for node in members:
            cluster_of[node] = k
        total = float(sum(support[members]))
        profile = np.sum(profiles[members] * support[members, None], axis=0) / max(total, 1)
        anchor = max(members, key=lambda i: (support[i], -i))
        clusters.append({"id": k, "members": sorted(members), "anchor": anchor,
                         "support": total, "profile": profile.tolist()})
    local_neighbors = [{} for _ in range(n)]
    for link in links:
        a, b = link["a"], link["b"]
        if cluster_of[a] == cluster_of[b]:
            local_neighbors[a][b] = min(local_neighbors[a].get(b, np.inf), link["local_hours"])
            local_neighbors[b][a] = min(local_neighbors[b].get(a, np.inf), link["local_hours"])
    # Several transport modes to one neighbour do not create several copies of
    # that neighbour's market/support. Use its best local access once.
    local_access = np.array([sum(support[other] / (1 + hours / 12)
                                 for other, hours in neighbors.items()) for neighbors in local_neighbors])
    cohesion = local_access / (local_access + np.maximum(support, typical * .2))
    baseline = .25 + .20 * cohesion
    occupation = baseline.copy()
    investment = np.zeros(len(links))
    history = [{"round": 0, "occupation": occupation.tolist(), "investment": investment.tolist(),
                "edge_exchange": [0.0] * len(links), "cluster_exchange": [0.0] * len(clusters), "trades": []}]
    for round_index in range(1, config.rounds + 1):
        costs = [link["hours"] / (1 + config.investment_strength * investment[e])
                 for e, link in enumerate(links)]
        mass = [float(sum(support[c["members"]] * occupation[c["members"]])) for c in clusters]
        offers = []
        for a, ca in enumerate(clusters):
            distances, parents = _shortest_network(adjacency, ca["anchor"], costs)
            for b in range(a + 1, len(clusters)):
                cb = clusters[b]
                target = cb["anchor"]
                if target not in distances or not mass[a] or not mass[b]:
                    continue
                path, node = [], target
                while node != ca["anchor"]:
                    node, edge = parents[node]
                    path.append(edge)
                if not path:
                    continue
                contrast = float(np.mean(np.abs(np.asarray(ca["profile"]) - cb["profile"])))
                capacity = min(links[e]["capacity"] for e in path)
                cost = distances[target]
                benefit = sqrt(mass[a] * mass[b]) * (.2 + config.resource_complementarity * contrast)
                benefit *= capacity * exp(-cost / config.trade_cost_scale_hours)
                benefit *= config.exchange_strength * sqrt(luck[ca["anchor"]] * luck[target])
                # A small fixed participation burden gives marginal long paths
                # a genuine feasibility threshold, rather than positive trade
                # everywhere simply because exponential decay never reaches zero.
                benefit -= config.minimum_exchange_return * sqrt(mass[a] * mass[b])
                if benefit > 0:
                    offers.append({"a": a, "b": b, "benefit": benefit, "cost": cost,
                                   "contrast": contrast, "edges": list(reversed(path))})
        # Finite participation budgets prevent counting every pair as a market.
        partners = [0] * len(clusters)
        remaining = np.asarray(mass) * .25
        activity, edge_activity = np.zeros(n), np.zeros(len(links))
        cluster_activity = np.zeros(len(clusters))
        selected = []
        for offer in sorted(offers, key=lambda o: (-o["benefit"], o["a"], o["b"])):
            a, b = offer["a"], offer["b"]
            if max(partners[a], partners[b]) >= config.exchange_partners:
                continue
            realized = min(offer["benefit"], remaining[a], remaining[b])
            if realized <= 0:
                continue
            offer = dict(offer, benefit=float(realized))
            selected.append(offer)
            for k in (a, b):
                remaining[k] -= realized
                partners[k] += 1
                cluster_activity[k] += realized
                members = clusters[k]["members"]
                activity[members] += realized * support[members] / max(clusters[k]["support"], 1)
            for e in offer["edges"]:
                edge_activity[e] += realized
            # Only junctions / mode transfers get a service benefit. Merely
            # lying beneath a long edge's geometry does not create a settlement.
            for left, right in zip(offer["edges"], offer["edges"][1:]):
                shared = set((links[left]["a"], links[left]["b"])) & set((links[right]["a"], links[right]["b"]))
                for node in shared:
                    if cluster_of[node] in (a, b):
                        continue
                    transfer = links[left]["mode"] != links[right]["mode"]
                    activity[node] += realized * (.08 if transfer else .02)
        pressure = activity / np.maximum(support * .08, 1)
        target_occupation = baseline + .35 * pressure / (1 + pressure)
        occupation = .65 * occupation + .35 * target_occupation
        edge_scale = np.asarray([sqrt(support[l["a"]] * support[l["b"]]) * .10 + typical * .02 for l in links])
        utilization = edge_activity / np.maximum(edge_scale, 1)
        target_investment = utilization / (1 + utilization)
        investment = .75 * investment + .25 * target_investment
        history.append({"round": round_index, "occupation": occupation.tolist(),
                        "investment": investment.tolist(), "edge_exchange": edge_activity.tolist(),
                        "cluster_exchange": cluster_activity.tolist(), "trades": selected})
    return {"clusters": clusters, "cluster_of": cluster_of.tolist(), "baseline": baseline.tolist(),
            "local_cohesion": cohesion.tolist(), "history": history}


def build_experiment(world, config):
    config.validate()
    candidates, links, support, profiles, owners, fractions = prepare_geography(world, config)
    result = develop_network(candidates, links, support, profiles, world.topology, config)
    final = np.asarray(result["history"][-1]["occupation"])
    baseline = np.asarray(result["baseline"])
    total_support = float(world.population_geography.support.conservative_support_people.sum())
    result.update({"config": asdict(config), "world_seed": world.config.seed,
                   "width_km": world.config.width_km, "height_km": world.config.height_km,
                   "grid_width": world.config.grid_width, "grid_height": world.config.grid_height,
                   "surface": world.hydrology.surface_class_code.ravel().tolist(),
                   "owners": owners.ravel().tolist(), "assigned_fraction": fractions.ravel().tolist(),
                   "support": support.tolist(), "resources": list(PROFILE_RESOURCES), "links": links,
                   "candidates": [{"id": c.id, "x": c.x_km, "y": c.y_km, "reasons": c.reasons} for c in candidates],
                   "metrics": {"candidates": len(candidates), "clusters": len(result["clusters"]),
                               "multi_centre_clusters": sum(len(c["members"]) > 1 for c in result["clusters"]),
                               "links": len(links), "exchanges": len(result["history"][-1]["trades"]),
                               "total_support": total_support, "assigned_support": float(support.sum()),
                               "unassigned_support": max(0.0, total_support - float(support.sum())),
                               "baseline_occupation_proxy": float(np.dot(support, baseline)),
                               "final_occupation_proxy": float(np.dot(support, final)),
                               "median_uplift": float(np.median(final - baseline)) if len(final) else 0,
                               "maximum_uplift": float(np.max(final - baseline)) if len(final) else 0,
                               "centres_without_exchange_gain": int(np.sum(final - baseline < 1e-8))},
                   "limitations": ["Experimental opportunity exchange, not commodity flows or prices.",
                                   "Occupation fractions are scenario assumptions, not calibrated historical populations.",
                                   "Resource profiles describe potentials, not exportable supplies.",
                                   "Crossings are penalized feasible opportunities, not constructed facilities.",
                                   "Symmetric freight costs omit river direction, winds and political access.",
                                   "Clusters remain fixed during exchange; no institutional model or regional merging.",
                                   "Road investment changes generalized cost, not surveyed infrastructure."]})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--development-seed", type=int, default=1)
    parser.add_argument("--grid-width", type=int, default=160)
    parser.add_argument("--grid-height", type=int, default=100)
    parser.add_argument("--spacing-km", type=float, default=75)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--exchange-strength", type=float, default=1)
    parser.add_argument("--investment-strength", type=float, default=.45)
    parser.add_argument("--output", type=Path, default=Path("output/network_mvp"))
    args = parser.parse_args()
    config = NetworkExperimentConfig(candidate_spacing_km=args.spacing_km, rounds=args.rounds,
                                     development_seed=args.development_seed,
                                     exchange_strength=args.exchange_strength,
                                     investment_strength=args.investment_strength)
    config.validate()
    started = perf_counter()
    world = generate_world(config=WorldConfig(seed=args.seed, grid_width=args.grid_width, grid_height=args.grid_height))
    result = build_experiment(world, config)
    args.output.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(result, separators=(",", ":"), allow_nan=False)
    (args.output / "experiment.json").write_text(encoded, encoding="utf-8")
    (args.output / "data.js").write_text("window.NETWORK_EXPERIMENT=" + encoded + ";", encoding="utf-8")
    source = Path(__file__).resolve().parents[1] / "experiments" / "network_mvp.html"
    (args.output / "index.html").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    report = ["# Network development MVP", "", f"World seed: {args.seed}; development seed: {args.development_seed}.",
              f"Grid: {args.grid_width} × {args.grid_height}; candidate spacing: {args.spacing_km:g} km.", ""]
    report.extend(f"- {key}: {value:,.4f}" if isinstance(value, float) else f"- {key}: {value}" for key, value in result["metrics"].items())
    report.extend(["", "## Limits", "", *[f"- {value}" for value in result["limitations"]]])
    (args.output / "summary.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps(result["metrics"], indent=2))
    print(f"Saved {args.output.resolve() / 'index.html'} ({perf_counter() - started:.1f}s)")


if __name__ == "__main__":
    main()
