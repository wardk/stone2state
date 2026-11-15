"""Pure, deterministic food-supported carrying-capacity calculation."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import floor, isclose, isfinite
from typing import Any, Mapping

from .agriculture import (
    LIMITING_FACTOR_ABSOLUTE_TOLERANCE,
    LIMITING_FACTOR_RELATIVE_TOLERANCE,
)
from .food import (
    CellFoodEnvironment,
    FoodCategory,
    FrozenDict,
    ProductionScenario,
    ProductionSystem,
    SpeciesProfile,
    TechnologyPackage,
)
from .production import land_capabilities, post_harvest, terrestrial_production


OMITTED_CONSTRAINTS = (
    "water",
    "shelter",
    "disease",
    "conflict",
    "non_food_land_use",
)


@dataclass(frozen=True)
class CellRef:
    x_index: int
    y_index: int


@dataclass(frozen=True)
class NutrientTotals:
    energy_kcal_per_year: float
    protein_kg_per_year: float
    fat_kg_per_year: float
    fibre_kg_per_year: float
    animal_derived_protein_kg_per_year: float


@dataclass(frozen=True)
class NutrientCapacity:
    energy_people: float
    protein_people: float
    fat_people: float | None
    fibre_people: float | None
    animal_derived_protein_people: float | None


@dataclass(frozen=True)
class ResultWarning:
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "details", FrozenDict(self.details))


@dataclass(frozen=True)
class FoodUtilization:
    effective_processing_survival: float
    effective_storage_survival: float
    inedible_mass_kg_per_year: float
    processing_loss_kg_per_year: float
    storage_loss_kg_per_year: float
    edible_food_kg_per_year: float
    total_lost_mass_kg_per_year: float
    usable_energy_kcal_per_year: float
    usable_protein_kg_per_year: float
    usable_fat_kg_per_year: float
    usable_fibre_kg_per_year: float
    usable_animal_derived_protein_kg_per_year: float


@dataclass(frozen=True)
class ProductionBreakdown:
    production_system_id: str
    output_food_id: str
    allocation_fraction: float
    land_capability_weights: Mapping[str, float]
    compatible_area_fraction: float
    compatible_area_km2: float
    allocated_area_km2: float
    allocated_area_ha: float
    environmental_response_factors: Mapping[str, float]
    limiting_environmental_factors: tuple[str, ...]
    environment_factor: float
    reference_yield_kg_per_ha_year: float
    technology_yield_multiplier: float
    realized_yield_kg_per_ha_year: float
    conversion_input_food_id: str | None
    conversion_output_mass_fraction: float
    conversion_input_biomass_kg_per_year: float
    conversion_loss_kg_per_year: float
    gross_food_kg_per_year: float
    edible_fraction: float
    effective_processing_survival: float
    effective_storage_survival: float
    inedible_mass_kg_per_year: float
    processing_loss_kg_per_year: float
    storage_loss_kg_per_year: float
    edible_food_kg_per_year: float
    total_lost_mass_kg_per_year: float
    species_digestibility: float
    usable_energy_kcal_per_year: float
    usable_protein_kg_per_year: float
    usable_fat_kg_per_year: float
    usable_fibre_kg_per_year: float
    usable_animal_derived_protein_kg_per_year: float
    labor_hours_per_year: float


@dataclass(frozen=True)
class CarryingCapacityResult:
    cell: CellRef
    species_id: str
    technology_id: str
    scenario_id: str
    land_capability_fractions: Mapping[str, float]
    usable_land_area_km2: float
    allocated_area_km2: float
    food_supported_population_people: float
    food_supported_population_whole_people: int
    food_supported_density_people_per_land_km2: float
    limiting_nutrients: tuple[str, ...]
    nutrient_totals: NutrientTotals
    nutrient_capacity_people: NutrientCapacity
    production_breakdown: tuple[ProductionBreakdown, ...]
    labor_hours_per_year: float
    labor_hours_per_supported_person: float | None
    omitted_constraints: tuple[str, ...]
    warnings: tuple[ResultWarning, ...]


def calculate_food_utilization(
    gross_food_kg_per_year: float,
    food: FoodCategory,
    system: ProductionSystem,
    species: SpeciesProfile,
    technology: TechnologyPackage,
) -> FoodUtilization:
    """Apply edible share, losses, and species digestion without creating mass."""
    if not isfinite(gross_food_kg_per_year) or gross_food_kg_per_year < 0:
        raise ValueError("gross food mass must be finite and nonnegative")
    if food.id not in species.food_digestibility:
        raise ValueError(f"missing digestibility for food {food.id}")

    losses = post_harvest(gross_food_kg_per_year, system, technology)
    edible_food = losses.edible_output_kg
    total_loss = losses.inedible_loss_kg + losses.processing_loss_kg + losses.storage_loss_kg
    digestibility = species.food_digestibility[food.id]

    usable_energy = edible_food * food.energy_kcal_per_edible_kg * digestibility
    usable_protein = edible_food * food.protein_kg_per_edible_kg * digestibility
    usable_fat = edible_food * food.fat_kg_per_edible_kg * digestibility
    usable_fibre = edible_food * food.fibre_kg_per_edible_kg * digestibility
    usable_animal_protein = usable_protein if food.is_animal_derived else 0.0

    return FoodUtilization(
        losses.processing_survival,
        losses.storage_survival,
        losses.inedible_loss_kg,
        losses.processing_loss_kg,
        losses.storage_loss_kg,
        edible_food,
        total_loss,
        usable_energy,
        usable_protein,
        usable_fat,
        usable_fibre,
        usable_animal_protein,
    )


def _validate_evaluation_inputs(
    species: SpeciesProfile,
    scenario: ProductionScenario,
    technology: TechnologyPackage,
    foods: Mapping[str, FoodCategory],
    production_systems: Mapping[str, ProductionSystem],
) -> None:
    for food_id, food in foods.items():
        if food_id != food.id:
            raise ValueError(f"food catalog key {food_id!r} does not match record id {food.id!r}")
        if food_id not in species.food_digestibility:
            raise ValueError(f"missing digestibility for food {food_id}")
    for system_id, system in production_systems.items():
        if system_id != system.id:
            raise ValueError(
                f"production-system catalog key {system_id!r} does not match record id {system.id!r}"
            )
        if system.output_food_id not in foods:
            raise ValueError(
                f"production system {system_id} references missing food {system.output_food_id}"
            )
        if (
            system.conversion_input_food_id is not None
            and system.conversion_input_food_id not in foods
        ):
            raise ValueError(
                f"production system {system_id} references missing conversion input "
                f"{system.conversion_input_food_id}"
            )
    scenario_system_ids = set(scenario.land_allocation_fraction)
    for allocations in scenario.land_class_allocation_fraction.values():
        scenario_system_ids.update(allocations)
    for system_id in scenario_system_ids:
        if system_id not in production_systems:
            raise ValueError(f"scenario references missing production system {system_id}")
        if system_id not in technology.yield_multiplier_by_system:
            raise ValueError(f"technology lacks yield multiplier for {system_id}")
        if system_id not in technology.labor_multiplier_by_system:
            raise ValueError(f"technology lacks labor multiplier for {system_id}")


def _capacity(total: float, daily_requirement: float, grams: bool = False) -> float | None:
    if daily_requirement == 0:
        return None
    annual_requirement = daily_requirement * 365.0
    if grams:
        annual_requirement /= 1000.0
    return total / annual_requirement


def estimate_carrying_capacity(
    environment: CellFoodEnvironment,
    species: SpeciesProfile,
    scenario: ProductionScenario,
    technology: TechnologyPackage,
    foods: Mapping[str, FoodCategory],
    production_systems: Mapping[str, ProductionSystem],
) -> CarryingCapacityResult:
    """Return the deterministic annual food ceiling for one species and cell."""
    _validate_evaluation_inputs(species, scenario, technology, foods, production_systems)

    usable_land_km2 = environment.cell_area_km2 * environment.usable_land_fraction
    capability_fractions = land_capabilities(environment)
    breakdowns: list[ProductionBreakdown] = []
    for item in terrestrial_production(
        environment, scenario, technology, production_systems, capabilities=capability_fractions,
    ):
        system = item.system
        food = foods[system.output_food_id]
        utilization = calculate_food_utilization(item.gross_output_kg, food, system, species, technology)
        breakdowns.append(
            ProductionBreakdown(
                production_system_id=system.id,
                output_food_id=food.id,
                allocation_fraction=item.allocation.fraction,
                land_capability_weights=system.land_capability_weights,
                compatible_area_fraction=item.compatible_area_fraction,
                compatible_area_km2=environment.cell_area_km2 * item.compatible_area_fraction,
                allocated_area_km2=item.allocated_area_km2,
                allocated_area_ha=item.allocated_area_km2 * 100.0,
                environmental_response_factors=item.yield_calculation.response_factors,
                limiting_environmental_factors=item.yield_calculation.limiting_factors,
                environment_factor=item.yield_calculation.environment_factor,
                reference_yield_kg_per_ha_year=system.reference_yield_kg_per_ha_year,
                technology_yield_multiplier=item.yield_multiplier,
                realized_yield_kg_per_ha_year=item.yield_calculation.gross_yield_kg_per_ha_year,
                conversion_input_food_id=system.conversion_input_food_id,
                conversion_output_mass_fraction=system.conversion_output_mass_fraction,
                conversion_input_biomass_kg_per_year=item.conversion_input_kg,
                conversion_loss_kg_per_year=item.conversion_loss_kg,
                gross_food_kg_per_year=item.gross_output_kg,
                edible_fraction=system.edible_fraction,
                effective_processing_survival=utilization.effective_processing_survival,
                effective_storage_survival=utilization.effective_storage_survival,
                inedible_mass_kg_per_year=utilization.inedible_mass_kg_per_year,
                processing_loss_kg_per_year=utilization.processing_loss_kg_per_year,
                storage_loss_kg_per_year=utilization.storage_loss_kg_per_year,
                edible_food_kg_per_year=utilization.edible_food_kg_per_year,
                total_lost_mass_kg_per_year=utilization.total_lost_mass_kg_per_year,
                species_digestibility=species.food_digestibility[food.id],
                usable_energy_kcal_per_year=utilization.usable_energy_kcal_per_year,
                usable_protein_kg_per_year=utilization.usable_protein_kg_per_year,
                usable_fat_kg_per_year=utilization.usable_fat_kg_per_year,
                usable_fibre_kg_per_year=utilization.usable_fibre_kg_per_year,
                usable_animal_derived_protein_kg_per_year=(
                    utilization.usable_animal_derived_protein_kg_per_year
                ),
                labor_hours_per_year=item.labor_hours,
            )
        )

    totals = NutrientTotals(
        energy_kcal_per_year=sum(item.usable_energy_kcal_per_year for item in breakdowns),
        protein_kg_per_year=sum(item.usable_protein_kg_per_year for item in breakdowns),
        fat_kg_per_year=sum(item.usable_fat_kg_per_year for item in breakdowns),
        fibre_kg_per_year=sum(item.usable_fibre_kg_per_year for item in breakdowns),
        animal_derived_protein_kg_per_year=sum(
            item.usable_animal_derived_protein_kg_per_year for item in breakdowns
        ),
    )
    capacities = NutrientCapacity(
        energy_people=_capacity(
            totals.energy_kcal_per_year, species.energy_requirement_kcal_per_day
        ),
        protein_people=_capacity(
            totals.protein_kg_per_year, species.protein_requirement_g_per_day, True
        ),
        fat_people=_capacity(totals.fat_kg_per_year, species.fat_requirement_g_per_day, True),
        fibre_people=_capacity(
            totals.fibre_kg_per_year, species.fibre_requirement_g_per_day, True
        ),
        animal_derived_protein_people=_capacity(
            totals.animal_derived_protein_kg_per_year,
            species.animal_derived_protein_requirement_g_per_day,
            True,
        ),
    )
    capacity_by_nutrient = {
        "energy": capacities.energy_people,
        "protein": capacities.protein_people,
        "fat": capacities.fat_people,
        "fibre": capacities.fibre_people,
        "animal_derived_protein": capacities.animal_derived_protein_people,
    }
    binding = {name: value for name, value in capacity_by_nutrient.items() if value is not None}
    population = min(binding.values())
    limiting_nutrients = tuple(
        name
        for name, value in binding.items()
        if isclose(
            value,
            population,
            rel_tol=LIMITING_FACTOR_RELATIVE_TOLERANCE,
            abs_tol=LIMITING_FACTOR_ABSOLUTE_TOLERANCE,
        )
    )
    labor_hours = sum(item.labor_hours_per_year for item in breakdowns)

    warnings: list[ResultWarning] = []
    if usable_land_km2 == 0:
        warnings.append(
            ResultWarning(
                "unsupported_environment",
                "Marine food production is not implemented; this cell has zero food-supported capacity.",
            )
        )
    elif all(item.gross_food_kg_per_year == 0 for item in breakdowns):
        warnings.append(
            ResultWarning(
                "no_food_production",
                "The selected scenario produces no food in this cell.",
            )
        )
    elif population == 0:
        warnings.append(
            ResultWarning(
                "nutritionally_infeasible",
                "The selected foods cannot satisfy every positive species nutrient requirement.",
                {"limiting_nutrients": limiting_nutrients},
            )
        )

    return CarryingCapacityResult(
        cell=CellRef(environment.x_index, environment.y_index),
        species_id=species.id,
        technology_id=technology.id,
        scenario_id=scenario.id,
        land_capability_fractions=FrozenDict(capability_fractions),
        usable_land_area_km2=usable_land_km2,
        allocated_area_km2=sum(item.allocated_area_km2 for item in breakdowns),
        food_supported_population_people=population,
        food_supported_population_whole_people=floor(population),
        food_supported_density_people_per_land_km2=(
            population / usable_land_km2 if usable_land_km2 else 0.0
        ),
        limiting_nutrients=limiting_nutrients,
        nutrient_totals=totals,
        nutrient_capacity_people=capacities,
        production_breakdown=tuple(breakdowns),
        labor_hours_per_year=labor_hours,
        labor_hours_per_supported_person=(labor_hours / population if population else None),
        omitted_constraints=OMITTED_CONSTRAINTS,
        warnings=tuple(warnings),
    )
