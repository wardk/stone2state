"""Export fixed-composition settlement-ledger outcomes as tidy CSV rows."""

from __future__ import annotations

from .world import LandscapeFoundationConfig

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Iterable, Mapping, Sequence

import numpy as np

from .agriculture import cell_food_environment
from .surface_classes import SURFACE_LAND
from .fishing import build_world_fishing_access, fishing_flows_for_cell
from .food_catalog import FOODS, SCENARIOS, SPECIES, TECHNOLOGIES
from .generation import generate_world
from .resource_ledger import build_resource_ledger
from .settlement import SettlementResult, evaluate_settlement
from .world import ClimateConfig, TectonicsConfig, World, WorldConfig


@dataclass(frozen=True)
class NamedMix:
    id: str
    shares: Mapping[str, float]


DEFAULT_MIXES = (
    NamedMix("harefolk_100", {"species.harefolk": 1.0}),
    NamedMix("harefolk_80_goatfolk_20", {"species.harefolk": 0.8, "species.goatfolk": 0.2}),
    NamedMix("harefolk_50_goatfolk_50", {"species.harefolk": 0.5, "species.goatfolk": 0.5}),
    NamedMix("harefolk_95_catfolk_5", {"species.harefolk": 0.95, "species.catfolk": 0.05}),
    NamedMix("harefolk_90_catfolk_10", {"species.harefolk": 0.9, "species.catfolk": 0.1}),
    NamedMix("harefolk_80_catfolk_20", {"species.harefolk": 0.8, "species.catfolk": 0.2}),
    NamedMix(
        "harefolk_76_goatfolk_19_catfolk_5",
        {"species.harefolk": 0.76, "species.goatfolk": 0.19, "species.catfolk": 0.05},
    ),
    NamedMix(
        "harefolk_72_goatfolk_18_catfolk_10",
        {"species.harefolk": 0.72, "species.goatfolk": 0.18, "species.catfolk": 0.10},
    ),
    NamedMix(
        "harefolk_64_goatfolk_16_catfolk_20",
        {"species.harefolk": 0.64, "species.goatfolk": 0.16, "species.catfolk": 0.20},
    ),
    NamedMix("catfolk_100", {"species.catfolk": 1.0}),
)

DEFAULT_SCENARIOS = ("scenario.mixed_fields_browse_and_meat",)
DEFAULT_TECHNOLOGIES = ("technology.baseline", "technology.improved_preindustrial")


def parse_mix(value: str) -> NamedMix:
    """Parse LABEL=species.id:share,species.id:share."""
    try:
        mix_id, encoded = value.split("=", 1)
        shares = {
            species_id.strip(): float(share)
            for item in encoded.split(",")
            for species_id, share in (item.rsplit(":", 1),)
        }
    except (ValueError, TypeError) as error:
        raise argparse.ArgumentTypeError(
            "mix must be LABEL=species.id:share,species.id:share"
        ) from error
    if not mix_id.strip() or not shares:
        raise argparse.ArgumentTypeError("mix label and shares cannot be empty")
    unknown = set(shares) - set(SPECIES)
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown species ids: {sorted(unknown)}")
    if any(share < 0 for share in shares.values()) or abs(sum(shares.values()) - 1.0) > 1e-9:
        raise argparse.ArgumentTypeError("mix shares must be nonnegative and sum to 1")
    return NamedMix(mix_id.strip(), shares)


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _fieldnames() -> list[str]:
    fields = [
        "seed", "x_index", "y_index", "world_x_km", "world_y_km", "cell_area_km2",
        "elevation_m", "biome", "scenario_id", "technology_id", "mix_id",
        "population_mix", "supported_population_people", "supported_population_whole_people",
        "density_people_per_land_km2", "supported_population_by_species",
        "binding_nutrients", "binding_foods", "binding_resources", "warnings",
        "food_allocation_kg_by_species", "species_usable_nutrients",
        "total_labor_hours", "labor_hours_per_supported_person",
        "potential_production_labor_hours", "labor_capacity_hours",
        "labor_capacity_utilization",
    ]
    fields.extend(f"food_supply_kg__{food_id.rsplit('.', 1)[-1]}" for food_id in FOODS)
    fields.extend(f"unused_food_kg__{food_id.rsplit('.', 1)[-1]}" for food_id in FOODS)
    fields.extend(
        f"unused_land_km2__{land_class}"
        for land_class in ("cultivable_fields", "wet_ground", "marginal_upland", "orchard_ground", "unusable")
    )
    fields.extend((
        "gross_fish_kg", "edible_fish_kg", "gross_terrestrial_meat_kg",
        "edible_terrestrial_meat_kg", "conversion_loss_kg", "inedible_loss_kg",
        "processing_loss_kg", "storage_loss_kg", "unused_aquatic_production_kg",
    ))
    return fields


