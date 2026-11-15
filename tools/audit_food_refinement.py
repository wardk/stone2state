"""Audit whether 25 km food potential can plausibly fit in 1 km tiles.

Run ``python -m tools.audit_food_refinement --config world.toml``. This
regenerates the authoritative overworld in memory; it does not overwrite the
viewer exports. Results are diagnostic, not a food-refinement allocator.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from backend.agriculture import (
    LAND_CAPABILITY_NAMES, LIMITING_FACTOR_NAMES,
    derive_land_capability_fractions, environmental_response_factors,
)
from backend.export import parse_world_args
from backend.generation import generate_world
from backend.tile_parent_contract import TILE_LAKE, TILE_OCEAN
from backend.tile_soil import _interpolate_parent
from backend.tile_views import TileSource
from backend.world import (
    LandscapeFoundationConfig, SettlementSnapshotConfig, TectonicsConfig,
    WorldConfig,
)


def _config(path: Path) -> WorldConfig:
    args = parse_world_args(["--config", str(path)])
    return WorldConfig(
        seed=args.seed, width_km=args.width_km, height_km=args.height_km,
        grid_width=args.grid_width, grid_height=args.grid_height,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(
            plate_count=args.plates, plate_warp_strength=args.plate_warp_strength)),
        settlement_snapshot=SettlementSnapshotConfig(
            snapshot_seed=args.snapshot_seed,
            population_fraction_of_support=args.fraction_of_support,
            urban_share=args.urban_share,
            rural_centre_share=args.rural_centre_share,
            centre_concentration=args.centre_concentration,
            minimum_mapped_population=args.minimum_mapped_population,
            persistence_strength=args.persistence_strength,
        ),
    )


def _select(world, source: TileSource, count: int) -> list[tuple[int, int, str]]:
    kinds = source.tiles.contract.tile_kind
    land = (kinds != TILE_OCEAN) & (kinds != TILE_LAKE)
    h, w = land.shape
    water_neighbor = np.zeros_like(land)
    water = ~land
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx or dy:
                shifted = np.roll(water, dx, axis=1)
                if dy > 0:
                    shifted = np.pad(shifted[:-dy], ((dy, 0), (0, 0)))
                elif dy < 0:
                    shifted = np.pad(shifted[-dy:], ((0, -dy), (0, 0)))
                water_neighbor |= shifted
    food = world.food_production_potential
    productive = 1 - food.land_capability_fractions["unusable"]
    grain = food.by_category["grain"].realized_yield_kg_per_ha_year
    fields = food.land_capability_fractions["cultivable_fields"]
    rng = np.random.default_rng(world.config.seed + 8091)
    choices: dict[tuple[int, int], str] = {}

    def add(mask, score, n, label):
        valid = np.flatnonzero(mask.ravel())
        if not len(valid):
            return
        for index in valid[np.argsort(score.ravel()[valid])[-n:][::-1]]:
            y, x = divmod(int(index), w)
            choices.setdefault((x, y), label)

    quota = max(1, count // 10)
    add(land & water_neighbor, productive, quota, "coast_or_lakeshore")
    add(land & water_neighbor, grain * fields, quota, "productive_shore")
    add(land, grain * fields, quota, "high_grain_potential")
    add(land, world.elevation.slope_m_per_km, quota, "steep")
    add(land, world.soil.salinity, quota, "saline")
    add(land, world.hydrology.floodplain_aquatic_area_equivalent_km2, quota, "floodplain")
    add(land, productive, quota, "high_productive_area")
    candidates = np.flatnonzero(land.ravel())
    for index in rng.permutation(candidates):
        y, x = divmod(int(index), w)
        choices.setdefault((x, y), "random")
        if len(choices) >= count:
            break
    return [(x, y, reason) for (x, y), reason in choices.items()]


def _best_mass(local_yield: np.ndarray, area_ha: float, dry: np.ndarray) -> float:
    """Optimistic mass if the mode gets the best available dry hectares."""
    values = np.sort(local_yield[dry].ravel())[::-1]
    full, part = divmod(max(area_ha, 0.0), 100.0)
    full = min(int(full), len(values))
    total = float(np.sum(values[:full]) * 100.0)
    if full < len(values):
        total += float(values[full] * part)
    return total


def _audit_tile(world, source, x: int, y: int, reason: str) -> dict:
    record = source.record(x, y)
    result = {"parent": [x, y], "selection_reason": reason, "status": record["status"]}
    if record["status"] != "generated":
        return result
    tile, soil, vegetation = record["tile"], record["soil"], record["vegetation"]
    dry = ~tile.is_water
    cell_area_ha = 100.0
    parent_area_ha = dry.size * cell_area_ha
    parent_caps = world.food_production_potential.land_capability_fractions
    productive_ha = parent_area_ha * sum(float(parent_caps[name][y, x]) for name in LAND_CAPABILITY_NAMES
                                      if name != "unusable")
    dry_ha = float(np.count_nonzero(dry) * cell_area_ha)
    result.update({"dry_ha": dry_ha, "parent_productive_ha": productive_ha,
                   "hard_land_shortfall_ha": max(0.0, productive_ha - dry_ha),
                   "land_area_pressure_fraction": (max(0.0, productive_ha - dry_ha) / productive_ha
                                                   if productive_ha > 0 else 0.0)})
    result["parent_environment"] = {
        "elevation_m": float(world.elevation.elevation_m[y, x]),
        "slope_m_per_km": float(world.elevation.slope_m_per_km[y, x]),
        "annual_temperature_c": float(world.climate.annual_temperature_c[y, x]),
        "annual_precipitation_mm": float(world.climate.annual_precipitation_mm[y, x]),
        "soil_depth_m": float(world.soil.soil_depth_m[y, x]),
        "mineral_nutrients": float(world.soil.mineral_nutrient_supply[y, x]),
        "waterlogging": float(world.soil.waterlogging_fraction[y, x]),
        "salinity": float(world.soil.salinity[y, x]),
        "erosion_risk": float(world.soil.erosion_risk[y, x]),
        "flood_area_time_km2": float(world.hydrology.floodplain_aquatic_area_equivalent_km2[y, x]),
        "lithology": world.bedrock.lithology_names[int(world.bedrock.lithology_code[y, x])],
    }

    ground = np.asarray(tile.surface_m)
    gy, gx = np.gradient(ground)
    slope = np.hypot(gx, gy)
    parent_erosion = float(world.soil.erosion_risk[y, x])
    salinity = soil.salinity
    # Erosion risk has no local field yet; hold its parent value constant.
    erosion = np.full_like(ground, parent_erosion)
    flood_total_ha = float(world.hydrology.floodplain_aquatic_area_equivalent_km2[y, x] * 100.0)
    from backend.tile_soil import PARENT_MATERIAL_NAMES
    flood_codes = [i for i, name in enumerate(PARENT_MATERIAL_NAMES) if name == "floodplain"]
    flood_candidate = dry & np.isin(soil.parent_material_code, flood_codes)
    flood = np.zeros_like(ground)
    if flood_candidate.any():
        flood[flood_candidate] = min(1.0, flood_total_ha / (100.0 * flood_candidate.sum()))
    result["flood_area_time_unplaced_ha"] = max(
        0.0, flood_total_ha - float(np.sum(flood) * cell_area_ha))
    local_caps = derive_land_capability_fractions(
        usable_land_fraction=dry.astype(float), slope_m_per_km=slope,
        waterlogging_fraction=soil.waterlogging_fraction, salinity=salinity,
        soil_depth_m=soil.depth_m, coarse_fragment_fraction=soil.coarse_fragment_fraction,
        erosion_risk=erosion, seasonal_flood_exposure_fraction=flood,
    )
    result["land_classes"] = {
        name: {"parent_ha": float(parent_caps[name][y, x] * parent_area_ha),
               "raw_local_ha": float(local_caps[name].sum() * cell_area_ha)}
        for name in LAND_CAPABILITY_NAMES
    }
    result["local_environment"] = {
        "mean_dry_slope_m_per_km": float(np.mean(slope[dry])) if dry.any() else None,
        "mean_dry_soil_depth_m": float(np.mean(soil.depth_m[dry])) if dry.any() else None,
        "mean_dry_growing_season": float(np.mean(vegetation.growing_season_fraction[dry])) if dry.any() else None,
        "mean_dry_moisture": float(np.mean(vegetation.moisture_availability[dry])) if dry.any() else None,
        "mean_dry_nutrients": float(np.mean(soil.mineral_nutrient_supply[dry])) if dry.any() else None,
        "mean_dry_waterlogging": float(np.mean(soil.waterlogging_fraction[dry])) if dry.any() else None,
    }
    parent_ground = _interpolate_parent(world.elevation.elevation_m, x, y, tile.size)
    local_temp = _interpolate_parent(world.climate.annual_temperature_c, x, y, tile.size)
    local_temp -= world.config.climate.lapse_rate_c_per_km * (ground - parent_ground) / 1000.0
    modes = {}
    for system in world.config.agriculture.production_systems:
        factors = environmental_response_factors(
            system, annual_temperature_c=local_temp,
            growing_season_fraction=vegetation.growing_season_fraction,
            moisture_availability=vegetation.moisture_availability,
            mineral_nutrient_supply=soil.mineral_nutrient_supply,
            slope_m_per_km=slope, waterlogging_fraction=soil.waterlogging_fraction,
            salinity=salinity,
        )
        local_yield = system.reference_yield_kg_per_ha_year * np.minimum.reduce(
            [factors[name] for name in LIMITING_FACTOR_NAMES])
        if dry.any():
            best = dry & (local_yield >= np.percentile(local_yield[dry], 90))
            limiting_codes = np.argmin(np.stack([factors[name] for name in LIMITING_FACTOR_NAMES]), axis=0)
            best_limiting = LIMITING_FACTOR_NAMES[int(np.bincount(limiting_codes[best],
                                                                  minlength=len(LIMITING_FACTOR_NAMES)).argmax())]
        else:
            best_limiting = None
        compatible_parent_ha = parent_area_ha * sum(
            float(parent_caps[name][y, x]) * weight
            for name, weight in system.land_capability_weights.items())
        target_kg = float(world.food_production_potential.by_category[system.id]
                          .realized_yield_kg_per_ha_year[y, x] * compatible_parent_ha)
        local_fraction = sum(local_caps[name] * weight
                             for name, weight in system.land_capability_weights.items())
        raw_kg = float(np.sum(local_yield * local_fraction) * cell_area_ha)
        ceiling_kg = _best_mass(local_yield, compatible_parent_ha, dry)
        modes[system.id] = {
            "parent_yield_kg_ha_year": float(world.food_production_potential.by_category[system.id]
                                             .realized_yield_kg_per_ha_year[y, x]),
            "parent_limiting_factor": world.food_production_potential.limiting_factor_names[
                int(world.food_production_potential.by_category[system.id].limiting_factor_code[y, x])],
            "local_yield_p50_kg_ha_year": float(np.median(local_yield[dry])) if dry.any() else 0.0,
            "local_yield_p90_kg_ha_year": float(np.percentile(local_yield[dry], 90)) if dry.any() else 0.0,
            "local_best_land_limiting_factor": best_limiting,
            "parent_target_kg_year": target_kg,
            "raw_local_kg_year": raw_kg,
            "optimistic_ceiling_kg_year": ceiling_kg,
            "raw_uplift_needed": (target_kg / raw_kg if raw_kg > 0 else None),
            "ceiling_shortfall_kg_year": max(0.0, target_kg - ceiling_kg),
            "ceiling_shortfall_fraction": (max(0.0, target_kg - ceiling_kg) / target_kg
                                           if target_kg > 0 else 0.0),
        }
    result["modes"] = modes
    result["largest_raw_uplift_needed"] = max(
        (value["raw_uplift_needed"] or 0.0 for value in modes.values()), default=0.0)
    result["any_ceiling_shortfall"] = any(v["ceiling_shortfall_kg_year"] > 1e-6 for v in modes.values())
    result["material_ceiling_shortfall"] = any(v["ceiling_shortfall_fraction"] > 0.05
                                                for v in modes.values())
    result["large_ceiling_shortfall"] = any(v["ceiling_shortfall_fraction"] > 0.20
                                             for v in modes.values())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("world.toml"))
    parser.add_argument("--sample", type=int, default=200)
    parser.add_argument("--output", type=Path, default=Path("output/food_refinement_audit.json"))
    args = parser.parse_args()
    if args.sample < 1:
        parser.error("--sample must be at least 1")
    world = generate_world(config=_config(args.config))
    # TileSource reads these compact parent fields for the existing 1 km soil
    # and vegetation rules. The World remains the source of exact food targets.
    world.vegetation_refinement = SimpleNamespace(
        annual_temperature_c=world.climate.annual_temperature_c,
        seasonal_temperature_amplitude_c=world.climate.seasonal_temperature_amplitude_c,
        annual_precipitation_mm=world.climate.annual_precipitation_mm,
        seasonal_precipitation_mm=world.climate.seasonal_precipitation_mm,
    )
    source = TileSource(world, cache_size=1)
    if not (source.has_soil and source.has_vegetation):
        raise RuntimeError("current world cannot supply the 1 km soil and vegetation rules")
    selected = _select(world, source, args.sample)
    rows = [_audit_tile(world, source, x, y, reason) for x, y, reason in selected]
    generated = [r for r in rows if r["status"] == "generated"]
    report = {
        "method": "diagnostic raw local placement and optimistic per-mode ceiling; no allocation performed",
        "world": {"seed": world.config.seed, "generator_version": world.config.generator_version,
                  "grid": [world.config.grid_width, world.config.grid_height],
                  "config": asdict(world.config)},
        "assumptions": [
            "Parent salinity and erosion risk held constant within each tile.",
            "Parent flood area-time placed in local floodplain-material cells where available.",
            "Optimistic mode ceilings ignore competition between land classes and modes.",
            "Raw local totals are not reconciled to parent targets.",
        ],
        "summary": {
            "sampled": len(rows), "generated": len(generated),
            "hard_land_shortfalls": sum(r["hard_land_shortfall_ha"] > 1e-6 for r in generated),
            "optimistic_yield_shortfalls": sum(r["any_ceiling_shortfall"] for r in generated),
            "material_yield_shortfalls_over_5_percent": sum(
                r["material_ceiling_shortfall"] for r in generated),
            "large_yield_shortfalls_over_20_percent": sum(
                r["large_ceiling_shortfall"] for r in generated),
            "land_area_pressure_over_20_percent": sum(
                r["land_area_pressure_fraction"] > 0.20 for r in generated),
            "flood_area_time_unplaced": sum(r["flood_area_time_unplaced_ha"] > 1e-6 for r in generated),
            "raw_uplift_p50": float(np.median([r["largest_raw_uplift_needed"] for r in generated])),
            "raw_uplift_p90": float(np.percentile([r["largest_raw_uplift_needed"] for r in generated], 90)),
        },
        "tiles": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
