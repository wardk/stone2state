"""Species-independent, conserved settlement production ledger.

The ledger deliberately stops at stored edible food.  Folk digestibility and
requirements are applied by :mod:`backend.settlement` in a separate step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Iterable, Mapping

from .food import (
    CellFoodEnvironment,
    FrozenDict,
    ProductionScenario,
    ProductionSystem,
    TechnologyPackage,
)
from .production import ALL_USABLE, land_capabilities, terrestrial_production


TERRESTRIAL_DOMAIN = "domain.terrestrial"
AQUATIC_DOMAIN = "domain.aquatic"


@dataclass(frozen=True)
class TimePeriod:
    id: str = "period.annual"
    duration_days: float = 365.0

    def __post_init__(self) -> None:
        if not self.id or not isfinite(self.duration_days) or self.duration_days <= 0:
            raise ValueError("time period needs an id and positive finite duration")


@dataclass(frozen=True)
class ResourceFlow:
    """One attributable production or conversion flow in physical units."""

    period_id: str
    source_id: str
    production_system_id: str
    resource_domain_id: str
    land_class_id: str | None
    output_resource_id: str
    allocation_fraction: float
    source_area_km2: float
    allocated_area_km2: float
    gross_input_resource_id: str | None
    gross_input_kg: float
    gross_output_kg: float
    conversion_loss_kg: float
    inedible_loss_kg: float
    processing_loss_kg: float
    storage_loss_kg: float
    edible_output_kg: float
    labor_hours: float
    technology_modifiers: Mapping[str, float] = field(default_factory=FrozenDict)
    environmental_response: Mapping[str, float] = field(default_factory=FrozenDict)
    limiting_factors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        numbers = (
            self.source_area_km2,
            self.allocated_area_km2,
            self.gross_input_kg,
            self.gross_output_kg,
            self.conversion_loss_kg,
            self.inedible_loss_kg,
            self.processing_loss_kg,
            self.storage_loss_kg,
            self.edible_output_kg,
            self.labor_hours,
        )
        if any(not isfinite(value) or value < -1e-9 for value in numbers):
            raise ValueError("resource-flow quantities must be finite and nonnegative")
        if self.gross_output_kg > self.gross_input_kg + 1e-8:
            raise ValueError("a resource flow cannot create mass")
        accounted = self.edible_output_kg + self.inedible_loss_kg
        accounted += self.processing_loss_kg + self.storage_loss_kg
        if abs(accounted - self.gross_output_kg) > max(1e-7, self.gross_output_kg * 1e-10):
            raise ValueError("output food mass is not conserved")
        if abs(
            self.gross_output_kg + self.conversion_loss_kg - self.gross_input_kg
        ) > max(1e-7, self.gross_input_kg * 1e-10):
            raise ValueError("conversion input mass is not conserved")
        object.__setattr__(self, "technology_modifiers", FrozenDict(self.technology_modifiers))
        object.__setattr__(self, "environmental_response", FrozenDict(self.environmental_response))


@dataclass(frozen=True)
class ResourceLedger:
    period: TimePeriod
    flows: tuple[ResourceFlow, ...]
    unused_terrestrial_area_km2: Mapping[str, float]
    unused_aquatic_production_kg: Mapping[str, float] = field(default_factory=FrozenDict)
    omitted_constraints: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "unused_terrestrial_area_km2", FrozenDict(self.unused_terrestrial_area_km2)
        )
        object.__setattr__(
            self, "unused_aquatic_production_kg", FrozenDict(self.unused_aquatic_production_kg)
        )

    @property
    def food_supply_kg(self) -> Mapping[str, float]:
        totals: dict[str, float] = {}
        for flow in self.flows:
            totals[flow.output_resource_id] = (
                totals.get(flow.output_resource_id, 0.0) + flow.edible_output_kg
            )
        return FrozenDict(totals)

    @property
    def labor_hours(self) -> float:
        return sum(flow.labor_hours for flow in self.flows)

    @property
    def losses_kg(self) -> Mapping[str, float]:
        return FrozenDict({
            "conversion": sum(flow.conversion_loss_kg for flow in self.flows),
            "inedible": sum(flow.inedible_loss_kg for flow in self.flows),
            "processing": sum(flow.processing_loss_kg for flow in self.flows),
            "storage": sum(flow.storage_loss_kg for flow in self.flows),
        })


def build_resource_ledger(
    environment: CellFoodEnvironment,
    scenario: ProductionScenario,
    technology: TechnologyPackage,
    production_systems: Mapping[str, ProductionSystem],
    *,
    period: TimePeriod = TimePeriod(),
    additional_flows: Iterable[ResourceFlow] = (),
    unused_aquatic_production_kg: Mapping[str, float] | None = None,
) -> ResourceLedger:
    """Produce a deterministic annual ledger without applying folk biology."""
    capabilities = land_capabilities(environment)
    unused: dict[str, float] = {
        name: environment.cell_area_km2 * fraction
        for name, fraction in capabilities.items()
        if name != "unusable"
    }
    unused["unusable"] = environment.cell_area_km2 * capabilities.get("unusable", 0.0)
    flows: list[ResourceFlow] = []
    for item in terrestrial_production(
        environment, scenario, technology, production_systems,
        capabilities=capabilities, period_fraction_of_year=period.duration_days / 365.0,
    ):
        losses = item.post_harvest
        flows.append(ResourceFlow(
            period.id,
            f"cell:{environment.x_index}:{environment.y_index}",
            item.system.id,
            TERRESTRIAL_DOMAIN,
            item.allocation.land_class,
            item.system.output_food_id,
            item.allocation.fraction,
            item.source_area_km2,
            item.allocated_area_km2,
            item.system.conversion_input_food_id,
            item.conversion_input_kg,
            item.gross_output_kg,
            item.conversion_loss_kg,
            losses.inedible_loss_kg,
            losses.processing_loss_kg,
            losses.storage_loss_kg,
            losses.edible_output_kg,
            item.labor_hours,
            {
                "yield_multiplier": item.yield_multiplier,
                "processing_survival": losses.processing_survival,
                "storage_survival": losses.storage_survival,
                "labor_multiplier": item.labor_multiplier,
            },
            item.yield_calculation.response_factors,
            item.yield_calculation.limiting_factors,
        ))
        if item.allocation.land_class == ALL_USABLE:
            # Legacy all-usable pools cannot be meaningfully split by class.
            for name in tuple(unused):
                if name != "unusable":
                    unused[name] *= max(0.0, 1.0 - item.allocation.fraction)
        else:
            unused[item.allocation.land_class] -= item.allocated_area_km2

    flows.extend(additional_flows)
    return ResourceLedger(
        period,
        tuple(flows),
        {name: max(0.0, value) for name, value in unused.items()},
        unused_aquatic_production_kg or {},
        ("water", "shelter", "disease", "conflict", "non_food_land_use"),
    )


def aggregate_ledgers(
    ledgers: Iterable[ResourceLedger],
    aggregate_period: TimePeriod = TimePeriod(),
) -> ResourceLedger:
    """Aggregate finer periods without a separate annual production path."""
    items = tuple(ledgers)
    if not items:
        raise ValueError("at least one ledger is required")
    duration = sum(item.period.duration_days for item in items)
    if abs(duration - aggregate_period.duration_days) > 1e-9:
        raise ValueError("source period durations must equal aggregate duration")
    unused_land = dict(items[0].unused_terrestrial_area_km2)
    if any(dict(item.unused_terrestrial_area_km2) != unused_land for item in items[1:]):
        raise ValueError("land allocation must match when aggregating period ledgers")
    unused_aquatic: dict[str, float] = {}
    for item in items:
        for resource_id, amount in item.unused_aquatic_production_kg.items():
            unused_aquatic[resource_id] = unused_aquatic.get(resource_id, 0.0) + amount
    omitted = tuple(dict.fromkeys(value for item in items for value in item.omitted_constraints))
    return ResourceLedger(
        aggregate_period,
        tuple(flow for item in items for flow in item.flows),
        unused_land,
        unused_aquatic,
        omitted,
    )
