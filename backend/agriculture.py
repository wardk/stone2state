"""Deterministic, species-independent environmental food-production potential."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from .generation_result import StageContract, timed_generation

from .food import CellFoodEnvironment, FrozenDict
from .topology import CylindricalTopology
from .world import (
    ClimateLayer,
    FoodProductionPotential,
    FoodProductionPotentialLayer,
    ElevationLayer,
    HydrologyLayer,
    SoilLayer,
    TrapezoidResponse,
    VegetationLayer,
    World,
    WorldConfig,
    AgricultureConfig,
)
from .surface_classes import SURFACE_LAND
from .shore_land_fraction import RULE_VERSION as SHORE_FRACTION_RULE_VERSION, derive_shore_dry_land_fraction


LIMITING_FACTOR_NAMES = (
    "temperature",
    "growing_season",
    "moisture",
    "nutrient",
    "slope",
    "waterlogging",
    "salinity",
)

LIMITING_FACTOR_RELATIVE_TOLERANCE = 1e-9
LIMITING_FACTOR_ABSOLUTE_TOLERANCE = 1e-12

LAND_CAPABILITY_NAMES = (
    "cultivable_fields",
    "wet_ground",
    "marginal_upland",
    "orchard_ground",
    "unusable",
)


@dataclass(frozen=True)
class YieldCalculation:
    response_factors: Mapping[str, float]
    limiting_factors: tuple[str, ...]
    environment_factor: float
    gross_yield_kg_per_ha_year: float


def seasonal_flood_exposure_fraction(
    floodplain_aquatic_area_equivalent_km2: float | np.ndarray, cell_area_km2: float,
) -> float | np.ndarray:
    """Full-year-equivalent flooded share of a cell, as used by the land-capability partition."""
    return floodplain_aquatic_area_equivalent_km2 / cell_area_km2


def derive_land_capability_fractions(
    *,
    usable_land_fraction: float | np.ndarray,
    slope_m_per_km: float | np.ndarray,
    waterlogging_fraction: float | np.ndarray,
    salinity: float | np.ndarray,
    soil_depth_m: float | np.ndarray,
    coarse_fragment_fraction: float | np.ndarray,
    erosion_risk: float | np.ndarray,
    seasonal_flood_exposure_fraction: float | np.ndarray = 0.0,
) -> dict[str, np.ndarray]:
    """Partition each cell into deterministic, non-overlapping land classes.

    Fractions describe the whole cell and always sum to one.  The calculation is
    deliberately continuous: a small input change cannot abruptly reclassify an
    entire cell, and every term has a named physical interpretation.
    """
    usable = np.clip(np.asarray(usable_land_fraction, dtype=float), 0.0, 1.0)
    slope = np.asarray(slope_m_per_km, dtype=float)
    waterlogging = np.asarray(waterlogging_fraction, dtype=float)
    salt = np.asarray(salinity, dtype=float)
    depth = np.asarray(soil_depth_m, dtype=float)
    coarse = np.asarray(coarse_fragment_fraction, dtype=float)
    erosion = np.asarray(erosion_risk, dtype=float)
    flood_exposure = np.clip(
        np.asarray(seasonal_flood_exposure_fraction, dtype=float), 0.0, 1.0
    )

    baseline_wet = np.clip(waterlogging * 0.80, 0.0, 0.60)
    # Flood exposure is cell-area × annual-duration, not permanent wetness.
    # Union it with background wet ground so the same fraction is not counted twice.
    wet = usable * np.clip(
        baseline_wet + flood_exposure * (1.0 - baseline_wet), 0.0, 0.60
    )
    after_wet = usable - wet
    steep = np.clip((slope - 30.0) / 270.0, 0.0, 1.0)
    shallow = np.clip((0.75 - depth) / 0.75, 0.0, 1.0)
    upland_pressure = np.maximum.reduce(
        (np.full_like(steep, 0.08), steep, 0.75 * shallow, 0.65 * coarse)
    )
    upland = after_wet * np.clip(upland_pressure, 0.0, 0.85)
    after_upland = after_wet - upland

    deep_soil = np.clip((depth - 0.65) / 1.35, 0.0, 1.0)
    gentle = np.exp(-slope / 130.0)
    orchard_share = 0.30 * deep_soil * gentle * (1.0 - waterlogging) * (1.0 - salt)
    orchard = after_upland * np.clip(orchard_share, 0.0, 0.30)
    after_orchard = after_upland - orchard

    field_quality = np.clip(1.0 - 0.70 * salt - 0.35 * erosion, 0.0, 1.0)
    fields = after_orchard * field_quality
    unusable = np.clip(1.0 - fields - wet - upland - orchard, 0.0, 1.0)
    return {
        "cultivable_fields": fields,
        "wet_ground": wet,
        "marginal_upland": upland,
        "orchard_ground": orchard,
        "unusable": unusable,
    }


def trapezoid_suitability(
    values: float | np.ndarray, response: TrapezoidResponse
) -> np.ndarray:
    """Evaluate the configured piecewise-linear trapezoid response."""
    rising = (values - response.minimum) / (response.optimum_low - response.minimum)
    falling = (response.maximum - values) / (response.maximum - response.optimum_high)
    return np.where(
        values <= response.minimum,
        0.0,
        np.where(
            values < response.optimum_low,
            rising,
            np.where(
                values <= response.optimum_high,
                1.0,
                np.where(values < response.maximum, falling, 0.0),
            ),
        ),
    ).clip(0.0, 1.0)


def environmental_response_factors(
    system: Any,
    *,
    annual_temperature_c: float | np.ndarray,
    growing_season_fraction: float | np.ndarray,
    moisture_availability: float | np.ndarray,
    mineral_nutrient_supply: float | np.ndarray,
    slope_m_per_km: float | np.ndarray,
    waterlogging_fraction: float | np.ndarray,
    salinity: float | np.ndarray,
) -> dict[str, np.ndarray]:
    """Evaluate the shared environmental yield equations for scalars or rasters."""
    return {
        "temperature": trapezoid_suitability(
            annual_temperature_c, system.temperature_response
        ),
        "growing_season": np.clip(
            np.asarray(growing_season_fraction, dtype=float)
            / system.required_growing_season_fraction,
            0.0,
            1.0,
        ),
        "moisture": trapezoid_suitability(
            moisture_availability, system.moisture_response
        ),
        "nutrient": np.clip(
            system.nutrient_response_floor
            + (1.0 - system.nutrient_response_floor)
            * np.asarray(mineral_nutrient_supply, dtype=float),
            0.0,
            1.0,
        ),
        "slope": np.clip(
            np.exp(
                -np.asarray(slope_m_per_km, dtype=float)
                / system.slope_tolerance_m_per_km
            ),
            0.0,
            1.0,
        ),
        "waterlogging": np.clip(
            1.0
            - system.waterlogging_sensitivity
            * np.asarray(waterlogging_fraction, dtype=float),
            0.0,
            1.0,
        ),
        "salinity": np.clip(
            1.0 - system.salinity_sensitivity * np.asarray(salinity, dtype=float),
            0.0,
            1.0,
        ),
    }


def calculate_yield(
    environment: CellFoodEnvironment,
    system: Any,
    technology_yield_multiplier: float = 1.0,
) -> YieldCalculation:
    """Calculate one system's explainable gross yield for a single cell."""
    if technology_yield_multiplier <= 0 or not np.isfinite(technology_yield_multiplier):
        raise ValueError("technology yield multiplier must be positive and finite")
    raw_factors = environmental_response_factors(
        system,
        annual_temperature_c=environment.annual_temperature_c,
        growing_season_fraction=environment.growing_season_fraction,
        moisture_availability=environment.moisture_availability,
        mineral_nutrient_supply=environment.mineral_nutrient_supply,
        slope_m_per_km=environment.slope_m_per_km,
        waterlogging_fraction=environment.waterlogging_fraction,
        salinity=environment.salinity,
    )
    factors = {name: float(value) for name, value in raw_factors.items()}
    environment_factor = min(factors.values())
    limiting = tuple(
        name
        for name in LIMITING_FACTOR_NAMES
        if np.isclose(
            factors[name],
            environment_factor,
            rtol=LIMITING_FACTOR_RELATIVE_TOLERANCE,
            atol=LIMITING_FACTOR_ABSOLUTE_TOLERANCE,
        )
    )
    gross_yield = (
        system.reference_yield_kg_per_ha_year
        * environment_factor
        * technology_yield_multiplier
    )
    return YieldCalculation(
        FrozenDict(factors), limiting, environment_factor, gross_yield
    )


