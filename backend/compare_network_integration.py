"""Controlled regional-network comparisons; no geography changes inside development."""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from .generation import generate_world
from .grid_routing import grid_search
from .network_development import generate_network_development
from .settlement_snapshot import generate_settlement_snapshot
from .population_geography import (
    EntitlementShare, ResourceEntitlement, _CATCHMENT_MIN_ASSIGNED_FRACTION,
    _CATCHMENT_TIE_TOLERANCE, generate_population_geography,
)
from .world import WorldConfig


def measures(layer, snapshot=None):
    baseline = sum(item.assigned_support_people * item.baseline_strength for item in layer.centres)
    result = {
        "candidates": len(layer.centres), "connections": len(layer.links),
        "clusters": len(layer.clusters),
        "multi_centre_clusters": sum(len(item.centre_ids) > 1 for item in layer.clusters),
        "mean_centre_strength": sum(item.development_strength for item in layer.centres) / max(len(layer.centres), 1),
        "developed_links": sum(item.selected for item in layer.links),
        "final_round_exchanges": sum(item.round_index == len(layer.round_strengths) - 1 for item in layer.exchanges),
        "assigned_support_people": layer.assigned_support_people,
        "unassigned_support_people": layer.unassigned_support_people,
        "baseline_developed_support_people": baseline,
        "developed_support_people": layer.developed_support_people,
        "exchange_gain_fraction": (layer.developed_support_people - baseline) / baseline if baseline else 0,
    }
    if snapshot is not None:
        result.update({
            "occupied_settlements": len(snapshot.settlements),
            "settled_reference_people": snapshot.settled_reference_people,
            "settled_population_fraction": (snapshot.settled_reference_people / snapshot.target_reference_people
                                            if snapshot.target_reference_people else 0),
        })
    return result


def routed_catchment_variant(world):
    """Change source-to-centre cost routing only; preserve candidates and links."""
    geography = world.population_geography
    movement = geography.movement
    rates = np.minimum(movement.wagon_unimproved_hours_per_km, movement.foot_hours_per_km)
    rates = np.where(np.isfinite(movement.inland_water_hours_per_km),
                     np.minimum(rates, movement.inland_water_hours_per_km), rates)
    budget = world.config.population_geography.bulk_catchment_budget_hours
    best = {}
    for index, centre in enumerate(geography.candidates):
        costs, _, _ = grid_search(world.topology, rates, [((centre.x_index, centre.y_index), index)], budget)
        for cell, cost in costs.items():
            ranked = best.setdefault(cell, [])
            ranked.append((cost, index))
            ranked.sort()
            del ranked[2:]
    entitlements = []
    for item in geography.entitlements:
        if item.resource_id != "support.reference_food_person_equivalent":
            entitlements.append(item)
            continue
        x, y = map(int, item.source_id.split(".")[1:])
        ranked = best.get((x, y), [])
        eligible = [entry for entry in ranked if entry[0] <= budget and entry[0] <= ranked[0][0] * _CATCHMENT_TIE_TOLERANCE + 1e-9] if ranked else []
        if eligible:
            weights = np.array([1 / (1 + cost) for cost, _ in eligible])
            weights /= weights.sum()
            assigned_total = max(_CATCHMENT_MIN_ASSIGNED_FRACTION,
                                 1 - eligible[0][0] / (budget * world.config.population_geography.catchment_remote_tail))
            shares = tuple(EntitlementShare(geography.candidates[index].id, float(weight * assigned_total),
                                            "routed_wagon_or_foot", float(cost))
                           for weight, (cost, index) in zip(weights, eligible))
        else:
            shares = ()
        entitlements.append(ResourceEntitlement(item.source_id, item.resource_id, item.period_id,
            item.available_quantity, item.quantity_unit, shares, 1 - sum(share.fraction for share in shares),
            None if shares else "outside routed economical catchment"))
    return replace(geography, entitlements=tuple(entitlements))


