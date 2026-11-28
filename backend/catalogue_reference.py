"""Batch the shared rain-fed catalogue solver for the generated map."""

from dataclasses import asdict
import json
from pathlib import Path
from subprocess import run

import numpy as np

from .food_catalog import FOODS, REFERENCE_HUMAN
from .reference_food import CONSTRAINTS, MODEL_VERSION, ReferenceSupport
from .settlement import DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON
from .surface_classes import SURFACE_LAND


RUNTIME = Path(__file__).with_name("production_runtime.cjs").resolve()
BATCH_SIZE = 32768


def run_production_runtime(payload, timeout):
    try:
        result = run(["node", str(RUNTIME)], input=json.dumps(payload), capture_output=True,
                     encoding="utf-8", timeout=timeout, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("Node.js is required for the rain-fed catalogue solver. Install Node.js and ensure node is on PATH.") from error
    if result.returncode:
        raise ValueError(result.stderr.strip() or "The production scenario could not be evaluated.")
    return json.loads(result.stdout)


def catalogue_support(cell_ha, elevation, climate, hydrology, soil, vegetation, food,
                      resources, portfolio, technology, systems, fishing):
    source = Path(__file__).with_name("data") / "species_catalog.json"
    published = json.loads(source.read_text(encoding="utf-8"))
    records = [record for record in (*published["species"], *published.get("production_species", ()))
               if record.get("products") or any(operation.get("livestock") for operation in record.get("harvest_operations", ()))]
    snapshot = {
        "catalogue_records": records,
        "dairy_mode": published["production_mode_registry"]["modes"]["upland_dairying"],
    }
    scenario = {**snapshot, "scenario": portfolio.id, "technology": technology.id,
                "constraints": CONSTRAINTS, "version": MODEL_VERSION}
    catalog = {
        "foods": {key: asdict(value) for key, value in FOODS.items()},
        "production_systems": {key: asdict(value) for key, value in systems.items()},
        "reference_human": asdict(REFERENCE_HUMAN),
        "reference_labor_hours_per_person": DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON,
        "reference_portfolios": {portfolio.id: asdict(portfolio)},
        "technologies": {technology.id: asdict(technology)},
        "fishing": asdict(fishing),
    }
    surface = hydrology.surface_class_code
    land = surface == SURFACE_LAND
    fields = {
        "surface_class_code": (surface, 0),
        "shore_dry_land_fraction": (food.dry_land_fraction, 4),
        "elevation_m": (elevation.elevation_m, 1),
        "slope_m_per_km": (elevation.slope_m_per_km, 2),
        "annual_temperature_c": (climate.annual_temperature_c, 2),
        "seasonal_temperature_amplitude_c": (climate.seasonal_temperature_amplitude_c, 2),
        "annual_precipitation_mm": (climate.annual_precipitation_mm, 1),
        "seasonal_precipitation_mm": (np.moveaxis(climate.seasonal_precipitation_mm, 0, -1), 1),
        "geomorphic_floodplain_fraction": (hydrology.geomorphic_floodplain_fraction, 5),
        "river_segment_id": (hydrology.river_segment_id, 0),
        "estuary_id": (hydrology.estuary_id, 0),
        "clay_fraction": (soil.clay_fraction, 4),
        "mineral_nutrient_supply": (soil.mineral_nutrient_supply, 4),
        "soil_salinity": (soil.salinity, 4),
        "waterlogging_fraction": (soil.waterlogging_fraction, 4),
        "growing_season_fraction": (vegetation.growing_season_fraction, 4),
        "vegetation_moisture_availability": (vegetation.moisture_availability, 4),
        "tree_cover_fraction": (vegetation.tree_cover_fraction, 4),
        **{f"land_capability_{name}_fraction": (values, 4) for name, values in food.land_capability_fractions.items()},
        **{f"{kind}_fishing_entitlement_kg_per_year": (values, 3)
           for kind, values in resources.fishing_entitlement_kg_year.items()},
        **{f"{name}_food_potential_yield_kg_per_ha_year": (potential.realized_yield_kg_per_ha_year, 2)
           for name, potential in food.by_category.items()},
    }
    columns = {name: (values.reshape(surface.size, *values.shape[surface.ndim:]), decimals)
               for name, (values, decimals) in fields.items()}
    land_cells = np.flatnonzero(land)
    maps = np.zeros((6, surface.size))
    maps[1] = 1 << CONSTRAINTS.index("no_food")
    for start in range(0, land_cells.size, BATCH_SIZE):
        indices = land_cells[start:start + BATCH_SIZE]
        batch = {name: np.round(values[indices], decimals).tolist() for name, (values, decimals) in columns.items()}
        values = run_production_runtime({"areaHa": cell_ha, "catalog": catalog, "reference": scenario, "columns": batch}, 900)
        results = np.asarray(values, dtype=float)
        if results.shape != (len(indices), len(maps)) or not np.isfinite(results).all():
            raise ValueError("The catalogue solver returned invalid world support.")
        maps[:, indices] = results.T
    maps = maps.reshape((6, *surface.shape))
    return ReferenceSupport(maps[0], maps[5], maps[1].astype(np.uint8), maps[2], maps[3], maps[4],
                            catalogue_snapshot=snapshot)