# Shared input adapter of carrying capacity, the resource ledger and settlement.
CELL_FOOD_ENVIRONMENT_CONTRACT = StageContract(
    "evaluator.cell_food_environment",
    produces=(),
    reads=(
        "climate.annual_temperature_c",
        "elevation.slope_m_per_km",
        "food.land_capability_fractions",
        "food.dry_land_fraction",
        "hydrology.floodplain_aquatic_area_equivalent_km2", "hydrology.surface_class_code",
        "soil.coarse_fragment_fraction", "soil.erosion_risk", "soil.mineral_nutrient_supply",
        "soil.salinity", "soil.soil_depth_m", "soil.waterlogging_fraction",
        "vegetation.growing_season_fraction", "vegetation.moisture_availability",
    ),
    source="backend.agriculture.cell_food_environment",
)


def cell_food_environment(world: World, x_km: float, y_km: float) -> CellFoodEnvironment:
    """Adapt generated world layers to the storage-independent food query contract."""
    x, y = world._cell_at(x_km, y_km)
    cell_area_km2 = world.topology.cell_width_km * world.topology.cell_height_km
    dry_fraction = world.food_production_potential.dry_land_fraction
    land = world.hydrology.surface_class_code[y, x] == SURFACE_LAND
    return CellFoodEnvironment(
        x_index=x,
        y_index=y,
        cell_area_km2=cell_area_km2,
        usable_land_fraction=(float(dry_fraction[y, x]) if dry_fraction is not None
                              else 1.0 if land else 0.0),
        annual_temperature_c=float(world.climate.annual_temperature_c[y, x]),
        growing_season_fraction=float(world.vegetation.growing_season_fraction[y, x]),
        moisture_availability=float(world.vegetation.moisture_availability[y, x]),
        mineral_nutrient_supply=float(world.soil.mineral_nutrient_supply[y, x]),
        slope_m_per_km=float(world.elevation.slope_m_per_km[y, x]),
        waterlogging_fraction=float(world.soil.waterlogging_fraction[y, x]),
        salinity=float(world.soil.salinity[y, x]),
        soil_depth_m=float(world.soil.soil_depth_m[y, x]),
        coarse_fragment_fraction=float(world.soil.coarse_fragment_fraction[y, x]),
        erosion_risk=float(world.soil.erosion_risk[y, x]),
        land_capability_fractions=FrozenDict({
            name: float(values[y, x])
            for name, values in world.food_production_potential.land_capability_fractions.items()
        }),
        seasonal_flood_exposure_fraction=float(seasonal_flood_exposure_fraction(
            world.hydrology.floodplain_aquatic_area_equivalent_km2[y, x], cell_area_km2,
        )),
    )