def routed_connection_variant(world, mode):
    """Reroute one eligible mode on existing links; never propose an extra pair."""
    geography = world.population_geography
    candidates = {centre.id: centre for centre in geography.candidates}
    rates = (geography.movement.pack_hours_per_km if mode == "pack"
             else geography.movement.inland_water_hours_per_km)
    updated = []
    for edge in geography.connections:
        if mode not in edge.eligible_modes:
            updated.append(edge)
            continue
        origin, destination = candidates[edge.origin_id], candidates[edge.destination_id]
        target = (destination.x_index, destination.y_index)
        maximum = max(edge.cost_hours_by_mode[mode] * 2, 1)
        costs, _, _ = grid_search(world.topology, rates,
            [((origin.x_index, origin.y_index), 0)], maximum, targets=(target,))
        if target in costs:
            mode_costs = dict(edge.cost_hours_by_mode)
            mode_costs[mode] = float(costs[target])
            updated.append(replace(edge, cost_hours_by_mode=mode_costs))
        else:
            modes = tuple(item for item in edge.eligible_modes if item != mode)
            if modes:
                updated.append(replace(edge, eligible_modes=modes,
                    cost_hours_by_mode={key: value for key, value in edge.cost_hours_by_mode.items() if key != mode},
                    directional_cost_multiplier={key: value for key, value in edge.directional_cost_multiplier.items() if key != mode}))
    return replace(geography, connections=tuple(updated))


def run(seed=12345, grid_width=320, grid_height=200, include_upstream=True, baseline_only=False):
    world = generate_world(config=WorldConfig(seed=seed, grid_width=grid_width, grid_height=grid_height))
    cfg = world.config.network_development
    result = {"world_seed": seed, "grid": [grid_width, grid_height],
              "scenarios": {"canonical": measures(world.network_development, world.settlement_snapshot)},
              "changed_fields": {"canonical": []}}
    if baseline_only:
        return result

    def add(name, config, geography=None, changed=()):
        source = geography or world.population_geography
        layer = generate_network_development(config, world.topology, source,
                                             world.resource_potential)
        snapshot = generate_settlement_snapshot(world.config.settlement_snapshot, world.topology, source, layer)
        result["scenarios"][name] = measures(layer, snapshot)
        result["changed_fields"][name] = list(changed)

    add("no_exchange", replace(cfg, exchange_strength=0), changed=("network_development.exchange_strength",))
    add("development_seed_2", replace(cfg, development_seed=2), changed=("network_development.development_seed",))
    add("resource_contrast_half", replace(cfg, resource_complementarity=cfg.resource_complementarity / 2),
        changed=("network_development.resource_complementarity",))
    add("sustained_activity_0_05", replace(cfg, sustained_activity_fraction=.05),
        changed=("network_development.sustained_activity_fraction",))
    if include_upstream:
        variants = {
            "candidate_spacing_100_km": replace(world.config.population_geography, candidate_service_radius_km=100),
            "bulk_catchment_budget_140_h": replace(world.config.population_geography, bulk_catchment_budget_hours=140),
            "general_neighbours_5": replace(world.config.population_geography, general_neighbor_count=5),
        }
        changed = {
            "candidate_spacing_100_km": "population_geography.candidate_service_radius_km",
            "bulk_catchment_budget_140_h": "population_geography.bulk_catchment_budget_hours",
            "general_neighbours_5": "population_geography.general_neighbor_count",
        }
        for name, pg_config in variants.items():
            geography = generate_population_geography(pg_config, world.topology, world.elevation, world.climate,
                world.hydrology, world.soil, world.vegetation, world.food_production_potential,
                world.resource_potential, world.sailing, seed=world.config.seed,
                production_systems={system.id: system for system in world.config.agriculture.production_systems},
                fishing=world.config.fishing)
            add(name, cfg, geography, changed=(changed[name],))
        add("routed_catchment_costs", cfg, routed_catchment_variant(world),
            changed=("population_geography.catchment_cost_routing_diagnostic",))
        add("routed_pack_connections", cfg, routed_connection_variant(world, "pack"),
            changed=("population_geography.pack_connection_routing_diagnostic",))
        add("routed_river_connections", cfg, routed_connection_variant(world, "river_or_lake"),
            changed=("population_geography.river_connection_routing_diagnostic",))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--skip-upstream", action="store_true")
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("output/network_integration_comparison.json"))
    args = parser.parse_args()
    result = run(args.seed, args.grid_width, args.grid_height, not args.skip_upstream, args.baseline_only)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
