"""The 25 km parent that refinement reads, adapted from a world export.

``parent_from_export`` turns ``output/regional_parent.json`` (or the full
``world.json``) into the small object the tile-local refinement modules
expect, without rerunning world generation. ``parent_fingerprint`` identifies
the parent facts a refinement result was built from.
"""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from types import SimpleNamespace

import numpy as np

from .topology import CylindricalTopology
from .world import World


def parent_fingerprint(world: World) -> str:
    config_object = world.config if isinstance(world.config, dict) else asdict(world.config)
    config = json.dumps(config_object, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(config)
    digest.update(np.asarray(world.elevation.elevation_m, dtype="<f8").tobytes())
    hydrology = getattr(world, "hydrology", None)
    if hydrology is not None:
        digest.update(np.asarray(hydrology.downstream_x, dtype="<i4").tobytes())
        digest.update(np.asarray(hydrology.downstream_y, dtype="<i4").tobytes())
        digest.update(np.asarray(hydrology.discharge_m3_s, dtype="<f8").tobytes())
        for name in ("local_runoff_mm", "watershed_id", "flow_accumulation_cells"):
            values = getattr(hydrology, name, None)
            if values is not None:
                digest.update(np.asarray(values, dtype="<f8").tobytes())
        digest.update(np.asarray(hydrology.lake_id, dtype="<i4").tobytes())
        surface = getattr(hydrology, "surface_class_code", None)
        if surface is not None:
            digest.update(np.asarray(surface, dtype="i1").tobytes())
        basins = getattr(hydrology, "enclosed_basin_id", None)
        if basins is not None:
            digest.update(np.asarray(basins, dtype="<i4").tobytes())
        filled = getattr(hydrology, "filled_elevation_m", None)
        if filled is not None:
            digest.update(np.asarray(filled, dtype="<f8").tobytes())
        for name in ("seasonal_local_runoff_mm", "seasonal_discharge_m3_s",
                     "seasonal_temperature_c", "seasonal_rain_mm", "seasonal_snow_mm",
                     "seasonal_snowmelt_mm", "seasonal_evapotranspiration_mm",
                     "seasonal_snow_storage_end_mm", "seasonal_groundwater_storage_end_mm",
                     "seasonal_proxy_melt_mm", "seasonal_precipitation_mm"):
            values = getattr(hydrology, name, None)
            if values is not None:
                digest.update(np.asarray(values, dtype="<f8").tobytes())
        climate = getattr(world, "climate", None)
        precipitation = getattr(climate, "seasonal_precipitation_mm", None)
        if precipitation is not None:
            digest.update(np.asarray(precipitation, dtype="<f8").tobytes())
        segments = [segment if isinstance(segment, dict) else asdict(segment)
                    for segment in hydrology.river_segments]
        digest.update(json.dumps(segments, sort_keys=True, separators=(",", ":")).encode())
        nodes = [node if isinstance(node, dict) else asdict(node)
                 for node in hydrology.river_nodes]
        digest.update(json.dumps(nodes, sort_keys=True, separators=(",", ":")).encode())
        lakes = [lake if isinstance(lake, dict) else asdict(lake)
                 for lake in getattr(hydrology, "lakes", [])]
        digest.update(json.dumps(lakes, sort_keys=True, separators=(",", ":")).encode())
    soil = getattr(world, "soil_refinement", None)
    if soil is not None:
        for name in SOIL_REFINEMENT_COLUMNS:
            digest.update(np.asarray(getattr(soil, name), dtype="<f8").tobytes())
        salinity = getattr(soil, "salinity", None)
        if salinity is not None:
            digest.update(np.asarray(salinity, dtype="<f8").tobytes())
        nutrients = getattr(soil, "mineral_nutrient_supply", None)
        if nutrients is not None:
            digest.update(np.asarray(nutrients, dtype="<f8").tobytes())
        waterlogging = getattr(soil, "waterlogging_fraction", None)
        if waterlogging is not None:
            digest.update(np.asarray(waterlogging, dtype="<f8").tobytes())
    vegetation = getattr(world, "vegetation_refinement", None)
    if vegetation is not None:
        for name in VEGETATION_REFINEMENT_COLUMNS:
            digest.update(np.asarray(getattr(vegetation, name), dtype="<f8").tobytes())
    food = getattr(world, "food_production_potential", None)
    dry_fraction = getattr(world, "shore_dry_land_fraction", None)
    if dry_fraction is None and food is not None:
        dry_fraction = getattr(food, "dry_land_fraction", None)
    if dry_fraction is not None:
        digest.update(np.asarray(dry_fraction, dtype="<f8").tobytes())
        metadata = getattr(world, "shore_land_fraction", None)
        version = (metadata.get("rule_version") if isinstance(metadata, dict) else
                   getattr(food, "shore_fraction_rule_version", None))
        digest.update(str(version).encode())
    return digest.hexdigest()


SOIL_REFINEMENT_COLUMNS = (
    "lithology_code", "chemical_weatherability", "bedrock_hardness",
    "fracture_permeability", "base_cation_supply", "carbonate_fraction",
    "clay_yield", "annual_precipitation_mm", "soil_depth_m", "slope_m_per_km",
)
VEGETATION_REFINEMENT_COLUMNS = (
    "annual_temperature_c", "seasonal_temperature_amplitude_c",
    "annual_precipitation_mm", "seasonal_precipitation_mm",
)


def parent_from_export(data: dict) -> SimpleNamespace:
    """Adapt the existing static world export without rerunning generation."""
    config = data["config"]
    topology = CylindricalTopology(data["width_km"], data["height_km"],
                                   data["grid_width"], data["grid_height"])
    elevation = np.asarray(data["cell_columns"]["elevation_m"], dtype=float).reshape(
        topology.grid_height, topology.grid_width)
    hydrology = None
    if "river_segments" in data and "downstream_x" in data["cell_columns"]:
        columns = data["cell_columns"]
        def seasonal(name):
            if name not in columns:
                return None
            return np.moveaxis(np.asarray(columns[name], dtype=float).reshape(
                topology.grid_height, topology.grid_width, 4), -1, 0)
        hydrology = SimpleNamespace(
            river_nodes=data["river_nodes"], river_segments=data["river_segments"],
            downstream_x=np.asarray(columns["downstream_x"], dtype=int).reshape(elevation.shape),
            downstream_y=np.asarray(columns["downstream_y"], dtype=int).reshape(elevation.shape),
            discharge_m3_s=np.asarray(columns["discharge_m3_s"], dtype=float).reshape(elevation.shape),
            lake_id=np.asarray(columns["lake_id"], dtype=int).reshape(elevation.shape),
            surface_class_code=(np.asarray(columns["surface_class_code"], dtype=np.int8).reshape(elevation.shape)
                                if "surface_class_code" in columns else None),
            enclosed_basin_id=(np.asarray(columns["enclosed_basin_id"], dtype=np.int32).reshape(elevation.shape)
                               if "enclosed_basin_id" in columns else None),
            enclosed_basins=data.get("enclosed_basins", []),
            filled_elevation_m=(np.asarray(columns["filled_elevation_m"], dtype=float).reshape(elevation.shape)
                                if "filled_elevation_m" in columns else None),
            local_runoff_mm=(np.asarray(columns["local_runoff_mm"], dtype=float).reshape(elevation.shape)
                             if "local_runoff_mm" in columns else None),
            seasonal_local_runoff_mm=seasonal("seasonal_local_runoff_mm"),
            seasonal_precipitation_mm=seasonal("seasonal_precipitation_mm"),
            seasonal_discharge_m3_s=seasonal("seasonal_discharge_m3_s"),
            seasonal_temperature_c=seasonal("seasonal_temperature_c"),
            seasonal_rain_mm=seasonal("seasonal_rain_mm"),
            seasonal_snow_mm=seasonal("seasonal_snow_mm"),
            seasonal_snowmelt_mm=seasonal("seasonal_snowmelt_mm"),
            seasonal_evapotranspiration_mm=seasonal("seasonal_evapotranspiration_mm"),
            seasonal_snow_storage_end_mm=seasonal("seasonal_snow_storage_end_mm"),
            seasonal_groundwater_storage_end_mm=seasonal("seasonal_groundwater_storage_end_mm"),
            seasonal_proxy_melt_mm=seasonal("seasonal_proxy_melt_mm"),
            seasonal_budget_maximum_error_mm=data.get("seasonal_budget_maximum_error_mm"),
            watershed_id=(np.asarray(columns["watershed_id"], dtype=int).reshape(elevation.shape)
                          if "watershed_id" in columns else None),
            flow_accumulation_cells=(np.asarray(columns["flow_accumulation_cells"], dtype=int).reshape(elevation.shape)
                                     if "flow_accumulation_cells" in columns else None),
            lakes=data.get("lakes", []),
        )
    columns = data["cell_columns"]
    soil_refinement = (SimpleNamespace(**{
        name: np.asarray(columns[name], dtype=float).reshape(elevation.shape)
        for name in SOIL_REFINEMENT_COLUMNS
    }, salinity=(np.asarray(columns["salinity"], dtype=float).reshape(elevation.shape)
                 if "salinity" in columns else None),
       mineral_nutrient_supply=(np.asarray(columns["mineral_nutrient_supply"], dtype=float).reshape(elevation.shape)
                                if "mineral_nutrient_supply" in columns else None),
       waterlogging_fraction=(np.asarray(columns["waterlogging_fraction"], dtype=float).reshape(elevation.shape)
                              if "waterlogging_fraction" in columns else None))
                       if all(name in columns for name in SOIL_REFINEMENT_COLUMNS) else None)
    vegetation_refinement = (SimpleNamespace(
        annual_temperature_c=np.asarray(columns["annual_temperature_c"], dtype=float).reshape(elevation.shape),
        seasonal_temperature_amplitude_c=np.asarray(columns["seasonal_temperature_amplitude_c"], dtype=float).reshape(elevation.shape),
        annual_precipitation_mm=np.asarray(columns["annual_precipitation_mm"], dtype=float).reshape(elevation.shape),
        seasonal_precipitation_mm=np.moveaxis(np.asarray(columns["seasonal_precipitation_mm"], dtype=float).reshape(
            topology.grid_height, topology.grid_width, 4), -1, 0),
    ) if all(name in columns for name in VEGETATION_REFINEMENT_COLUMNS) else None)
    shore_dry_land_fraction = (np.asarray(columns["shore_dry_land_fraction"], dtype=float).reshape(elevation.shape)
                               if "shore_dry_land_fraction" in columns else None)
    parent = SimpleNamespace(config=config, topology=topology,
                             elevation=SimpleNamespace(elevation_m=elevation),
                             hydrology=hydrology, river_contract=data.get("river_contract"),
                             layer_seeds=data["layer_seeds"],
                             soil_refinement=soil_refinement,
                             vegetation_refinement=vegetation_refinement,
                             shore_dry_land_fraction=shore_dry_land_fraction,
                             shore_land_fraction=data.get("shore_land_fraction"))
    from .river_contract import CONTRACT_VERSION, build_parent_river_contract
    if parent.river_contract is not None and parent.river_contract.get("version") != CONTRACT_VERSION:
        parent.river_contract = build_parent_river_contract(parent)
    return parent
