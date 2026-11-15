"""Terrestrial production on allocated land, shared by every food evaluator.

Land capability, allocation to production systems, environmental yield,
conversion, post-harvest losses and labour are computed here once.  Carrying
capacity and the resource ledger differ only in what they do with the result:
carrying capacity applies species digestion, the ledger records conserved flows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .agriculture import YieldCalculation, calculate_yield, derive_land_capability_fractions
from .food import CellFoodEnvironment, ProductionScenario, ProductionSystem, TechnologyPackage


# A land pool spanning every usable class, for systems without class weights.
ALL_USABLE = "all_usable"


def land_capabilities(environment: CellFoodEnvironment) -> dict[str, float]:
    """Stored land-capability fractions, or the same partition derived for hand-built cells."""
    if environment.land_capability_fractions:
        return dict(environment.land_capability_fractions)
    return {
        name: float(value)
        for name, value in derive_land_capability_fractions(
            usable_land_fraction=environment.usable_land_fraction,
            slope_m_per_km=environment.slope_m_per_km,
            waterlogging_fraction=environment.waterlogging_fraction,
            salinity=environment.salinity,
            soil_depth_m=environment.soil_depth_m,
            coarse_fragment_fraction=environment.coarse_fragment_fraction,
            erosion_risk=environment.erosion_risk,
        ).items()
    }


def compatible_area_fraction(
    system: ProductionSystem,
    land_class: str,
    capabilities: Mapping[str, float],
    usable_land_fraction: float,
) -> float:
    """Share of the cell that ``system`` can use within one land pool (works on arrays too)."""
    pool = usable_land_fraction if land_class == ALL_USABLE else capabilities[land_class]
    return pool * system.land_capability_weights[land_class]


def system_compatible_area_fraction(
    system: ProductionSystem,
    capabilities: Mapping[str, float],
    usable_land_fraction: float,
) -> float:
    """Share of the cell that ``system`` can use across all its land pools."""
    weights = system.land_capability_weights
    return sum(
        compatible_area_fraction(system, land_class, capabilities, usable_land_fraction)
        for land_class in ((ALL_USABLE,) if ALL_USABLE in weights else weights)
    )


@dataclass(frozen=True)
class Allocation:
    """A share of one land pool given to one production system."""
    system_id: str
    land_class: str
    fraction: float


def scenario_allocations(
    scenario: ProductionScenario,
    systems: Mapping[str, ProductionSystem],
    capabilities: Mapping[str, float],
) -> tuple[Allocation, ...]:
    """Explicit per-class allocations; the legacy flat form expands onto each usable class."""
    if scenario.land_class_allocation_fraction:
        by_class = {
            land_class: dict(values)
            for land_class, values in scenario.land_class_allocation_fraction.items()
        }
    else:
        by_class: dict[str, dict[str, float]] = {}
        for system_id, fraction in scenario.land_allocation_fraction.items():
            if system_id not in systems:
                raise ValueError(f"scenario references missing production system {system_id}")
            weights = systems[system_id].land_capability_weights
            for land_class in ((ALL_USABLE,) if ALL_USABLE in weights else weights):
                by_class.setdefault(land_class, {})[system_id] = fraction
    result: list[Allocation] = []
    for land_class, values in by_class.items():
        if land_class != ALL_USABLE and land_class not in capabilities:
            raise ValueError(f"scenario references unknown land class {land_class}")
        if sum(values.values()) > 1.0 + 1e-12:
            raise ValueError(f"allocation for {land_class} exceeds 100%")
        for system_id, fraction in values.items():
            if system_id not in systems:
                raise ValueError(f"scenario references missing production system {system_id}")
            if land_class not in systems[system_id].land_capability_weights:
                raise ValueError(f"{system_id} cannot use land class {land_class}")
            result.append(Allocation(system_id, land_class, fraction))
    return tuple(result)


@dataclass(frozen=True)
class PostHarvest:
    """Edible share, processing and storage applied to gross output mass."""
    processing_survival: float
    storage_survival: float
    inedible_loss_kg: float
    processing_loss_kg: float
    storage_loss_kg: float
    edible_output_kg: float


def post_harvest(gross_output_kg: float, system: ProductionSystem, technology: TechnologyPackage) -> PostHarvest:
    processing_survival = min(1.0, system.processing_survival * technology.processing_survival_multiplier)
    storage_survival = min(1.0, system.storage_survival * technology.storage_survival_multiplier)
    edible_before_processing = gross_output_kg * system.edible_fraction
    after_processing = edible_before_processing * processing_survival
    edible_output = after_processing * storage_survival
    return PostHarvest(
        processing_survival,
        storage_survival,
        gross_output_kg - edible_before_processing,
        edible_before_processing - after_processing,
        after_processing - edible_output,
        edible_output,
    )


@dataclass(frozen=True)
class TerrestrialProduction:
    """One allocation's area, yield, conversion, losses and labour over a period."""
    allocation: Allocation
    system: ProductionSystem
    source_area_km2: float
    compatible_area_fraction: float
    allocated_area_km2: float
    yield_multiplier: float
    yield_calculation: YieldCalculation
    gross_output_kg: float
    conversion_input_kg: float
    conversion_loss_kg: float
    post_harvest: PostHarvest
    labor_multiplier: float
    labor_hours: float


