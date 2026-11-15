"""Controlled network comparisons, regional stability, and corridor persistence.

Generates physical geography once per world seed and reuses it for every test.
No comparison mutates the production world or the original experiment exports.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from .generation import generate_world
from .network_mvp import NetworkExperimentConfig, develop_network, prepare_geography
from .world import WorldConfig


def regional_values(values, owners, cell_support, columns=16, rows=10):
    """Support-weighted development in fixed geographic tiles, not cluster IDs."""
    height, width = owners.shape
    tile_x = np.arange(width) * columns // width
    tile_y = np.arange(height) * rows // height
    tiles = (tile_y[:, None] * columns + tile_x[None, :]).ravel()
    valid = owners.ravel() >= 0
    weights = cell_support.ravel()[valid]
    totals = np.bincount(tiles[valid], weights=weights, minlength=rows * columns)
    amounts = np.bincount(tiles[valid], weights=weights * np.asarray(values)[owners.ravel()[valid]],
                          minlength=rows * columns)
    return np.divide(amounts, totals, out=np.zeros_like(amounts), where=totals > 0), totals


def weighted_correlation(a, b, weights):
    a, b, weights = np.asarray(a), np.asarray(b), np.asarray(weights)
    if not weights.sum():
        return None
    weights = weights / weights.sum()
    da, db = a - np.dot(a, weights), b - np.dot(b, weights)
    denominator = np.sqrt(np.dot(da * da, weights) * np.dot(db * db, weights))
    return float(np.clip(np.dot(da * db, weights) / denominator, -1, 1)) if denominator > 1e-14 else None


def persistence(scenarios, thresholds):
    """Share of runs in which an edge serves substantial final-round exchange."""
    activity = np.asarray([s["edge_exchange"] for s in scenarios])
    return np.mean(activity >= np.asarray(thresholds), axis=0).tolist() if len(scenarios) else []


def summarize_run(result, support, owners, cell_support, reference=None, thresholds=None):
    final = result["history"][-1]
    occupation = np.asarray(final["occupation"])
    baseline = np.asarray(result["baseline"])
    uplift = occupation - baseline
    regions, region_support = regional_values(uplift, owners, cell_support)
    regional_occupation, _ = regional_values(occupation, owners, cell_support)
    gain = float(np.dot(support, uplift))
    baseline_total = float(np.dot(support, baseline))
    gained = np.asarray(support) * np.maximum(uplift, 0)
    top = max(1, int(np.ceil(len(gained) * .1)))
    stats = {
        "occupation_gain_percent": 100 * gain / max(baseline_total, 1),
        "median_gain_pp": 100 * float(np.median(uplift)) if len(uplift) else 0,
        "unaffected_centres": int(np.sum(uplift < 1e-8)),
        "cluster_count": len(result["clusters"]),
        "exchange_count": len(final["trades"]),
        "top_tenth_gain_share": float(np.sort(gained)[-top:].sum() / gained.sum()) if gained.sum() > 1e-8 else 0,
    }
    if reference is not None:
        ref_regions = np.asarray(reference["regional_gain"])
        stats["regional_correlation"] = weighted_correlation(regions, ref_regions, region_support)
        stats["regional_mean_absolute_change_pp"] = float(
            100 * np.dot(np.abs(regions - ref_regions), region_support) / max(region_support.sum(), 1))
        active = np.asarray(final["edge_exchange"]) >= thresholds
        ref_active = np.asarray(reference["edge_exchange"]) >= thresholds
        union = np.sum(active | ref_active)
        stats["corridor_overlap"] = float(np.sum(active & ref_active) / union) if union else None
    return {"occupation": occupation.tolist(), "baseline": baseline.tolist(), "gain": uplift.tolist(),
            "regional_gain": regions.tolist(), "regional_occupation": regional_occupation.tolist(),
            "edge_exchange": final["edge_exchange"], "cluster_of": result["cluster_of"], "stats": stats}


def compare_world(world, config, development_seeds):
    candidates, links, support, profiles, owners, fractions = prepare_geography(world, config)
    cell_support = world.population_geography.support.conservative_support_people * fractions
    reference_result = develop_network(candidates, links, support, profiles, world.topology, config)
    members = [c["members"] for c in reference_result["clusters"]]
    typical = max(float(np.median(support[support > 0])) if np.any(support > 0) else 1, 1)
    thresholds = np.asarray([max(.01 * np.sqrt(support[l["a"]] * support[l["b"]]), .002 * typical)
                             for l in links])
    reference = summarize_run(reference_result, support, owners, cell_support)
    reference.update(id="reference", label="Reference · development seed 1", group="reference",
                     description="Normal settings; local clusters and exchange formed with development seed 1.",
                     config=asdict(config), fixed_clusters=False)
    scenarios = [reference]

    def run(run_id, label, group, description, settings, fixed=True, altered_profiles=None, altered_links=None):
        result = develop_network(candidates, links if altered_links is None else altered_links, support,
                                 profiles if altered_profiles is None else altered_profiles,
                                 world.topology, settings, fixed_members=members if fixed else None)
        scenario = summarize_run(result, support, owners, cell_support, reference, thresholds)
        scenario.update(id=run_id, label=label, group=group, description=description,
                        config=asdict(settings), fixed_clusters=fixed)
        scenarios.append(scenario)
        return scenario

    fixed_seed_runs, free_seed_runs = [], []
    for seed in development_seeds:
        settings = replace(config, development_seed=seed)
        if seed == config.development_seed:
            # Same computation as reference, explicitly identified as a seed trial.
            same = summarize_run(reference_result, support, owners, cell_support, reference, thresholds)
            same.update(id=f"fixed_seed_{seed}", label=f"Exchange seed {seed} · fixed clusters", group="fixed_seeds",
                        description="Only exchange variation changes; the reference partition and baseline stay fixed.",
                        config=asdict(settings), fixed_clusters=True)
            scenarios.append(same)
            fixed_seed_runs.append(same)
            free_seed_runs.append(reference)
        else:
            fixed_seed_runs.append(run(f"fixed_seed_{seed}", f"Exchange seed {seed} · fixed clusters", "fixed_seeds",
                                      "Only exchange variation changes; the reference partition and baseline stay fixed.", settings))
            free_seed_runs.append(run(f"free_seed_{seed}", f"Development seed {seed} · varying clusters", "free_seeds",
                                     "Local cluster formation and exchange both vary. Each run uses its own local baseline.", settings, False))
    for factor in (.5, 2.0):
        run(f"resources_{factor}", f"Resource complementarity ×{factor:g}", "parameters",
            "Resource contrast weight changes; geography, local clusters, costs and development seed stay fixed.",
            replace(config, resource_complementarity=config.resource_complementarity * factor))
    for factor in (.75, 1.25):
        run(f"cost_{factor}", f"Freight costs ×{factor:g}", "parameters",
            "All generalized exchange freight costs change; local clustering costs and baselines stay fixed.",
            config, altered_links=[dict(l, hours=l["hours"] * factor) for l in links])
        run(f"investment_{factor}", f"Investment strength ×{factor:g}", "parameters",
            "Only the reduction in cost from accumulated investment changes; other inputs stay fixed.",
            replace(config, investment_strength=config.investment_strength * factor))
    run("no_exchange", "No wider exchange", "controls", "Checks that local development alone receives no exchange uplift.",
        replace(config, exchange_strength=0))
    run("no_resources", "No resource differences", "controls",
        "All centres receive the same resource profile. The smaller market-integration benefit remains.",
        config, altered_profiles=np.zeros_like(profiles))
    run("no_investment", "No investment feedback", "controls",
        "Exchange and market growth remain; freight costs receive no improvement from investment.",
        replace(config, investment_strength=0))

    _, region_support = regional_values(np.zeros(len(candidates)), owners, cell_support)
    ensembles = {}
    for name, runs in (("fixed", fixed_seed_runs), ("free", free_seed_runs)):
        gains = np.asarray([r["gain"] for r in runs])
        region_gains = np.asarray([r["regional_gain"] for r in runs])
        ensembles[name] = {
            "count": len(runs), "scenario_ids": [r["id"] for r in runs],
            "mean_gain": gains.mean(axis=0).tolist(), "gain_std": gains.std(axis=0).tolist(),
            "regional_mean_gain": region_gains.mean(axis=0).tolist(),
            "regional_gain_std": region_gains.std(axis=0).tolist(),
            "corridor_persistence": persistence(runs, thresholds),
        }
    return {"world_seed": world.config.seed, "width_km": world.config.width_km, "height_km": world.config.height_km,
            "grid_width": world.config.grid_width, "grid_height": world.config.grid_height,
            "surface": world.hydrology.surface_class_code.ravel().tolist(), "owners": owners.ravel().tolist(),
            "assigned_fraction": fractions.ravel().tolist(), "support": support.tolist(),
            "candidates": [{"id": c.id, "x": c.x_km, "y": c.y_km} for c in candidates],
            "links": links, "scenarios": scenarios, "ensembles": ensembles,
            "regions": {"columns": 16, "rows": 10, "support": region_support.tolist()},
            "edge_thresholds": thresholds.tolist()}


def write_report(worlds, output):
    lines = ["# Network stability comparisons", "", "All scenarios within a world share the same physical geography, candidate sites, routed hinterlands and support ceilings.",
             "Parameter changes and controls keep local clusters fixed. Development trials distinguish exchange-only variation from variation in clustering and exchange.", "",
             "Regional metrics use support-weighted 500 × 500 km geographic tiles. Corridors count as substantial when final exchange is at least 1% of geometric-mean endpoint support, with a floor of 0.2% of median centre support.",
             "", "Correlations and overlaps compare to the reference run. A constant gain map has no defined correlation. Concentration measures the fraction of total population-proxy gain accruing to the top 10% of centres.", ""]
    for world in worlds:
        lines.extend([f"## World {world['world_seed']} · {world['grid_width']} × {world['grid_height']}", "",
                      "| Scenario | Occupation proxy gain | Regional correlation | Regional change, pp | Corridor overlap | No-gain centres |",
                      "|---|---:|---:|---:|---:|---:|"])
        for scenario in world["scenarios"]:
            s = scenario["stats"]
            correlation = s.get("regional_correlation")
            overlap = s.get("corridor_overlap")
            lines.append(f"| {scenario['label']} | {s['occupation_gain_percent']:.2f}% | "
                         f"{f'{correlation:.3f}' if correlation is not None else '—'} | "
                         f"{s.get('regional_mean_absolute_change_pp', 0):.3f} | "
                         f"{f'{100 * overlap:.1f}%' if overlap is not None else '—'} | {s['unaffected_centres']} |")
        lines.append("")
    lines.extend(["## Interpretation limits", "", "These tests measure sensitivity of an opportunity model, not historical accuracy. Fixed physical inputs do not establish that omitted prices, production, institutions or security would preserve the same pattern. Development seeds vary bounded attractiveness and cluster join order; they do not simulate founding dates.",
                  "All maps use shared absolute scales. Difference maps show variant minus reference; free-cluster gains subtract each run's own local baseline. They can be switched to absolute occupation to expose changes in that baseline."])
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=[12345, 7, 42])
    parser.add_argument("--trials", type=int, default=10)
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--output", type=Path, default=Path("output/network_comparisons"))
    args = parser.parse_args()
    if args.trials < 2:
        parser.error("--trials must be at least 2")
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    worlds = []
    started = perf_counter()
    for seed in args.seeds:
        print(f"World {seed}: generating geography once…", flush=True)
        world = generate_world(config=WorldConfig(seed=seed, grid_width=args.grid_width, grid_height=args.grid_height))
        print(f"World {seed}: testing fixed clusters, varying clusters, parameters and controls…", flush=True)
        result = compare_world(world, NetworkExperimentConfig(), range(1, args.trials + 1))
        worlds.append(result)
        (output / f"world_{seed}.json").write_text(json.dumps(result, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        try:
            from .render_network_comparisons import render_world
            render_world(result, output)
        except ImportError as error:
            if error.name != "PIL":
                raise
            print("Pillow unavailable; interactive maps remain available, static PNGs skipped.", flush=True)
        print(f"World {seed}: {len(result['scenarios'])} comparisons saved ({perf_counter() - started:.1f}s elapsed)", flush=True)
    bundle = {"worlds": worlds}
    (output / "data.js").write_text("window.NETWORK_COMPARISONS=" + json.dumps(bundle, separators=(",", ":"), allow_nan=False) + ";", encoding="utf-8")
    source = Path(__file__).resolve().parents[1] / "experiments" / "network_comparisons.html"
    (output / "index.html").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    write_report(worlds, output)
    print(f"Saved {output.resolve() / 'index.html'}", flush=True)


if __name__ == "__main__":
    main()
