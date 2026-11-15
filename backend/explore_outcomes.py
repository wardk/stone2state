"""Pandas exploration of the arable-cell carrying-capacity CSV."""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd


DENSITY_PREFIX = "density_people_per_land_km2__"
LABOR_PREFIX = "labor_hours_per_supported_person__"
CAPABILITY_PREFIX = "land_capability_fraction__"
COMPATIBLE_AREA_PREFIX = "compatible_area_fraction__"
PRODUCTIVE_AREA_PREFIX = "productive_area_fraction__"
AREA_ADJUSTED_YIELD_PREFIX = "area_adjusted_yield_kg_per_cell_ha_year__"
BEST_SCENARIO_PREFIX = "best_scenario__"
BEST_COMBINATION_PREFIX = "best_species_scenario__"


def _parts(column: str, prefix: str, expected: int) -> tuple[str, ...]:
    parts = tuple(column.removeprefix(prefix).split("__"))
    if len(parts) != expected:
        raise ValueError(f"unexpected analysis column {column!r}")
    return parts


def outcome_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Distribution of every technology/species/scenario density outcome."""
    rows: list[dict[str, object]] = []
    for column in sorted(name for name in data if name.startswith(DENSITY_PREFIX)):
        technology, species, scenario = _parts(column, DENSITY_PREFIX, 3)
        values = data[column].astype(float)
        mean = float(values.mean())
        rows.append({
            "technology": technology,
            "species": species,
            "scenario": scenario,
            "arable_cells": len(values),
            "nonzero_cell_share": float((values > 0).mean()),
            "mean_density": mean,
            "median_density": float(values.median()),
            "p10_density": float(values.quantile(0.10)),
            "p90_density": float(values.quantile(0.90)),
            "maximum_density": float(values.max()),
            "coefficient_of_variation": float(values.std() / mean) if mean else np.nan,
        })
    return pd.DataFrame(rows)


def land_capability_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Summarize the extent and dominance of each mutually exclusive land class."""
    columns = sorted(name for name in data if name.startswith(CAPABILITY_PREFIX))
    if not columns:
        return pd.DataFrame()
    values = data[columns].astype(float)
    maximum = values.max(axis=1)
    rows: list[dict[str, object]] = []
    for column in columns:
        capability = column.removeprefix(CAPABILITY_PREFIX)
        series = values[column]
        rows.append({
            "land_capability": capability,
            "mean_cell_fraction": float(series.mean()),
            "median_cell_fraction": float(series.median()),
            "p10_cell_fraction": float(series.quantile(0.10)),
            "p90_cell_fraction": float(series.quantile(0.90)),
            "positive_cell_share": float((series > 0.0).mean()),
            "dominant_cell_share": float(np.isclose(series, maximum).mean()),
        })
    return pd.DataFrame(rows)


