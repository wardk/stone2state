"""Annual production and diet for the overworld's reference human."""

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from .fishing import fishing_production
from .food_catalog import FOODS, REFERENCE_HUMAN
from .production import post_harvest
from .resource_ledger import AQUATIC_DOMAIN, TERRESTRIAL_DOMAIN, ResourceFlow, ResourceLedger, TimePeriod
from .settlement import (
    DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON, NUTRIENTS,
    _food_nutrient, _requirement, _simplex_maximize, evaluate_settlement,
)


MODEL_VERSION = "reference-human-food-6"
DIET_NUTRIENTS = tuple(name for name in NUTRIENTS if _requirement(REFERENCE_HUMAN, name, 365))
CONSTRAINTS = (*DIET_NUTRIENTS, "labour", "no_food")
BROWSE = "managed_leafy_browse_forage"
MEAT = "browse_raised_meat"
FIELD = "cultivable_fields"
WATER_TYPES = ("lake", "coastal", "river", "secondary_river", "floodplain", "estuary")


def reference_options(portfolio, systems):
    caps = {}
    options = []
    for original, share in portfolio.system_shares.items():
        pool = portfolio.system_land_capability[original]
        caps[pool] = caps.get(pool, 0.0) + share
        system = MEAT if original == BROWSE else original
        options.append(dict(id=f"{system}.{pool}", system=system, pool=pool,
                            rate=system, multiplier=systems[system].land_capability_weights.get(pool, 0.0),
                            name=systems[system].name))
    # Dry-ground roots already have field compatibility. Field browse is a
    # provisional extensive use with half the upland output per hectare.
    options.extend((
        dict(id="pearl_millet", system="grain", pool=FIELD, rate="pearl_millet",
             multiplier=systems["grain"].land_capability_weights.get(FIELD, 0.0), name="Pearl millet"),
        dict(id="roots.fields", system="roots", pool=FIELD, rate="roots",
             multiplier=systems["roots"].land_capability_weights.get(FIELD, 0.0), name="Root cultivation on fields"),
        dict(id="browse.fields", system=MEAT, pool=FIELD, rate=MEAT, multiplier=0.50, name="Browse-fed meat on fields"),
    ))
    options.extend(dict(id=f"{kind}_fishing", kind=kind, pool=None, name=f"{kind.replace('_', ' ')} fishing")
                   for kind in WATER_TYPES)
    return caps, options


@dataclass(frozen=True)
class ReferenceFlow:
    system_id: str
    food_id: str
    land_pool: str | None
    hectares: object
    catch_entitlement: object
    gross: object
    conversion_input: object
    inedible_loss: object
    processing_loss: object
    storage_loss: object
    stored: object
    labour: object


@dataclass(frozen=True)
class ReferenceSupport:
    people: np.ndarray
    nutrient_ceiling_people: np.ndarray
    constraint_mask: np.ndarray
    stored_kg: np.ndarray
    available_labour_hours: np.ndarray
    fish_kg: np.ndarray
    allocation: np.ndarray | None = None
    millet_yield: np.ndarray | None = None
    ceilings: np.ndarray | None = None
    catalogue_snapshot: dict | None = None


def option_flow(option, amount, yields, catch, technology, systems, fishing):
    pool = option["pool"]
    if pool is None:
        kind = option["kind"]
        gross, before, processed, stored, labour = fishing_production(amount, kind, technology, fishing)
        return ReferenceFlow(option["id"], "food.fish", None, 0, catch[kind], gross, gross,
                             gross - before, before - processed, processed - stored, stored, labour)
    system_id = option["system"]
    system = systems[system_id]
    gross = amount * yields[option["rate"]] * technology.yield_multiplier_by_system[system_id] * option["multiplier"]
    losses = post_harvest(gross, system, technology)
    return ReferenceFlow(option["id"], system.output_food_id, pool, amount, 0, gross,
                         gross / system.conversion_output_mass_fraction, losses.inedible_loss_kg,
                         losses.processing_loss_kg, losses.storage_loss_kg, losses.edible_output_kg,
                         amount * system.labor_hours_per_ha_year * technology.labor_multiplier_by_system[system_id])


