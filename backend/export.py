from __future__ import annotations

from .world import LandscapeFoundationConfig

import argparse
from hashlib import sha256
import json
import os
from dataclasses import asdict, replace
from pathlib import Path
from time import perf_counter

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

import numpy as np

from .generation import generate_world
from .food_catalog import (
    CALIBRATION_BASIS,
    CALIBRATION_STATUS,
    FOODS,
    REFERENCE_HUMAN,
    REFERENCE_PORTFOLIOS,
    SCENARIOS,
    SPECIES,
    TECHNOLOGIES,
)
from .fishing import (
    fishing_access_count_arrays,
)
from .food_service import FOOD_INPUTS_FILENAME, food_inputs_export
from .model_atlas import atlas_to_dict
from .ocean_currents import OceanCurrentsConfig
from .reference_food import CONSTRAINTS, MODEL_VERSION
from .resource_potential import (
    FORMATION_INFLUENCE_CUTOFF, RESOURCE_SIGNALS, formation_influence, formula_text, resource_diagnostics,
    resource_formulas,
)
from .stage_contracts import all_rule_parameters
from .seasonal_winds import SeasonalWindsConfig
from .settlement import DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON
from .surface_classes import SURFACE_LAND
from .world import ClimateConfig, SettlementSnapshotConfig, TectonicsConfig, World, WorldConfig


FISHING_CONFIG_UNITS = {
    "lake_catch_kg_per_km2_year": "kg/km2/year",
    "coastal_catch_kg_per_km2_year": "kg/km2/year",
    "river_catch_kg_per_km2_year": "kg/km2/year",
    "secondary_river_catch_kg_per_km2_year": "kg/km2/year",
    "floodplain_catch_kg_per_km2_year": "kg/km2/year",
    "estuary_catch_kg_per_km2_year": "kg/km2/year",
    "edible_fraction": "fraction",
    "processing_survival": "fraction",
    "storage_survival": "fraction",
    "labor_hours_per_kg_catch": "hours/kg",
    "river_labor_hours_per_kg_catch": "hours/kg",
    "secondary_river_labor_hours_per_kg_catch": "hours/kg",
    "floodplain_labor_hours_per_kg_catch": "hours/kg",
    "estuary_labor_hours_per_kg_catch": "hours/kg",
    "temperature_optimum_c": "degC",
    "temperature_response_width_c": "degC",
    "temperature_response_floor": "fraction",
    "lake_nutrient_base": "fraction",
    "lake_nutrient_runoff_scale_mm": "mm/year",
    "coastal_nutrient_base": "fraction",
    "coastal_nutrient_precipitation_scale_mm": "mm/year",
}

LAND_MOVEMENT_MODE_UNITS = {
    "speed_kmh": "km/h",
    "slope_scale_m_per_km": "m/km",
    "slope_exponent": "dimensionless",
    "wet_penalty": "dimensionless",
    "obstruction_penalty": "dimensionless",
}

POPULATION_GEOGRAPHY_CONFIG_UNITS = {
    "package_id": "identifier",
    "version": "identifier",
    "food_technology_id": "identifier",
    "reference_portfolio_id": "identifier",
    "conservative_food_land_fraction": "fraction",
    "attainable_food_land_fraction": "fraction",
    "freshwater_access_decay_km": "km",
    "candidate_service_radius_km": "km",
    "candidate_min_support_people": "people",
    "local_catchment_budget_hours": "hours",
    "bulk_catchment_budget_hours": "hours",
    "maximum_land_link_km": "km",
    "maximum_water_link_km": "km",
    "harbour_candidate_threshold": "index",
    "harbour_role_threshold": "index",
    "port_role_threshold": "index",
    "harbour_candidate_min_support_people": "people",
    "general_neighbor_count": "count",
    "mode_neighbor_count": "count",
    "navigable_water_threshold": "index",
    "resource_attraction_weights": "dimensionless per resource id",
    "freshwater_discharge_response_m3_s": "m3/s",
    "freshwater_runoff_scale_mm": "mm/year",
    "freshwater_runoff_reliability_floor": "fraction",
    "freshwater_local_runoff_cap": "fraction",
    "support_thermal_optimum_c": "degC",
    "support_thermal_width_c": "degC",
    "support_growing_season_reference": "fraction",
    "support_workable_slope_scale_m_per_km": "m/km",
    "support_workable_slope_exponent": "dimensionless",
    "support_seasonal_cv_weight": "dimensionless",
    "support_hazard_waterlogging_weight": "fraction",
    "support_hazard_erosion_weight": "fraction",
    "support_freshwater_saturation": "index",
    "support_workable_floor": "fraction",
    "support_hazard_penalty": "fraction",
    "support_attainable_constraint_floor": "fraction",
    "support_attainable_constraint_gain": "dimensionless",
    "support_dense_fuel_saturation": "index",
    "support_dense_factor": "fraction",
    "movement_foot": LAND_MOVEMENT_MODE_UNITS,
    "movement_pack_speed_kmh": "km/h",
    "movement_wagon_improved_potential_speed_kmh": "km/h",
    "movement_shrub_obstruction_weight": "dimensionless",
    "movement_inland_water_speed_kmh": "km/h",
    "movement_inland_water_slope_scale_m_per_km": "m/km",
    "movement_barrier_reference_discharge_m3_s": "m3/s",
    "movement_ferry_high_flow_weight": "dimensionless",
    "movement_reliability_high_flow_weight": "dimensionless",
    "movement_reliability_wet_weight": "dimensionless",
    "candidate_concentrated_weight": "dimensionless",
    "candidate_min_density_people_km2": "people/km2",
    "candidate_strategic_min_discharge_m3_s": "m3/s",
    "candidate_strategic_min_ferry": "index",
    "candidate_productive_district_people": "people",
    "connection_min_land_fraction": "fraction",
    "connection_min_navigable_fraction": "fraction",
    "connection_river_speed_kmh": "km/h",
    "connection_coastal_speed_kmh": "km/h",
    "connection_capacity_coastal": "index",
    "connection_capacity_river_or_lake": "index",
    "connection_capacity_wagon": "index",
    "connection_flow_cost_scale_hours": "hours",
    "catchment_remote_tail": "dimensionless",
}

NETWORK_DEVELOPMENT_CONFIG_UNITS = {
    "development_seed": "integer seed", "rounds": "equilibrium rounds",
    "local_link_budget_hours": "generalized freight hours",
    "max_cluster_span_km": "km", "max_cluster_members": "centres",
    "max_partners": "clusters", "participation_fraction": "fraction",
    "exchange_strength": "multiplier", "exchange_cost_scale_hours": "generalized freight hours",
    "resource_complementarity": "multiplier", "participation_burden": "fraction of market index",
    "friction_reduction": "bounded multiplier", "variation_fraction": "fraction",
    "sustained_activity_fraction": "fraction of assigned support",
    "profile_resources": "resource ids",
}

