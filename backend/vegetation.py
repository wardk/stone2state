from __future__ import annotations

import numpy as np

from .generation_result import StageContract, timed_generation

from .surface_classes import SURFACE_LAND
from .world import ClimateLayer, HydrologyLayer, SoilLayer, VegetationLayer, VegetationConfig


BIOME_NAMES = (
    "open_water",
    "polar_desert",
    "tundra",
    "alpine_tundra",
    "cold_desert",
    "temperate_desert",
    "hot_desert",
    "cold_steppe",
    "temperate_grassland",
    "tropical_savanna",
    "boreal_forest",
    "temperate_woodland",
    "temperate_forest",
    "tropical_dry_forest",
    "tropical_rainforest",
    "wetland",
)


def _monthly_temperature(mean: np.ndarray, amplitude: np.ndarray, month: int) -> np.ndarray:
    """Representative monthly temperature; hemisphere phase does not affect counts."""
    return mean + amplitude * np.cos(2.0 * np.pi * (month - 6) / 12.0)


CONTRACT = StageContract(
    "vegetation",
    produces=("vegetation",),
    reads=(
        "climate.annual_precipitation_mm", "climate.annual_temperature_c",
        "climate.seasonal_precipitation_mm", "climate.seasonal_temperature_amplitude_c",
        "elevation.elevation_m",
        "hydrology.geomorphic_floodplain_fraction", "hydrology.perenniality_index",
        "hydrology.secondary_channel_area_km2", "hydrology.surface_class_code",
        "soil.available_water_capacity_mm", "soil.mineral_nutrient_supply", "soil.ph", "soil.salinity",
        "soil.soil_depth_m", "soil.waterlogging_fraction",
    ),
    source="backend.vegetation.generate_vegetation",
)