def flexible_support(cell_ha, pools, yields, catch, portfolio, technology, systems, fishing):
    """Jointly choose hectares, catch, and the number of complete local diets."""
    caps, options = reference_options(portfolio, systems)
    shape = np.shape(pools[FIELD])
    budgets = {pool: cell_ha * pools[pool] * share for pool, share in caps.items()}
    bounds = [budgets[option["pool"]] if option["pool"] else catch[option["kind"]] for option in options]
    flows = [option_flow(option, bound, yields, catch, technology, systems, fishing)
             for option, bound in zip(options, bounds)]
    supply = np.stack([flow.stored for flow in flows]).reshape(len(options), -1)
    labour = np.stack([flow.labour for flow in flows]).reshape(len(options), -1)
    required = np.array([_requirement(REFERENCE_HUMAN, name, 365) for name in DIET_NUTRIENTS])
    per_kg = np.array([[_food_nutrient(FOODS[flow.food_id], name) for flow in flows] for name in DIET_NUTRIENTS])
    nutrient = per_kg[:, :, None] * supply / required[:, None, None]
    domains = [np.array([i for i, option in enumerate(options) if option["pool"] == pool]) for pool in caps]
    fish = np.array([i for i, option in enumerate(options) if option["pool"] is None])
    ceilings = nutrient[:, fish].sum(axis=1)
    for group in domains:
        ceilings += nutrient[:, group].max(axis=1)
    upper = np.min(ceilings, axis=0)
    people = np.zeros_like(upper)
    fractions = np.zeros_like(supply)
    labour_bit = 1 << len(DIET_NUTRIENTS)
    flags = np.full(upper.size, labour_bit, dtype=np.uint8)
    missing = upper == 0
    flags[missing] = 0
    for i, limit in enumerate(ceilings):
        flags[missing & (limit == 0)] |= 1 << i
    flags[~np.any(supply > 0, axis=0)] = 1 << CONSTRAINTS.index("no_food")

    # Each option variable is the fraction of its pool cap (or fish
    # entitlement) actually used. The population variable is scaled by upper.
    groups = np.zeros((len(domains) + len(fish), len(options)))
    for i, indices in enumerate(domains + [np.array([index]) for index in fish]):
        groups[i, indices] = 1
    allowance = DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON
    for index in np.flatnonzero(~missing):
        active = supply[:, index] > 0
        resource_rows = groups[:, active]
        resource_rows = resource_rows[np.any(resource_rows, axis=1)]
        count = np.count_nonzero(active)
        rows = np.zeros((len(resource_rows) + len(required) + 1, count + 1))
        rows[:len(resource_rows), :-1] = resource_rows
        rows[len(resource_rows):-1, :-1] = -nutrient[:, active, index] / upper[index]
        rows[len(resource_rows):-1, -1] = 1
        rows[-1, :-1] = labour[active, index] / (allowance * upper[index])
        rows[-1, -1] = -1
        _, plan = _simplex_maximize(rows, [1.0] * len(resource_rows) + [0.0] * (len(required) + 1),
                                    [0.0] * count + [1.0])
        if plan[-1] <= 0:
            continue
        people[index] = plan[-1] * upper[index]
        fractions[active, index] = plan[:-1]
        supplied = nutrient[:, :, index] @ fractions[:, index]
        flags[index] = sum(1 << i for i, amount in enumerate(supplied)
                           if np.isclose(amount, people[index], rtol=1e-7, atol=1e-7))
        if np.isclose(labour[:, index] @ fractions[:, index], people[index] * allowance, rtol=1e-7):
            flags[index] |= labour_bit
    allocation = np.stack(bounds).reshape(len(options), -1) * fractions
    return ReferenceSupport(
        people.reshape(shape), upper.reshape(shape), flags.reshape(shape),
        (supply * fractions).sum(axis=0).reshape(shape), (labour * fractions).sum(axis=0).reshape(shape),
        (supply[fish] * fractions[fish]).sum(axis=0).reshape(shape),
        allocation.reshape((len(options), *shape)), yields["pearl_millet"], ceilings.reshape((len(required), *shape)),
    )