def _result_row(
    world: World,
    x: int,
    y: int,
    scenario_id: str,
    technology_id: str,
    mix: NamedMix,
    ledger: object,
    result: SettlementResult,
) -> dict[str, object]:
    x_km, y_km = world.topology.cell_center(x, y)
    cell_area = world.topology.cell_width_km * world.topology.cell_height_km
    row: dict[str, object] = {
        "seed": world.config.seed,
        "x_index": x,
        "y_index": y,
        "world_x_km": round(x_km, 3),
        "world_y_km": round(y_km, 3),
        "cell_area_km2": cell_area,
        "elevation_m": round(float(world.elevation_m[y, x]), 3),
        "biome": world.vegetation.biome_names[int(world.vegetation.biome_code[y, x])],
        "scenario_id": scenario_id,
        "technology_id": technology_id,
        "mix_id": mix.id,
        "population_mix": _json(mix.shares),
        "supported_population_people": result.supported_population_people,
        "supported_population_whole_people": result.supported_population_whole_people,
        "density_people_per_land_km2": result.supported_population_people / cell_area,
        "supported_population_by_species": _json(result.supported_population_by_species),
        "binding_nutrients": ";".join(result.binding_nutrients),
        "binding_foods": ";".join(result.binding_foods),
        "binding_resources": ";".join(result.binding_resources),
        "warnings": ";".join(warning.code for warning in result.warnings),
        "food_allocation_kg_by_species": _json(result.food_allocation_kg_by_species),
        "species_usable_nutrients": _json(result.species_usable_nutrients),
        "total_labor_hours": result.total_labor_hours,
        "labor_hours_per_supported_person": result.labor_hours_per_supported_person,
        "potential_production_labor_hours": result.potential_production_labor_hours,
        "labor_capacity_hours": result.labor_capacity_hours,
        "labor_capacity_utilization": result.labor_capacity_utilization,
    }
    supply = ledger.food_supply_kg
    for food_id in FOODS:
        short = food_id.rsplit(".", 1)[-1]
        row[f"food_supply_kg__{short}"] = supply.get(food_id, 0.0)
        row[f"unused_food_kg__{short}"] = result.unused_food_kg.get(food_id, 0.0)
    for land_class in ("cultivable_fields", "wet_ground", "marginal_upland", "orchard_ground", "unusable"):
        row[f"unused_land_km2__{land_class}"] = result.unused_land_km2.get(land_class, 0.0)
    fish_flows = [flow for flow in ledger.flows if flow.output_resource_id == "food.fish"]
    meat_flows = [flow for flow in ledger.flows if flow.output_resource_id == "food.terrestrial_meat"]
    row.update({
        "gross_fish_kg": sum(flow.gross_output_kg for flow in fish_flows),
        "edible_fish_kg": sum(flow.edible_output_kg for flow in fish_flows),
        "gross_terrestrial_meat_kg": sum(flow.gross_output_kg for flow in meat_flows),
        "edible_terrestrial_meat_kg": sum(flow.edible_output_kg for flow in meat_flows),
        "conversion_loss_kg": result.losses_kg["conversion"],
        "inedible_loss_kg": result.losses_kg["inedible"],
        "processing_loss_kg": result.losses_kg["processing"],
        "storage_loss_kg": result.losses_kg["storage"],
        "unused_aquatic_production_kg": sum(result.unused_aquatic_production_kg.values()),
    })
    return row