def generate_vegetation(
    config: VegetationConfig,
    elevation_m: np.ndarray,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    soil: SoilLayer,
    rng: np.random.Generator,
    *,
    cell_area_km2: float,
    productivity_variation: np.ndarray | None = None,
) -> VegetationLayer:
    """Derive potential natural vegetation without feeding back into parent layers."""
    vegetation = config
    terrestrial = hydrology.surface_class_code == SURFACE_LAND

    monthly = np.stack([
        _monthly_temperature(
            climate.annual_temperature_c,
            climate.seasonal_temperature_amplitude_c,
            month,
        )
        for month in range(12)
    ])
    growing_season = np.mean(
        monthly >= vegetation.minimum_growing_temperature_c, axis=0
    )

    warm = np.clip((climate.annual_temperature_c + 8.0) / 32.0, 0.0, 1.0)
    heat_load = np.clip((climate.annual_temperature_c + 5.0) / 30.0, 0.0, 1.0)
    potential_evaporation_mm = 260.0 + 1250.0 * heat_load + 18.0 * climate.seasonal_temperature_amplitude_c
    climatic_moisture = climate.annual_precipitation_mm / np.maximum(
        climate.annual_precipitation_mm + potential_evaporation_mm, 1.0
    )
    seasonal_reliability = np.min(climate.seasonal_precipitation_mm, axis=0) / np.maximum(
        np.mean(climate.seasonal_precipitation_mm, axis=0), 1.0
    )
    soil_buffer = np.clip(soil.available_water_capacity_mm / 260.0, 0.0, 1.0)
    # River routing is cell-to-cell, but riparian vegetation occupies only a
    # sub-grid share of each cell.  Raw flow accumulation is therefore not a
    # suitable cell-wide moisture bonus: on smooth slopes, single-receiver
    # routing can alternate receiving cells and imprint that lattice on biome
    # classes.  Use modeled channel/floodplain area and low-season reliability
    # instead, so incidental drainage paths have no vegetation-scale effect.
    channel_fraction = np.clip(
        hydrology.secondary_channel_area_km2 / cell_area_km2,
        0.0,
        0.05,
    )
    riparian_fraction = np.clip(
        hydrology.geomorphic_floodplain_fraction + channel_fraction,
        0.0,
        0.35,
    )
    riparian_bonus = (
        0.10
        * np.sqrt(riparian_fraction)
        * np.clip(hydrology.perenniality_index, 0.0, 1.0)
    )
    moisture = np.clip(
        0.66 * climatic_moisture
        + 0.18 * soil_buffer
        + 0.10 * seasonal_reliability
        + riparian_bonus
        - 0.18 * soil.salinity,
        0.0,
        1.0,
    )

    ph_suitability = np.clip(1.0 - np.abs(soil.ph - 6.5) / 3.2, 0.0, 1.0)
    depth_suitability = np.clip(soil.soil_depth_m / 1.2, 0.0, 1.0)
    nutrient = np.clip(
        0.58 * soil.mineral_nutrient_supply
        + 0.24 * ph_suitability
        + 0.18 * depth_suitability
        - 0.25 * soil.salinity,
        0.0,
        1.0,
    )

    thermal_growth = np.clip((climate.annual_temperature_c + 6.0) / 24.0, 0.0, 1.0)
    stress = (1.0 - 0.55 * soil.waterlogging_fraction) * (1.0 - 0.80 * soil.salinity)
    productivity = vegetation.maximum_productivity_kg_m2_year * (
        growing_season * thermal_growth * np.sqrt(moisture * nutrient) * stress
    )
    # Low-amplitude, seeded heterogeneity prevents implausibly uniform vegetation
    # inside otherwise identical coarse cells without changing biome-scale causes.
    productivity *= (rng.uniform(0.94, 1.06, productivity.shape)
                     if productivity_variation is None else productivity_variation)
    productivity = np.clip(productivity, 0.0, vegetation.maximum_productivity_kg_m2_year)

    tree_climate = np.clip(
        (climate.annual_temperature_c - vegetation.tree_establishment_temperature_c) / 12.0,
        0.0,
        1.0,
    )
    tree_water = np.clip(
        (moisture - vegetation.tree_establishment_moisture) / 0.34, 0.0, 1.0
    )
    tree = np.clip(tree_climate * tree_water * (0.45 + 0.55 * nutrient), 0.0, 0.94)
    cold_tree = np.clip((climate.annual_temperature_c + 9.0) / 12.0, 0.0, 1.0)
    tree = np.maximum(tree, cold_tree * np.clip((moisture - 0.34) / 0.30, 0.0, 1.0) * 0.72)
    tree *= 1.0 - 0.70 * soil.waterlogging_fraction

    herb_capacity = np.clip(productivity / 1.1, 0.0, 1.0)
    grass = herb_capacity * np.clip(1.15 - tree - 0.45 * soil.waterlogging_fraction, 0.0, 1.0)
    shrub = np.clip(
        (0.18 + 0.52 * (1.0 - moisture))
        * growing_season
        * (1.0 - tree)
        * np.clip(productivity / 0.65, 0.0, 1.0),
        0.0,
        0.72,
    )
    total_cover = np.clip(tree + grass + shrub, 0.0, 1.0)
    scale = np.maximum(tree + grass + shrub, 1.0)
    tree, grass, shrub = tree / scale, grass / scale, shrub / scale
    bare = 1.0 - total_cover

    biomass = productivity * (
        1.8 + 9.0 * tree + 2.8 * shrub + 1.1 * grass
    )
    dryness = np.clip(1.0 - moisture, 0.0, 1.0)
    flammability = np.clip(
        total_cover * dryness * (0.35 + 0.65 * warm) * (1.0 - 0.75 * soil.waterlogging_fraction),
        0.0,
        1.0,
    )

    temperature = climate.annual_temperature_c
    biome = np.full(temperature.shape, BIOME_NAMES.index("temperate_grassland"), dtype=np.int16)
    biome[temperature < -8.0] = BIOME_NAMES.index("polar_desert")
    biome[(temperature >= -8.0) & (temperature < 1.5)] = BIOME_NAMES.index("tundra")
    biome[(elevation_m > 2800.0) & (temperature < 7.0)] = BIOME_NAMES.index("alpine_tundra")
    biome[(temperature < 7.0) & (moisture < 0.30)] = BIOME_NAMES.index("cold_desert")
    biome[(temperature >= 7.0) & (temperature < 19.0) & (moisture < 0.27)] = BIOME_NAMES.index("temperate_desert")
    biome[(temperature >= 19.0) & (moisture < 0.27)] = BIOME_NAMES.index("hot_desert")
    biome[(temperature < 7.0) & (moisture >= 0.30) & (moisture < 0.43)] = BIOME_NAMES.index("cold_steppe")
    biome[(temperature >= 18.0) & (moisture >= 0.27) & (tree < 0.38)] = BIOME_NAMES.index("tropical_savanna")
    biome[(temperature < 7.0) & (moisture >= 0.43) & (tree >= 0.20)] = BIOME_NAMES.index("boreal_forest")
    biome[(temperature >= 7.0) & (temperature < 18.0) & (tree >= 0.18) & (tree < 0.52)] = BIOME_NAMES.index("temperate_woodland")
    biome[(temperature >= 7.0) & (temperature < 18.0) & (tree >= 0.52)] = BIOME_NAMES.index("temperate_forest")
    biome[(temperature >= 18.0) & (tree >= 0.38) & (moisture < 0.62)] = BIOME_NAMES.index("tropical_dry_forest")
    biome[(temperature >= 18.0) & (tree >= 0.38) & (moisture >= 0.62)] = BIOME_NAMES.index("tropical_rainforest")
    biome[terrestrial & (soil.waterlogging_fraction > 0.62) & (moisture > 0.48)] = BIOME_NAMES.index("wetland")
    # Thermal treelines override moisture classes at climatic extremes.
    biome[terrestrial & (elevation_m > 2800.0) & (temperature < 7.0)] = BIOME_NAMES.index("alpine_tundra")
    biome[terrestrial & (temperature >= -8.0) & (temperature < 1.5)] = BIOME_NAMES.index("tundra")
    biome[terrestrial & (temperature < -8.0)] = BIOME_NAMES.index("polar_desert")

    for field in (growing_season, moisture, nutrient, productivity, tree, shrub, grass, biomass, flammability):
        field[~terrestrial] = 0.0
    bare[~terrestrial] = 0.0
    biome[~terrestrial] = BIOME_NAMES.index("open_water")

    return VegetationLayer(
        growing_season_fraction=growing_season,
        moisture_availability=moisture,
        nutrient_availability=nutrient,
        potential_productivity_kg_m2_year=productivity,
        tree_cover_fraction=tree,
        shrub_cover_fraction=shrub,
        grass_cover_fraction=grass,
        bare_ground_fraction=bare,
        potential_biomass_kg_m2=biomass,
        flammability=flammability,
        biome_code=biome,
        biome_names=BIOME_NAMES,
    )


build_vegetation = timed_generation("vegetation_generation_seconds")(generate_vegetation)