def reference_flows(cell_ha, pools, yields, catch, portfolio, technology, systems, fishing):
    """Apply the prescribed allocations to either one tile or a raster."""
    flows = []
    for portfolio_id, share in portfolio.system_shares.items():
        system_id = MEAT if portfolio_id == BROWSE else portfolio_id
        system = systems[system_id]
        pool = portfolio.system_land_capability[portfolio_id]
        hectares = cell_ha * pools[pool] * share * system.land_capability_weights.get(pool, 0.0)
        gross = hectares * yields[system_id] * technology.yield_multiplier_by_system[system_id]
        losses = post_harvest(gross, system, technology)
        flows.append(ReferenceFlow(
            system_id, system.output_food_id, pool, hectares, 0, gross,
            gross / system.conversion_output_mass_fraction, losses.inedible_loss_kg,
            losses.processing_loss_kg, losses.storage_loss_kg, losses.edible_output_kg,
            hectares * system.labor_hours_per_ha_year * technology.labor_multiplier_by_system[system_id],
        ))
    for kind, entitlement in catch.items():
        gross, before, processed, stored, labour = fishing_production(
            entitlement, kind, technology, fishing,
        )
        flows.append(ReferenceFlow(
            f"{kind}_fishing", "food.fish", None, 0, entitlement, gross, gross,
            gross - before, before - processed, processed - stored, stored, labour,
        ))
    return tuple(flows)


def food_supply(flows):
    """Group production by food using the same average labour cost as the diet evaluator."""
    by_food = {}
    for flow in flows:
        stored, labour = by_food.get(flow.food_id, (0, 0))
        by_food[flow.food_id] = stored + flow.stored, labour + flow.labour
    return by_food


def reference_support(flows):
    by_food = food_supply(flows)
    food_ids = sorted(by_food)
    template = next(iter(by_food.values()))[0]
    supply = np.stack([np.broadcast_to(by_food[food][0], np.shape(template)) for food in food_ids])
    labour = np.stack([np.broadcast_to(by_food[food][1], np.shape(template)) for food in food_ids])
    nutrients = np.array([[_food_nutrient(FOODS[food], name) for food in food_ids]
                          for name in DIET_NUTRIENTS])
    required = np.array([_requirement(REFERENCE_HUMAN, name, 365) for name in DIET_NUTRIENTS])
    nutrient_people = np.einsum("ij,j...->i...", nutrients, supply)
    nutrient_people /= required.reshape((-1,) + (1,) * np.ndim(template))
    upper = np.min(nutrient_people, axis=0)
    stored = supply.sum(axis=0)
    total_labour = np.where(supply > 0, labour, 0).sum(axis=0)
    allowance = DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON
    people = np.array(upper, copy=True)
    flags = np.zeros(np.shape(template), dtype=np.uint8)
    for i, capacity in enumerate(nutrient_people):
        flags |= np.where(np.isclose(capacity, upper, rtol=1e-8, atol=1e-8), 1 << i, 0).astype(np.uint8)
    labour_bit = 1 << len(DIET_NUTRIENTS)
    flags |= np.where((upper > 0) & np.isclose(total_labour, upper * allowance),
                      labour_bit, 0).astype(np.uint8)
    flags = np.where(stored > 0, flags, 1 << CONSTRAINTS.index("no_food")).astype(np.uint8)

    # The nutrient ceiling is attainable whenever the entire supply fits its
    # labour allowance. Only the remaining cells need a linear solve.
    for index in np.flatnonzero((upper > 0) & (total_labour > upper * allowance)):
        amount = supply.reshape(len(food_ids), -1)[:, index]
        hours = labour.reshape(len(food_ids), -1)[:, index]
        active = amount > 0
        amount, hours = amount[active], hours[active]
        composition = nutrients[:, active]
        count = len(amount)
        # Food variables are fractions of the available supply. Normalize the
        # population variable by its nutrient ceiling to keep tableau scales similar.
        ceiling = upper.flat[index]
        rows = np.zeros((count + len(required) + 1, count + 1))
        rows[:count, :count] = np.eye(count)
        rows[count:-1, :count] = -composition * amount / (required * ceiling)[:, None]
        rows[count:-1, -1] = 1
        rows[-1, :count] = hours / (allowance * ceiling)
        rows[-1, -1] = -1
        _, solution = _simplex_maximize(
            rows, [1.0] * count + [0.0] * (len(required) + 1), [0.0] * count + [1.0],
        )
        fraction = solution[-1]
        people.flat[index] = fraction * ceiling
        if fraction >= 1 - 1e-8:
            continue
        flags.flat[index] = labour_bit
        if fraction > 1e-8:
            for i, supplied in enumerate(composition @ (amount * solution[:-1])):
                if np.isclose(supplied, required[i] * people.flat[index], rtol=1e-8, atol=1e-8):
                    flags.flat[index] |= 1 << i
    fish = np.broadcast_to(by_food.get("food.fish", (0, 0))[0], np.shape(template))
    return ReferenceSupport(people, upper, flags, stored, total_labour, fish)