SETTLEMENT_SNAPSHOT_CONFIG_UNITS = {
    "snapshot_seed": "integer seed",
    "population_fraction_of_support": "fraction",
    "urban_share": "fraction of target population in regional urban centres",
    "rural_centre_share": "fraction of target population in mapped local rural centres",
    "centre_concentration": "fraction",
    "minimum_mapped_population": "reference people",
    "persistence_strength": "score",
}

RESOURCE_POTENTIAL_CONFIG_UNITS = {
    "package_id": "identifier",
    "version": "identifier",
    "calibration_status": "identifier",
    "regional_scale_cells": "cells",
    "regional_variation_strength": "fraction",
    "exceptional_formation_rate_per_province": "probability",
    "exceptional_min_radius_cells": "cells",
    "exceptional_max_radius_cells": "cells",
    "definitions": "resource definitions",
    "discharge_ramp_low_m3_s": "m3/s",
    "discharge_ramp_high_m3_s": "m3/s",
    "channel_gradient_ramp_low_m_per_km": "m/km",
    "channel_gradient_ramp_high_m_per_km": "m/km",
    "flow_seasonality_divisor": "dimensionless",
    "biomass_ramp_kg_m2": "kg/m2",
    "navigability_base": "index",
    "navigability_perennial_weight": "index",
    "navigability_steady_flow_weight": "index",
    "navigability_gradient_penalty": "fraction",
    "harbour_shelter_weight": "index",
    "harbour_low_relief_weight": "index",
    "harbour_navigability_weight": "index",
    "harbour_relief_ramp_low_m": "m",
    "harbour_relief_ramp_high_m": "m",
    "woody_shrub_weight": "fraction",
    "fuelwood_base": "index",
    "fuelwood_biomass_weight": "index",
    "fuelwood_productivity_weight": "index",
}

HYDROLOGY_CONFIG_UNITS = {
    "runoff_coefficient": "fraction",
    "river_min_discharge_m3_s": "m3/s",
    "river_min_drainage_area_km2": "km2",
    "river_min_stream_order": "dimensionless",
    "lake_min_depth_m": "m",
    "season_duration_days": "days",
    "perennial_reference_ratio": "dimensionless",
    "major_channel_min_discharge_m3_s": "m3/s",
    "major_channel_min_drainage_area_km2": "km2",
    "major_channel_min_stream_order": "dimensionless",
    "major_reference_discharge_m3_s": "m3/s",
    "major_reference_width_m": "m",
    "major_width_discharge_exponent": "dimensionless",
    "major_minimum_width_m": "m",
    "major_maximum_width_m": "m",
    "secondary_min_drainage_area_km2": "km2",
    "secondary_min_discharge_m3_s": "m3/s",
    "secondary_min_perenniality": "fraction",
    "secondary_reference_discharge_m3_s": "m3/s",
    "secondary_reference_width_m": "m",
    "secondary_width_discharge_exponent": "dimensionless",
    "secondary_minimum_width_m": "m",
    "secondary_maximum_width_m": "m",
    "floodplain_min_drainage_area_km2": "km2",
    "floodplain_min_discharge_m3_s": "m3/s",
    "floodplain_slope_response_scale_m_per_km": "m/km",
    "floodplain_reference_drainage_area_km2": "km2",
    "floodplain_maximum_fraction": "fraction",
    "floodplain_overbank_ratio_start": "dimensionless",
    "floodplain_overbank_ratio_range": "dimensionless",
    "estuary_min_drainage_area_km2": "km2",
    "estuary_min_discharge_m3_s": "m3/s",
    "estuary_reference_discharge_m3_s": "m3/s",
    "estuary_reference_area_km2": "km2",
    "estuary_area_exponent": "dimensionless",
    "estuary_minimum_area_km2": "km2",
    "estuary_maximum_area_km2": "km2",
    "estuary_coastal_relief_scale_m": "m",
}


EXPORTED_RESOURCE_SIGNALS = ("workable_terrain", "surface_water_access")


def formation_influence_cells(world: World) -> dict[str, list[list[float]]]:
    """``[cell index, influence]`` for each cell a formation reaches above the explanation cutoff."""
    land = world.hydrology.surface_class_code == SURFACE_LAND
    result = {}
    for formation in world.resource_potential.exceptional_formations:
        influence = formation_influence(formation, land).ravel()
        cells = np.flatnonzero(influence >= FORMATION_INFLUENCE_CUTOFF)
        result[formation.id] = [[int(index), round(float(influence[index]), 4)] for index in cells]
    return result


