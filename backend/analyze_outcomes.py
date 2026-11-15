"""Export all canonical carrying-capacity outcomes for every arable world cell."""

from __future__ import annotations

from .world import LandscapeFoundationConfig

import argparse
import csv
from math import isclose
from pathlib import Path
from time import perf_counter
from typing import Iterable, Sequence

import numpy as np

from .agriculture import cell_food_environment
from .production import (
    compatible_area_fraction,
    land_capabilities,
    scenario_allocations,
    system_compatible_area_fraction,
)
from .surface_classes import SURFACE_LAND
from .carrying_capacity import CarryingCapacityResult, estimate_carrying_capacity
from .food_catalog import FOODS, PRODUCTION_SYSTEMS, SCENARIOS, SPECIES, TECHNOLOGIES
from .generation import generate_world
from .world import ClimateConfig, TectonicsConfig, World, WorldConfig


def _short_id(value: str) -> str:
    return value.rsplit(".", 1)[-1]


def _outcome_key(technology_id: str, species_id: str, scenario_id: str) -> str:
    return "__".join(map(_short_id, (technology_id, species_id, scenario_id)))


def _compatible_area_fraction(world: World, system_id: str, x: int, y: int) -> float:
    """Return the whole-cell fraction usable by one production system."""
    system = next(
        system for system in world.config.agriculture.production_systems
        if system.id == system_id
    )
    capabilities = {
        name: float(values[y, x])
        for name, values in world.food_production_potential.land_capability_fractions.items()
    }
    land = float(world.hydrology.surface_class_code[y, x] == SURFACE_LAND)
    return float(system_compatible_area_fraction(system, capabilities, land))


def _winner(values: Sequence[tuple[str, float]]) -> tuple[str, float, int, float]:
    """Return winner IDs, best value, tie count, and fractional lead over runner-up."""
    ordered = sorted(values, key=lambda item: (-item[1], item[0]))
    best_value = ordered[0][1]
    tied = [
        item_id
        for item_id, value in ordered
        if isclose(value, best_value, rel_tol=1e-9, abs_tol=1e-12)
    ]
    runner_up = next(
        (value for _, value in ordered if not isclose(value, best_value, rel_tol=1e-9, abs_tol=1e-12)),
        best_value,
    )
    lead = (best_value - runner_up) / best_value if best_value > 0 else 0.0
    return ";".join(tied), best_value, len(tied), lead


def _arable_mask(world: World) -> np.ndarray:
    """Land where at least one system has both positive yield and compatible area."""
    land = world.hydrology.surface_class_code == SURFACE_LAND
    any_yield = np.zeros(land.shape, dtype=bool)
    capabilities = world.food_production_potential.land_capability_fractions
    systems = {system.id: system for system in world.config.agriculture.production_systems}
    for system_id, potential in world.food_production_potential.by_category.items():
        compatible = system_compatible_area_fraction(systems[system_id], capabilities, land.astype(float))
        any_yield |= (potential.realized_yield_kg_per_ha_year > 0.0) & (compatible > 0.0)
    return land & any_yield


def _fieldnames(
    world: World,
    species_ids: Sequence[str],
    scenario_ids: Sequence[str],
    technology_ids: Sequence[str],
) -> list[str]:
    fields = [
        "seed", "grid_width", "grid_height", "x_index", "y_index",
        "world_x_km", "world_y_km",
        "cell_area_km2", "elevation_m", "biome", "annual_temperature_c",
        "growing_season_fraction", "moisture_availability",
        "mineral_nutrient_supply", "slope_m_per_km",
        "waterlogging_fraction", "salinity",
    ]
    fields.extend(f"land_capability_fraction__{name}" for name in world.food_production_potential.land_capability_fractions)
    for category in world.food_production_potential.by_category:
        fields.extend((
            f"potential_yield_kg_per_ha_year__{category}",
            f"yield_limiting_factor__{category}",
            f"compatible_area_fraction__{category}",
            f"productive_area_fraction__{category}",
            f"area_adjusted_yield_kg_per_cell_ha_year__{category}",
        ))
    for scenario_id in scenario_ids:
        scenario = _short_id(scenario_id)
        fields.extend((
            f"allocated_area_fraction__{scenario}",
            f"productive_allocated_area_fraction__{scenario}",
        ))
    for technology_id in technology_ids:
        for species_id in species_ids:
            for scenario_id in scenario_ids:
                key = _outcome_key(technology_id, species_id, scenario_id)
                fields.extend((
                    f"population_people__{key}",
                    f"density_people_per_land_km2__{key}",
                    f"limiting_nutrients__{key}",
                    f"warnings__{key}",
                    f"labor_hours_per_supported_person__{key}",
                ))
            winner_key = "__".join(map(_short_id, (technology_id, species_id)))
            fields.extend((
                f"best_scenario__{winner_key}",
                f"best_scenario_density__{winner_key}",
                f"best_scenario_tie_count__{winner_key}",
                f"best_scenario_lead_fraction__{winner_key}",
            ))
        technology_key = _short_id(technology_id)
        fields.extend((
            f"best_species_scenario__{technology_key}",
            f"best_species_scenario_density__{technology_key}",
            f"best_species_scenario_tie_count__{technology_key}",
            f"best_species_scenario_lead_fraction__{technology_key}",
        ))
    return fields