def terrestrial_production(
    environment: CellFoodEnvironment,
    scenario: ProductionScenario,
    technology: TechnologyPackage,
    systems: Mapping[str, ProductionSystem],
    *,
    capabilities: Mapping[str, float] | None = None,
    period_fraction_of_year: float = 1.0,
) -> tuple[TerrestrialProduction, ...]:
    """Run every allocation of ``scenario`` on one cell."""
    capabilities = land_capabilities(environment) if capabilities is None else capabilities
    result: list[TerrestrialProduction] = []
    for allocation in scenario_allocations(scenario, systems, capabilities):
        system = systems[allocation.system_id]
        if allocation.system_id not in technology.yield_multiplier_by_system:
            raise ValueError(f"technology lacks yield multiplier for {allocation.system_id}")
        if allocation.system_id not in technology.labor_multiplier_by_system:
            raise ValueError(f"technology lacks labor multiplier for {allocation.system_id}")
        pool_fraction = (
            environment.usable_land_fraction if allocation.land_class == ALL_USABLE
            else capabilities[allocation.land_class]
        )
        compatible_fraction = compatible_area_fraction(
            system, allocation.land_class, capabilities, environment.usable_land_fraction,
        )
        allocated_area_km2 = environment.cell_area_km2 * compatible_fraction * allocation.fraction
        yield_multiplier = technology.yield_multiplier_by_system[allocation.system_id]
        calculation = calculate_yield(environment, system, yield_multiplier)
        gross_output = calculation.gross_yield_kg_per_ha_year * allocated_area_km2 * 100.0 * period_fraction_of_year
        conversion_input = (
            gross_output / system.conversion_output_mass_fraction
            if system.conversion_input_food_id is not None else gross_output
        )
        labor_multiplier = technology.labor_multiplier_by_system[allocation.system_id]
        result.append(TerrestrialProduction(
            allocation=allocation,
            system=system,
            source_area_km2=environment.cell_area_km2 * pool_fraction,
            compatible_area_fraction=compatible_fraction,
            allocated_area_km2=allocated_area_km2,
            yield_multiplier=yield_multiplier,
            yield_calculation=calculation,
            gross_output_kg=gross_output,
            conversion_input_kg=conversion_input,
            conversion_loss_kg=conversion_input - gross_output,
            post_harvest=post_harvest(gross_output, system, technology),
            labor_multiplier=labor_multiplier,
            labor_hours=(
                allocated_area_km2 * 100.0 * system.labor_hours_per_ha_year
                * period_fraction_of_year * labor_multiplier
            ),
        ))
    return tuple(result)