def world_to_dict(world: World) -> dict:
    fishing_config = world.config.fishing
    fishing_access = world.fishing_access()
    fishing_entitlements = world.resource_potential.fishing_entitlement_kg_year
    fishing_access_counts = fishing_access_count_arrays(
        world, fishing_access, fishing_config
    )
    data = world.metadata()
    data["config_units"] = {
        "hydrology": HYDROLOGY_CONFIG_UNITS,
        "fishing": FISHING_CONFIG_UNITS,
        "resource_potential": RESOURCE_POTENTIAL_CONFIG_UNITS,
        "ecological_features": {
            "enabled": "boolean", "region_threshold": "index",
            "minimum_region_cells": "cells", "maximum_stranding_sites": "sites",
            "stranding_spacing_km": "km",
            "geothermal_enabled": "boolean", "lithothermes_min_productivity_kg_m2_year": "kg/m2/year",
            "lithothermes_range_radius_km": "km", "lithothermes_colony_probability": "fraction",
            "lithothermes_colony_spacing_km": "km", "lithothermes_minimum_colonies": "sites",
            "lithothermes_maximum_colonies": "sites",
        },
        "volcanism": {key: "index" for key in (
            "arc_activity_threshold", "rift_activity_threshold", "hydrothermal_threshold",
            "magmatic_heat_threshold", "fault_heat_threshold", "fault_circulation_threshold",
            "fault_heat_scale", "recharge_threshold", "permeability_threshold") } | {
            "enabled": "boolean", "volcanic_spacing_km": "km",
            "volcanic_arc_interval_km": "km", "volcanic_corridor_km": "km",
            "hydrothermal_spacing_km": "km", "fault_corridor_km": "km",
        },
        "sailing": {"wind_influence": "dimensionless alignment coefficient"},
        "population_geography": POPULATION_GEOGRAPHY_CONFIG_UNITS,
        "network_development": NETWORK_DEVELOPMENT_CONFIG_UNITS,
        "settlement_snapshot": SETTLEMENT_SNAPSHOT_CONFIG_UNITS,
    }
    data["sailing"] = {
        "interpretation": "physical route opportunity; directional difficulty is km-equivalent, not travel time",
        "cost_rule": "move length km × (1 − wind_influence × wind alignment)",
        "route_storage": "on demand; no all-pairs routes or directional cost grid exported",
        "omitted_constraints": ["wind speed", "seasonal wind", "ocean currents", "storms and sea state", "vessel capability", "port construction", "political access"],
    }
    data["plates"] = [asdict(p) for p in world.plates]
    data["boundaries"] = [asdict(b) for b in world.boundaries]
    data["river_nodes"] = [asdict(n) for n in world.hydrology.river_nodes]
    data["river_segments"] = [asdict(s) for s in world.hydrology.river_segments]
    from .river_contract import build_parent_river_contract
    data["river_contract"] = build_parent_river_contract(world)
    data["secondary_river_reaches"] = [
        asdict(reach) for reach in world.hydrology.secondary_river_reaches
    ]
    data["estuaries"] = [asdict(estuary) for estuary in world.hydrology.estuaries]
    data["lakes"] = [asdict(lake) for lake in world.hydrology.lakes]
    data["enclosed_basins"] = world.hydrology.enclosed_basins
    data["tectonic_zones"] = [asdict(zone) for zone in world.bedrock.tectonic_zones]
    data["geologic_episodes"] = [asdict(episode) for episode in world.bedrock.episodes]
    data["bedrock_provinces"] = [asdict(province) for province in world.bedrock.provinces]
    resources = world.resource_potential
    data["resource_potential"] = {
        "package_id": resources.package_id,
        "package_version": resources.package_version,
        "calibration_status": resources.calibration_status,
        "interpretation": "comparative natural opportunity, not reserves, discovery, or production",
        "definitions": {key: asdict(value) for key, value in resources.definitions.items()},
        "formulas": {
            key: {"text": formula_text(formula), **asdict(formula)}
            for key, formula in resource_formulas(world.config.resource_potential).items()
        },
        "signal_labels": {signal.id: signal.label for signal in RESOURCE_SIGNALS},
        "exceptional_formations": [asdict(item) for item in resources.exceptional_formations],
        "formation_influence_cells": formation_influence_cells(world),
        "omitted_constraints": list(resources.omitted_constraints),
    }
    population_geography = world.population_geography
    data["population_geography"] = {
        "package_id": population_geography.package_id,
        "package_version": population_geography.package_version,
        "reference_portfolio_id": population_geography.reference_portfolio_id,
        "interpretation": "geographical opportunity and technological feasibility only",
        "candidates": [asdict(candidate) for candidate in population_geography.candidates],
        "connections": [asdict(connection) for connection in population_geography.connections],
        "resource_entitlements": [asdict(item) for item in population_geography.entitlements],
        "potential_flows": [asdict(item) for item in population_geography.potential_flows],
        "network_diagnostics": [asdict(item) for item in population_geography.network_diagnostics],
        "omitted_constraints": list(population_geography.omitted_constraints),
    }
    network = world.network_development
    data["network_development"] = {
        "package_version": network.package_version,
        "interpretation": "bounded regional development opportunity; not historical population or completed trade",
        "resource_ids": list(network.resource_ids),
        "centres": [asdict(item) for item in network.centres],
        "links": [asdict(item) for item in network.links],
        "clusters": [asdict(item) for item in network.clusters],
        "exchanges": [asdict(item) for item in network.exchanges],
        "assigned_support_people": network.assigned_support_people,
        "unassigned_support_people": network.unassigned_support_people,
        "dispersed_support_people": network.dispersed_support_people,
        "developed_support_people": network.developed_support_people,
        "round_strengths": network.round_strengths,
        "omitted_constraints": list(network.omitted_constraints),
    }
    snapshot = world.settlement_snapshot
    data["settlement_snapshot"] = {
        "package_version": snapshot.package_version,
        "population_unit": snapshot.population_unit,
        "interpretation": "occupied sites and reference-person estimates in a present-day scenario",
        "settlements": [asdict(item) for item in snapshot.settlements],
        "candidate_decisions": [asdict(item) for item in snapshot.candidate_decisions],
        "source_allocations": [asdict(item) for item in snapshot.source_allocations],
        "rural_place_estimates": [asdict(item) for item in snapshot.rural_place_estimates],
        "target_reference_people": snapshot.target_reference_people,
        "settled_reference_people": snapshot.settled_reference_people,
        "urban_reference_people": snapshot.urban_reference_people,
        "rural_centre_reference_people": snapshot.rural_centre_reference_people,
        "dispersed_reference_people": snapshot.dispersed_reference_people,
        "unplaced_reference_people": snapshot.unplaced_reference_people,
        "omitted_constraints": list(snapshot.omitted_constraints),
    }
    data["lithology_names"] = list(world.bedrock.lithology_names)
    data["surface_class_names"] = list(world.hydrology.surface_class_names)
    data["secondary_channel_exclusion_names"] = list(world.hydrology.secondary_channel_exclusion_names)
    data["parent_material_names"] = list(world.surface.parent_material_names)
    data["drainage_names"] = list(world.soil.drainage_names)
    data["soil_class_names"] = list(world.soil.soil_class_names)
    data["biome_names"] = list(world.vegetation.biome_names)
    data["food_production_categories"] = list(world.food_production_potential.by_category)
    data["food_production_limiting_factor_names"] = list(
        world.food_production_potential.limiting_factor_names
    )
    data["land_capability_names"] = list(
        world.food_production_potential.land_capability_fractions
    )
    data["shore_land_fraction"] = {
        "rule_version": world.food_production_potential.shore_fraction_rule_version,
        "shore_tile_count": world.food_production_potential.shore_tile_count,
        "meaning": "dry share of the whole parent cell implied by the 1 km shore mask",
    }
    data["carrying_capacity_catalog"] = {
        "calibration_status": CALIBRATION_STATUS,
        "calibration_basis": CALIBRATION_BASIS,
        "foods": {key: asdict(value) for key, value in FOODS.items()},
        "production_systems": {
            system.id: asdict(system)
            for system in world.config.agriculture.production_systems
        },
        "species": {key: asdict(value) for key, value in SPECIES.items()},
        "scenarios": {key: asdict(value) for key, value in SCENARIOS.items()},
        "reference_portfolios": {key: asdict(value) for key, value in REFERENCE_PORTFOLIOS.items()},
        "technologies": {
            key: asdict(value) for key, value in TECHNOLOGIES.items()
        },
        "fishing": {**asdict(fishing_config), "units": FISHING_CONFIG_UNITS},
        "reference_human": asdict(REFERENCE_HUMAN),
        "reference_labor_hours_per_person": DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON,
    }
    catalogue_snapshot = population_geography.support.local_food.catalogue_snapshot
    data["reference_food_support"] = {
        "version": MODEL_VERSION,
        "export_id": sha256(json.dumps((data["seed"], data["generator_version"], data["config"], MODEL_VERSION, catalogue_snapshot),
                                        sort_keys=True).encode()).hexdigest()[:20],
        "scenario": world.config.population_geography.reference_portfolio_id,
        "technology": world.config.population_geography.food_technology_id,
        "diet": REFERENCE_HUMAN.id,
        "constraints": CONSTRAINTS,
        **catalogue_snapshot,
    }
    data["summary"] = world.summary()
    land_count = max(1, int(np.count_nonzero(world.hydrology.surface_class_code == SURFACE_LAND)))
    data["summary"]["aquatic_habitat_land_cell_fraction"] = {
        "secondary_river": float(np.count_nonzero(world.hydrology.secondary_river_reach_id >= 0) / land_count),
        "floodplain": float(np.count_nonzero(world.hydrology.geomorphic_floodplain_fraction > 0) / land_count),
        "estuary": float(np.count_nonzero(world.hydrology.estuary_id >= 0) / land_count),
    }
    catch_by_system: dict[str, float] = {}
    for resource in fishing_access.resources.values():
        catch_by_system[resource.water_body_type] = (
            catch_by_system.get(resource.water_body_type, 0.0) + resource.sustainable_catch_kg
        )
    data["summary"]["gross_sustainable_catch_kg_per_year_by_system"] = catch_by_system
    data["summary"]["resource_potential_diagnostics"] = resource_diagnostics(
        resources, world.hydrology.surface_class_code
    )
    data["timings"] = world.timings.copy()
    h, w = world.plate_ids.shape
    topology = world.topology

    def rounded(values, decimals: int) -> list:
        return np.round(values, decimals).ravel().tolist()

    def integers(values) -> list[int]:
        return values.astype(np.int64, copy=False).ravel().tolist()

    x_indices = np.tile(np.arange(w), h)
    y_indices = np.repeat(np.arange(h), w)
    world_x = (x_indices + 0.5) * topology.cell_width_km
    world_y = (y_indices + 0.5) * topology.cell_height_km
    seasonal_precipitation = np.moveaxis(
        world.climate.seasonal_precipitation_mm, 0, -1
    ).reshape(h * w, 4)
    seasonal_discharge = np.moveaxis(
        world.hydrology.seasonal_discharge_m3_s, 0, -1
    ).reshape(h * w, 4)
    seasonal_budget_columns = {
        name: np.round(np.moveaxis(getattr(world.hydrology, name), 0, -1).reshape(h * w, 4),
                       6).tolist()
        for name in (
            "seasonal_local_runoff_mm", "seasonal_temperature_c", "seasonal_rain_mm",
            "seasonal_snow_mm", "seasonal_snowmelt_mm",
            "seasonal_evapotranspiration_mm", "seasonal_snow_storage_end_mm",
            "seasonal_groundwater_storage_end_mm", "seasonal_proxy_melt_mm",
        )
    }
    estimated_villages = np.zeros((h, w), dtype=int)
    estimated_hamlets = np.zeros((h, w), dtype=int)
    for estimate in snapshot.rural_place_estimates:
        _, sx, sy = estimate.source_id.split(".")
        estimated_villages[int(sy), int(sx)] = estimate.estimated_villages
        estimated_hamlets[int(sy), int(sx)] = estimate.estimated_hamlets

    # Raster fields are column-oriented: every array uses row-major cell order,
    # so cell (x, y) is always at index y * grid_width + x.
    data["cell_columns"] = {
        "x_index": x_indices.tolist(),
        "y_index": y_indices.tolist(),
        "world_x_km": rounded(world_x, 3),
        "world_y_km": rounded(world_y, 3),
        "plate_id": integers(world.plate_ids),
        "crust": world.crust.ravel().tolist(),
        "base_elevation_m": rounded(world.base_elevation_m, 1),
        "tectonic_effect_m": rounded(world.tectonic_effect_m, 1),
        "regional_variation_m": rounded(world.regional_variation_m, 1),
        "terrain_detail_m": rounded(world.terrain_detail_m, 1),
        "unclipped_elevation_m": rounded(world.unclipped_elevation_m, 1),
        "elevation_clip_adjustment_m": rounded(world.elevation_clip_adjustment_m, 1),
        "elevation_m": rounded(world.elevation_m, 1),
        "nearest_boundary_id": integers(world.nearest_boundary_id),
        "latitude_deg": rounded(world.climate.latitude_deg, 3),
        "temperature_latitude_c": rounded(world.climate.temperature_latitude_c, 2),
        "temperature_elevation_effect_c": rounded(world.climate.temperature_elevation_effect_c, 2),
        "temperature_ocean_effect_c": rounded(world.climate.temperature_ocean_effect_c, 2),
        "annual_temperature_c": rounded(world.climate.annual_temperature_c, 2),
        "seasonal_temperature_amplitude_c": rounded(world.climate.seasonal_temperature_amplitude_c, 2),
        "continentality": rounded(world.climate.continentality, 4),
        "wind_x": rounded(world.climate.wind_x, 4),
        "wind_y": rounded(world.climate.wind_y, 4),
        "atmospheric_moisture": rounded(world.climate.atmospheric_moisture, 4),
        "background_precipitation_mm": rounded(world.climate.background_precipitation_mm, 1),
        "orographic_precipitation_mm": rounded(world.climate.orographic_precipitation_mm, 1),
        "annual_precipitation_mm": rounded(world.climate.annual_precipitation_mm, 1),
        "seasonal_precipitation_mm": np.round(seasonal_precipitation, 1).tolist(),
        "filled_elevation_m": rounded(world.hydrology.filled_elevation_m, 1),
        "lake_depth_m": rounded(world.hydrology.lake_depth_m, 1),
        "lake_id": integers(world.hydrology.lake_id),
        "enclosed_basin_id": integers(world.hydrology.enclosed_basin_id),
        "downstream_x": integers(world.hydrology.downstream_x),
        "downstream_y": integers(world.hydrology.downstream_y),
        "flow_accumulation_cells": integers(world.hydrology.flow_accumulation_cells),
        "stream_order": integers(world.hydrology.stream_order),
        "local_runoff_mm": rounded(world.hydrology.local_runoff_mm, 1),
        "discharge_m3_s": rounded(world.hydrology.discharge_m3_s, 3),
        "seasonal_discharge_m3_s": np.round(seasonal_discharge, 3).tolist(),
        **seasonal_budget_columns,
        "high_flow_ratio": rounded(world.hydrology.high_flow_ratio, 4),
        "low_flow_ratio": rounded(world.hydrology.low_flow_ratio, 4),
        "perenniality_index": rounded(world.hydrology.perenniality_index, 4),
        "watershed_id": integers(world.hydrology.watershed_id),
        "river_segment_id": integers(world.hydrology.river_segment_id),
        "secondary_river_reach_id": integers(world.hydrology.secondary_river_reach_id),
        "secondary_channel_length_km": rounded(world.hydrology.secondary_channel_length_km, 3),
        "secondary_channel_width_m": rounded(world.hydrology.secondary_channel_width_m, 3),
        "secondary_channel_area_km2": rounded(world.hydrology.secondary_channel_area_km2, 5),
        "secondary_channel_exclusion_flags": integers(world.hydrology.secondary_channel_exclusion_flags),
        "geomorphic_floodplain_fraction": rounded(world.hydrology.geomorphic_floodplain_fraction, 5),
        "seasonally_inundated_fraction": rounded(world.hydrology.seasonally_inundated_fraction, 5),
        "inundation_duration_fraction": rounded(world.hydrology.inundation_duration_fraction, 5),
        "floodplain_aquatic_area_equivalent_km2": rounded(world.hydrology.floodplain_aquatic_area_equivalent_km2, 4),
        "estuary_id": integers(world.hydrology.estuary_id),
        "estuary_area_km2": rounded(world.hydrology.estuary_area_km2, 4),
        "surface_class_code": integers(world.hydrology.surface_class_code),
        "major_channel": integers(world.hydrology.major_channel),
        "major_channel_width_m": rounded(world.hydrology.major_channel_width_m, 3),
        "population_support_food_conservative_people": rounded(population_geography.support.terrestrial_food_people_conservative, 2),
        "population_support_food_attainable_people": rounded(population_geography.support.terrestrial_food_people_attainable, 2),
        "population_support_aquatic_people": rounded(population_geography.support.aquatic_food_people, 2),
        "population_support_freshwater_access": rounded(population_geography.support.freshwater_access, 4),
        "population_support_reliable_freshwater_distance_km": rounded(population_geography.support.reliable_freshwater_distance_km, 2),
        "population_support_freshwater_source_reliability": rounded(population_geography.support.freshwater_source_reliability, 4),
        "population_support_routed_freshwater_access": rounded(population_geography.support.routed_freshwater_access, 4),
        "population_support_local_runoff_freshwater_access": rounded(population_geography.support.local_runoff_freshwater_access, 4),
        "population_support_thermal_habitability": rounded(population_geography.support.thermal_habitability, 4),
        "population_support_useful_land_fraction": rounded(population_geography.support.useful_land_fraction, 4),
        "population_support_workable_terrain": rounded(population_geography.support.workable_terrain, 4),
        "population_support_seasonal_reliability": rounded(population_geography.support.seasonal_reliability, 4),
        "population_support_physical_hazard": rounded(population_geography.support.physical_hazard, 4),
        "population_support_fuel_availability": rounded(population_geography.support.fuel_availability, 4),
        "population_support_complementary_resource_access": rounded(population_geography.support.complementary_resource_access, 4),
        "population_support_conservative_people": rounded(population_geography.support.conservative_support_people, 2),
        "local_food_support_people": rounded(population_geography.support.local_food.people, 6),
        "local_food_support_constraints": integers(population_geography.support.local_food.constraint_mask),
        "local_food_support_stored_kg": rounded(population_geography.support.local_food.stored_kg, 2),
        "local_food_support_potential_labour_hours": rounded(population_geography.support.local_food.available_labour_hours, 2),
        "local_food_support_fish_kg": rounded(population_geography.support.local_food.fish_kg, 2),
        "legacy_population_support_people": rounded(population_geography.support.legacy_support_people, 2),
        "settlement_suitability": rounded(population_geography.support.settlement_suitability, 4),
        "settlement_dispersed_reference_people": rounded(snapshot.dispersed_population, 2),
        "settlement_estimated_villages": integers(estimated_villages),
        "settlement_estimated_hamlets": integers(estimated_hamlets),
        "population_support_attainable_people": rounded(population_geography.support.attainable_support_people, 2),
        "population_concentrated_potential": rounded(population_geography.support.concentrated_population_potential, 2),
        "movement_foot_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.foot_hours_per_km), population_geography.movement.foot_hours_per_km, -1), 4),
        "movement_pack_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.pack_hours_per_km), population_geography.movement.pack_hours_per_km, -1), 4),
        "movement_wagon_unimproved_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.wagon_unimproved_hours_per_km), population_geography.movement.wagon_unimproved_hours_per_km, -1), 4),
        "movement_wagon_improved_potential_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.wagon_improved_potential_hours_per_km), population_geography.movement.wagon_improved_potential_hours_per_km, -1), 4),
        "movement_inland_water_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.inland_water_hours_per_km), population_geography.movement.inland_water_hours_per_km, -1), 4),
        "movement_coastal_sailing_hours_per_km": rounded(np.where(np.isfinite(population_geography.movement.coastal_sailing_hours_per_km), population_geography.movement.coastal_sailing_hours_per_km, -1), 4),
        "movement_seasonal_reliability": rounded(population_geography.movement.seasonal_reliability, 4),
        "movement_river_barrier_strength": rounded(population_geography.movement.river_barrier_strength, 4),
        "movement_ford_suitability": rounded(population_geography.movement.ford_suitability, 4),
        "movement_ferry_suitability": rounded(population_geography.movement.ferry_suitability, 4),
        "movement_bridge_feasibility": rounded(population_geography.movement.bridge_feasibility, 4),
        "movement_navigable_water": integers(population_geography.movement.navigable_water),
        "local_catchment_centre_index": integers(population_geography.local_catchment_centre_index),
        "bulk_catchment_centre_index": integers(population_geography.bulk_catchment_centre_index),
        "primary_entitlement_fraction": rounded(population_geography.primary_entitlement_fraction, 5),
        "unassigned_support_fraction": rounded(population_geography.unassigned_support_fraction, 5),
        "bedrock_province_index": integers(world.bedrock.province_index),
        "tectonic_zone_index": integers(world.bedrock.tectonic_zone_index),
        "boundary_distance_km": rounded(world.bedrock.boundary_distance_km, 1),
        "lithology_code": integers(world.bedrock.lithology_code),
        "bedrock_hardness": rounded(world.bedrock.hardness, 4),
        "chemical_weatherability": rounded(world.bedrock.chemical_weatherability, 4),
        "fracture_permeability": rounded(world.bedrock.fracture_permeability, 4),
        "base_cation_supply": rounded(world.bedrock.base_cation_supply, 4),
        "carbonate_fraction": rounded(world.bedrock.carbonate_fraction, 4),
        "clay_yield": rounded(world.bedrock.clay_yield, 4),
        "silica_fraction": rounded(world.bedrock.silica_fraction, 4),
        "geothermal_activity": rounded(world.bedrock.geothermal_activity, 4),
        "slope_m_per_km": rounded(world.elevation.slope_m_per_km, 2),
        "erosion_potential": rounded(world.surface.erosion_potential, 4),
        "sediment_flux_index": rounded(world.surface.sediment_flux_index, 4),
        "deposition_index": rounded(world.surface.deposition_index, 4),
        "flow_concentration_index": rounded(world.surface.flow_concentration_index, 4),
        "parent_material_code": integers(world.surface.parent_material_code),
        "floodplain_soil_influence_fraction": rounded(
            world.hydrology.geomorphic_floodplain_fraction, 8
        ),
        "seasonal_flood_exposure_fraction": rounded(
            world.hydrology.floodplain_aquatic_area_equivalent_km2
            / (topology.cell_width_km * topology.cell_height_km), 6
        ),
        "soil_depth_m": rounded(world.soil.soil_depth_m, 3),
        "sand_fraction": rounded(world.soil.sand_fraction, 4),
        "silt_fraction": rounded(world.soil.silt_fraction, 4),
        "clay_fraction": rounded(world.soil.clay_fraction, 4),
        "coarse_fragment_fraction": rounded(world.soil.coarse_fragment_fraction, 4),
        "soil_ph": rounded(world.soil.ph, 3),
        "base_saturation": rounded(world.soil.base_saturation, 4),
        "mineral_nutrient_supply": rounded(world.soil.mineral_nutrient_supply, 4),
        "soil_permeability_mm_h": rounded(world.soil.permeability_mm_h, 2),
        "available_water_capacity_mm": rounded(world.soil.available_water_capacity_mm, 1),
        "soil_drainage_code": integers(world.soil.drainage_code),
        "waterlogging_fraction": rounded(world.soil.waterlogging_fraction, 4),
        "soil_salinity": rounded(world.soil.salinity, 4),
        "soil_erosion_risk": rounded(world.soil.erosion_risk, 4),
        "carbon_storage_capacity_kg_m2": rounded(world.soil.carbon_storage_capacity_kg_m2, 2),
        "soil_class_code": integers(world.soil.soil_class_code),
        "growing_season_fraction": rounded(world.vegetation.growing_season_fraction, 4),
        "vegetation_moisture_availability": rounded(world.vegetation.moisture_availability, 4),
        "vegetation_nutrient_availability": rounded(world.vegetation.nutrient_availability, 4),
        "potential_productivity_kg_m2_year": rounded(world.vegetation.potential_productivity_kg_m2_year, 3),
        "tree_cover_fraction": rounded(world.vegetation.tree_cover_fraction, 4),
        "shrub_cover_fraction": rounded(world.vegetation.shrub_cover_fraction, 4),
        "grass_cover_fraction": rounded(world.vegetation.grass_cover_fraction, 4),
        "bare_ground_fraction": rounded(world.vegetation.bare_ground_fraction, 4),
        "potential_biomass_kg_m2": rounded(world.vegetation.potential_biomass_kg_m2, 2),
        "vegetation_flammability": rounded(world.vegetation.flammability, 4),
        "biome_code": integers(world.vegetation.biome_code),
        "lake_fishing_entitlement_kg_per_year": rounded(
            fishing_entitlements["lake"], 3
        ),
        "coastal_fishing_entitlement_kg_per_year": rounded(
            fishing_entitlements["coastal"], 3
        ),
        "river_fishing_entitlement_kg_per_year": rounded(
            fishing_entitlements["river"], 3
        ),
        "river_fishing_reach_count": integers(fishing_access_counts["river"]),
        "secondary_river_fishing_entitlement_kg_per_year": rounded(fishing_entitlements["secondary_river"], 3),
        "floodplain_fishing_entitlement_kg_per_year": rounded(fishing_entitlements["floodplain"], 3),
        "estuary_fishing_entitlement_kg_per_year": rounded(fishing_entitlements["estuary"], 3),
        "secondary_river_fishing_reach_count": integers(fishing_access_counts["secondary_river"]),
        "floodplain_fishing_resource_count": integers(fishing_access_counts["floodplain"]),
        "estuary_fishing_resource_count": integers(fishing_access_counts["estuary"]),
    }
    climate = world.climate
    columns = data["cell_columns"]
    if world.config.climate.ocean_currents.enabled:
        for name in (
            "ocean_current_u_ms", "ocean_current_v_ms", "ocean_current_speed_ms",
            "ocean_sst_anomaly_c", "ocean_current_temperature_effect_c",
            "ocean_gyre_streamfunction",
        ):
            columns[name] = rounded(getattr(climate, name).astype(np.float64), 4)
        columns["ocean_basin_id"] = integers(climate.ocean_basin_id)
    if world.config.climate.seasonal_winds.enabled:
        for name in ("seasonal_wind_x", "seasonal_wind_y", "seasonal_upwelling_index"):
            values = np.moveaxis(getattr(climate, name), 0, -1).reshape(h * w, 4)
            columns[name] = np.round(values.astype(np.float64), 4).tolist()
        columns["annual_upwelling_index"] = rounded(climate.annual_upwelling_index.astype(np.float64), 4)

    data["cell_columns"]["shore_dry_land_fraction"] = rounded(
        world.food_production_potential.dry_land_fraction, 4)
    for name, values in world.food_production_potential.land_capability_fractions.items():
        data["cell_columns"][f"land_capability_{name}_fraction"] = rounded(values, 4)
    for category, potential in world.food_production_potential.by_category.items():
        prefix = f"{category}_food_potential"
        data["cell_columns"].update({
            f"{prefix}_yield_kg_per_ha_year": rounded(potential.realized_yield_kg_per_ha_year, 2),
            f"{prefix}_temperature_suitability": rounded(potential.temperature_suitability, 4),
            f"{prefix}_growing_season_suitability": rounded(potential.growing_season_suitability, 4),
            f"{prefix}_moisture_suitability": rounded(potential.moisture_suitability, 4),
            f"{prefix}_nutrient_suitability": rounded(potential.nutrient_suitability, 4),
            f"{prefix}_slope_suitability": rounded(potential.slope_suitability, 4),
            f"{prefix}_waterlogging_suitability": rounded(potential.waterlogging_suitability, 4),
            f"{prefix}_salinity_suitability": rounded(potential.salinity_suitability, 4),
            f"{prefix}_limiting_factor_code": integers(potential.limiting_factor_code),
        })
    for resource_id, values in resources.by_resource.items():
        data["cell_columns"][f"resource_potential_{resource_id}"] = rounded(values, 4)
    # Stage signals the resource panel quotes for access, so the viewer need not re-derive them.
    signals = world.resource_signals()
    for signal_id in EXPORTED_RESOURCE_SIGNALS:
        data["cell_columns"][f"resource_signal_{signal_id}"] = rounded(signals[signal_id], 4)
    from .geographic_features import extract_geographic_features
    from .overworld_names import generate_overworld_names

    catalogue = extract_geographic_features(world)
    data["geographic_features"] = catalogue.export()
    data["overworld_names"] = generate_overworld_names(world, catalogue)
    data["cell_columns"]["landmass_feature_index"] = integers(catalogue.landmass_index)
    data["cell_columns"]["ocean_feature_index"] = integers(catalogue.ocean_index)
    data["cell_columns"]["sea_feature_index"] = integers(catalogue.sea_index)
    data["cell_columns"]["mountain_feature_index"] = integers(catalogue.mountain_index)
    data["cell_columns"]["region_feature_index"] = integers(catalogue.region_index)
    ecology = world.ecological_features
    if ecology is not None:
        data["ecological_features"] = {
            "package_version": ecology.package_version,
            "interpretation": ecology.interpretation,
            "features": [asdict(feature) for feature in ecology.features],
            "geothermal_candidates": [asdict(candidate) for candidate in ecology.geothermal_candidates],
            "lithothermes_landmass_id": ecology.lithothermes_landmass_id,
        }
        for name in ("giganticus_presence", "aeroraptor_presence", "stranding_likelihood"):
            data["cell_columns"][f"ecology_{name}"] = rounded(getattr(ecology, name), 4)
        for name in ("lithothermes_eligible", "lithothermes_range", "lithothermes_presence",
                     "glyptoryctes_presence", "lithothermes_predation_exposure"):
            data["cell_columns"][f"ecology_{name}"] = rounded(getattr(ecology, name), 4)
    volcanism = world.volcanism
    if volcanism is not None:
        data["volcanism"] = {
            "package_version": volcanism.package_version,
            "interpretation": volcanism.interpretation,
            "volcanic_systems": [asdict(site) for site in volcanism.volcanic_systems],
            "hydrothermal_complexes": [asdict(site) for site in volcanism.hydrothermal_complexes],
        }
        for name in ("volcanic_potential", "hydrothermal_potential", "hydrothermal_heat",
                     "hydrothermal_recharge", "hydrothermal_circulation"):
            data["cell_columns"][name] = rounded(getattr(volcanism, name), 4)
    data["rule_parameters"] = all_rule_parameters()
    data["model_atlas"] = atlas_to_dict(set(data["cell_columns"]))
    return data