CONTRACT = StageContract(
    "agriculture",
    produces=("food",),
    reads=(
        "climate.annual_temperature_c",
        "elevation.elevation_m", "elevation.slope_m_per_km",
        "hydrology.floodplain_aquatic_area_equivalent_km2", "hydrology.surface_class_code",
        "hydrology.downstream_x", "hydrology.downstream_y", "hydrology.filled_elevation_m",
        "hydrology.lake_id",
        "soil.coarse_fragment_fraction", "soil.erosion_risk", "soil.mineral_nutrient_supply",
        "soil.salinity", "soil.soil_depth_m", "soil.waterlogging_fraction",
        "vegetation.growing_season_fraction", "vegetation.moisture_availability",
    ),
    source="backend.agriculture.generate_food_production_potential",
)


def generate_food_production_potential(
    config: AgricultureConfig,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    soil: SoilLayer,
    vegetation: VegetationLayer,
    *,
    topology: CylindricalTopology,
    world_config: WorldConfig,
) -> FoodProductionPotentialLayer:
    """Calculate gross annual environmental yields without randomness or feedback."""
    ocean = hydrology.surface_class_code != SURFACE_LAND
    dry_land_fraction, shore_tile_count, shore_refined = derive_shore_dry_land_fraction(
        world_config, topology, elevation, hydrology)
    by_category: dict[str, FoodProductionPotential] = {}

    for system in config.production_systems:
        named_factors = environmental_response_factors(
            system,
            annual_temperature_c=climate.annual_temperature_c,
            growing_season_fraction=vegetation.growing_season_fraction,
            moisture_availability=vegetation.moisture_availability,
            mineral_nutrient_supply=soil.mineral_nutrient_supply,
            slope_m_per_km=elevation.slope_m_per_km,
            waterlogging_fraction=soil.waterlogging_fraction,
            salinity=soil.salinity,
        )
        factors = [named_factors[name] for name in LIMITING_FACTOR_NAMES]
        for factor in factors:
            factor[ocean] = 0.0
        stacked = np.stack(factors)
        limiting = np.argmin(stacked, axis=0).astype(np.int8)
        realized = system.reference_yield_kg_per_ha_year * np.min(stacked, axis=0)

        by_category[system.id] = FoodProductionPotential(
            realized_yield_kg_per_ha_year=realized,
            temperature_suitability=named_factors["temperature"],
            growing_season_suitability=named_factors["growing_season"],
            moisture_suitability=named_factors["moisture"],
            nutrient_suitability=named_factors["nutrient"],
            slope_suitability=named_factors["slope"],
            waterlogging_suitability=named_factors["waterlogging"],
            salinity_suitability=named_factors["salinity"],
            limiting_factor_code=limiting,
        )

    land_capabilities = derive_land_capability_fractions(
        usable_land_fraction=dry_land_fraction,
        slope_m_per_km=elevation.slope_m_per_km,
        waterlogging_fraction=soil.waterlogging_fraction,
        salinity=soil.salinity,
        soil_depth_m=soil.soil_depth_m,
        coarse_fragment_fraction=soil.coarse_fragment_fraction,
        erosion_risk=soil.erosion_risk,
        seasonal_flood_exposure_fraction=seasonal_flood_exposure_fraction(
            hydrology.floodplain_aquatic_area_equivalent_km2,
            topology.cell_width_km * topology.cell_height_km,
        ),
    )
    return FoodProductionPotentialLayer(
        by_category, LIMITING_FACTOR_NAMES, land_capabilities,
        dry_land_fraction, shore_tile_count,
        SHORE_FRACTION_RULE_VERSION if shore_refined else "coarse-surface-class",
    )


build_food_production_potential = timed_generation("food_production_potential_generation_seconds")(
    generate_food_production_potential,
)