def export_settlement_csv(
    world: World,
    path: Path,
    *,
    mixes: Sequence[NamedMix] = DEFAULT_MIXES,
    scenario_ids: Sequence[str] = DEFAULT_SCENARIOS,
    technology_ids: Sequence[str] = DEFAULT_TECHNOLOGIES,
    include_fishing: bool = True,
    include_zero_capacity: bool = True,
    progress_every: int = 1000,
) -> int:
    """Write one tidy row per land cell, scenario, technology, and fixed mix."""
    if not mixes:
        raise ValueError("at least one population mix is required")
    for requested, catalog, label in (
        (scenario_ids, SCENARIOS, "scenario"),
        (technology_ids, TECHNOLOGIES, "technology"),
    ):
        unknown = set(requested) - set(catalog)
        if unknown:
            raise ValueError(f"unknown {label} ids: {sorted(unknown)}")
    systems = {system.id: system for system in world.config.agriculture.production_systems}
    fishing_access = build_world_fishing_access(world, world.config.fishing) if include_fishing else None
    settlement_mask = world.hydrology.surface_class_code == SURFACE_LAND
    cells = np.argwhere(settlement_mask)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    written = 0
    evaluated_cells = 0
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_fieldnames())
        writer.writeheader()
        for y_value, x_value in cells:
            x, y = int(x_value), int(y_value)
            x_km, y_km = world.topology.cell_center(x, y)
            environment = cell_food_environment(world, x_km, y_km)
            for technology_id in technology_ids:
                technology = TECHNOLOGIES[technology_id]
                fishing_flows, unused_aquatic = (), {}
                if fishing_access is not None:
                    fishing_flows, unused_aquatic = fishing_flows_for_cell(
                        world, x, y, technology, access=fishing_access,
                        config=world.config.fishing,
                    )
                for scenario_id in scenario_ids:
                    ledger = build_resource_ledger(
                        environment,
                        SCENARIOS[scenario_id],
                        technology,
                        systems,
                        additional_flows=fishing_flows,
                        unused_aquatic_production_kg=unused_aquatic,
                    )
                    for mix in mixes:
                        result = evaluate_settlement(ledger, mix.shares, SPECIES, FOODS)
                        if include_zero_capacity or result.supported_population_people > 0:
                            writer.writerow(_result_row(
                                world, x, y, scenario_id, technology_id, mix, ledger, result
                            ))
                            written += 1
            evaluated_cells += 1
            if progress_every and evaluated_cells % progress_every == 0:
                print(f"Evaluated {evaluated_cells:,} / {len(cells):,} settlement cells")
    temporary.replace(path)
    return written


def _selected_ids(values: Iterable[str] | None, catalog: object, defaults: Sequence[str]) -> tuple[str, ...]:
    return tuple(values) if values else tuple(defaults)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export fixed-composition settlement ledger outcomes as tidy CSV."
    )
    parser.add_argument("--output", type=Path, default=Path("output/settlement_outcomes.csv"))
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--width-km", type=float, default=8000)
    parser.add_argument("--height-km", type=float, default=5000)
    parser.add_argument("--grid-width", type=int, default=320)
    parser.add_argument("--grid-height", type=int, default=200)
    parser.add_argument("--plates", type=int, default=22)
    parser.add_argument("--moisture-iterations", type=int, default=80)
    parser.add_argument("--scenario", action="append", choices=tuple(SCENARIOS))
    parser.add_argument("--technology", action="append", choices=tuple(TECHNOLOGIES))
    parser.add_argument("--mix", action="append", type=parse_mix)
    parser.add_argument("--no-fishing", action="store_true")
    parser.add_argument(
        "--positive-only",
        action="store_true",
        help="omit nutritionally infeasible and zero-capacity rows",
    )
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
    mixes = tuple(args.mix) if args.mix else DEFAULT_MIXES
    scenario_ids = _selected_ids(
        args.scenario, SCENARIOS, DEFAULT_SCENARIOS
    )
    technology_ids = _selected_ids(
        args.technology, TECHNOLOGIES, DEFAULT_TECHNOLOGIES
    )
    print(
        f"Evaluating {len(mixes)} mixes × {len(scenario_ids)} scenarios × "
        f"{len(technology_ids)} technologies per land cell..."
    )
    rows = export_settlement_csv(
        world,
        args.output,
        mixes=mixes,
        scenario_ids=scenario_ids,
        technology_ids=technology_ids,
        include_fishing=not args.no_fishing,
        include_zero_capacity=not args.positive_only,
        progress_every=args.progress_every,
    )
    print(f"Wrote {rows:,} rows to {args.output} in {perf_counter() - started:.1f} seconds.")


if __name__ == "__main__":
    main()