def compact_ocean_columns(data: dict) -> dict:
    """Omit repeated ocean values from display columns on disk.

    The mask is the existing surface-class raster (0 = ocean). Only columns
    whose ocean entries are identical are eligible, so their exact values can
    be restored without inventing data. Parent-refinement inputs remain dense.
    """
    columns = data["cell_columns"]
    surface = columns["surface_class_code"]
    ocean = [i for i, code in enumerate(surface) if code == 0]
    non_ocean = [i for i, code in enumerate(surface) if code != 0]
    if not ocean or not non_ocean:
        return data
    parent_columns = {
        "elevation_m", "filled_elevation_m", "downstream_x", "downstream_y",
        "discharge_m3_s", "lake_id", "surface_class_code", "enclosed_basin_id",
        "watershed_id", "flow_accumulation_cells", "local_runoff_mm",
        "annual_temperature_c", "seasonal_temperature_amplitude_c",
        "seasonal_precipitation_mm", "seasonal_discharge_m3_s",
        "seasonal_local_runoff_mm", "seasonal_temperature_c", "seasonal_rain_mm",
        "seasonal_snow_mm", "seasonal_snowmelt_mm",
        "seasonal_evapotranspiration_mm", "seasonal_snow_storage_end_mm",
        "seasonal_groundwater_storage_end_mm", "seasonal_proxy_melt_mm",
    }
    sparse = {}
    for name, values in list(columns.items()):
        if name in parent_columns or len(values) != len(surface):
            continue
        ocean_value = values[ocean[0]]
        if not all(values[i] == ocean_value for i in ocean):
            continue
        # Short or nearly all-land columns are cheaper in their original form.
        if len(ocean) < len(surface) // 5:
            continue
        sparse[name] = {"ocean_value": ocean_value,
                        "values": [values[i] for i in non_ocean]}
        del columns[name]
    if sparse:
        data["sparse_cell_columns"] = sparse
    return data