def production_system_land_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Measure whether systems receive and productively use distinct land niches."""
    rows: list[dict[str, object]] = []
    for column in sorted(name for name in data if name.startswith(COMPATIBLE_AREA_PREFIX)):
        system = column.removeprefix(COMPATIBLE_AREA_PREFIX)
        compatible = data[column].astype(float)
        productive = data[f"{PRODUCTIVE_AREA_PREFIX}{system}"].astype(float)
        yield_values = data[f"potential_yield_kg_per_ha_year__{system}"].astype(float)
        adjusted = data[f"{AREA_ADJUSTED_YIELD_PREFIX}{system}"].astype(float)
        rows.append({
            "production_system": system,
            "compatible_cell_share": float((compatible > 0.0).mean()),
            "productive_cell_share": float((productive > 0.0).mean()),
            "mean_compatible_area_fraction": float(compatible.mean()),
            "mean_productive_area_fraction": float(productive.mean()),
            "mean_yield_on_productive_cells": (
                float(yield_values[productive > 0.0].mean())
                if (productive > 0.0).any() else 0.0
            ),
            "mean_area_adjusted_yield_kg_per_cell_ha_year": float(adjusted.mean()),
        })
    return pd.DataFrame(rows)


def scenario_tradeoff_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Retain coverage, land use, capacity, and labor as separate outcomes."""
    rows: list[dict[str, object]] = []
    for column in sorted(name for name in data if name.startswith(DENSITY_PREFIX)):
        technology, species, scenario = _parts(column, DENSITY_PREFIX, 3)
        density = data[column].astype(float)
        labor = pd.to_numeric(
            data.get(f"{LABOR_PREFIX}{technology}__{species}__{scenario}"),
            errors="coerce",
        )
        allocated = data[f"allocated_area_fraction__{scenario}"].astype(float)
        productive = data[f"productive_allocated_area_fraction__{scenario}"].astype(float)
        viable = density > 0.0
        rows.append({
            "technology": technology,
            "species": species,
            "scenario": scenario,
            "productive_cell_share": float((productive > 0.0).mean()),
            "nutritionally_viable_cell_share": float(viable.mean()),
            "mean_allocated_area_fraction": float(allocated.mean()),
            "mean_productive_allocated_area_fraction": float(productive.mean()),
            "mean_density_people_per_land_km2": float(density.mean()),
            "mean_density_per_allocated_km2": float(
                (density[allocated > 0.0] / allocated[allocated > 0.0]).mean()
            ) if (allocated > 0.0).any() else 0.0,
            "median_labor_hours_per_supported_person": float(labor.median())
            if labor.notna().any() else np.nan,
            "p90_labor_hours_per_supported_person": float(labor.quantile(0.90))
            if labor.notna().any() else np.nan,
        })
    return pd.DataFrame(rows)


