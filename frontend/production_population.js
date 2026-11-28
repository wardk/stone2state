"use strict";

(function (root) {
  const production = typeof module !== "undefined" ? require("./production_ledger.js") : root.ProductionLedger;
  const solver = typeof module !== "undefined" ? require("./settlement_solver.js") : root.SettlementSolver;
  const humanId = "reference_human";
  const daysPerYear = 365;
  const dailyTargets = {energy: 2250, protein: 55, fat: 45, fibre: 25};

  function referenceDiet(catalog, foods = catalog.foods) {
    const profile = catalog.reference_human ?? {
      energy_requirement_kcal_per_day: dailyTargets.energy, protein_requirement_g_per_day: dailyTargets.protein,
      fat_requirement_g_per_day: dailyTargets.fat, fibre_requirement_g_per_day: dailyTargets.fibre,
      animal_derived_protein_requirement_g_per_day: 0,
    };
    const human = {...profile, food_digestibility: Object.fromEntries(Object.keys(foods).map(id => [id, 1]))};
    return {...catalog, foods, species: {[humanId]: human}};
  }

  function profileTargets(profile) {
    return {energy: profile.energy_requirement_kcal_per_day, protein: profile.protein_requirement_g_per_day,
      fat: profile.fat_requirement_g_per_day, fibre: profile.fibre_requirement_g_per_day};
  }

  function edibleCropFlows(ledger) {
    return ledger.groups.flatMap(group => group.candidates
      .filter(candidate => candidate.flow && candidate.product.uses.some(use => use.kind === "human_food"))
      .map(({foodId, flow, nutrition}) => ({foodId: foodId ?? group.foodId,
        feedGrain: group.systemId === "grain" && nutrition?.fat_kg_per_edible_kg !== 1,
        edible: flow.stored, labor: flow.labor})));
  }

  function solve(catalog, cropFlows, fishFlows, plannedPeople, plannedLabor) {
    const flows = [...cropFlows, ...fishFlows].filter(flow => flow.edible > 0);
    const supply = {};
    let labor = 0;
    for (const flow of flows) {
      supply[flow.foodId] = (supply[flow.foodId] ?? 0) + flow.edible;
      labor += flow.labor;
    }
    const result = plannedPeople === undefined
      ? solver.evaluate({catalog, supply, flows, labor}, {[humanId]: 1})
      : {population: plannedPeople, allocation: {[humanId]: supply}, activeLabor: plannedLabor ?? labor,
        laborCapacity: plannedPeople * (catalog.reference_labor_hours_per_person ?? solver.LABOR_HOURS_PER_PERSON)};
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
    const targets = profileTargets(catalog.species[humanId]);
    const nutrientCeilings = Object.fromEntries(Object.entries(targets).map(([name, target]) => [
      name, availableFoods.reduce((total, food) => total + supply[food] * solver.foodNutrient(catalog.foods[food], name), 0)
        / (daysPerYear * (name === "energy" ? target : target / 1000)),
    ]));
    if (plannedLabor !== undefined) {
      result.bindingNutrients = nutrients.filter(name => Math.abs(nutrientCeilings[name] - plannedPeople) <= Math.max(1e-7, plannedPeople * 1e-7))
        .map(name => `${humanId}:${name}`);
      result.laborCapacityUtilization = result.laborCapacity ? plannedLabor / result.laborCapacity : null;
    }
    return {...result, supply, missingNutrients, storedKcal, diet, targets, nutrientCeilings,
      storedKg: Object.values(supply).reduce((total, kg) => total + kg, 0)};
  }

  function cropChoice(crop, group, flow) {
    const foodId = crop.foodId ?? group.foodId;
    const forage = group.systemId === "managed_leafy_browse_forage";
    return {crop, ha: flow.hectares, pool: crop.landClass, supply: forage ? {} : {[foodId]: flow.stored},
      labor: flow.labor, grain: group.systemId === "grain" && foodId === "food.grain" ? flow.stored : 0,
      forage: forage ? flow.stored : 0, recovered: flow.recoveredFeed?.kg ?? 0,
      recoveryRate: flow.recoveredFeed?.fraction ? flow.recoveredFeed.labor / flow.recoveredFeed.kg : 0};
  }

  function managedBundle(ledger) {
    if (!ledger?.usedHa) return null;
    const bundle = {managed: true, supply: {}, labor: ledger.labor, grain: 0, forage: 0, recovered: 0,
      recoveryRate: 0, uplandForage: 0};
    for (const group of ledger.groups) {
      for (const crop of group.candidates) {
        if (!crop.flow) continue;
        const choice = cropChoice(crop, group, crop.flow);
        for (const [id, kg] of Object.entries(choice.supply)) bundle.supply[id] = (bundle.supply[id] ?? 0) + kg;
        for (const feed of ["grain", "forage", "recovered"]) bundle[feed] += choice[feed];
        if (choice.pool === "marginal_upland") bundle.uplandForage += choice.forage;
        bundle.recoveryRate = Math.max(bundle.recoveryRate, choice.recoveryRate);
      }
    }
    return bundle;
  }

  function rainfedChoices(ledger, catalog, fish, technology, legacyPortfolio) {
    let landLimits = ledger.pools;
    if (legacyPortfolio) {
      landLimits = Object.fromEntries(Object.keys(ledger.pools).map(pool => [pool, 0]));
      for (const [system, share] of Object.entries(legacyPortfolio.system_shares)) {
        const pool = legacyPortfolio.system_land_capability[system];
        landLimits[pool] += share * ledger.pools[pool];
      }
    }
    const crops = ledger.groups.flatMap(group => group.candidates.flatMap(crop => {
      const cap = landLimits[crop.landClass];
      if (!cap || !(crop.yieldPerHa > 0) || crop.seedAvailable === false) return [];
      return [cropChoice(crop, group, production.cropHarvest(crop, group, cap, catalog, technology))];
    }));
    const catches = fish.map(flow => ({fish: flow, supply: {[flow.foodId]: flow.edible}, labor: flow.labor}));
    return {landLimits, crops, catches};
  }

  const grazing = kind => ["grazing_sheep", "upland_dairying", "generic_grazing"].includes(kind);

  function stockChoices(cell, ledger, catalog, records, crops, technology, options) {
    if (cell.surface_class_code !== 2 || !catalog.production_systems.browse_raised_meat || !catalog.foods["food.terrestrial_meat"]) return [];
    const hasGrain = crops.some(choice => choice.grain > 0);
    const hasForage = crops.some(choice => choice.forage > 0);
    const feedScale = Math.max(1, ...crops.map(choice => Math.max(choice.grain, choice.forage, choice.recovered)));
    const recoveryRate = Math.max(0, ...crops.map(choice => choice.recoveryRate));
    const mastPerHa = (ledger.mast.score ?? 0) * (ledger.mast.mastReference ?? 0);
    const {unavailableCropIds: excluded, dairyMode, allowGenericFallbacks} = options;
    const candidates = production.livestockCandidates(cell, records, excluded, dairyMode);
    const conversion = catalog.production_systems.browse_raised_meat.conversion_output_mass_fraction;
    if (allowGenericFallbacks && conversion > 0 && crops.some(choice => choice.uplandForage > 0
      || choice.pool === "marginal_upland" && choice.forage > 0)
      && cell.browse_raised_meat_food_potential_yield_kg_per_ha_year > 0
      && !candidates.some(stock => grazing(stock.operation.livestock.system))
      && !(excluded?.size && production.livestockCandidates(cell, records, undefined, dairyMode)
        .some(stock => grazing(stock.operation.livestock.system)))) {
      const name = "Generic grazing livestock";
      candidates.push({record: {Species_ID: "generic_grazing", products: []}, product: {name: "Generic grazing meat"},
        suitability: 1, operation: {name, basis: "Broad browse habitat screen, with provisional conversion and husbandry labour per kg of stored upland forage.",
          livestock: {system: "generic_grazing",
            feed_to_gross_meat_fraction: conversion,
            labor_hours_per_kg_feed: 0.06}}});
    }
    return candidates.flatMap(stock => {
      const p = stock.operation.livestock;
      if (p.system === "woodland_pigs" && !(mastPerHa * ledger.mast.woodedHa > 0)) return [];
      if (p.system === "wetland_ducks" && (!(ledger.pools.wet_ground > 0) || !(cell.soil_salinity <= p.max_salinity))) return [];
      const forage = grazing(p.system);
      if (forage ? !hasForage : !hasGrain) return [];
      return (forage ? ["forage"] : p.max_recovered_feed_fraction ? ["grain", "recovered"] : ["grain"]).map(kind => {
        const feed = {grain: 0, forage: 0, recovered: 0, acorns: 0, [kind]: feedScale};
        if (p.system === "woodland_pigs") feed.acorns = feedScale * (1 - p.grain_ration_fraction) / p.grain_ration_fraction;
        const output = production.livestockOutput(stock, feed, catalog, 0, 0, technology, dairyMode);
        const supply = {[output.foodId]: output.edible};
        if (feed.grain) supply["food.grain"] = -feed.grain;
        return {stock, feed, supply, labor: output.stockLabor + feed.recovered * recoveryRate,
          kind: p.system, suitability: stock.suitability, mastPerHa};
      });
    });
  }

  function maximizeRainfed(ledger, choices, stocks, catalog, includePigs, managed) {
    const crops = managed ? [...choices.crops, managed] : choices.crops;
    const options = [...crops, ...choices.catches, ...stocks.filter(stock => includePigs || stock.kind !== "woodland_pigs")];
    const rows = [], limits = [];
    const targets = profileTargets(catalog.species[humanId]);
    const nutrientRows = Object.entries(targets).map(([name, target]) => ({
      need: daysPerYear * (name === "energy" ? target : target / 1000),
      supply: options.map(choice => Object.entries(choice.supply).reduce((sum, [foodId, kg]) =>
        sum + kg * solver.foodNutrient(catalog.foods[foodId], name), 0)),
    }));
    // A ration is scaled by the largest single crop feed supply. Even if
    // all crops grew to their individual caps, no stock can use more than
    // this many rations from the shared feed supply.
    const bounds = options.map(choice => choice.stock ? crops.length : 1);
    const populationScale = Math.min(...nutrientRows.map(({need, supply}) =>
      supply.reduce((sum, kg, i) => sum + Math.max(0, kg) * bounds[i], 0) / need));
    if (!(populationScale > 0)) return {options, people: 0, amounts: options.map(() => 0)};
    // Normalize each constraint after expressing production variables as
    // fractions of a pool cap, a catch entitlement, or a representative ration.
    function constrain(coefficient, limit = 0, population = 0) {
      const row = [...options.map(coefficient), population];
      const scale = Math.max(Math.abs(limit), ...row.map(Math.abs));
      if (!scale) return;
      rows.push(row.map(value => value / scale));
      limits.push(limit / scale);
    }
    for (const [pool, cap] of Object.entries(choices.landLimits)) {
      constrain(choice => choice.pool === pool ? choice.ha : 0, cap);
    }
    for (const option of choices.catches) constrain(choice => Number(choice === option), 1);
    for (const [i, option] of options.entries()) {
      if (option.stock || option.managed) constrain(choice => Number(choice === option), bounds[i]);
    }
    for (const feed of ["grain", "recovered", "forage"]) {
      constrain(choice => choice.stock
        ? choice.feed[feed] / (feed === "forage" ? choice.suitability : 1) : -(choice[feed] ?? 0));
    }
    if (options.some(choice => choice.kind === "generic_grazing")) {
      constrain(choice => choice.kind === "generic_grazing" ? choice.feed.forage
        : -(choice.uplandForage ?? (choice.pool === "marginal_upland" ? choice.forage : 0)));
    }
    for (const kind of ["woodland_pigs", "wetland_ducks"]) {
      const operation = options.find(choice => choice.kind === kind)?.stock.operation.livestock;
      if (!operation) continue;
      constrain(choice => choice.kind === kind ? choice.feed.grain / choice.suitability
        : -(choice.grain ?? 0) * operation.max_grain_fraction);
      if (kind === "wetland_ducks") constrain(choice => choice.kind === kind
        ? (choice.feed.grain + choice.feed.recovered) / (choice.suitability * choice.stock.operation.livestock.max_feed_kg_per_wet_ha)
        : choice.pool === "wet_ground" ? choice.ha : 0, ledger.pools.wet_ground);
      if (kind === "woodland_pigs") constrain(choice => choice.kind === kind
        ? choice.feed.acorns / (choice.suitability * choice.mastPerHa * choice.stock.operation.livestock.mast_access_fraction)
        : choice.ha ?? 0, ledger.mast.woodedHa);
    }
    for (const stock of new Set(stocks.map(choice => choice.stock))) {
      const fraction = stock.operation.livestock.max_recovered_feed_fraction ?? 0;
      if (fraction > 0) constrain(choice => choice.stock === stock
        ? choice.feed.recovered * (1 - fraction) - choice.feed.grain * fraction : 0);
    }
    for (const {need, supply} of nutrientRows) {
      constrain((_, i) => -supply[i], 0, need * populationScale);
    }
    constrain(choice => choice.labor, 0, -populationScale * (catalog.reference_labor_hours_per_person ?? solver.LABOR_HOURS_PER_PERSON));
    constrain(() => 0, 1, 1);
    const priority = managed ? [...options.map(choice => Number(choice.managed === true)), 0] : undefined;
    const solution = solver.maximizeProduction(rows, limits, [...options.map(() => 0), 1], priority);
    const plantsManaged = !managed || solution[options.indexOf(managed)] >= 1 - 1e-8;
    return {options, people: plantsManaged ? solution.at(-1) * populationScale : 0, amounts: solution.slice(0, -1)};
  }

  function planRainfed(ledger, cell, catalog, records, options, preparedDiet, managedLedger) {
    const technology = catalog.technologies[options.technologyId ?? "technology.baseline"];
    const legacyPortfolio = options.useLegacyLandCaps ? catalog.reference_portfolios[options.portfolioId] : null;
    const fish = solver.aquaticFlows(cell, catalog, technology, solver.FISHERIES);
    const targets = preparedDiet ?? referenceDiet(catalog, production.dietFoods(catalog.foods, records));
    const choices = rainfedChoices(ledger, catalog, fish, technology, legacyPortfolio);
    const managed = managedBundle(managedLedger);
    if (managed && ledger.mast.woodedHa !== null) {
      ledger = {...ledger, mast: {...ledger.mast, woodedHa: Math.max(0, ledger.mast.woodedHa - managedLedger.usedHa)}};
    }
    const feedSources = managed ? [...choices.crops, managed] : choices.crops;
    const stocks = stockChoices(cell, ledger, catalog, records, feedSources, technology, options);
    let plan = maximizeRainfed(ledger, choices, stocks, targets, false, managed);
    if (stocks.some(choice => choice.kind === "woodland_pigs")) {
      const withPigs = maximizeRainfed(ledger, choices, stocks, targets, true, managed);
      if (withPigs.people > plan.people + 1e-7) plan = withPigs;
    }
    const planting = new Map(), catches = [], feeds = new Map();
    const people = plan.people > 1e-8 ? plan.people : 0;
    let labor = managed?.labor ?? 0;
    plan.options.forEach((choice, index) => {
      const amount = people ? plan.amounts[index] : 0;
      if (amount <= 0 || choice.managed) return;
      labor += choice.labor * amount;
      if (choice.crop) planting.set(choice.crop, choice.ha * amount);
      else if (choice.fish) catches.push({...choice.fish, edible: choice.fish.edible * amount, labor: choice.labor * amount});
      else {
        const feed = feeds.get(choice.stock) ?? {grain: 0, forage: 0, recovered: 0, acorns: 0};
        for (const key of Object.keys(feed)) feed[key] += amount * choice.feed[key];
        feeds.set(choice.stock, feed);
      }
    });
    const revised = production.applyRainfedPlan(ledger, catalog, planting, technology);
    if (legacyPortfolio) revised.caps = choices.landLimits;
    const cropFlows = [...edibleCropFlows(revised), ...(managed ? edibleCropFlows(managedLedger) : [])];
    const groups = managed ? [...revised.groups, ...managedLedger.groups] : revised.groups;
    const harvested = groups.flatMap(group => group.candidates.filter(crop => crop.flow).map(crop => ({crop, group})));
    const grain = cropFlows.filter(flow => flow.foodId === "food.grain");
    const forage = harvested.filter(({group}) => group.systemId === "managed_leafy_browse_forage").map(({crop}) => crop.flow);
    const recoveredFeed = harvested.flatMap(({crop}) => crop.flow.recoveredFeed ? [crop.flow.recoveredFeed] : []);
    const sum = (items, field) => items.reduce((total, item) => total + item[field], 0);
    const grainKg = sum(grain, "edible"), forageKg = sum(forage, "stored");
    const recoveryRate = Math.max(0, ...feedSources.map(choice => choice.recoveryRate));
    const outputs = [...feeds].map(([stock, feed]) => production.livestockOutput(stock, feed, catalog,
      (feed.grain ? sum(grain, "labor") * feed.grain / grainKg : 0)
      + (feed.forage ? sum(forage, "labor") * feed.forage / forageKg : 0) + feed.recovered * recoveryRate,
      feed.forage ? sum(forage, "hectares") * feed.forage / forageKg : 0, technology, options.dairyMode));
    const grainUsed = outputs.reduce((total, output) => total + output.feed.grain, 0);
    const grainShare = grainKg ? Math.min(1, grainUsed / grainKg) : 0;
    const humanCrops = cropFlows.map(flow => flow.foodId === "food.grain"
      ? {...flow, edible: flow.edible * (1 - grainShare), labor: flow.labor * (1 - grainShare)} : flow);
    const result = solve(targets, [...humanCrops, ...outputs], catches, people, labor);
    if (!people) result.missingNutrients = Object.keys(result.targets).filter(name =>
      !plan.options.some(choice => Object.entries(choice.supply).some(([food, kg]) => kg > 0 && solver.foodNutrient(targets.foods[food], name) > 0)));
    return {ledger: revised, plan: {fish, catches, result, hasProduction: choices.crops.length > 0 || catches.length > 0 || fish.length > 0,
      livestock: {outputs, grainUsed, grainShare, recoveredFeed,
      recoveredFeedAvailable: sum(recoveredFeed, "kg"), recoveredFeedUsed: outputs.reduce((total, output) => total + output.feed.recovered, 0)}}};
  }

  function prepareCatalogueReference(areaHa, catalog, scenario) {
    const records = scenario.catalogue_records;
    const options = {flexible: true, portfolioId: scenario.scenario, technologyId: scenario.technology,
      useLegacyLandCaps: scenario.version === "reference-human-food-3",
      allowUplandForageFallback: scenario.version === "reference-human-food-5",
      allowGenericFallbacks: !["reference-human-food-3", "reference-human-food-4", "reference-human-food-5"].includes(scenario.version),
      dairyMode: scenario.dairy_mode};
    const dietCatalog = referenceDiet(catalog, production.dietFoods(catalog.foods, records));
    return (cell, detailed = false) => {
      const crops = production.build(cell, areaHa, catalog, records, options);
      const {ledger, plan} = planRainfed(crops, cell, catalog, records, options, dietCatalog);
      const diet = plan.result;
      const binding = diet.bindingNutrients.map(name => name.split(":")[1]);
      const constraints = diet.population > 0
        ? [...binding, ...(diet.laborCapacityUtilization >= 1 - 1e-7 ? ["labour"] : [])]
        : !plan.hasProduction ? ["no_food"] : diet.missingNutrients.length ? diet.missingNutrients : ["labour"];
      const fishKg = plan.catches.reduce((total, fish) => total + fish.edible, 0);
      const result = {ledger: {...ledger, mapReference: true}, population: {
        grounded: diet, technologyName: catalog.technologies[scenario.technology].name,
        foods: Object.entries(diet.supply).map(([id, kg]) => [dietCatalog.foods[id].name, 0, kg]),
        livestock: plan.livestock, dairyOption: plan.livestock.outputs.find(output => output.dairy),
        fishKg, constraints,
      }};
      if (detailed) {
        const flows = ledger.groups.flatMap(group => group.candidates.filter(candidate => candidate.flow).map(candidate => ({
          name: candidate.name, pool: candidate.landClass, hectares: candidate.flow.hectares,
          stored: candidate.product.uses.some(use => use.kind === "human_food")
            ? candidate.flow.stored * (group.systemId === "grain" && candidate.foodId === "food.grain"
              ? 1 - plan.livestock.grainShare : 1) : 0,
        })));
        flows.push(...plan.livestock.outputs.map(stock => ({name: stock.name, pool: null, hectares: 0, stored: stock.edible})),
          ...plan.catches.map(fish => ({name: fish.name, pool: null, hectares: 0, stored: fish.edible})));
        result.reference = {people: Number(diet.population.toFixed(6)), stored: Number(diet.storedKg.toFixed(2)),
          diet, dryHa: ledger.dryHa, caps: ledger.caps ?? ledger.pools, flows, constraints};
      }
      return result;
    };
  }

  function chooseLivestock(cell, catalog, solverCatalog, records, rainfed, managed, cropFlows, fish, unavailableStockIds) {
    const allocate = production.prepareLivestock(cell, catalog, records, rainfed, managed, cropFlows, unavailableStockIds);
    const singles = new Map(production.livestockSystems.map(kind => [kind, allocate([kind])]).filter(([, option]) => option.outputs.length));
    const dairyOption = singles.get("upland_dairying")?.outputs[0] ?? null;
    const combinations = [...singles.keys()].reduce((subsets, kind) => [...subsets, ...subsets.map(set => [...set, kind])], [[]]);
    const alternatives = [];
    let best;
    function evaluate(livestock) {
      const humanCrops = cropFlows.map(flow => production.grainFeed(flow) ? {...flow,
        edible: flow.edible * (1 - livestock.grainShare), labor: flow.labor * (1 - livestock.grainShare)} : flow);
      const flows = [...humanCrops, ...livestock.outputs];
      return {livestock, flows, result: solve(solverCatalog, flows, fish)};
    }
    for (const kinds of combinations) {
      const livestock = kinds.length === 1 ? singles.get(kinds[0]) : allocate(kinds);
      if (livestock.outputs.length !== kinds.length) continue;
      let option = evaluate(livestock);
      if (livestock.recoveredFeedAvailable > 0 && kinds.includes("woodland_pigs") && kinds.includes("wetland_ducks")) {
        const duckFirst = allocate([...kinds].reverse());
        if (duckFirst.outputs.length === kinds.length && duckFirst.recoveredFeedUsed > 0) {
          const alternate = evaluate(duckFirst);
          if (alternate.result.population > option.result.population + 1e-6 ||
              Math.abs(alternate.result.population - option.result.population) <= 1e-6 &&
              duckFirst.grainUsed < option.livestock.grainUsed) option = alternate;
        }
      }
      const {livestock: adopted, result} = option;
      alternatives.push({kinds, names: adopted.outputs.map(output => output.name), grainUsed: adopted.grainUsed,
        recoveredFeedUsed: adopted.recoveredFeedUsed, population: result.population});
      const improvement = result.population - (best?.result.population ?? 0);
      const tied = Math.abs(improvement) <= 1e-6;
      if (!best || improvement > 1e-6 || tied && (adopted.grainUsed < best.livestock.grainUsed - 1e-6
        || Math.abs(adopted.grainUsed - best.livestock.grainUsed) <= 1e-6 && kinds.length < best.kinds.length)) {
        best = {kinds, ...option};
      }
    }
    return {...best, dairyOption, alternatives: alternatives.map(option => ({...option, selected: option.kinds === best.kinds}))};
  }

  function calculate(ledger, cell, catalog, records, unavailableCropIds, plan) {
    const dietFoods = production.dietFoods(catalog.foods, records);
    const solverCatalog = referenceDiet(catalog, dietFoods);
    const result = {
      worldPeople: cell.local_food_support_people ?? cell.population_support_conservative_people,
      legacyWorld: !Number.isFinite(cell.local_food_support_people),
      laborHoursPerPerson: catalog.reference_labor_hours_per_person ?? solver.LABOR_HOURS_PER_PERSON,
      targets: profileTargets(solverCatalog.species[humanId]),
    };

    const technology = catalog.technologies["technology.baseline"];
    const fish = plan?.fish ?? solver.aquaticFlows(cell, catalog, technology, solver.FISHERIES);
    const managed = ledger.mode ? ledger : null;
    const rainfed = plan?.rainfed ?? (managed ? production.build(cell, ledger.areaHa, catalog, records, {
      unavailableCropIds, reservedHaByPool: managed.plantedByPool,
    }) : ledger);
    const rainfedFlows = edibleCropFlows(rainfed);
    const managedFlows = managed ? edibleCropFlows(managed) : [];
    const cropFlows = [...rainfedFlows, ...managedFlows];
    const adopted = plan ?? chooseLivestock(cell, catalog, solverCatalog, records, rainfed, managed, cropFlows, fish, unavailableCropIds);
    const genericMeat = production.genericMeat(cell, ledger, catalog);
    const generic = solve(solverCatalog, [...ledger.genericFoodFlows, ...(genericMeat ? [genericMeat] : [])], fish);
    const grounded = adopted.result;
    const foods = [...new Set([...Object.keys(generic.supply), ...Object.keys(grounded.supply)])].sort()
      .map(id => [dietFoods[id].name, generic.supply[id] ?? 0, grounded.supply[id] ?? 0]);
    const plantedByPool = Object.fromEntries(Object.keys(ledger.pools).map(pool => [
      pool, (rainfed.plantedByPool[pool] ?? 0) + (managed?.plantedByPool[pool] ?? 0),
    ]));
    const catches = plan?.catches ?? fish;
    return {...result, generic, grounded, foods, plantedByPool, technologyName: technology.name, livestock: adopted.livestock, livestockOptions: adopted.alternatives,
      genericMeat, dairyOption: plan?.livestock.outputs.find(output => output.dairy) ?? adopted.dairyOption,
      fishKg: catches.reduce((sum, flow) => sum + flow.edible, 0),
      fishHarvest: managed && plan ? catches.map(({name, edible}) => ({name, edible})) : undefined,
      managedHa: managed?.usedHa ?? 0, managedPools: managed?.plantedByPool ?? {},
      rainfedHa: rainfed.usedHa, rainfedKcal: rainfed.kcal, flexibleRainfed: Boolean(plan),
      rainfedPlantings: managed && plan ? rainfed.groups.flatMap(group => group.candidates
        .filter(crop => crop.flow).map(({name, landClass: pool, flow: {hectares, stored, labor}}) =>
          ({name, pool, hectares, stored, labor}))) : undefined};
  }

  function reference(cell, areaHa, catalog, scenario) {
    const ledger = production.referenceLedger(cell, areaHa, catalog, scenario);
    const withdrawals = scenario.options && Object.fromEntries(scenario.options.flatMap((option, index) =>
      option.kind ? [[option.kind, cell.local_food_support_allocation[index]]] : []));
    const fish = solver.aquaticFlows(cell, catalog, ledger.technology, solver.FISHERIES, withdrawals).map(flow => ({
      ...flow, gross: flow.grossOutput, stored: flow.edible,
    }));
    const diet = solve(referenceDiet(catalog), ledger.flows, fish, withdrawals ? cell.local_food_support_people : undefined);
    const ceilings = cell.local_food_support_nutrient_ceilings;
    const nutrientCeilings = ceilings ? Object.fromEntries(Object.keys(dailyTargets).map((name, i) => [name, ceilings[i]]))
      : diet.nutrientCeilings;
    if (ceilings) diet.missingNutrients = Object.keys(dailyTargets).filter(name => nutrientCeilings[name] === 0);
    return {...ledger, flows: [...ledger.flows, ...fish], diet,
      people: cell.local_food_support_people, nutrientCeilings,
      stored: cell.local_food_support_stored_kg,
      potentialLabor: cell.local_food_support_potential_labour_hours,
      laborHoursPerPerson: catalog.reference_labor_hours_per_person ?? solver.LABOR_HOURS_PER_PERSON,
      constraints: scenario.constraints.filter((_, index) => (cell.local_food_support_constraints & (1 << index)) !== 0)};
  }

  function evaluateScenario(cell, areaHa, catalog, records, options = {}) {
    const managed = options.modeId && options.modeId !== "baseline"
      ? production.build(cell, areaHa, catalog, records, options) : null;
    const settings = {...options, modeId: "baseline", flexible: true, allowGenericFallbacks: true,
      reservedHaByPool: managed?.plantedByPool ?? options.reservedHaByPool};
    const candidateLedger = production.build(cell, areaHa, catalog, records, settings);
    const {ledger: rainfed, plan} = planRainfed(candidateLedger, cell, catalog, records, settings, undefined, managed);
    const ledger = managed ?? rainfed;
    return {ledger, population: calculate(ledger, cell, catalog, records, options.unavailableCropIds, {...plan, rainfed})};
  }

  root.ProductionPopulation = {calculate, chooseLivestock, edibleCropFlows, dailyTargets, daysPerYear,
    reference, referenceDiet, evaluateScenario, prepareCatalogueReference, defaultLaborHoursPerPerson: solver.LABOR_HOURS_PER_PERSON};
  if (typeof module !== "undefined") module.exports = root.ProductionPopulation;
})(typeof window !== "undefined" ? window : globalThis);