def export_world(world: World, path: Path) -> float:
    started = perf_counter()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = world_to_dict(world)
    from .dossier import dossier_from_export

    (path.parent / "dracotheuthis.json").write_text(
        json.dumps(dossier_from_export(data), separators=(",", ":"), allow_nan=False), encoding="utf-8")
    from .fieldbook import fieldbook_from_export

    (path.parent / "fieldbook.json").write_text(
        json.dumps(fieldbook_from_export(data), separators=(",", ":"), allow_nan=False), encoding="utf-8")
    # Small parent input for lazy regional requests; values match the displayed
    # coarse export exactly, including its elevation rounding.
    regional_parent = {key: data[key] for key in (
        "seed", "generator_version", "width_km", "height_km", "grid_width", "grid_height",
        "sea_level_m", "config", "layer_seeds", "shore_land_fraction",
    )}
    regional_parent["cell_columns"] = {"elevation_m": data["cell_columns"]["elevation_m"]}
    regional_parent["cell_columns"]["shore_dry_land_fraction"] = (
        world.food_production_potential.dry_land_fraction.ravel().tolist())
    regional_parent["cell_columns"].update({key: data["cell_columns"][key] for key in (
        "filled_elevation_m", "downstream_x", "downstream_y", "discharge_m3_s", "lake_id",
        "surface_class_code", "enclosed_basin_id",
        "watershed_id",
        "flow_accumulation_cells",
        "local_runoff_mm", "annual_temperature_c", "seasonal_temperature_amplitude_c",
        "seasonal_precipitation_mm", "seasonal_discharge_m3_s",
        "seasonal_local_runoff_mm", "seasonal_temperature_c", "seasonal_rain_mm",
        "seasonal_snow_mm", "seasonal_snowmelt_mm",
        "seasonal_evapotranspiration_mm", "seasonal_snow_storage_end_mm",
        "seasonal_groundwater_storage_end_mm", "seasonal_proxy_melt_mm",
    )})
    # Local mineral soil reads regional geology and climate as guidance; these
    # indices are not conserved quantities and display precision is sufficient.
    regional_parent["cell_columns"].update({key: data["cell_columns"][key] for key in (
        "lithology_code", "chemical_weatherability", "bedrock_hardness",
        "fracture_permeability", "base_cation_supply", "carbonate_fraction",
        "clay_yield", "annual_precipitation_mm", "soil_depth_m",
        "slope_m_per_km",
    )})
    regional_parent["cell_columns"]["salinity"] = world.soil.salinity.ravel().tolist()
    regional_parent["cell_columns"]["mineral_nutrient_supply"] = (
        world.soil.mineral_nutrient_supply.ravel().tolist())
    regional_parent["cell_columns"]["waterlogging_fraction"] = (
        world.soil.waterlogging_fraction.ravel().tolist())
    # Regional water budgets use unrounded model volumes, unlike the display
    # columns in world.json. Rounding seasonal Q before routing can break
    # conservation at a shared parent edge.
    for name in ("local_runoff_mm", "discharge_m3_s"):
        regional_parent["cell_columns"][name] = getattr(world.hydrology, name).ravel().tolist()
    for name in ("seasonal_discharge_m3_s", "seasonal_local_runoff_mm",
                 "seasonal_temperature_c", "seasonal_rain_mm", "seasonal_snow_mm",
                 "seasonal_snowmelt_mm", "seasonal_evapotranspiration_mm",
                 "seasonal_snow_storage_end_mm", "seasonal_groundwater_storage_end_mm",
                 "seasonal_proxy_melt_mm"):
        regional_parent["cell_columns"][name] = np.moveaxis(
            getattr(world.hydrology, name), 0, -1).reshape(
                world.topology.grid_height * world.topology.grid_width, 4).tolist()
    regional_parent["cell_columns"]["seasonal_precipitation_mm"] = np.moveaxis(
        world.climate.seasonal_precipitation_mm, 0, -1).reshape(
            world.topology.grid_height * world.topology.grid_width, 4).tolist()
    regional_parent["seasonal_budget_maximum_error_mm"] = (
        world.hydrology.seasonal_budget_maximum_error_mm)
    regional_parent["river_nodes"] = data["river_nodes"]
    regional_parent["river_segments"] = data["river_segments"]
    regional_parent["river_contract"] = data["river_contract"]
    regional_parent["lakes"] = data["lakes"]
    regional_parent["enclosed_basins"] = data["enclosed_basins"]
    food_inputs = compact_ocean_columns(food_inputs_export(data))
    compact_ocean_columns(data)
    # Write the derived input before the world export. The server checks their
    # seed and modification times together when opening a food trace.
    (path.parent / FOOD_INPUTS_FILENAME).write_text(
        json.dumps(food_inputs, separators=(",", ":")), encoding="utf-8")
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    (path.parent / "regional_parent.json").write_text(
        json.dumps(regional_parent, separators=(",", ":")), encoding="utf-8")
    elapsed = perf_counter() - started
    world.timings["json_export_seconds"] = elapsed
    return elapsed


