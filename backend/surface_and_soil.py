"""Generate routed surface material and mineral soil from the landscape."""

from __future__ import annotations

import heapq

import numpy as np

from .generation_result import RuleParameter, StageContract, timed_generation

from .landscape_foundation import LITHOLOGY, LITHOLOGY_TEXTURES
from .world import (
    BedrockLayer, ClimateLayer, ElevationLayer, HydrologyLayer, SoilLayer,
    SurfaceAndSoilLayer, SurfaceLayer, SurfaceAndSoilConfig,
)
from .surface_classes import SURFACE_LAKE, SURFACE_OCEAN


PARENT_MATERIAL_NAMES = (
    "submerged_bedrock",
    "exposed_bedrock",
    "residual_regolith",
    "colluvium",
    "alluvium",
    "floodplain",
    "lacustrine_sediment",
    "volcanic_deposit",
)
PARENT = {name: index for index, name in enumerate(PARENT_MATERIAL_NAMES)}

# Ordered parent-material rules (later rules override earlier ones); see RULE_PARAMETERS.
EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM = 38.0
COLLUVIUM_MIN_SLOPE_M_PER_KM = 20.0
ALLUVIUM_MIN_DEPOSITION_INDEX = 0.12
ALLUVIUM_MAX_SLOPE_M_PER_KM = 12.0
ALLUVIUM_MIN_FLOW_CONCENTRATION = 0.32

DRAINAGE_NAMES = ("none", "very_poor", "poor", "moderate", "well", "excessive")
SOIL_CLASS_NAMES = (
    "none",
    "subaqueous",
    "shallow_rocky",
    "colluvial",
    "alluvial",
    "lacustrine",
    "volcanic",
    "calcareous",
    "leached_acidic",
    "saline_basin",
    "deep_residual",
    "residual",
    "floodplain_mosaic",
)


def _source_order(land: np.ndarray, downstream_x: np.ndarray, downstream_y: np.ndarray) -> list[tuple[int, int]]:
    upstream = np.zeros(land.shape, dtype=np.int32)
    for y, x in np.argwhere(land):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            upstream[dy, dx] += 1
    queue = [(int(y), int(x)) for y, x in np.argwhere(land & (upstream == 0))]
    heapq.heapify(queue)
    result: list[tuple[int, int]] = []
    while queue:
        y, x = heapq.heappop(queue)
        result.append((x, y))
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            upstream[dy, dx] -= 1
            if upstream[dy, dx] == 0:
                heapq.heappush(queue, (dy, dx))
    if len(result) != int(np.count_nonzero(land)):
        raise ValueError("Cannot route sediment through cyclic drainage")
    return result