def _cell_row(
    world: World,
    x: int,
    y: int,
    species_ids: Sequence[str],
    scenario_ids: Sequence[str],
    technology_ids: Sequence[str],
) -> dict[str, object]:
    x_km, y_km = world.topology.cell_center(x, y)
    environment = cell_food_environment(world, x_km, y_km)
    row: dict[str, object] = {
        "seed": world.config.seed,
        "grid_width": world.config.grid_width,
        "grid_height": world.config.grid_height,
        "x_index": x,
        "y_index": y,
        "world_x_km": round(x_km, 3),
        "world_y_km": round(y_km, 3),
        "cell_area_km2": environment.cell_area_km2,
        "elevation_m": round(float(world.elevation_m[y, x]), 3),
        "biome": world.vegetation.biome_names[int(world.vegetation.biome_code[y, x])],
        "annual_temperature_c": environment.annual_temperature_c,
        "growing_season_fraction": environment.growing_season_fraction,
        "moisture_availability": environment.moisture_availability,
        "mineral_nutrient_supply": environment.mineral_nutrient_supply,
        "slope_m_per_km": environment.slope_m_per_km,
        "waterlogging_fraction": environment.waterlogging_fraction,
        "salinity": environment.salinity,
    }
    row.update({
        f"land_capability_fraction__{name}": value
        for name, value in environment.land_capability_fractions.items()
    })
    for category, potential in world.food_production_potential.by_category.items():
        realized_yield = float(potential.realized_yield_kg_per_ha_year[y, x])
        compatible_fraction = _compatible_area_fraction(world, category, x, y)
        row[f"potential_yield_kg_per_ha_year__{category}"] = realized_yield
        row[f"yield_limiting_factor__{category}"] = (
            world.food_production_potential.limiting_factor_names[
                int(potential.limiting_factor_code[y, x])
            ]
        )
        row[f"compatible_area_fraction__{category}"] = compatible_fraction
        row[f"productive_area_fraction__{category}"] = (
            compatible_fraction if realized_yield > 0.0 else 0.0
        )
        row[f"area_adjusted_yield_kg_per_cell_ha_year__{category}"] = (
            realized_yield * compatible_fraction
        )

    capabilities = land_capabilities(environment)
    for scenario_id in scenario_ids:
        scenario = SCENARIOS[scenario_id]
        allocated = 0.0
        productive = 0.0
        for allocation in scenario_allocations(scenario, PRODUCTION_SYSTEMS, capabilities):
            allocated_share = allocation.fraction * compatible_area_fraction(
                PRODUCTION_SYSTEMS[allocation.system_id], allocation.land_class,
                capabilities, environment.usable_land_fraction,
            )
            allocated += allocated_share
            if float(row[f"potential_yield_kg_per_ha_year__{allocation.system_id}"]) > 0.0:
                productive += allocated_share
        scenario = _short_id(scenario_id)
        row[f"allocated_area_fraction__{scenario}"] = allocated
        row[f"productive_allocated_area_fraction__{scenario}"] = productive

    production_systems = {
        system.id: system for system in world.config.agriculture.production_systems
    }
    outcomes: dict[tuple[str, str, str], CarryingCapacityResult] = {}
    for technology_id in technology_ids:
        for species_id in species_ids:
            for scenario_id in scenario_ids:
                result = estimate_carrying_capacity(
                    environment,
                    SPECIES[species_id],
                    SCENARIOS[scenario_id],
                    TECHNOLOGIES[technology_id],
                    FOODS,
                    production_systems,
                )
                outcomes[technology_id, species_id, scenario_id] = result
                key = _outcome_key(technology_id, species_id, scenario_id)
                row[f"population_people__{key}"] = result.food_supported_population_people
                row[f"density_people_per_land_km2__{key}"] = (
                    result.food_supported_density_people_per_land_km2
                )
                row[f"limiting_nutrients__{key}"] = ";".join(result.limiting_nutrients)
                row[f"warnings__{key}"] = ";".join(warning.code for warning in result.warnings)
                row[f"labor_hours_per_supported_person__{key}"] = (
                    result.labor_hours_per_supported_person
                    if result.labor_hours_per_supported_person is not None
                    else ""
                )

            scenario_values = [
                (
                    _short_id(scenario_id),
                    outcomes[technology_id, species_id, scenario_id].food_supported_density_people_per_land_km2,
                )
                for scenario_id in scenario_ids
            ]
            winners, best, ties, lead = _winner(scenario_values)
            winner_key = "__".join(map(_short_id, (technology_id, species_id)))
            row[f"best_scenario__{winner_key}"] = winners
            row[f"best_scenario_density__{winner_key}"] = best
            row[f"best_scenario_tie_count__{winner_key}"] = ties
            row[f"best_scenario_lead_fraction__{winner_key}"] = lead

        combination_values = [
            (
                f"{_short_id(species_id)}:{_short_id(scenario_id)}",
                outcomes[technology_id, species_id, scenario_id].food_supported_density_people_per_land_km2,
            )
            for species_id in species_ids
            for scenario_id in scenario_ids
        ]
        winners, best, ties, lead = _winner(combination_values)
        technology_key = _short_id(technology_id)
        row[f"best_species_scenario__{technology_key}"] = winners
        row[f"best_species_scenario_density__{technology_key}"] = best
        row[f"best_species_scenario_tie_count__{technology_key}"] = ties
        row[f"best_species_scenario_lead_fraction__{technology_key}"] = lead
    return row