def winner_frequency(data: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Count positive-capacity winners, giving tied entries equal credit."""
    rows: list[dict[str, object]] = []
    columns = sorted(
        name for name in data
        if name.startswith(prefix)
        and "_density__" not in name
        and "_tie_count__" not in name
        and "_lead_fraction__" not in name
    )
    for column in columns:
        identifiers = _parts(column, prefix, 2 if prefix == BEST_SCENARIO_PREFIX else 1)
        suffix = column.removeprefix(prefix)
        density_prefix = (
            "best_scenario_density__"
            if prefix == BEST_SCENARIO_PREFIX
            else "best_species_scenario_density__"
        )
        eligible = data[f"{density_prefix}{suffix}"].astype(float) > 0.0
        eligible_count = int(eligible.sum())
        if eligible_count == 0:
            continue
        credits: dict[str, float] = {}
        mentions: dict[str, int] = {}
        for value in data.loc[eligible, column].fillna("").astype(str):
            winners = [winner for winner in value.split(";") if winner]
            if not winners:
                continue
            for winner in winners:
                credits[winner] = credits.get(winner, 0.0) + 1.0 / len(winners)
                mentions[winner] = mentions.get(winner, 0) + 1
        for winner in sorted(credits, key=lambda item: (-credits[item], item)):
            row: dict[str, object] = {
                "winner": winner,
                "cell_mentions": mentions[winner],
                "eligible_cells": eligible_count,
                "feasible_cell_share": eligible_count / len(data),
                "mention_share": mentions[winner] / eligible_count,
                "fractional_wins": credits[winner],
                "fractional_win_share": credits[winner] / eligible_count,
                "fractional_win_share_all_cells": credits[winner] / len(data),
            }
            if prefix == BEST_SCENARIO_PREFIX:
                row.update({"technology": identifiers[0], "species": identifiers[1]})
            else:
                row.update({"technology": identifiers[0]})
                species, scenario = winner.split(":", 1)
                row.update({"species": species, "scenario": scenario})
            rows.append(row)
    columns_order = (
        ["technology", "species", "scenario"]
        if prefix == BEST_COMBINATION_PREFIX
        else ["technology", "species", "winner"]
    )
    return pd.DataFrame(rows)[
        columns_order
        + [
            "eligible_cells", "feasible_cell_share", "cell_mentions", "mention_share",
            "fractional_wins", "fractional_win_share", "fractional_win_share_all_cells",
        ]
    ]


def pairwise_scenario_comparison(data: pd.DataFrame) -> pd.DataFrame:
    """Head-to-head scenario win rates for each species and technology."""
    columns: dict[tuple[str, str], dict[str, str]] = {}
    for column in (name for name in data if name.startswith(DENSITY_PREFIX)):
        technology, species, scenario = _parts(column, DENSITY_PREFIX, 3)
        columns.setdefault((technology, species), {})[scenario] = column
    rows: list[dict[str, object]] = []
    for (technology, species), scenario_columns in sorted(columns.items()):
        for scenario_a, scenario_b in combinations(sorted(scenario_columns), 2):
            a = data[scenario_columns[scenario_a]].to_numpy(dtype=float)
            b = data[scenario_columns[scenario_b]].to_numpy(dtype=float)
            tied = np.isclose(a, b, rtol=1e-9, atol=1e-12)
            rows.append({
                "technology": technology,
                "species": species,
                "scenario_a": scenario_a,
                "scenario_b": scenario_b,
                "scenario_a_win_share": float(np.mean((a > b) & ~tied)),
                "scenario_b_win_share": float(np.mean((b > a) & ~tied)),
                "tie_share": float(np.mean(tied)),
                "decisive_cell_share": float(np.mean(~tied)),
                "response_crosses": bool(np.any((a > b) & ~tied) and np.any((b > a) & ~tied)),
                "mean_density_difference_a_minus_b": float(np.mean(a - b)),
                "median_density_difference_a_minus_b": float(np.median(a - b)),
            })
    return pd.DataFrame(rows)


def biome_outcome_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Mean and median outcomes by biome to expose environmental specialization."""
    if "biome" not in data:
        return pd.DataFrame()
    rows: list[dict[str, object]] = []
    for column in sorted(name for name in data if name.startswith(DENSITY_PREFIX)):
        technology, species, scenario = _parts(column, DENSITY_PREFIX, 3)
        grouped = data.groupby("biome", observed=True)[column]
        for biome, values in grouped:
            rows.append({
                "biome": biome,
                "technology": technology,
                "species": species,
                "scenario": scenario,
                "cell_count": len(values),
                "mean_density": float(values.mean()),
                "median_density": float(values.median()),
            })
    return pd.DataFrame(rows)


def winner_environment_profiles(data: pd.DataFrame) -> pd.DataFrame:
    """Describe the environments in which each scenario wins.

    Exact ties receive fractional membership, matching winner-frequency credit.
    The standardized difference makes niche direction comparable across inputs.
    """
    dimensions = [
        name for name in (
            "elevation_m",
            "annual_temperature_c",
            "growing_season_fraction",
            "moisture_availability",
            "mineral_nutrient_supply",
            "slope_m_per_km",
            "waterlogging_fraction",
            "salinity",
        ) if name in data
    ]
    dimensions.extend(sorted(name for name in data if name.startswith(CAPABILITY_PREFIX)))
    rows: list[dict[str, object]] = []
    winner_columns = sorted(
        name for name in data
        if name.startswith(BEST_SCENARIO_PREFIX)
        and "_density__" not in name
        and "_tie_count__" not in name
        and "_lead_fraction__" not in name
    )
    for column in winner_columns:
        technology, species = _parts(column, BEST_SCENARIO_PREFIX, 2)
        suffix = column.removeprefix(BEST_SCENARIO_PREFIX)
        eligible = data[f"best_scenario_density__{suffix}"].astype(float) > 0.0
        if not eligible.any():
            continue
        winner_lists = data[column].fillna("").astype(str).map(
            lambda value: tuple(item for item in value.split(";") if item)
        )
        scenarios = sorted({item for values in winner_lists for item in values})
        for scenario in scenarios:
            weights = winner_lists.map(
                lambda values: 1.0 / len(values) if scenario in values else 0.0
            ).to_numpy(dtype=float)
            weights = weights * eligible.to_numpy(dtype=float)
            weight_sum = float(weights.sum())
            if weight_sum == 0.0:
                continue
            for dimension in dimensions:
                values = data[dimension].to_numpy(dtype=float)
                overall_mean = float(np.mean(values))
                overall_std = float(np.std(values))
                winner_mean = float(np.average(values, weights=weights))
                rows.append({
                    "technology": technology,
                    "species": species,
                    "scenario": scenario,
                    "dimension": dimension.removeprefix(CAPABILITY_PREFIX),
                    "fractional_wins": weight_sum,
                    "winner_mean": winner_mean,
                    "all_cell_mean": overall_mean,
                    "standardized_difference": (
                        (winner_mean - overall_mean) / overall_std
                        if overall_std > 0.0 else 0.0
                    ),
                })
    return pd.DataFrame(rows)


def winner_geography(data: pd.DataFrame) -> pd.DataFrame:
    """Measure whether neighboring arable cells select the same winner set."""
    required = {"x_index", "y_index", "grid_width"}
    if not required <= set(data):
        return pd.DataFrame()
    width = int(data["grid_width"].iloc[0])
    coordinates = list(zip(data["x_index"].astype(int), data["y_index"].astype(int)))
    rows: list[dict[str, object]] = []
    winner_columns = sorted(
        name for name in data
        if name.startswith(BEST_SCENARIO_PREFIX)
        and "_density__" not in name
        and "_tie_count__" not in name
        and "_lead_fraction__" not in name
    )
    for column in winner_columns:
        technology, species = _parts(column, BEST_SCENARIO_PREFIX, 2)
        suffix = column.removeprefix(BEST_SCENARIO_PREFIX)
        eligible = data[f"best_scenario_density__{suffix}"].astype(float) > 0.0
        if not eligible.any():
            continue
        values = data.loc[eligible, column].fillna("").astype(str)
        eligible_coordinates = [
            coordinate for coordinate, keep in zip(coordinates, eligible) if keep
        ]
        by_cell = dict(zip(eligible_coordinates, values))
        matches = 0
        pair_count = 0
        for (x, y), value in by_cell.items():
            for neighbor in (((x + 1) % width, y), (x, y + 1)):
                if neighbor in by_cell:
                    pair_count += 1
                    matches += value == by_cell[neighbor]
        frequencies = values.value_counts(normalize=True)
        random_expectation = float(np.sum(frequencies.to_numpy(dtype=float) ** 2))
        observed = matches / pair_count if pair_count else np.nan
        rows.append({
            "technology": technology,
            "species": species,
            "neighbor_pair_count": pair_count,
            "same_winner_neighbor_share": observed,
            "frequency_only_expected_share": random_expectation,
            "spatial_coherence_lift": observed - random_expectation,
        })
    return pd.DataFrame(rows)


def yield_limiting_factor_summary(data: pd.DataFrame) -> pd.DataFrame:
    """Frequency and mean yield associated with each crop limitation."""
    rows: list[dict[str, object]] = []
    prefix = "yield_limiting_factor__"
    for factor_column in sorted(name for name in data if name.startswith(prefix)):
        category = factor_column.removeprefix(prefix)
        yield_column = f"potential_yield_kg_per_ha_year__{category}"
        grouped = data.groupby(factor_column, observed=True)[yield_column]
        for factor, values in grouped:
            rows.append({
                "category": category,
                "limiting_factor": factor,
                "cell_count": len(values),
                "cell_share": len(values) / len(data),
                "mean_potential_yield_kg_per_ha_year": float(values.mean()),
                "median_potential_yield_kg_per_ha_year": float(values.median()),
            })
    return pd.DataFrame(rows)


def winner_diversity(
    data: pd.DataFrame,
    scenario_winners: pd.DataFrame,
    combination_winners: pd.DataFrame,
) -> pd.DataFrame:
    """Quantify whether winners are diverse or dominated by one choice."""
    rows: list[dict[str, object]] = []
    groups = [
        ("scenario", scenario_winners, ["technology", "species"]),
        ("species_scenario", combination_winners, ["technology"]),
    ]
    for comparison, table, keys in groups:
        group_key: str | list[str] = keys[0] if len(keys) == 1 else keys
        for identifiers, group in table.groupby(group_key, sort=True):
            identifier_values = identifiers if isinstance(identifiers, tuple) else (identifiers,)
            identity = dict(zip(keys, identifier_values))
            probabilities = group["fractional_win_share"].to_numpy(dtype=float)
            positive = probabilities[probabilities > 0]
            entropy = float(-np.sum(positive * np.log(positive)))
            possible = len(positive)
            normalized_entropy = entropy / np.log(possible) if possible > 1 else 0.0
            if comparison == "scenario":
                density_column = (
                    f"best_scenario_density__{identity['technology']}__{identity['species']}"
                )
                lead_column = (
                    f"best_scenario_lead_fraction__{identity['technology']}__{identity['species']}"
                )
            else:
                density_column = f"best_species_scenario_density__{identity['technology']}"
                lead_column = f"best_species_scenario_lead_fraction__{identity['technology']}"
            rows.append({
                "comparison": comparison,
                "technology": identity["technology"],
                "species": identity.get("species", "all"),
                "positive_best_cell_share": float((data[density_column] > 0).mean()),
                "top_fractional_win_share": float(probabilities.max()),
                "winner_hhi": float(np.sum(probabilities ** 2)),
                "winner_entropy_normalized": normalized_entropy,
                "effective_winner_count": float(np.exp(entropy)),
                "median_lead_fraction": float(data[lead_column].median()),
            })
    return pd.DataFrame(rows)


def _summary_markdown(
    data: pd.DataFrame,
    scenario_winners: pd.DataFrame,
    combination_winners: pd.DataFrame,
    capabilities: pd.DataFrame,
    tradeoffs: pd.DataFrame,
    geography: pd.DataFrame,
    pairwise: pd.DataFrame,
) -> str:
    lines = [
        "# Outcome diversity summary",
        "",
        f"Arable cells: {len(data):,}",
        "",
    ]
    if not capabilities.empty:
        lines.extend(("## Land capability", ""))
        for row in capabilities.sort_values("mean_cell_fraction", ascending=False).itertuples():
            lines.append(
                f"- {row.land_capability}: mean cell share {row.mean_cell_fraction:.1%}; "
                f"dominant in {row.dominant_cell_share:.1%} of analyzed cells."
            )
        lines.append("")
    lines.extend(("## Best scenario by species", ""))
    for (technology, species), group in scenario_winners.groupby(
        ["technology", "species"], sort=True
    ):
        top = group.sort_values(["fractional_win_share", "winner"], ascending=[False, True]).iloc[0]
        lead_column = f"best_scenario_lead_fraction__{technology}__{species}"
        median_lead = float(data[lead_column].median())
        lines.append(
            f"- {technology} / {species}: {top['winner']} receives "
            f"{top['fractional_win_share']:.1%} of win credit; median lead {median_lead:.1%}."
        )
    lines.extend(("", "## Best species/scenario combination", ""))
    for technology, group in combination_winners.groupby("technology", sort=True):
        top = group.sort_values(
            ["fractional_win_share", "species", "scenario"], ascending=[False, True, True]
        ).iloc[0]
        lead_column = f"best_species_scenario_lead_fraction__{technology}"
        median_lead = float(data[lead_column].median())
        lines.append(
            f"- {technology}: {top['species']} / {top['scenario']} receives "
            f"{top['fractional_win_share']:.1%} of win credit; median lead {median_lead:.1%}."
        )
    decisive_pairs = pairwise[pairwise["decisive_cell_share"] > 0.0]
    if not decisive_pairs.empty:
        lines.extend(("", "## Response crossings", ""))
        for (technology, species), group in decisive_pairs.groupby(
            ["technology", "species"], sort=True
        ):
            crossing_count = int(group["response_crosses"].sum())
            lines.append(
                f"- {technology} / {species}: {crossing_count} of {len(group)} "
                "decisive scenario pairs win in both directions across the world."
            )
    if not geography.empty:
        lines.extend(("", "## Geographic coherence", ""))
        for row in geography.itertuples():
            lines.append(
                f"- {row.technology} / {row.species}: adjacent cells share a winner "
                f"{row.same_winner_neighbor_share:.1%} of the time versus "
                f"{row.frequency_only_expected_share:.1%} from overall frequencies "
                f"(lift {row.spatial_coherence_lift:+.1%})."
            )
    if not tradeoffs.empty:
        lines.extend(("", "## Coverage and labor", ""))
        for (technology, species), group in tradeoffs.groupby(
            ["technology", "species"], sort=True
        ):
            coverage = group.sort_values(
                ["nutritionally_viable_cell_share", "scenario"], ascending=[False, True]
            ).iloc[0]
            viable_labor = group[
                (group["nutritionally_viable_cell_share"] > 0.0)
                & group["median_labor_hours_per_supported_person"].notna()
            ]
            labor_note = ""
            if not viable_labor.empty:
                least_labor = viable_labor.sort_values(
                    ["median_labor_hours_per_supported_person", "scenario"]
                ).iloc[0]
                labor_note = (
                    f" Lowest median labor is {least_labor['scenario']} at "
                    f"{least_labor['median_labor_hours_per_supported_person']:.0f} hours/person/year."
                )
            lines.append(
                f"- {technology} / {species}: widest nutritional viability is "
                f"{coverage['scenario']} at {coverage['nutritionally_viable_cell_share']:.1%} of cells."
                f"{labor_note}"
            )
    lines.extend((
        "",
        "Winner statistics exclude cells whose best capacity is zero. Win credit is divided equally among exact ties; lead is measured against the best non-tied runner-up.",
        "Catfolk plant-only outcomes are expected to be nutritionally infeasible under the current catalog.",
        "Interpret winner concentration together with land access, response crossings, labor, and spatial coherence; no target winner share is assumed.",
        "",
    ))
    return "\n".join(lines)


def explore_outcomes(input_path: Path, output_dir: Path) -> dict[str, Path]:
    """Build compact pandas summaries from a wide arable-outcomes export."""
    data = pd.read_csv(input_path, low_memory=False)
    if data.empty:
        raise ValueError("outcome CSV contains no arable cells")
    density_columns = [name for name in data if name.startswith(DENSITY_PREFIX)]
    if not density_columns:
        raise ValueError("outcome CSV has no density outcome columns")

    outputs = {
        "outcome_summary": output_dir / "outcome_summary.csv",
        "scenario_winners": output_dir / "scenario_winner_frequency.csv",
        "combination_winners": output_dir / "species_scenario_winner_frequency.csv",
        "pairwise": output_dir / "scenario_pairwise_comparison.csv",
        "biomes": output_dir / "biome_outcomes.csv",
        "yield_limits": output_dir / "yield_limiting_factors.csv",
        "diversity": output_dir / "winner_diversity.csv",
        "land_capabilities": output_dir / "land_capability_summary.csv",
        "system_land": output_dir / "production_system_land_summary.csv",
        "tradeoffs": output_dir / "scenario_tradeoffs.csv",
        "winner_environments": output_dir / "winner_environment_profiles.csv",
        "winner_geography": output_dir / "winner_geography.csv",
        "summary": output_dir / "summary.md",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    summaries = outcome_summary(data)
    scenario_winners = winner_frequency(data, BEST_SCENARIO_PREFIX)
    combination_winners = winner_frequency(data, BEST_COMBINATION_PREFIX)
    pairwise = pairwise_scenario_comparison(data)
    biomes = biome_outcome_summary(data)
    yield_limits = yield_limiting_factor_summary(data)
    diversity = winner_diversity(data, scenario_winners, combination_winners)
    capabilities = land_capability_summary(data)
    system_land = production_system_land_summary(data)
    tradeoffs = scenario_tradeoff_summary(data)
    winner_environments = winner_environment_profiles(data)
    geography = winner_geography(data)
    for table, key in (
        (summaries, "outcome_summary"),
        (scenario_winners, "scenario_winners"),
        (combination_winners, "combination_winners"),
        (pairwise, "pairwise"),
        (biomes, "biomes"),
        (yield_limits, "yield_limits"),
        (diversity, "diversity"),
        (capabilities, "land_capabilities"),
        (system_land, "system_land"),
        (tradeoffs, "tradeoffs"),
        (winner_environments, "winner_environments"),
        (geography, "winner_geography"),
    ):
        table.to_csv(outputs[key], index=False)
    outputs["summary"].write_text(
        _summary_markdown(
            data,
            scenario_winners,
            combination_winners,
            capabilities,
            tradeoffs,
            geography,
            pairwise,
        ),
        encoding="utf-8",
    )
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize an arable-outcomes CSV with pandas.")
    parser.add_argument("input", type=Path, nargs="?", default=Path("output/arable_outcomes.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/outcome_analysis"))
    args = parser.parse_args()
    outputs = explore_outcomes(args.input, args.output_dir)
    print(f"Analyzed {args.input}")
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