def parse_world_args(argv: list[str] | None = None) -> argparse.Namespace:
    config_parser = argparse.ArgumentParser(add_help=False)
    config_parser.add_argument("--config", type=Path)
    config_args, _ = config_parser.parse_known_args(argv)

    settings = {}
    if config_args.config is not None:
        with config_args.config.open("rb") as config_file:
            document = tomllib.load(config_file)
        if "world" not in document or not isinstance(document["world"], dict):
            config_parser.error("config must contain a [world] table")
        unknown_tables = set(document) - {"world", "population", "settlements", "climate"}
        if unknown_tables:
            config_parser.error(f"unknown config table(s): {', '.join(sorted(unknown_tables))}")
        settings = document

    fields = {
        "world": {
            "seed": (int, 12345),
            "width_km": (float, 8000),
            "height_km": (float, 5000),
            "grid_width": (int, 320),
            "grid_height": (int, 200),
            "plates": (int, 22),
            "plate_warp_strength": (float, 0.18),
        },
        "population": {
            "fraction_of_support": (float, 0.2),
            "urban_share": (float, 0.08),
            "rural_centre_share": (float, 0.01),
        },
        "settlements": {
            "snapshot_seed": (int, 1),
            "centre_concentration": (float, 0.5),
            "minimum_mapped_population": (float, 500),
            "persistence_strength": (float, 0.25),
        },
    }

    parser = argparse.ArgumentParser(description="Generate a deterministic cylindrical geology world")
    parser.add_argument("--config", type=Path, help="TOML file with world, population, settlement, and climate settings")
    for table, table_fields in fields.items():
        section = settings.get(table, {})
        if not isinstance(section, dict):
            parser.error(f"[{table}] must be a table")
        unknown = set(section) - set(table_fields)
        if unknown:
            parser.error(f"unknown {table} setting(s): {', '.join(sorted(unknown))}")
        for name, (value_type, fallback) in table_fields.items():
            value = section.get(name, fallback)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or (
                value_type is int and not isinstance(value, int)
            ):
                parser.error(f"invalid value for {name} in [{table}]: {value!r}")
            env_name = f"WORLD_{name.upper()}"
            default = os.environ.get(env_name, value_type(value))
            parser.add_argument(f"--{name.replace('_', '-')}", type=value_type, default=default)
    parser.add_argument("--output", type=Path, default=Path("output/world.json"))
    features = {"ocean_currents": OceanCurrentsConfig(), "seasonal_winds": SeasonalWindsConfig()}
    climate = settings.get("climate", {})
    if not isinstance(climate, dict):
        parser.error("[climate] must be a table")
    unknown = set(climate) - set(features)
    if unknown:
        parser.error(f"unknown climate setting(s): {', '.join(sorted(unknown))}")
    for name, defaults in features.items():
        table = f"climate.{name}"
        section = climate.get(name, {})
        if not isinstance(section, dict):
            parser.error(f"[{table}] must be a table")
        parameters = asdict(defaults)
        for key, value in section.items():
            if key not in parameters:
                parser.error(f"unknown [{table}] setting: {key}")
            expected = type(parameters[key])
            accepted = (int, float) if expected is float else (expected,)
            if type(value) not in accepted:
                parser.error(f"invalid value for {key} in [{table}]: {value!r}")
        feature = replace(defaults, **section)
        try:
            feature.validate()
        except ValueError as error:
            parser.error(f"[{table}] {error}")
        features[name] = feature
        parser.add_argument(
            f"--{name.replace('_', '-')}", action=argparse.BooleanOptionalAction,
            default=feature.enabled, help=f"enable or disable {name.replace('_', ' ')}",
        )
    args = parser.parse_args(argv)
    args.climate = ClimateConfig(
        ocean_currents=replace(features["ocean_currents"], enabled=args.ocean_currents),
        seasonal_winds=replace(features["seasonal_winds"], enabled=args.seasonal_winds),
    )
    return args


def main() -> None:
    args = parse_world_args()
    config = WorldConfig(
        seed=args.seed, width_km=args.width_km, height_km=args.height_km,
        grid_width=args.grid_width, grid_height=args.grid_height,
        climate=args.climate,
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
    world = generate_world(config=config)
    export_time = export_world(world, args.output)
    print(json.dumps({**world.summary(), "timings": {**world.timings, "json_export_seconds": export_time}}, indent=2))


if __name__ == "__main__":
    main()
