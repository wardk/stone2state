"""Experimental resource-seeking overseas connections after regional development.

This is a separate feasibility test, not part of generate_world. Resource fields
are opportunities, not extraction or quantities of traded commodities.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from math import exp, isfinite, log1p
from pathlib import Path
import json

import numpy as np

from .generation import generate_world
from .network_mvp import (
    NetworkExperimentConfig, PROFILE_RESOURCES,
    _shortest_network, develop_network, prepare_geography,
)
from .world import WorldConfig


@dataclass(frozen=True)
class OverseasConfig:
    min_sea_km: float = 1400.0
    max_sea_km: float = 4000.0
    max_regional_access_hours: float = 180.0
    max_gateway_options: int = 2
    max_resources_per_buyer: int = 2
    max_deals_per_supplier: int = 3
    buyer_strength_percentile: float = 70.0
    scarce_percentile: float = 60.0
    supplier_percentile: float = 75.0
    minimum_score: float = 0.004
    market_reference_people: float = 1_000_000.0
    sea_difficulty_scale_km_equivalent: float = 1800.0

    def validate(self):
        if not 0 < self.min_sea_km < self.max_sea_km or self.max_regional_access_hours <= 0:
            raise ValueError("overseas distance and access limits must be ordered and positive")
        if not 0 < self.buyer_strength_percentile < 100 or not 0 < self.scarce_percentile < self.supplier_percentile < 100:
            raise ValueError("overseas percentiles must be ordered within (0, 100)")
        if min(self.max_gateway_options, self.max_resources_per_buyer, self.max_deals_per_supplier) < 1 or self.minimum_score < 0 or self.market_reference_people <= 0 or not isfinite(self.sea_difficulty_scale_km_equivalent) or self.sea_difficulty_scale_km_equivalent <= 0:
            raise ValueError("overseas opportunity limits must be positive")


def regional_resource_access(profiles, selected_trades, *, include_partners=True):
    """Best local and 1–2 hop regional supply proxy, discounted by travel cost."""
    profiles = np.asarray(profiles, dtype=float)
    access = profiles.copy()
    if not include_partners:
        return access
    adjacency = [[] for _ in profiles]
    for trade in selected_trades:
        a, b = trade["a"], trade["b"]
        attenuation = .85 * exp(-trade["cost"] / 250)
        adjacency[a].append((b, attenuation))
        adjacency[b].append((a, attenuation))
    for origin in range(len(profiles)):
        for middle, attenuation in adjacency[origin]:
            access[origin] = np.maximum(access[origin], profiles[middle] * attenuation)
            for other, second in adjacency[middle]:
                if other != origin:
                    access[origin] = np.maximum(access[origin], profiles[other] * attenuation * second)
    return access


def score_opportunity(access, profiles, buyer, supplier, resource, buyer_mass, harbour, sea_difficulty, inland_hours, config):
    """Relative scarcity and a distant specialist, with no supplier-size gate."""
    local = access[buyer, resource]
    scarcity = np.percentile(profiles[:, resource], config.scarce_percentile)
    speciality = np.percentile(profiles[:, resource], config.supplier_percentile)
    offered = profiles[supplier, resource]
    if local >= scarcity or offered <= speciality or offered <= local:
        return 0.0
    shortage = (scarcity - local) / max(scarcity, .05)
    improvement = offered - local
    market = min(1, log1p(buyer_mass[buyer]) / log1p(config.market_reference_people))
    return float(shortage * improvement * market * (.35 + .65 * harbour)
                 * exp(-sea_difficulty / config.sea_difficulty_scale_km_equivalent) * exp(-inland_hours / 180))


def select_deals(offers, config):
    """Finite buyer-resource and supplier participation, deterministic ties."""
    selected, buyer_count, supplier_count, occupied = [], {}, {}, set()
    for offer in sorted(offers, key=lambda o: (-o["score"], o["buyer"], o["supplier"], o["resource"])):
        buyer, supplier, resource = offer["buyer"], offer["supplier"], offer["resource"]
        if offer["score"] < config.minimum_score or (buyer, resource) in occupied:
            continue
        if buyer_count.get(buyer, 0) >= config.max_resources_per_buyer or supplier_count.get(supplier, 0) >= config.max_deals_per_supplier:
            continue
        selected.append(offer)
        occupied.add((buyer, resource))
        buyer_count[buyer] = buyer_count.get(buyer, 0) + 1
        supplier_count[supplier] = supplier_count.get(supplier, 0) + 1
    return selected


def apply_deals(regional_occupation, clusters, deals, candidate_count):
    """Bounded *opportunity* uplift; no food or mineral quantities are created."""
    base = np.asarray(regional_occupation, dtype=float)
    increment = np.zeros(candidate_count)
    roles = []
    for deal in deals:
        intensity = deal["score"] / (deal["score"] + .02)
        buyer, supplier, gateway = deal["buyer"], deal["supplier"], deal["buyer_gateway_cluster"]
        for member in clusters[buyer]["members"]:
            increment[member] += .08 * intensity
        for member in clusters[supplier]["members"]:
            increment[member] += .06 * intensity
        if gateway not in (buyer, supplier):
            for member in clusters[gateway]["members"]:
                increment[member] += .018 * intensity
        roles.append({"buyer": buyer, "supplier": supplier, "gateway": gateway,
                      "buyer_gain_pp": 8 * intensity, "supplier_gain_pp": 6 * intensity})
    final = np.minimum(1, base + np.minimum(increment, .18))
    return final, roles


def build_overseas_experiment(world, config=OverseasConfig(), regional_config=NetworkExperimentConfig()):
    config.validate()
    candidates, links, support, profiles, owners, fractions = prepare_geography(world, regional_config)
    regional = develop_network(candidates, links, support, profiles, world.topology, regional_config)
    clusters = regional["clusters"]
    cluster_of = regional["cluster_of"]
    occupation = np.asarray(regional["history"][-1]["occupation"])
    profiles_by_cluster = np.asarray([c["profile"] for c in clusters])
    mass = np.asarray([sum(support[i] * occupation[i] for i in c["members"]) for c in clusters])
    access = regional_resource_access(profiles_by_cluster, regional["history"][-1]["trades"])
    own_access = regional_resource_access(profiles_by_cluster, (), include_partners=False)
    strength = np.percentile(mass[mass > 0], config.buyer_strength_percentile) if np.any(mass > 0) else np.inf
    buyers = [i for i, m in enumerate(mass) if m >= strength]
    coastal = [i for i, c in enumerate(candidates) if c.coastal_access]
    harbour = world.resource_potential.by_resource["sheltered_harbour"]
    adjacency = [[] for _ in candidates]
    active = regional["history"][-1]["edge_exchange"]
    investment = regional["history"][-1]["investment"]
    for edge, link in enumerate(links):
        if active[edge] > 0 or cluster_of[link["a"]] == cluster_of[link["b"]]:
            cost = link["hours"] / (1 + regional_config.investment_strength * investment[edge])
            adjacency[link["a"]].append((link["b"], edge))
            adjacency[link["b"]].append((link["a"], edge))
    costs = [link["hours"] / (1 + regional_config.investment_strength * investment[e]) for e, link in enumerate(links)]
    gateways = {}
    for buyer in buyers:
        choices = {}
        for member in clusters[buyer]["members"]:
            distance, _ = _shortest_network(adjacency, member, costs)
            for gateway in coastal:
                hours = distance.get(gateway, np.inf)
                if hours <= config.max_regional_access_hours and hours < choices.get(gateway, np.inf):
                    choices[gateway] = hours
        gateways[buyer] = sorted(choices.items(), key=lambda item: (item[1] - 20 * harbour[candidates[item[0]].y_index, candidates[item[0]].x_index], item[0]))[:config.max_gateway_options]

    # One shared-layer search per gateway and wind mode finds coastal suppliers.
    route_cache = {False: {}, True: {}}
    coasts = {i: (candidates[i].x_index, candidates[i].y_index) for i in coastal}
    coast_to_candidate = {cell: i for i, cell in coasts.items()}
    for gateway in sorted({g for choices in gateways.values() for g, _ in choices}):
        destinations = [cell for i, cell in coasts.items() if i != gateway]
        for wind_aware in (False, True):
            limit = config.max_sea_km * (1 + (world.config.sailing.wind_influence if wind_aware else 0))
            found = world.sailing.routes_from(
                coasts[gateway], destinations, wind_aware=wind_aware,
                include_path=True, max_difficulty=limit,
            )
            routes = {}
            for cell, route in found.items():
                if route.status != "found":
                    continue
                sea_km = route.departure_access_km + route.open_water_distance_km + route.arrival_access_km
                if config.min_sea_km <= sea_km <= config.max_sea_km:
                    routes[coast_to_candidate[cell]] = (
                        sea_km, route.open_water_difficulty_km_equivalent
                        + route.departure_access_km + route.arrival_access_km,
                        [coasts[gateway], *route.path, cell],
                    )
            route_cache[wind_aware][gateway] = routes

    def make_offers(resource_access, wind_aware):
        offers = []
        for buyer in buyers:
            for gateway, inland_hours in gateways[buyer]:
                for supplier_gateway, (sea_km, sea_difficulty, path) in route_cache[wind_aware][gateway].items():
                    supplier = cluster_of[supplier_gateway]
                    if supplier == buyer:
                        continue
                    port = float(harbour[candidates[supplier_gateway].y_index, candidates[supplier_gateway].x_index])
                    for resource, name in enumerate(PROFILE_RESOURCES):
                        score = score_opportunity(resource_access, profiles_by_cluster, buyer, supplier, resource,
                                                  mass, port, sea_difficulty, inland_hours, config)
                        if score >= config.minimum_score:
                            offers.append({"buyer": buyer, "supplier": supplier, "resource": name,
                                           "score": score, "buyer_gateway": gateway,
                                           "buyer_gateway_cluster": cluster_of[gateway],
                                           "supplier_gateway": supplier_gateway,
                                           "sea_km": sea_km, "sea_difficulty_km_equivalent": sea_difficulty,
                                           "wind_aware": wind_aware, "inland_hours": inland_hours,
                                           "buyer_access": float(resource_access[buyer, resource]),
                                           "supplier_potential": float(profiles_by_cluster[supplier, resource]),
                                           "buyer_mass": float(mass[buyer]), "supplier_mass": float(mass[supplier]),
                                           "path": path})
        return offers

    neutral_offers = make_offers(access, False)
    neutral_deals = select_deals(neutral_offers, config)
    offers = make_offers(access, True)
    deals = select_deals(offers, config)
    final, roles = apply_deals(occupation, clusters, deals, len(candidates))
    without_regional_supply = select_deals(make_offers(own_access, True), config)
    neutral_keys = {(d["buyer"], d["supplier"], d["resource"]) for d in neutral_deals}
    wind_keys = {(d["buyer"], d["supplier"], d["resource"]) for d in deals}
    total = max(float(np.dot(support, occupation)), 1)
    return {
        "world_seed": world.config.seed, "grid_width": world.config.grid_width, "grid_height": world.config.grid_height,
        "width_km": world.config.width_km, "height_km": world.config.height_km,
        "config": asdict(config), "regional_config": asdict(regional_config),
        "resources": list(PROFILE_RESOURCES), "surface": world.hydrology.surface_class_code.ravel().tolist(),
        "owners": owners.ravel().tolist(), "assigned_fraction": fractions.ravel().tolist(),
        "candidates": [{"id": c.id, "x": c.x_km, "y": c.y_km} for c in candidates],
        "support": support.tolist(), "clusters": clusters, "cluster_of": cluster_of,
        "regional_occupation": occupation.tolist(), "overseas_occupation": final.tolist(),
        "deals": deals, "wind_neutral_deals": neutral_deals, "roles": roles,
        "regional_access": access.tolist(), "metrics": {
            "developed_buyers": len(buyers), "buyers_with_regional_gateway": sum(bool(v) for v in gateways.values()),
            "coastal_candidates": len(coastal), "routes_searched": len(route_cache[True]),
            "wind_neutral_selected_deals": len(neutral_deals),
            "selected_deals_changed_by_wind": len(neutral_keys.symmetric_difference(wind_keys)),
            "feasible_resource_route_offers": len(offers), "selected_overseas_deals": len(deals),
            "buyers_served": len({d["buyer"] for d in deals}), "supplier_clusters": len({d["supplier"] for d in deals}),
            "supplier_weaker_than_half_buyer": sum(d["supplier_mass"] < .5 * d["buyer_mass"] for d in deals),
            "deals_without_regional_supply_check": len(without_regional_supply),
            "regional_occupation_proxy": float(np.dot(support, occupation)),
            "additional_occupation_proxy": float(np.dot(support, final - occupation)),
            "additional_occupation_percent": 100 * float(np.dot(support, final - occupation)) / total,
        },
        "limitations": ["Only the five regional MVP resource profiles are considered, as opportunities rather than exportable quantities.",
                        "Sources must be existing coastal candidates; inland deposits and unselected coastal sites are missed.",
                        "Regional supply is approximated by selected trade partners within two hops, not commodity balances.",
                        "Sea difficulty uses annual prevailing wind direction only; no wind speed, seasons, currents, storms, ships, price or security model.",
                        "Opportunity uplifts are scenario assumptions; no trade or additional physical production is asserted."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--output", type=Path, default=Path("output/overseas_mvp"))
    args = parser.parse_args()
    world = generate_world(config=WorldConfig(seed=args.seed, grid_width=args.grid_width, grid_height=args.grid_height))
    result = build_overseas_experiment(world)
    args.output.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(result, separators=(",", ":"), allow_nan=False)
    (args.output / "experiment.json").write_text(encoded, encoding="utf-8")
    (args.output / "data.js").write_text("window.OVERSEAS_EXPERIMENT=" + encoded + ";", encoding="utf-8")
    source = Path(__file__).resolve().parents[1] / "experiments" / "overseas_mvp.html"
    (args.output / "index.html").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        from .render_overseas_mvp import render_overseas
        render_overseas(result, args.output / "comparison.png")
    except ImportError as error:
        if error.name != "PIL":
            raise
        print("Pillow unavailable; interactive maps remain available, static PNG skipped.")
    (args.output / "summary.md").write_text("# Overseas resource opportunity MVP\n\n" +
        "\n".join(f"- {k}: {v:.3f}" if isinstance(v, float) else f"- {k}: {v}"
                  for k, v in result["metrics"].items()) + "\n\n" +
        "\n".join(f"- {item}" for item in result["limitations"]) + "\n", encoding="utf-8")
    print(json.dumps(result["metrics"], indent=2))
    print(f"Saved {args.output.resolve() / 'index.html'}")


if __name__ == "__main__":
    main()
