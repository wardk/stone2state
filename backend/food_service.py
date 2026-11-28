"""Compact export and on-demand evaluation for the tile production ledger."""

import json
from math import isfinite
from .catalogue_reference import run_production_runtime
from .reference_food import reference_trace


FOOD_INPUTS_FILENAME = "food_inputs.json"
_CELL_FIELDS = frozenset("""
    surface_class_code shore_dry_land_fraction annual_temperature_c seasonal_temperature_amplitude_c
    annual_precipitation_mm seasonal_precipitation_mm elevation_m slope_m_per_km soil_depth_m
    vegetation_moisture_availability waterlogging_fraction mineral_nutrient_supply soil_salinity
    growing_season_fraction seasonal_discharge_m3_s seasonal_temperature_c geomorphic_floodplain_fraction
    seasonally_inundated_fraction inundation_duration_fraction clay_fraction estuary_id
    river_segment_id tree_cover_fraction major_channel secondary_river_reach_id downstream_x downstream_y
""".split())
_RICE_FIELDS = (
    "surface_class_code", "major_channel", "river_segment_id", "secondary_river_reach_id",
    "downstream_x", "downstream_y", "seasonal_discharge_m3_s", "elevation_m", "estuary_id",
)


def food_inputs_export(world_export):
    payload = {name: world_export[name] for name in (
        "seed", "grid_width", "grid_height", "cell_width_km", "cell_height_km",
        "reference_food_support", "carrying_capacity_catalog",
    )}
    payload["cell_columns"] = {
        key: column for key, column in world_export["cell_columns"].items()
        if key in _CELL_FIELDS or key.startswith(("land_capability_", "local_food_support_"))
        or "_food_potential_" in key or key.endswith("_fishing_entitlement_kg_per_year")
    }
    return payload


def read_food_inputs(path):
    with path.open(encoding="utf-8") as source:
        world = json.load(source)
    surface = world["cell_columns"]["surface_class_code"]
    world["non_ocean_offsets"] = {index: offset for offset, index in enumerate(
        index for index, code in enumerate(surface) if code != 0
    )}
    return world


def evaluate_tile_food(world, x, y, mode, water_case, irrigable_ha, pulse_rotation, unavailable):
    width, height = world["grid_width"], world["grid_height"]
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Selected tile is outside the food export.")
    if water_case not in {"conservative", "upper", "manual"} or not isfinite(irrigable_ha) or irrigable_ha < 0:
        raise ValueError("Invalid irrigation settings.")
    columns = world["cell_columns"]
    sparse = world.get("sparse_cell_columns", {})
    offsets = world.get("non_ocean_offsets", {})

    def value(name, index):
        if name in columns:
            return columns[name][index]
        column = sparse[name]
        offset = offsets.get(index)
        return column["ocean_value"] if offset is None else column["values"][offset]

    index = y * width + x
    names = columns.keys() | sparse.keys()
    cell = {name: value(name, index) for name in names}
    cell.update(x_index=x, y_index=y)
    area = world["cell_width_km"] * world["cell_height_km"] * 100
    catalog = world["carrying_capacity_catalog"]
    if mode == "reference":
        reference = world["reference_food_support"]
        if "catalogue_records" in reference:
            result = run_production_runtime({"cell": cell, "areaHa": area, "catalog": catalog, "reference": reference}, 10)
            result["reference"].update(people=cell["local_food_support_people"], stored=cell["local_food_support_stored_kg"])
            return result
        return {"reference": reference_trace(cell, area, catalog, reference)}

    neighbors = [sy * width + (x + dx) % width
                 for sy in range(max(0, y - 1), min(height, y + 2)) for dx in (-1, 0, 1)]
    inputs = {
        "cell": cell, "areaHa": area, "catalog": catalog,
        "world": {"grid_width": width, "grid_height": height, "cell_columns": {
            key: {i: value(key, i) for i in neighbors} for key in _RICE_FIELDS if key in names
        }},
        "options": {"modeId": mode, "waterCase": water_case,
                    "irrigableHa": irrigable_ha if water_case == "manual" else None,
                    "pulseRotation": pulse_rotation, "unavailableCropIds": unavailable},
    }
    return run_production_runtime(inputs, 10)
