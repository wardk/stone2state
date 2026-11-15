"""Compare revised overworld food area with the former all-land convention."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from backend.agriculture import derive_land_capability_fractions, seasonal_flood_exposure_fraction
from backend.food_catalog import REFERENCE_PORTFOLIOS, TECHNOLOGIES
from backend.generation import generate_world
from backend.surface_classes import SURFACE_LAND
from tools.audit_food_refinement import _config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("world.toml"))
    parser.add_argument("--output", type=Path, default=Path("output/shore_food_effect.json"))
    args = parser.parse_args()
    world = generate_world(config=_config(args.config))
    food = world.food_production_potential
    land = world.hydrology.surface_class_code == SURFACE_LAND
    cell_ha = world.topology.cell_width_km * world.topology.cell_height_km * 100.0
    former = derive_land_capability_fractions(
        usable_land_fraction=land.astype(float),
        slope_m_per_km=world.elevation.slope_m_per_km,
        waterlogging_fraction=world.soil.waterlogging_fraction,
        salinity=world.soil.salinity,
        soil_depth_m=world.soil.soil_depth_m,
        coarse_fragment_fraction=world.soil.coarse_fragment_fraction,
        erosion_risk=world.soil.erosion_risk,
        seasonal_flood_exposure_fraction=seasonal_flood_exposure_fraction(
            world.hydrology.floodplain_aquatic_area_equivalent_km2,
            world.topology.cell_width_km * world.topology.cell_height_km),
    )
    current = food.land_capability_fractions
    pc = world.config.population_geography
    portfolio = REFERENCE_PORTFOLIOS[pc.reference_portfolio_id]
    technology = TECHNOLOGIES[pc.food_technology_id]

    def terrestrial_support(caps):
        food_kg = np.zeros(land.shape, dtype=float)
        for system_id, share in portfolio.system_shares.items():
            capability = portfolio.system_land_capability[system_id]
            yield_kg_ha = (food.by_category[system_id].realized_yield_kg_per_ha_year
                           * technology.yield_multiplier_by_system[system_id])
            food_kg += yield_kg_ha * caps[capability] * share * cell_ha
        return float(np.sum(food_kg * portfolio.stored_edible_fraction
                            * pc.conservative_food_land_fraction
                            / portfolio.annual_food_equivalent_kg_per_person))

    def productive_ha(caps):
        return float(np.sum(1.0 - caps["unusable"]) * cell_ha)

    modes = {}
    for system in world.config.agriculture.production_systems:
        y = food.by_category[system.id].realized_yield_kg_per_ha_year
        def mass(caps):
            area = sum(caps[name] * weight for name, weight in system.land_capability_weights.items())
            return float(np.sum(y * area) * cell_ha)
        before, after = mass(former), mass(current)
        modes[system.id] = {"former_potential_kg_year": before,
                            "revised_potential_kg_year": after,
                            "change_fraction": after / before - 1 if before else 0.0}
    before_support, after_support = terrestrial_support(former), terrestrial_support(current)
    report = {
        "world_seed": world.config.seed,
        "grid": [world.config.grid_width, world.config.grid_height],
        "shore_rule_version": food.shore_fraction_rule_version,
        "shore_tiles": food.shore_tile_count,
        "land_parents": int(np.count_nonzero(land)),
        "lost_dry_area_km2": float(np.sum(land.astype(float) - food.dry_land_fraction)
                                    * world.topology.cell_width_km * world.topology.cell_height_km),
        "productive_area_ha": {"former": productive_ha(former),
                               "revised": productive_ha(current)},
        "conservative_terrestrial_food_support_people": {
            "former_proxy": before_support,
            "revised_proxy": after_support,
            "change_fraction": after_support / before_support - 1 if before_support else 0.0,
        },
        "mode_potential": modes,
        "settlement_snapshot": {
            "target_reference_people": world.settlement_snapshot.target_reference_people,
            "settled_reference_people": world.settlement_snapshot.settled_reference_people,
        },
        "generation_seconds": world.timings["total_generation_seconds"],
        "food_stage_seconds": world.timings["food_production_potential_generation_seconds"],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