def _sediment_and_parent_material(
    config: SurfaceAndSoilConfig,
    elevation_m: np.ndarray,
    lithology_code: np.ndarray,
    weatherability: np.ndarray,
    hardness: np.ndarray,
    slope: np.ndarray,
    hydrology: HydrologyLayer,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    land = hydrology.surface_class_code != SURFACE_OCEAN
    precipitation_factor = np.clip(hydrology.local_runoff_mm / 900.0, 0.05, 2.0)
    relief_factor = slope / (slope + 18.0)
    erosion = np.where(
        land,
        np.clip((0.25 + weatherability) * (1.15 - 0.55 * hardness) * precipitation_factor * relief_factor, 0.0, 1.0),
        0.0,
    )
    lake = hydrology.surface_class_code == SURFACE_LAKE
    erosion[lake] = 0.0
    source = erosion * config.sediment_mobility
    load = np.zeros(elevation_m.shape, dtype=float)
    deposited = np.zeros(elevation_m.shape, dtype=float)
    accumulation = hydrology.flow_accumulation_cells.astype(float)
    accumulation_scale = np.log1p(accumulation) / max(float(np.max(np.log1p(accumulation))), 1e-9)
    order = _source_order(land, hydrology.downstream_x, hydrology.downstream_y)
    for x, y in order:
        total = load[y, x] + source[y, x]
        flatness = float(np.exp(-slope[y, x] / 12.0))
        fraction = 0.03 + 0.30 * flatness * accumulation_scale[y, x]
        if lake[y, x]:
            fraction = max(fraction, 0.72)
        fraction = min(float(fraction), 0.85)
        deposited[y, x] = total * fraction
        remainder = total - deposited[y, x]
        dx, dy = int(hydrology.downstream_x[y, x]), int(hydrology.downstream_y[y, x])
        if dx >= 0 and dy >= 0 and land[dy, dx]:
            load[dy, dx] += remainder
    flux_scale = max(float(np.max(np.log1p(load))), 1e-9)
    deposition_scale = max(float(np.max(np.log1p(deposited))), 1e-9)
    flux_index = np.log1p(load) / flux_scale
    deposition_index = np.log1p(deposited) / deposition_scale

    parent = np.full(elevation_m.shape, PARENT["residual_regolith"], dtype=np.int16)
    parent[~land] = PARENT["submerged_bedrock"]
    parent[land & (slope > EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM)] = PARENT["exposed_bedrock"]
    parent[
        land & (slope > COLLUVIUM_MIN_SLOPE_M_PER_KM) & (slope <= EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM)
    ] = PARENT["colluvium"]
    volcanic = np.isin(lithology_code, (LITHOLOGY["felsic_volcanic"], LITHOLOGY["mafic_volcanic"]))
    # Volcanic deposits are retained on ground too gentle for colluvium.
    parent[land & volcanic & (slope <= COLLUVIUM_MIN_SLOPE_M_PER_KM)] = PARENT["volcanic_deposit"]
    depositional = (
        land & (deposition_index > ALLUVIUM_MIN_DEPOSITION_INDEX) & (slope < ALLUVIUM_MAX_SLOPE_M_PER_KM)
        & (accumulation_scale > ALLUVIUM_MIN_FLOW_CONCENTRATION)
    )
    parent[depositional] = PARENT["alluvium"]
    # Hydrology owns the physical floodplain classification; geology consumes it.
    parent[land & (hydrology.geomorphic_floodplain_fraction > 0.0)] = PARENT["floodplain"]
    parent[lake] = PARENT["lacustrine_sediment"]
    return erosion, flux_index, deposition_index, accumulation_scale, parent


def _soil_layer(
    config: SurfaceAndSoilConfig,
    elevation_m: np.ndarray,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    lithology_code: np.ndarray,
    parent_material_code: np.ndarray,
    slope: np.ndarray,
    erosion_potential: np.ndarray,
    deposition_index: np.ndarray,
    fracture_permeability: np.ndarray,
    base_cation_supply: np.ndarray,
    carbonate_fraction: np.ndarray,
    clay_yield: np.ndarray,
) -> SoilLayer:
    land = hydrology.surface_class_code != SURFACE_OCEAN
    lake = hydrology.surface_class_code == SURFACE_LAKE
    shape = elevation_m.shape
    sand = np.zeros(shape, dtype=float)
    silt = np.zeros(shape, dtype=float)
    clay = np.zeros(shape, dtype=float)
    for name, code in LITHOLOGY.items():
        texture = LITHOLOGY_TEXTURES[name]
        mask = lithology_code == code
        sand[mask], silt[mask], clay[mask] = texture

    alluvial = parent_material_code == PARENT["alluvium"]
    floodplain_fraction = np.clip(hydrology.geomorphic_floodplain_fraction, 0.0, 1.0)
    lacustrine = parent_material_code == PARENT["lacustrine_sediment"]
    colluvial = parent_material_code == PARENT["colluvium"]
    volcanic = parent_material_code == PARENT["volcanic_deposit"]
    sand[alluvial], silt[alluvial], clay[alluvial] = 0.30, 0.48, 0.22
    # Floodplains occupy sub-grid fractions. Blend only that portion toward
    # alluvial texture instead of replacing the whole cell's mineral character.
    sand = sand * (1.0 - floodplain_fraction) + 0.30 * floodplain_fraction
    silt = silt * (1.0 - floodplain_fraction) + 0.48 * floodplain_fraction
    clay = clay * (1.0 - floodplain_fraction) + 0.22 * floodplain_fraction
    sand[lacustrine], silt[lacustrine], clay[lacustrine] = 0.10, 0.42, 0.48
    sand[colluvial] += 0.12
    silt[colluvial] -= 0.07
    clay[colluvial] -= 0.05
    sand[volcanic], silt[volcanic], clay[volcanic] = 0.34, 0.30, 0.36
    texture_total = sand + silt + clay
    sand = np.divide(sand, texture_total, out=np.zeros_like(sand), where=texture_total > 0)
    silt = np.divide(silt, texture_total, out=np.zeros_like(silt), where=texture_total > 0)
    clay = np.divide(clay, texture_total, out=np.zeros_like(clay), where=texture_total > 0)

    temperature_factor = np.clip((climate.annual_temperature_c + 8.0) / 32.0, 0.0, 1.0)
    moisture_factor = np.clip(climate.annual_precipitation_mm / 1500.0, 0.05, 1.35)
    wettest_season = np.max(climate.seasonal_precipitation_mm, axis=0)
    precipitation_seasonality = np.clip(
        wettest_season / np.maximum(climate.annual_precipitation_mm, 1e-9) - 0.25,
        0.0,
        0.75,
    ) / 0.75
    moisture_reliability = 1.0 - 0.28 * precipitation_seasonality
    weathering = temperature_factor * moisture_factor * moisture_reliability
    stability = np.exp(-slope / 25.0) * (1.0 - 0.72 * erosion_potential)
    depth = 0.08 + config.weathering_depth_scale_m * weathering * stability
    depth += config.alluvial_depth_scale_m * deposition_index
    depth += (
        config.alluvial_depth_scale_m
        * floodplain_fraction
        * (0.25 + 0.75 * deposition_index)
    )
    depth[parent_material_code == PARENT["exposed_bedrock"]] *= 0.18
    depth[colluvial] = np.maximum(depth[colluvial], 0.30 + 0.8 * deposition_index[colluvial])
    depth[lacustrine] = np.maximum(depth[lacustrine], 1.0 + 2.0 * deposition_index[lacustrine])
    depth = np.clip(depth, 0.0, config.maximum_soil_depth_m)
    depth[~land] = 0.0

    freeze_thaw = np.clip(
        (climate.seasonal_temperature_amplitude_c - np.abs(climate.annual_temperature_c)) / 12.0,
        0.0,
        1.0,
    )
    coarse = np.clip(
        0.08 + slope / 120.0 + 0.12 * freeze_thaw
        + 0.28 * (parent_material_code == PARENT["exposed_bedrock"]),
        0.02,
        0.75,
    )
    coarse[alluvial | lacustrine] *= 0.35
    coarse *= 1.0 - 0.65 * floodplain_fraction
    coarse[~land] = 0.0

    leaching = np.clip((climate.annual_precipitation_mm - 550.0) / 1900.0, 0.0, 1.0) * temperature_factor
    ph = np.clip(5.35 + 2.25 * carbonate_fraction + 0.85 * base_cation_supply - 1.35 * leaching, 3.8, 8.6)
    base_saturation = np.clip(0.18 + 0.72 * base_cation_supply + 0.35 * carbonate_fraction - 0.48 * leaching, 0.02, 1.0)
    nutrients = np.clip(0.12 + 0.70 * base_cation_supply + 0.22 * clay_yield + 0.18 * volcanic - 0.42 * leaching, 0.0, 1.0)

    permeability = np.clip(4.0 + 62.0 * sand + 35.0 * fracture_permeability - 42.0 * clay, 0.5, 110.0)
    permeability[lacustrine] *= 0.35
    awc_per_m = np.clip(45.0 + 150.0 * silt + 205.0 * clay - 35.0 * sand, 35.0, 260.0)
    available_water = depth * awc_per_m * (1.0 - 0.35 * coarse)

    accumulation = hydrology.flow_accumulation_cells.astype(float)
    topographic_wetness = np.log1p(accumulation) / max(float(np.max(np.log1p(accumulation))), 1e-9)
    annual_surplus = np.clip((climate.annual_precipitation_mm - 450.0) / 1500.0, 0.0, 1.0)
    wet_season_surplus = np.clip((wettest_season * 4.0 - 500.0) / 1600.0, 0.0, 1.0)
    climate_surplus = 0.65 * annual_surplus + 0.35 * wet_season_surplus
    waterlogging = np.clip(
        climate_surplus * np.exp(-slope / 9.0) * (0.35 + 0.75 * topographic_wetness) * (1.25 - permeability / 140.0),
        0.0,
        1.0,
    )
    waterlogging[lake] = 1.0
    waterlogging[~land] = 0.0
    drainage_score = np.clip(0.36 * (permeability / 60.0) + 0.34 * (slope / 25.0) + 0.30 * (1.0 - waterlogging), 0.0, 1.0)
    drainage = np.zeros(shape, dtype=np.int16)
    drainage[land & (drainage_score < 0.20)] = 1
    drainage[land & (drainage_score >= 0.20) & (drainage_score < 0.36)] = 2
    drainage[land & (drainage_score >= 0.36) & (drainage_score < 0.58)] = 3
    drainage[land & (drainage_score >= 0.58) & (drainage_score < 0.78)] = 4
    drainage[land & (drainage_score >= 0.78)] = 5
    drainage[lake] = 1

    aridity = np.clip((700.0 - climate.annual_precipitation_mm) / 650.0, 0.0, 1.0)
    salinity = np.clip(
        aridity * (0.75 + 0.25 * precipitation_seasonality)
        * (0.25 + 0.75 * (1.0 - drainage_score))
        * (0.35 + 0.65 * topographic_wetness),
        0.0,
        1.0,
    )
    salinity[~land | lake] = 0.0
    erosion_risk = np.clip(0.55 * erosion_potential + 0.30 * slope / (slope + 20.0) + 0.15 * (1.0 - depth / config.maximum_soil_depth_m), 0.0, 1.0)
    erosion_risk[~land | lake] = 0.0

    preservation = np.clip(0.30 + 0.45 * clay + 0.25 * silt + 0.35 * waterlogging - 0.25 * temperature_factor, 0.0, 1.0)
    carbon_capacity = np.clip(depth * (2.0 + 16.0 * preservation), 0.0, 65.0)
    carbon_capacity[~land] = 0.0

    soil_class = np.full(shape, 11, dtype=np.int16)
    soil_class[~land] = 0
    soil_class[lake] = 1
    soil_class[land & (depth < 0.28)] = 2
    soil_class[land & colluvial & (depth >= 0.28)] = 3
    soil_class[land & alluvial] = 4
    soil_class[land & lacustrine] = 5
    soil_class[land & volcanic & ~alluvial] = 6
    soil_class[land & (carbonate_fraction > 0.55) & ~alluvial & ~lake] = 7
    soil_class[land & (ph < 5.1) & (leaching > 0.45) & ~alluvial] = 8
    soil_class[land & (salinity > 0.52) & ~lake] = 9
    soil_class[land & (depth > 2.1) & (parent_material_code == PARENT["residual_regolith"])] = 10
    soil_class[land & (floodplain_fraction > 0.0) & (salinity <= 0.52)] = 12

    # Ocean cells have bedrock and a surface-material classification, but no
    # terrestrial mineral soil. Numeric zero is the explicit no-soil sentinel.
    for field in (
        sand, silt, clay, coarse, ph, base_saturation, nutrients, permeability,
        available_water, waterlogging, salinity, erosion_risk, carbon_capacity,
    ):
        field[~land] = 0.0

    return SoilLayer(
        soil_depth_m=depth,
        sand_fraction=sand,
        silt_fraction=silt,
        clay_fraction=clay,
        coarse_fragment_fraction=coarse,
        ph=ph,
        base_saturation=base_saturation,
        mineral_nutrient_supply=nutrients,
        permeability_mm_h=permeability,
        available_water_capacity_mm=available_water,
        drainage_code=drainage,
        drainage_names=DRAINAGE_NAMES,
        waterlogging_fraction=waterlogging,
        salinity=salinity,
        erosion_risk=erosion_risk,
        carbon_storage_capacity_kg_m2=carbon_capacity,
        soil_class_code=soil_class,
        soil_class_names=SOIL_CLASS_NAMES,
    )


RULE_PARAMETERS = (
    RuleParameter(
        "surface.exposed_bedrock_min_slope_m_per_km", "backend.surface_and_soil.EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM",
        "m/km", "Land steeper than this is exposed bedrock.",
    ),
    RuleParameter(
        "surface.colluvium_min_slope_m_per_km", "backend.surface_and_soil.COLLUVIUM_MIN_SLOPE_M_PER_KM", "m/km",
        "Land steeper than this, up to the exposed-bedrock slope, is colluvium; volcanic deposits need gentler ground.",
    ),
    RuleParameter(
        "surface.alluvium_min_deposition_index", "backend.surface_and_soil.ALLUVIUM_MIN_DEPOSITION_INDEX", "index",
        "Alluvium needs a world-normalized deposition index above this.",
    ),
    RuleParameter(
        "surface.alluvium_max_slope_m_per_km", "backend.surface_and_soil.ALLUVIUM_MAX_SLOPE_M_PER_KM", "m/km",
        "Alluvium needs slope below this.",
    ),
    RuleParameter(
        "surface.alluvium_min_flow_concentration", "backend.surface_and_soil.ALLUVIUM_MIN_FLOW_CONCENTRATION", "index",
        "Alluvium needs a routed-flow concentration index above this.",
    ),
)

CONTRACT = StageContract(
    "surface_and_soil",
    produces=("surface", "soil"),
    reads=(
        "bedrock.base_cation_supply", "bedrock.carbonate_fraction", "bedrock.chemical_weatherability",
        "bedrock.clay_yield", "bedrock.fracture_permeability", "bedrock.hardness", "bedrock.lithology_code",
                "climate.annual_precipitation_mm", "climate.annual_temperature_c",
        "climate.seasonal_precipitation_mm", "climate.seasonal_temperature_amplitude_c",
        "elevation.elevation_m", "elevation.slope_m_per_km",
        "hydrology.downstream_x", "hydrology.downstream_y", "hydrology.flow_accumulation_cells",
        "hydrology.geomorphic_floodplain_fraction", "hydrology.local_runoff_mm", "hydrology.surface_class_code",
    ),
    source="backend.surface_and_soil.generate_surface_and_soil",
)


def generate_surface_and_soil(
    config: SurfaceAndSoilConfig,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    bedrock: BedrockLayer,
) -> SurfaceAndSoilLayer:
    """Finish surface processes after hydrology, then derive mineral soil."""
    erosion, sediment_flux, deposition, flow_concentration, parent_material = _sediment_and_parent_material(
        config, elevation.elevation_m, bedrock.lithology_code, bedrock.chemical_weatherability,
        bedrock.hardness, elevation.slope_m_per_km, hydrology,
    )
    surface = SurfaceLayer(
        erosion_potential=erosion,
        sediment_flux_index=sediment_flux,
        deposition_index=deposition,
        flow_concentration_index=flow_concentration,
        parent_material_code=parent_material,
        parent_material_names=PARENT_MATERIAL_NAMES,
    )
    soil = _soil_layer(
        config, elevation.elevation_m, climate, hydrology, bedrock.lithology_code, parent_material,
        elevation.slope_m_per_km, erosion, deposition, bedrock.fracture_permeability,
        bedrock.base_cation_supply, bedrock.carbonate_fraction, bedrock.clay_yield,
    )
    return SurfaceAndSoilLayer(surface, soil)




build_surface_and_soil = timed_generation("surface_and_soil_generation_seconds")(generate_surface_and_soil)
