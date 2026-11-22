"use strict";

(function (root) {
  const production = typeof module !== "undefined" ? require("./production_ledger.js") : root.ProductionLedger;
  const solver = typeof module !== "undefined" ? require("./settlement_solver.js") : root.SettlementSolver;
  const humanId = "reference_human";
  const daysPerYear = 365;
  const dailyTargets = {energy: 2250, protein: 55, fat: 45, fibre: 25};

  function edibleCropFlows(ledger) {
    return ledger.groups.flatMap(group => group.candidates
      .filter(candidate => candidate.flow && candidate.product.uses.some(use => use.kind === "human_food"))
      .map(({flow}) => ({foodId: group.foodId, edible: flow.stored, labor: flow.labor})));
  }

  function solve(catalog, cropFlows, fishFlows) {
    const flows = [...cropFlows, ...fishFlows].filter(flow => flow.edible > 0);
    const supply = {};
    let labor = 0;
    for (const flow of flows) {
      supply[flow.foodId] = (supply[flow.foodId] ?? 0) + flow.edible;
      labor += flow.labor;
    }
    const result = solver.evaluate({catalog, supply, flows, labor}, {[humanId]: 1});
    const nutrients = Object.keys(dailyTargets);
    const availableFoods = Object.keys(supply);
    const missingNutrients = nutrients.filter(nutrient => !availableFoods.some(id => solver.foodNutrient(catalog.foods[id], nutrient) > 0));
    const storedKcal = availableFoods.reduce((sum, id) => sum + supply[id] * solver.foodNutrient(catalog.foods[id], "energy"), 0);
    const personDays = result.population * daysPerYear;
    const diet = personDays > 0 ? Object.entries(result.allocation[humanId]).filter(([, kg]) => kg > 0).map(([id, kg]) => {
      const food = catalog.foods[id];
      const dailyKg = kg / personDays;
      return {name: food.name, grams: dailyKg * 1000, kcal: dailyKg * solver.foodNutrient(food, "energy"),
        protein: dailyKg * solver.foodNutrient(food, "protein") * 1000,
        fat: dailyKg * solver.foodNutrient(food, "fat") * 1000, fibre: dailyKg * solver.foodNutrient(food, "fibre") * 1000};
    }).sort((a, b) => b.kcal - a.kcal) : [];
    return {...result, supply, missingNutrients, storedKcal, diet};
  }

  function calculate(ledger, cell, catalog, records, unavailableCropIds) {
    const human = {
      energy_requirement_kcal_per_day: dailyTargets.energy, protein_requirement_g_per_day: dailyTargets.protein,
      fat_requirement_g_per_day: dailyTargets.fat, fibre_requirement_g_per_day: dailyTargets.fibre,
      animal_derived_protein_requirement_g_per_day: 0,
      food_digestibility: Object.fromEntries(Object.keys(catalog.foods).map(id => [id, 1])),
    };
    const solverCatalog = {...catalog, species: {[humanId]: human}};
    const result = {
      worldPeople: cell.population_support_conservative_people,
      laborHoursPerPerson: solver.LABOR_HOURS_PER_PERSON,
    };

    const technology = catalog.technologies["technology.baseline"];
    const fish = solver.aquaticFlows(cell, catalog, technology, solver.FISHERIES);
    const managed = ledger.mode ? ledger : null;
    const rainfed = managed ? production.build(cell, ledger.areaHa, catalog, records, {
      unavailableCropIds, reservedHaByPool: {[managed.mode.source]: managed.usedHa},
    }) : ledger;
    const rainfedFlows = edibleCropFlows(rainfed);
    const managedFlows = managed ? edibleCropFlows(managed) : [];
    const generic = solve(solverCatalog, ledger.genericFoodFlows, fish);
    const grounded = solve(solverCatalog, [...rainfedFlows, ...managedFlows], fish);
    const foods = [...new Set([...Object.keys(generic.supply), ...Object.keys(grounded.supply)])].sort()
      .map(id => [catalog.foods[id].name, generic.supply[id] ?? 0, grounded.supply[id] ?? 0]);
    return {...result, generic, grounded, foods, fishKg: fish.reduce((sum, flow) => sum + flow.edible, 0),
      managedHa: managed?.usedHa ?? 0, managedPool: managed?.mode.source,
      rainfedHa: rainfed.usedHa, rainfedKcal: rainfed.kcal};
  }

  root.ProductionPopulation = {calculate, dailyTargets, daysPerYear};
  if (typeof module !== "undefined") module.exports = root.ProductionPopulation;
})(typeof window !== "undefined" ? window : globalThis);