def export_outcomes_csv(
    world: World,
    path: Path,
    *,
    species_ids: Sequence[str] = tuple(SPECIES),
    scenario_ids: Sequence[str] = tuple(SCENARIOS),
    technology_ids: Sequence[str] = tuple(TECHNOLOGIES),
    progress_every: int = 1000,
) -> int:
    """Stream one wide row per arable cell and return the row count."""
    for requested, catalog, label in (
        (species_ids, SPECIES, "species"),
        (scenario_ids, SCENARIOS, "scenario"),
        (technology_ids, TECHNOLOGIES, "technology"),
    ):
        unknown = set(requested) - set(catalog)
        if unknown:
            raise ValueError(f"unknown {label} ids: {sorted(unknown)}")
        if not requested:
            raise ValueError(f"at least one {label} is required")

    arable_yx = np.argwhere(_arable_mask(world))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    fieldnames = _fieldnames(world, species_ids, scenario_ids, technology_ids)
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row_number, (y, x) in enumerate(arable_yx, 1):
            writer.writerow(
                _cell_row(
                    world, int(x), int(y), species_ids, scenario_ids, technology_ids
                )
            )
            if progress_every and row_number % progress_every == 0:
                print(f"Wrote {row_number:,} / {len(arable_yx):,} arable cells")
    temporary.replace(path)
    return len(arable_yx)


def _selected_ids(values: Iterable[str] | None, catalog: object) -> tuple[str, ...]:
    return tuple(values) if values else tuple(catalog)  # type: ignore[arg-type]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export every canonical carrying-capacity outcome for all arable cells."
    )
    parser.add_argument("--output", type=Path, default=Path("output/arable_outcomes.csv"))
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--width-km", type=float, default=8000)
    parser.add_argument("--height-km", type=float, default=5000)
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--plates", type=int, default=22)
    parser.add_argument("--moisture-iterations", type=int, default=80)
    parser.add_argument("--species", action="append", choices=tuple(SPECIES))
    parser.add_argument("--scenario", action="append", choices=tuple(SCENARIOS))
    parser.add_argument("--technology", action="append", choices=tuple(TECHNOLOGIES))
    parser.add_argument("--progress-every", type=int, default=1000)
    args = parser.parse_args()

    config = WorldConfig(
        seed=args.seed,
        width_km=args.width_km,
        height_km=args.height_km,
        grid_width=args.grid_width,
        grid_height=args.grid_height,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=args.plates)),
        climate=ClimateConfig(moisture_transport_iterations=args.moisture_iterations),
    )
    started = perf_counter()
    print("Generating deterministic world layers...")
    world = generate_world(config=config)
    species_ids = _selected_ids(args.species, SPECIES)
    scenario_ids = _selected_ids(args.scenario, SCENARIOS)
    technology_ids = _selected_ids(args.technology, TECHNOLOGIES)
    combinations = len(species_ids) * len(scenario_ids) * len(technology_ids)
    print(f"Evaluating {combinations} outcomes per arable cell...")
    row_count = export_outcomes_csv(
        world,
        args.output,
        species_ids=species_ids,
        scenario_ids=scenario_ids,
        technology_ids=technology_ids,
        progress_every=args.progress_every,
    )
    print(
        f"Wrote {row_count:,} arable cells to {args.output} "
        f"in {perf_counter() - started:.1f} seconds."
    )


if __name__ == "__main__":
    main()
