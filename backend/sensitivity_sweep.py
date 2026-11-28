"""One-at-a-time sensitivity of population-geography outcomes to stage 7-8 knobs.

Every numeric leaf of ``WorldConfig.fishing``, ``resource_potential`` and
``population_geography`` is perturbed down and up while everything else stays
at its default.  Upstream layers are generated once per seed; a perturbation
re-runs only the stages that read the parameter.  The effect score is a
normalised one-sided elasticity, so knobs that cannot move outcomes score zero.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, fields, is_dataclass, replace
from math import log
from multiprocessing import Pool
from os import cpu_count
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from .generation import generate_world
from .population_geography import generate_population_geography
from .resource_potential import build_resource_potentials
from .surface_classes import SURFACE_LAND
from .world import World, WorldConfig

SWEPT_SECTIONS = ("fishing", "resource_potential", "population_geography")
# Identities and structured tables are not scalar knobs.
NOT_SCALAR = {
    "resource_potential.package_id", "resource_potential.version",
    "resource_potential.calibration_status", "resource_potential.definitions",
    "population_geography.package_id", "population_geography.version",
    "population_geography.food_technology_id", "population_geography.reference_portfolio_id",
    "population_geography.resource_attraction_weights",
}
# Settlement-ledger parameters: they act after generation, so no generated outcome can respond.
EVALUATOR_ONLY = {
    "fishing.processing_survival", "fishing.storage_survival",
    "fishing.labor_hours_per_kg_catch", "fishing.river_labor_hours_per_kg_catch",
    "fishing.secondary_river_labor_hours_per_kg_catch",
    "fishing.floodplain_labor_hours_per_kg_catch", "fishing.estuary_labor_hours_per_kg_catch",
}
DOWN_FACTOR = 0.8
UP_FACTOR = 1.25
EPSILON = 1e-9
METRICS = (
    "conservative_support_people", "attainable_support_people", "aquatic_share",
    "mean_land_freshwater_access", "mean_land_settlement_suitability", "unassigned_support_fraction", "candidate_count",
    "candidate_stability", "port_role_count", "river_port_role_count",
    "connection_count", "mean_connection_degree", "total_potential_flow",
)


def get_path(config: Any, path: str) -> Any:
    for name in path.split("."):
        config = getattr(config, name)
    return config


def set_path(config: Any, path: str, value: Any) -> Any:
    """Return a copy of a frozen dataclass tree with one dotted leaf replaced."""
    head, _, rest = path.partition(".")
    if not rest:
        return replace(config, **{head: value})
    return replace(config, **{head: set_path(getattr(config, head), rest, value)})


def _leaves(obj: Any, prefix: str):
    for item in fields(obj):
        path = f"{prefix}.{item.name}"
        value = getattr(obj, item.name)
        if is_dataclass(value):
            yield from _leaves(value, path)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            yield path, value


def swept_parameters(config: WorldConfig) -> list[tuple[str, int | float]]:
    return [
        (path, value)
        for section in SWEPT_SECTIONS
        for path, value in _leaves(getattr(config, section), section)
        if path not in NOT_SCALAR and path not in EVALUATOR_ONLY
    ]


def _valid(config: WorldConfig) -> bool:
    try:
        config.validate()
    except (ValueError, TypeError):
        return False
    return True


def parameter_variants(config: WorldConfig, path: str) -> dict[str, float]:
    """Down and up values that pass validation; fractions are clamped to one."""
    base = get_path(config, path)
    if isinstance(base, int):
        proposals = {"down": base - 1, "up": base + 1}
    else:
        proposals = {"down": base * DOWN_FACTOR, "up": base * UP_FACTOR}
    variants = {}
    for side, value in proposals.items():
        if value == base or value <= 0 or base <= 0:
            continue
        if _valid(set_path(config, path, value)):
            variants[side] = value
        elif side == "up" and isinstance(base, float) and base < 1 < value:
            if _valid(set_path(config, path, 1.0)):
                variants[side] = 1.0
    return variants


def outcome_metrics(world: World, layer, baseline_candidates=None, radius_km=None) -> dict[str, float]:
    land = world.hydrology.surface_class_code == SURFACE_LAND
    support = layer.support
    conservative = support.conservative_support_people
    total = float(np.sum(conservative))
    food = float(np.sum(support.local_food.stored_kg[land]))
    candidates = layer.candidates
    stability = 1.0
    if baseline_candidates is not None:
        topology = world.topology
        positions = [(c.x_km, c.y_km) for c in candidates]
        matched = sum(
            any(topology.distance((b.x_km, b.y_km), p) <= radius_km for p in positions)
            for b in baseline_candidates
        )
        stability = matched / len(baseline_candidates) if baseline_candidates else 1.0
    return {
        "conservative_support_people": total,
        "attainable_support_people": float(np.sum(support.attainable_support_people)),
        "aquatic_share": float(np.sum(support.local_food.fish_kg[land])) / max(food, EPSILON),
        "mean_land_freshwater_access": float(np.mean(support.freshwater_access[land])) if np.any(land) else 0.0,
        "mean_land_settlement_suitability": float(np.mean(support.settlement_suitability[land])) if np.any(land) else 0.0,
        "unassigned_support_fraction": float(np.sum(conservative * layer.unassigned_support_fraction)) / max(total, EPSILON),
        "candidate_count": float(len(candidates)),
        "candidate_stability": float(stability),
        "port_role_count": float(sum("port opportunity" in c.roles for c in candidates)),
        "river_port_role_count": float(sum("river-port opportunity" in c.roles for c in candidates)),
        "connection_count": float(len(layer.connections)),
        "mean_connection_degree": 2.0 * len(layer.connections) / max(len(candidates), 1),
        "total_potential_flow": float(sum(f.potential_flow_index for f in layer.potential_flows)),
    }


def rerun_outcomes(world: World, config: WorldConfig):
    """Re-run dependent opportunity stages on cached upstream physical layers."""
    resources = world.resource_potential
    if config.fishing != world.config.fishing or config.resource_potential != world.config.resource_potential:
        resources = build_resource_potentials(
            config.resource_potential, world.topology, world.elevation, world.climate, world.hydrology,
            world.bedrock, world.surface, world.soil, world.vegetation, world.food_production_potential,
            world.layer_seeds["resource_potential"],
            foundation_config=config.landscape_foundation, hydrology_config=config.hydrology,
            surface_config=config.surface_and_soil, vegetation_config=config.vegetation,
            agriculture_config=config.agriculture, fishing_config=config.fishing,
        ).layer
    if resources is world.resource_potential and config.sailing == world.config.sailing:
        sailing = world.sailing
    else:
        from .sailing import generate_sailing
        sailing = generate_sailing(config.sailing, world.topology, world.hydrology, world.climate, resources)
    return generate_population_geography(
        config.population_geography, world.topology, world.elevation, world.climate, world.hydrology,
        world.soil, world.vegetation, world.food_production_potential, resources, sailing, seed=config.seed,
        production_systems={system.id: system for system in config.agriculture.production_systems},
        fishing=config.fishing,
    )


@dataclass(frozen=True)
class SweepSettings:
    grid_width: int
    grid_height: int


_WORLDS: dict[int, World] = {}
_SETTINGS: SweepSettings | None = None


def _init_worker(settings: SweepSettings) -> None:
    global _SETTINGS
    _SETTINGS = settings


def _world(seed: int) -> World:
    if seed not in _WORLDS:
        _WORLDS[seed] = generate_world(config=WorldConfig(
            seed=seed, grid_width=_SETTINGS.grid_width, grid_height=_SETTINGS.grid_height,
        ))
    return _WORLDS[seed]


def _run_task(task: tuple[int, str | None, str, float | None]) -> dict[str, Any]:
    seed, path, side, value = task
    world = _world(seed)
    baseline = world.population_geography
    radius = world.config.population_geography.candidate_service_radius_km
    layer = baseline if path is None else rerun_outcomes(world, set_path(world.config, path, value))
    return {
        "seed": seed, "path": path, "side": side, "value": value,
        "metrics": outcome_metrics(world, layer, baseline.candidates, radius),
    }


def effect_scores(base_value: float, base: dict[str, float], variants: dict[str, tuple[float, dict[str, float]]]):
    """Largest one-sided elasticity per metric: |dm / m| / |d ln p|."""
    scores = {}
    for metric in METRICS:
        m0 = base[metric]
        best = 0.0
        for value, metrics in variants.values():
            step = abs(log(value / base_value))
            if step > 0:
                best = max(best, abs(metrics[metric] - m0) / (abs(m0) + EPSILON) / step)
        scores[metric] = best
    return scores


def run_sweep(
    seeds: tuple[int, ...], grid_width: int, grid_height: int, workers: int,
    only: tuple[str, ...] = (), output_dir: Path | None = None, threshold: float = 0.05,
    progress: bool = True,
) -> list[dict[str, Any]]:
    template = WorldConfig(grid_width=grid_width, grid_height=grid_height)
    parameters = [
        (path, value) for path, value in swept_parameters(template)
        if not only or any(path.startswith(prefix) for prefix in only)
    ]
    variants = {path: parameter_variants(template, path) for path, _ in parameters}
    tasks = [(seed, None, "base", None) for seed in seeds]
    tasks += [
        (seed, path, side, value)
        for path, sides in variants.items() for side, value in sides.items() for seed in seeds
    ]
    settings = SweepSettings(grid_width, grid_height)
    started = perf_counter()
    results = []
    if workers <= 1:
        _init_worker(settings)
        iterator = map(_run_task, tasks)
        pool = None
    else:
        pool = Pool(workers, initializer=_init_worker, initargs=(settings,))
        iterator = pool.imap_unordered(_run_task, tasks, chunksize=1)
    try:
        for index, result in enumerate(iterator, 1):
            results.append(result)
            if progress and (index % 25 == 0 or index == len(tasks)):
                print(f"{index}/{len(tasks)} runs, {perf_counter() - started:.0f}s", flush=True)
    finally:
        if pool is not None:
            pool.close()
            pool.join()

    base = {r["seed"]: r["metrics"] for r in results if r["path"] is None}
    ranking = []
    for path, base_value in parameters:
        per_seed = []
        for seed in seeds:
            seed_variants = {
                r["side"]: (r["value"], r["metrics"])
                for r in results if r["path"] == path and r["seed"] == seed
            }
            per_seed.append((seed, effect_scores(base_value, base[seed], seed_variants)))
        score, metric, seed = max(
            ((scores[m], m, s) for s, scores in per_seed for m in METRICS),
            key=lambda item: item[0], default=(0.0, "", None),
        )
        ranking.append({
            "path": path, "default": base_value,
            "down": variants[path].get("down"), "up": variants[path].get("up"),
            "score": score, "dominant_metric": metric if score > 0 else "",
            "dominant_seed": seed if score > 0 else "",
            "freeze_candidate": score < threshold,
            "note": "" if len(variants[path]) == 2 else "one-sided: other side fails validation"
                    if variants[path] else "not perturbed: no valid variant",
        })
    ranking.sort(key=lambda row: (-row["score"], row["path"]))
    if output_dir is not None:
        _write_outputs(output_dir, results, ranking, seeds, grid_width, grid_height, threshold,
                       perf_counter() - started)
    return ranking


def _write_outputs(output_dir, results, ranking, seeds, grid_width, grid_height, threshold, seconds):
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "runs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("path", "side", "value", "seed", "metric", "metric_value"))
        for r in sorted(results, key=lambda r: (r["path"] or "", r["side"], r["seed"])):
            for metric, value in r["metrics"].items():
                writer.writerow((r["path"] or "(baseline)", r["side"], r["value"], r["seed"], metric, value))
    with (output_dir / "ranking.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ranking[0]))
        writer.writeheader()
        writer.writerows(ranking)
    live = [row for row in ranking if not row["freeze_candidate"]]
    frozen = [row for row in ranking if row["freeze_candidate"]]
    lines = [
        "# Stage 7-8 sensitivity sweep",
        "",
        f"Seeds {', '.join(map(str, seeds))} on a {grid_width}x{grid_height} grid; "
        f"{len(results)} runs in {seconds / 60:.1f} min. Each knob moved x{DOWN_FACTOR} and x{UP_FACTOR} "
        "(integers +/-1) with everything else at default.",
        "",
        "**Score** is the largest one-sided elasticity |dm/m| / |d ln p| over all metrics and seeds. "
        f"The suggested cut freezes knobs scoring below {threshold}.",
        "",
        f"Evaluator-only parameters, not swept: {', '.join(sorted(EVALUATOR_ONLY))}.",
        "",
        f"## Live knobs ({len(live)})",
        "",
        "| Parameter | Default | Score | Dominant metric |",
        "|---|---|---|---|",
    ]
    lines += [f"| `{r['path']}` | {r['default']:g} | {r['score']:.3f} | {r['dominant_metric']} |" for r in live]
    lines += ["", f"## Freeze candidates ({len(frozen)})", "", "| Parameter | Default | Score | Dominant metric | Note |", "|---|---|---|---|---|"]
    lines += [
        f"| `{r['path']}` | {r['default']:g} | {r['score']:.4f} | {r['dominant_metric']} | {r['note']} |"
        for r in frozen
    ]
    (output_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, nargs="+", default=[12345, 1808, 42])
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--workers", type=int, default=max(1, (cpu_count() or 2) - 2))
    parser.add_argument("--only", nargs="*", default=[], help="dotted parameter-path prefixes")
    parser.add_argument("--threshold", type=float, default=0.05)
    parser.add_argument("--output-dir", type=Path, default=Path("output/sensitivity"))
    args = parser.parse_args()
    ranking = run_sweep(
        tuple(args.seeds), args.grid_width, args.grid_height, args.workers,
        tuple(args.only), args.output_dir, args.threshold,
    )
    live = sum(not row["freeze_candidate"] for row in ranking)
    print(f"{live} live knobs, {len(ranking) - live} freeze candidates; see {args.output_dir / 'summary.md'}")


if __name__ == "__main__":
    main()
