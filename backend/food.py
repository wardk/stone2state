"""Immutable food, species, technology, and production-scenario contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Mapping, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class FrozenDict(dict[K, V]):
    """A JSON-serializable dictionary that rejects mutation after construction."""

    @staticmethod
    def _immutable(*args: object, **kwargs: object) -> None:
        raise TypeError("FrozenDict is immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable
    __ior__ = _immutable

    def __deepcopy__(self, memo: dict[int, object]) -> "FrozenDict[K, V]":
        return self


def _frozen_copy(values: Mapping[K, V]) -> Mapping[K, V]:
    """Detach caller-owned dictionaries into an immutable, serializable mapping."""
    return FrozenDict(values)


def _require_id(value: str, field_name: str = "id") -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _require_finite(value: float, field_name: str) -> None:
    if not isfinite(value):
        raise ValueError(f"{field_name} must be finite")


def _require_nonnegative(value: float, field_name: str) -> None:
    _require_finite(value, field_name)
    if value < 0:
        raise ValueError(f"{field_name} cannot be negative")


def _require_positive(value: float, field_name: str) -> None:
    _require_finite(value, field_name)
    if value <= 0:
        raise ValueError(f"{field_name} must be positive")


def _require_fraction(value: float, field_name: str) -> None:
    _require_finite(value, field_name)
    if not 0 <= value <= 1:
        raise ValueError(f"{field_name} must be in [0, 1]")


@dataclass(frozen=True)
class TrapezoidResponse:
    minimum: float
    optimum_low: float
    optimum_high: float
    maximum: float

    def __post_init__(self) -> None:
        self.validate("trapezoid response")

    def validate(self, name: str) -> None:
        for value, suffix in (
            (self.minimum, "minimum"),
            (self.optimum_low, "optimum_low"),
            (self.optimum_high, "optimum_high"),
            (self.maximum, "maximum"),
        ):
            _require_finite(value, f"{name} {suffix}")
        if not self.minimum < self.optimum_low <= self.optimum_high < self.maximum:
            raise ValueError(
                f"{name} must satisfy minimum < optimum_low <= optimum_high < maximum"
            )


@dataclass(frozen=True)
class SpeciesProfile:
    id: str
    name: str
    energy_requirement_kcal_per_day: float
    protein_requirement_g_per_day: float
    fat_requirement_g_per_day: float
    fibre_requirement_g_per_day: float
    animal_derived_protein_requirement_g_per_day: float
    food_digestibility: Mapping[str, float]

    def __post_init__(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        _require_positive(self.energy_requirement_kcal_per_day, "energy requirement")
        _require_positive(self.protein_requirement_g_per_day, "protein requirement")
        _require_nonnegative(self.fat_requirement_g_per_day, "fat requirement")
        _require_nonnegative(self.fibre_requirement_g_per_day, "fibre requirement")
        _require_nonnegative(
            self.animal_derived_protein_requirement_g_per_day,
            "animal-derived protein requirement",
        )
        if (
            self.animal_derived_protein_requirement_g_per_day
            > self.protein_requirement_g_per_day
        ):
            raise ValueError("animal-derived protein requirement cannot exceed total protein")
        digestibility = dict(self.food_digestibility)
        for food_id, value in digestibility.items():
            _require_id(food_id, "digestibility food id")
            _require_fraction(value, f"digestibility for {food_id}")
        object.__setattr__(self, "food_digestibility", _frozen_copy(digestibility))


@dataclass(frozen=True)
class FoodCategory:
    id: str
    name: str
    energy_kcal_per_edible_kg: float
    protein_kg_per_edible_kg: float
    fat_kg_per_edible_kg: float
    fibre_kg_per_edible_kg: float
    is_animal_derived: bool

    def __post_init__(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        _require_nonnegative(self.energy_kcal_per_edible_kg, "food energy density")
        _require_nonnegative(self.protein_kg_per_edible_kg, "food protein density")
        _require_nonnegative(self.fat_kg_per_edible_kg, "food fat density")
        _require_nonnegative(self.fibre_kg_per_edible_kg, "food fibre density")
        if (
            self.protein_kg_per_edible_kg
            + self.fat_kg_per_edible_kg
            + self.fibre_kg_per_edible_kg
            > 1.0 + 1e-12
        ):
            raise ValueError("protein, fat, and fibre cannot exceed edible food mass")
        if not isinstance(self.is_animal_derived, bool):
            raise ValueError("is_animal_derived must be a boolean")


@dataclass(frozen=True)
class ProductionSystem:
    id: str
    name: str
    output_food_id: str
    reference_yield_kg_per_ha_year: float
    edible_fraction: float
    temperature_response: TrapezoidResponse
    required_growing_season_fraction: float
    moisture_response: TrapezoidResponse
    nutrient_response_floor: float
    slope_tolerance_m_per_km: float
    waterlogging_sensitivity: float
    salinity_sensitivity: float
    processing_survival: float
    storage_survival: float
    labor_hours_per_ha_year: float
    land_capability_weights: Mapping[str, float] = field(
        default_factory=lambda: FrozenDict({"all_usable": 1.0})
    )
    conversion_input_food_id: str | None = None
    conversion_output_mass_fraction: float = 1.0

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        _require_id(self.output_food_id, "output_food_id")
        _require_positive(self.reference_yield_kg_per_ha_year, "reference yield")
        _require_fraction(self.edible_fraction, "edible_fraction")
        self.temperature_response.validate(f"{self.id} temperature response")
        self.moisture_response.validate(f"{self.id} moisture response")
        _require_positive(
            self.required_growing_season_fraction,
            "required_growing_season_fraction",
        )
        if self.required_growing_season_fraction > 1:
            raise ValueError("required_growing_season_fraction must be in (0, 1]")
        _require_fraction(self.nutrient_response_floor, "nutrient_response_floor")
        _require_positive(self.slope_tolerance_m_per_km, "slope_tolerance_m_per_km")
        _require_fraction(self.waterlogging_sensitivity, "waterlogging_sensitivity")
        _require_fraction(self.salinity_sensitivity, "salinity_sensitivity")
        _require_fraction(self.processing_survival, "processing_survival")
        _require_fraction(self.storage_survival, "storage_survival")
        _require_nonnegative(self.labor_hours_per_ha_year, "labor_hours_per_ha_year")
        weights = dict(self.land_capability_weights)
        if not weights:
            raise ValueError("land_capability_weights cannot be empty")
        for capability, value in weights.items():
            _require_id(capability, "land capability id")
            _require_fraction(value, f"land capability weight for {capability}")
        object.__setattr__(self, "land_capability_weights", _frozen_copy(weights))
        _require_positive(
            self.conversion_output_mass_fraction,
            "conversion_output_mass_fraction",
        )
        if self.conversion_output_mass_fraction > 1.0:
            raise ValueError("conversion_output_mass_fraction cannot exceed 1")
        if self.conversion_input_food_id is None:
            if self.conversion_output_mass_fraction != 1.0:
                raise ValueError(
                    "direct production systems must have conversion output fraction 1"
                )
        else:
            _require_id(self.conversion_input_food_id, "conversion_input_food_id")
            if self.conversion_output_mass_fraction >= 1.0:
                raise ValueError(
                    "conversion pathways must lose some input biomass"
                )


@dataclass(frozen=True)
class TechnologyPackage:
    id: str
    name: str
    yield_multiplier_by_system: Mapping[str, float]
    processing_survival_multiplier: float
    storage_survival_multiplier: float
    labor_multiplier_by_system: Mapping[str, float]
    aquatic_yield_multiplier_by_system: Mapping[str, float] = field(default_factory=FrozenDict)
    aquatic_labor_multiplier_by_system: Mapping[str, float] = field(default_factory=FrozenDict)

    def __post_init__(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        yields = dict(self.yield_multiplier_by_system)
        labor = dict(self.labor_multiplier_by_system)
        for system_id, value in yields.items():
            _require_id(system_id, "yield multiplier system id")
            _require_positive(value, f"yield multiplier for {system_id}")
        for system_id, value in labor.items():
            _require_id(system_id, "labor multiplier system id")
            _require_positive(value, f"labor multiplier for {system_id}")
        _require_nonnegative(
            self.processing_survival_multiplier, "processing survival multiplier"
        )
        _require_nonnegative(self.storage_survival_multiplier, "storage survival multiplier")
        object.__setattr__(self, "yield_multiplier_by_system", _frozen_copy(yields))
        object.__setattr__(self, "labor_multiplier_by_system", _frozen_copy(labor))
        aquatic_yields = dict(self.aquatic_yield_multiplier_by_system)
        aquatic_labor = dict(self.aquatic_labor_multiplier_by_system)
        for system_id, value in aquatic_yields.items():
            _require_id(system_id, "aquatic yield multiplier system id")
            _require_positive(value, f"aquatic yield multiplier for {system_id}")
            if value > 1.0:
                raise ValueError("aquatic catch efficiency cannot exceed sustainable potential")
        for system_id, value in aquatic_labor.items():
            _require_id(system_id, "aquatic labor multiplier system id")
            _require_positive(value, f"aquatic labor multiplier for {system_id}")
        object.__setattr__(
            self, "aquatic_yield_multiplier_by_system", _frozen_copy(aquatic_yields)
        )
        object.__setattr__(
            self, "aquatic_labor_multiplier_by_system", _frozen_copy(aquatic_labor)
        )


@dataclass(frozen=True)
class ProductionScenario:
    id: str
    name: str
    land_allocation_fraction: Mapping[str, float]
    land_class_allocation_fraction: Mapping[str, Mapping[str, float]] = field(
        default_factory=FrozenDict
    )

    def __post_init__(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        allocations = dict(self.land_allocation_fraction)
        for system_id, value in allocations.items():
            _require_id(system_id, "allocation system id")
            _require_fraction(value, f"allocation for {system_id}")
        if sum(allocations.values()) > 1.0 + 1e-12:
            # The flat form is the legacy, global-budget contract.  New
            # portfolios should use land_class_allocation_fraction instead.
            raise ValueError("legacy scenario land allocation cannot exceed 1")
        object.__setattr__(self, "land_allocation_fraction", _frozen_copy(allocations))
        by_class: dict[str, Mapping[str, float]] = {}
        for land_class, class_allocations in self.land_class_allocation_fraction.items():
            _require_id(land_class, "land class id")
            copied = dict(class_allocations)
            for system_id, value in copied.items():
                _require_id(system_id, "allocation system id")
                _require_fraction(value, f"allocation for {land_class}/{system_id}")
            if sum(copied.values()) > 1.0 + 1e-12:
                raise ValueError(
                    f"scenario allocation for land class {land_class} cannot exceed 1"
                )
            by_class[land_class] = _frozen_copy(copied)
        if allocations and by_class:
            raise ValueError(
                "use either legacy global allocations or per-land-class allocations, not both"
            )
        object.__setattr__(
            self, "land_class_allocation_fraction", _frozen_copy(by_class)
        )


@dataclass(frozen=True)
class ReferencePortfolio:
    """Species-neutral food proxy used to place candidate centres.

    Each production system receives ``share`` of its one land capability; the
    shares are a single global budget.  Deliberately simpler than a
    :class:`ProductionScenario` evaluated with a species: settlement placement
    must not depend on which folk live there.
    """

    id: str
    name: str
    system_shares: Mapping[str, float]
    system_land_capability: Mapping[str, str]
    stored_edible_fraction: float
    annual_food_equivalent_kg_per_person: float

    def __post_init__(self) -> None:
        _require_id(self.id)
        _require_id(self.name, "name")
        shares = dict(self.system_shares)
        capabilities = dict(self.system_land_capability)
        if not shares:
            raise ValueError("reference portfolio shares cannot be empty")
        if set(shares) != set(capabilities):
            raise ValueError("every reference portfolio system needs exactly one land capability")
        for system_id, value in shares.items():
            _require_id(system_id, "portfolio system id")
            _require_fraction(value, f"portfolio share for {system_id}")
            _require_id(capabilities[system_id], f"land capability for {system_id}")
        if sum(shares.values()) > 1.0 + 1e-12:
            raise ValueError("reference portfolio shares cannot exceed 1")
        _require_fraction(self.stored_edible_fraction, "stored_edible_fraction")
        _require_positive(self.annual_food_equivalent_kg_per_person, "annual_food_equivalent_kg_per_person")
        object.__setattr__(self, "system_shares", _frozen_copy(shares))
        object.__setattr__(self, "system_land_capability", _frozen_copy(capabilities))


@dataclass(frozen=True)
class CellFoodEnvironment:
    x_index: int
    y_index: int
    cell_area_km2: float
    usable_land_fraction: float
    annual_temperature_c: float
    growing_season_fraction: float
    moisture_availability: float
    mineral_nutrient_supply: float
    slope_m_per_km: float
    waterlogging_fraction: float
    salinity: float
    soil_depth_m: float = 1.0
    coarse_fragment_fraction: float = 0.0
    erosion_risk: float = 0.0
    land_capability_fractions: Mapping[str, float] = field(default_factory=FrozenDict)
    seasonal_flood_exposure_fraction: float = 0.0

    def __post_init__(self) -> None:
        if self.x_index < 0 or self.y_index < 0:
            raise ValueError("cell indices cannot be negative")
        _require_positive(self.cell_area_km2, "cell_area_km2")
        _require_fraction(self.usable_land_fraction, "usable_land_fraction")
        _require_finite(self.annual_temperature_c, "annual_temperature_c")
        _require_fraction(self.growing_season_fraction, "growing_season_fraction")
        _require_fraction(self.moisture_availability, "moisture_availability")
        _require_fraction(self.mineral_nutrient_supply, "mineral_nutrient_supply")
        _require_nonnegative(self.slope_m_per_km, "slope_m_per_km")
        _require_fraction(self.waterlogging_fraction, "waterlogging_fraction")
        _require_fraction(self.salinity, "salinity")
        _require_nonnegative(self.soil_depth_m, "soil_depth_m")
        _require_fraction(self.coarse_fragment_fraction, "coarse_fragment_fraction")
        _require_fraction(self.erosion_risk, "erosion_risk")
        _require_fraction(
            self.seasonal_flood_exposure_fraction,
            "seasonal_flood_exposure_fraction",
        )
        capabilities = dict(self.land_capability_fractions)
        for capability, value in capabilities.items():
            _require_id(capability, "land capability id")
            _require_fraction(value, f"land capability fraction for {capability}")
        if capabilities and not isfinite(sum(capabilities.values())):
            raise ValueError("land capability fractions must have a finite sum")
        if capabilities and abs(sum(capabilities.values()) - 1.0) > 1e-9:
            raise ValueError("land capability fractions must sum to 1")
        object.__setattr__(
            self, "land_capability_fractions", _frozen_copy(capabilities)
        )