def reference_trace(cell, cell_ha, catalogue, scenario):
    """Evaluate an exported tile using the same unrounded results from its display inputs."""
    portfolio = SimpleNamespace(**catalogue["reference_portfolios"][scenario["scenario"]])
    technology = SimpleNamespace(**catalogue["technologies"][scenario["technology"]])
    systems = {key: SimpleNamespace(**value) for key, value in catalogue["production_systems"].items()}
    fishing = SimpleNamespace(**catalogue["fishing"])
    pools = {pool: cell[f"land_capability_{pool}_fraction"]
             for pool in portfolio.system_land_capability.values()}
    yields = {key: cell[f"{key}_food_potential_yield_kg_per_ha_year"] for key in systems}
    catch = {key.removesuffix("_fishing_entitlement_kg_per_year"): value
             for key, value in cell.items() if key.endswith("_fishing_entitlement_kg_per_year")}
    if "options" in scenario:
        return flexible_trace(cell, cell_ha, scenario, pools, yields, catch, technology, systems, fishing)
    flows = reference_flows(cell_ha, pools, yields, catch, portfolio, technology, systems, fishing)
    support = reference_support(flows)
    period = TimePeriod()
    # The detailed solve uses the same ledger convention for average labour by food.
    ledger = ResourceLedger(period, tuple(
        ResourceFlow(
            period.id, f"cell:{cell['x_index']}:{cell['y_index']}", flow.system_id,
            TERRESTRIAL_DOMAIN if flow.land_pool else AQUATIC_DOMAIN, flow.land_pool, flow.food_id,
            0.0, 0.0, flow.hectares / 100, None, flow.conversion_input, flow.gross,
            flow.conversion_input - flow.gross, flow.inedible_loss, flow.processing_loss,
            flow.storage_loss, flow.stored, flow.labour,
        ) for flow in flows if flow.hectares > 0 or flow.catch_entitlement > 0
    ), {})
    human_id = REFERENCE_HUMAN.id
    result = evaluate_settlement(ledger, {human_id: 1.0}, {human_id: REFERENCE_HUMAN}, FOODS)
    days = result.supported_population_people * period.duration_days
    diet = []
    for food_id, kg in result.food_allocation_kg_by_species[human_id].items():
        if days <= 0 or kg <= 0:
            continue
        food = FOODS[food_id]
        daily = kg / days
        diet.append({
            "name": food.name, "grams": 1000 * daily, "kcal": daily * food.energy_kcal_per_edible_kg,
            "protein": 1000 * daily * food.protein_kg_per_edible_kg,
            "fat": 1000 * daily * food.fat_kg_per_edible_kg,
            "fibre": 1000 * daily * food.fibre_kg_per_edible_kg,
        })
    return {
        "people": round(float(support.people), 2), "stored": round(float(support.stored_kg), 2),
        "potentialLabor": round(float(support.available_labour_hours), 2),
        "dryHa": cell_ha * cell["shore_dry_land_fraction"],
        "pools": {name: fraction * cell_ha for name, fraction in pools.items()},
        "nutrientCeilings": {
            name: sum(flow.stored * _food_nutrient(FOODS[flow.food_id], name) for flow in flows)
            / _requirement(REFERENCE_HUMAN, name, 365) for name in DIET_NUTRIENTS
        },
        "laborHoursPerPerson": DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON,
        "constraints": [name for i, name in enumerate(CONSTRAINTS) if int(support.constraint_mask) & 1 << i],
        "diet": {"population": result.supported_population_people, "activeLabor": result.total_labor_hours,
                 "laborCapacity": result.labor_capacity_hours,
                 "diet": sorted(diet, key=lambda item: -item["kcal"]),
                 "targets": {name: _requirement(REFERENCE_HUMAN, name, 1) * (1 if name == "energy" else 1000)
                             for name in DIET_NUTRIENTS},
                 "missingNutrients": [name for name in DIET_NUTRIENTS
                                      if not any(flow.stored > 0 and _food_nutrient(FOODS[flow.food_id], name) > 0
                                                 for flow in flows)],
                 "storedKcal": sum(flow.stored * FOODS[flow.food_id].energy_kcal_per_edible_kg for flow in flows)},
        "flows": [{
            "name": systems[flow.system_id].name if flow.land_pool else flow.system_id.replace("_", " "),
            "pool": flow.land_pool, "hectares": flow.hectares, "entitlement": flow.catch_entitlement, "gross": flow.gross,
            "conversionLoss": flow.conversion_input - flow.gross, "inedibleLoss": flow.inedible_loss,
            "processingLoss": flow.processing_loss, "storageLoss": flow.storage_loss,
            "stored": flow.stored, "labor": flow.labour,
        } for flow in flows if flow.land_pool or flow.catch_entitlement > 0],
    }


