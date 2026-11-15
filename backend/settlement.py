"""Fixed-composition settlement evaluation over a resource ledger."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import floor, isclose, isfinite
from typing import Mapping, Sequence

from .food import FoodCategory, FrozenDict, SpeciesProfile
from .resource_ledger import AQUATIC_DOMAIN, ResourceLedger


NUTRIENTS = ("energy", "protein", "fat", "fibre", "animal_derived_protein")
DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON = 2000.0
_LEXICOGRAPHIC_POPULATION_WEIGHT = 1.0e6


@dataclass(frozen=True)
class SettlementWarning:
    code: str
    message: str
    details: Mapping[str, object] = field(default_factory=FrozenDict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "details", FrozenDict(self.details))


@dataclass(frozen=True)
class SettlementResult:
    population_mix: Mapping[str, float]
    supported_population_people: float
    supported_population_whole_people: int
    supported_population_by_species: Mapping[str, float]
    food_allocation_kg_by_species: Mapping[str, Mapping[str, float]]
    species_usable_nutrients: Mapping[str, Mapping[str, float]]
    binding_nutrients: tuple[str, ...]
    binding_foods: tuple[str, ...]
    binding_resources: tuple[str, ...]
    unused_food_kg: Mapping[str, float]
    unused_land_km2: Mapping[str, float]
    unused_aquatic_production_kg: Mapping[str, float]
    losses_kg: Mapping[str, float]
    total_labor_hours: float
    labor_hours_per_supported_person: float | None
    potential_production_labor_hours: float
    labor_capacity_hours: float | None
    labor_capacity_utilization: float | None
    omitted_constraints: tuple[str, ...]
    warnings: tuple[SettlementWarning, ...]


def _simplex_maximize(
    a: Sequence[Sequence[float]], b: Sequence[float], c: Sequence[float]
) -> tuple[float, list[float]]:
    """Small deterministic primal simplex for Ax <= b, x >= 0, b >= 0."""
    rows, variables = len(a), len(c)
    if any(value < -1e-12 for value in b):
        raise ValueError("simplex requires a feasible zero origin")
    width = variables + rows + 1
    tableau = [[0.0] * width for _ in range(rows + 1)]
    basis = [variables + row for row in range(rows)]
    for row in range(rows):
        tableau[row][:variables] = list(a[row])
        tableau[row][variables + row] = 1.0
        tableau[row][-1] = b[row]
    for column, value in enumerate(c):
        tableau[-1][column] = -value

    tolerance = 1e-10
    for _ in range(10000):
        entering = next(
            (column for column in range(width - 1) if tableau[-1][column] < -tolerance),
            None,
        )
        if entering is None:
            solution = [0.0] * variables
            for row, basic in enumerate(basis):
                if basic < variables:
                    solution[basic] = max(0.0, tableau[row][-1])
            return tableau[-1][-1], solution
        candidates = [
            (tableau[row][-1] / tableau[row][entering], basis[row], row)
            for row in range(rows)
            if tableau[row][entering] > tolerance
        ]
        if not candidates:
            raise ValueError("settlement allocation is unexpectedly unbounded")
        _, _, leaving = min(candidates)
        pivot = tableau[leaving][entering]
        tableau[leaving] = [value / pivot for value in tableau[leaving]]
        for row in range(rows + 1):
            if row == leaving:
                continue
            factor = tableau[row][entering]
            if abs(factor) > tolerance:
                tableau[row] = [
                    value - factor * pivot_value
                    for value, pivot_value in zip(tableau[row], tableau[leaving])
                ]
        basis[leaving] = entering
    raise RuntimeError("settlement simplex did not converge")


def _requirement(species: SpeciesProfile, nutrient: str, duration_days: float) -> float:
    value = {
        "energy": species.energy_requirement_kcal_per_day,
        "protein": species.protein_requirement_g_per_day / 1000.0,
        "fat": species.fat_requirement_g_per_day / 1000.0,
        "fibre": species.fibre_requirement_g_per_day / 1000.0,
        "animal_derived_protein": (
            species.animal_derived_protein_requirement_g_per_day / 1000.0
        ),
    }[nutrient]
    return value * duration_days


def _food_nutrient(food: FoodCategory, nutrient: str) -> float:
    if nutrient == "energy":
        return food.energy_kcal_per_edible_kg
    if nutrient == "protein":
        return food.protein_kg_per_edible_kg
    if nutrient == "fat":
        return food.fat_kg_per_edible_kg
    if nutrient == "fibre":
        return food.fibre_kg_per_edible_kg
    return food.protein_kg_per_edible_kg if food.is_animal_derived else 0.0


def _labor_hours_per_edible_kg(ledger: ResourceLedger) -> dict[str, float]:
    """Average attributable labor for each stored-edible food stream."""
    edible: dict[str, float] = {}
    labor: dict[str, float] = {}
    for flow in ledger.flows:
        food_id = flow.output_resource_id
        edible[food_id] = edible.get(food_id, 0.0) + flow.edible_output_kg
        labor[food_id] = labor.get(food_id, 0.0) + flow.labor_hours
    return {
        food_id: labor.get(food_id, 0.0) / amount
        for food_id, amount in edible.items()
        if amount > 0
    }


def evaluate_settlement(
    ledger: ResourceLedger,
    population_mix: Mapping[str, float],
    species_catalog: Mapping[str, SpeciesProfile],
    foods: Mapping[str, FoodCategory],
    *,
    labor_capacity_hours_per_person: float | None = (
        DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON
    ),
) -> SettlementResult:
    """Maximize a fixed mix, then minimize active labor and allocated food.

    Food that is not allocated is treated as production potential that the
    settlement can leave idle.  Labor is therefore charged in proportion to
    the stored-edible food streams actually used, instead of charging every
    hectare in the scenario's maximum production portfolio.
    """
    mix = dict(population_mix)
    if not mix or any(not isfinite(value) or value < 0 for value in mix.values()):
        raise ValueError("population mix must contain finite nonnegative shares")
    if not isclose(sum(mix.values()), 1.0, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("population mix must sum to 1")
    mix = {key: value for key, value in mix.items() if value > 0}
    for species_id in mix:
        if species_id not in species_catalog:
            raise ValueError(f"unknown species {species_id}")
    if labor_capacity_hours_per_person is not None and (
        not isfinite(labor_capacity_hours_per_person)
        or labor_capacity_hours_per_person <= 0
    ):
        raise ValueError("labor capacity must be positive and finite, or None")

    supply = dict(ledger.food_supply_kg)
    food_ids = tuple(sorted(food_id for food_id, amount in supply.items() if amount > 0))
    species_ids = tuple(sorted(mix))
    for food_id in food_ids:
        if food_id not in foods:
            raise ValueError(f"ledger references unknown food {food_id}")
    allocation_variables = tuple(
        (species_id, food_id) for species_id in species_ids for food_id in food_ids
    )
    population_index = len(allocation_variables)
    variable_count = population_index + 1
    constraints: list[list[float]] = []
    bounds: list[float] = []
    labor_hours_per_kg = _labor_hours_per_edible_kg(ledger)

    for food_id in food_ids:
        row = [0.0] * variable_count
        for index, (_, variable_food_id) in enumerate(allocation_variables):
            if variable_food_id == food_id:
                row[index] = 1.0
        constraints.append(row)
        bounds.append(supply[food_id])

    nutrient_rows: list[tuple[str, str, int]] = []
    for species_id in species_ids:
        species = species_catalog[species_id]
        for nutrient in NUTRIENTS:
            requirement = _requirement(species, nutrient, ledger.period.duration_days)
            if requirement <= 0:
                continue
            row = [0.0] * variable_count
            for index, (variable_species_id, food_id) in enumerate(allocation_variables):
                if variable_species_id == species_id:
                    digestibility = species.food_digestibility.get(food_id, 0.0)
                    row[index] = -_food_nutrient(foods[food_id], nutrient) * digestibility
            row[population_index] = requirement * mix[species_id]
            constraints.append(row)
            bounds.append(0.0)
            nutrient_rows.append((species_id, nutrient, len(constraints) - 1))

    if labor_capacity_hours_per_person is not None:
        row = [0.0] * variable_count
        for index, (_, food_id) in enumerate(allocation_variables):
            row[index] = labor_hours_per_kg.get(food_id, 0.0)
        row[population_index] = -labor_capacity_hours_per_person
        constraints.append(row)
        bounds.append(0.0)

    objective = [0.0] * variable_count
    objective[population_index] = 1.0
    _, primary_solution = _simplex_maximize(constraints, bounds, objective)
    primary_population = max(0.0, primary_solution[population_index])

    # A bounded scalarization implements a deterministic second objective.
    # The secondary penalty is at most roughly one unit, so it can trade away
    # less than 2e-6 people while removing arbitrary surplus allocations.
    potential_labor = ledger.labor_hours
    secondary_objective = [0.0] * variable_count
    for index, (_, food_id) in enumerate(allocation_variables):
        normalized_labor = (
            labor_hours_per_kg.get(food_id, 0.0) / potential_labor
            if potential_labor > 0 else 0.0
        )
        normalized_mass = 0.001 / supply[food_id]
        secondary_objective[index] = -(normalized_labor + normalized_mass)
    secondary_objective[population_index] = _LEXICOGRAPHIC_POPULATION_WEIGHT
    _, secondary_solution = _simplex_maximize(
        constraints, bounds, secondary_objective
    )
    secondary_population = max(0.0, secondary_solution[population_index])
    if isclose(secondary_population, primary_population, rel_tol=1e-9, abs_tol=1e-6):
        solution = secondary_solution
        population = secondary_population
    else:
        # Retain the primary optimum if extreme numeric scaling defeats the
        # bounded tie-break objective.
        solution = primary_solution
        population = primary_population

    allocation: dict[str, dict[str, float]] = {key: {} for key in species_ids}
    for index, (species_id, food_id) in enumerate(allocation_variables):
        amount = max(0.0, solution[index])
        allocation[species_id][food_id] = amount
    used_food = {
        food_id: sum(allocation[species_id].get(food_id, 0.0) for species_id in species_ids)
        for food_id in supply
    }
    unused_food = {
        food_id: max(0.0, amount - used_food.get(food_id, 0.0))
        for food_id, amount in supply.items()
    }
    active_labor = sum(
        amount * labor_hours_per_kg.get(food_id, 0.0)
        for values in allocation.values()
        for food_id, amount in values.items()
    )
    labor_capacity = (
        population * labor_capacity_hours_per_person
        if labor_capacity_hours_per_person is not None else None
    )

    usable: dict[str, Mapping[str, float]] = {}
    binding_nutrients: list[str] = []
    for species_id in species_ids:
        species = species_catalog[species_id]
        totals: dict[str, float] = {}
        for nutrient in NUTRIENTS:
            totals[nutrient] = sum(
                amount * species.food_digestibility.get(food_id, 0.0)
                * _food_nutrient(foods[food_id], nutrient)
                for food_id, amount in allocation[species_id].items()
            )
            required = _requirement(species, nutrient, ledger.period.duration_days)
            target = required * mix[species_id] * population
            if required > 0 and isclose(totals[nutrient], target, rel_tol=1e-8, abs_tol=1e-7):
                binding_nutrients.append(f"{species_id}:{nutrient}")
        usable[species_id] = FrozenDict(totals)

    binding_foods = tuple(
        food_id for food_id in sorted(supply)
        if supply[food_id] > 0
        and isclose(unused_food[food_id], 0.0, rel_tol=0.0, abs_tol=1e-7)
    )
    binding_resources = [
        f"land:{land_class}" for land_class, area in sorted(ledger.unused_terrestrial_area_km2.items())
        if land_class != "unusable" and isclose(area, 0.0, abs_tol=1e-9)
    ]
    if any(flow.resource_domain_id == AQUATIC_DOMAIN for flow in ledger.flows):
        binding_resources.extend(
            f"aquatic:{resource_id}"
            for resource_id, amount in sorted(ledger.unused_aquatic_production_kg.items())
            if isclose(amount, 0.0, abs_tol=1e-7)
        )
    if (
        labor_capacity is not None
        and population > 0
        and isclose(active_labor, labor_capacity, rel_tol=1e-8, abs_tol=1e-7)
    ):
        binding_resources.append("labor")

    warnings: list[SettlementWarning] = []
    if population <= 1e-9:
        missing = tuple(sorted(set(binding_nutrients)))
        warnings.append(SettlementWarning(
            "infeasible_population_mix",
            "Available foods cannot support a positive settlement with this composition.",
            {"binding_nutrients": missing},
        ))

    frozen_allocation = FrozenDict({
        species_id: FrozenDict(values) for species_id, values in allocation.items()
    })
    return SettlementResult(
        FrozenDict(mix),
        population,
        floor(population),
        FrozenDict({key: population * share for key, share in mix.items()}),
        frozen_allocation,
        FrozenDict(usable),
        tuple(sorted(set(binding_nutrients))),
        binding_foods,
        tuple(binding_resources),
        FrozenDict(unused_food),
        ledger.unused_terrestrial_area_km2,
        ledger.unused_aquatic_production_kg,
        ledger.losses_kg,
        active_labor,
        active_labor / population if population else None,
        potential_labor,
        labor_capacity,
        active_labor / labor_capacity if labor_capacity else None,
        ledger.omitted_constraints,
        tuple(warnings),
    )


def composition_frontier(
    ledger: ResourceLedger,
    population_mixes: Sequence[Mapping[str, float]],
    species_catalog: Mapping[str, SpeciesProfile],
    foods: Mapping[str, FoodCategory],
) -> tuple[SettlementResult, ...]:
    """Evaluate caller-selected pure and mixed compositions without optimization."""
    return tuple(
        evaluate_settlement(ledger, mix, species_catalog, foods)
        for mix in population_mixes
    )