def flexible_trace(cell, cell_ha, scenario, pools, yields, catch, technology, systems, fishing):
    yields["pearl_millet"] = cell["local_food_support_millet_yield"]
    options = scenario["options"]
    amounts = cell["local_food_support_allocation"]
    flows = [option_flow(option, amount, yields, catch, technology, systems, fishing)
             for option, amount in zip(options, amounts)]
    people = cell["local_food_support_people"]
    days = people * 365
    stored_kcal = sum(flow.stored * FOODS[flow.food_id].energy_kcal_per_edible_kg for flow in flows)
    daily = []
    for food_id, (kg, _) in food_supply(flows).items():
        if days <= 0 or kg <= 0:
            continue
        food = FOODS[food_id]
        daily.append({"name": food.name, "grams": 1000 * kg / days,
                      **{name if name != "energy" else "kcal": kg / days * _food_nutrient(food, name)
                         * (1 if name == "energy" else 1000) for name in DIET_NUTRIENTS}})
    limits = dict(zip(DIET_NUTRIENTS, cell["local_food_support_nutrient_ceilings"]))
    return {
        "people": people, "stored": cell["local_food_support_stored_kg"],
        "potentialLabor": cell["local_food_support_potential_labour_hours"],
        "dryHa": cell_ha * cell["shore_dry_land_fraction"],
        "pools": {name: fraction * cell_ha for name, fraction in pools.items()},
        "caps": {name: share * pools[name] * cell_ha for name, share in scenario["land_caps"].items()},
        "nutrientCeilings": limits,
        "laborHoursPerPerson": DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON,
        "constraints": [name for i, name in enumerate(CONSTRAINTS) if cell["local_food_support_constraints"] & 1 << i],
        "diet": {"population": people, "activeLabor": sum(flow.labour for flow in flows),
                 "laborCapacity": people * DEFAULT_ANNUAL_LABOR_CAPACITY_HOURS_PER_PERSON,
                 "diet": sorted(daily, key=lambda item: -item["kcal"]),
                 "targets": {name: _requirement(REFERENCE_HUMAN, name, 1) * (1 if name == "energy" else 1000)
                             for name in DIET_NUTRIENTS},
                 "missingNutrients": [name for name in DIET_NUTRIENTS if limits[name] == 0],
                 "storedKcal": stored_kcal},
        "flows": [{
            "name": option["name"], "pool": flow.land_pool, "hectares": flow.hectares,
            "entitlement": flow.catch_entitlement, "gross": flow.gross,
            "input": flow.conversion_input if option.get("system") == MEAT else None,
            "conversionLoss": flow.conversion_input - flow.gross, "inedibleLoss": flow.inedible_loss,
            "processingLoss": flow.processing_loss, "storageLoss": flow.storage_loss,
            "stored": flow.stored, "labor": flow.labour,
            "yieldPerHa": yields[option["rate"]] * technology.yield_multiplier_by_system[option["system"]]
            * option["multiplier"] if flow.land_pool else None,
        } for option, flow in zip(options, flows) if flow.land_pool or flow.catch_entitlement > 0],
    }
