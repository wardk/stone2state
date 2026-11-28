"use strict";

importScripts("../world_columns.js", "../production_ledger.js", "../settlement_solver.js",
  "../production_population.js", "model.js");

const L = ProductionLedger;
const P = ProductionPopulation;
const S = SettlementSolver;
const human = "reference_human";
const sheep = new Set(["grazing_sheep", "upland_dairying"]);
const importedOil = "sandbox.imported_oil";
let data, plans, diet;

async function json(url) {
  const result = await fetch(url);
  if (!result.ok) throw Error(`Could not load ${url} (${result.status}).`);
  return result.json();
}

function dietCatalog(catalog, records) {
  const foods = L.dietFoods(catalog.foods, records);
  foods[importedOil] = {name: "Trial imported oil", energy_kcal_per_edible_kg: 8840,
    protein_kg_per_edible_kg: 0, fat_kg_per_edible_kg: 1, fibre_kg_per_edible_kg: 0};
  return P.referenceDiet(catalog, foods);
}

function cropGroup(foodId) {
  if (foodId === "food.grain") return "dry_grain";
  if (foodId === "food.pulse") return "dry_pulses";
  if (foodId === "food.root") return "roots_and_tubers";
  if (foodId === "food.fruit") return "fruit";
  if (foodId.endsWith(".marsh_elder_seed")) return "marsh_elder_seed";
  if (foodId.endsWith("_oil")) return foodId.split(".").at(-1);
  return foodId;
}

function cropTraces(ledgers, grainShare) {
  return ledgers.flatMap(ledger => ledger.groups.flatMap(group => group.candidates.flatMap(crop => {
    if (!crop.flow || !crop.product.uses.some(use => use.kind === "human_food")) return [];
    const {flow, foodId, landClass} = crop;
    const fraction = group.systemId === "grain" && crop.nutrition?.fat_kg_per_edible_kg !== 1 ? 1 - grainShare : 1;
    const key = cropGroup(foodId);
    const keys = [key];
    if (key.endsWith("_oil")) keys.push("edible_oil");
    if (key === "roots_and_tubers" && landClass === "wet_ground") keys.push("wet_ground_roots");
    return [{keys, source: crop.product.name, hectares: flow.hectares, gross: flow.gross,
      stored: flow.stored, edible: flow.stored * fraction}];
  })));
}

function livestockTrace(output) {
  const key = output.kind === "grazing_sheep" ? "mutton"
    : output.kind === "upland_dairying" ? "sheep_cheese" : output.foodId;
  return {keys: [key], source: output.name, gross: output.gross, stored: output.edible, edible: output.edible,
    hectares: output.dairy?.forageHa, forageDry: output.dairy?.forageDryKg, ewes: output.dairy?.ewes};
}

function prepare(source, catalog, records, registry, area) {
  const {tile} = source;
  const fish = S.aquaticFlows(tile, catalog, catalog.technologies["technology.baseline"], S.FISHERIES);
  function evaluate(rainfed, managed) {
    const ledgers = managed ? [rainfed, managed] : [rainfed];
    const crops = ledgers.flatMap(P.edibleCropFlows);
    return {ledgers, ...P.chooseLivestock(tile, catalog, diet, records, rainfed, managed, crops, fish)};
  }
  const rainfed = L.build(tile, area, catalog, records);
  let preferred = evaluate(rainfed, null);
  for (const [modeId, mode] of Object.entries(registry.modes)) {
    if (modeId === "baseline" || mode.rule === "grazing_dairy") continue;
    for (const pulseRotation of mode.pulse_rotation_treatment ? [false, true] : [false]) {
      const managed = L.build(tile, area, catalog, records, {modeId, pulseRotation, riceSources: source.riceSources});
      if (!managed.usedHa || pulseRotation && !managed.mode.rotation?.plantedHa) continue;
      const rest = L.build(tile, area, catalog, records, {reservedHaByPool: managed.plantedByPool});
      const trial = evaluate(rest, managed);
      const a = trial.result, b = preferred.result;
      if (a.population > b.population + 1e-6 || Math.abs(a.population - b.population) <= 1e-6 && a.storedKcal > b.storedKcal) {
        preferred = trial;
      }
    }
  }
  const sheepOutputs = preferred.livestock.outputs.filter(output => sheep.has(output.kind));
  const traces = cropTraces(preferred.ledgers, preferred.livestock.grainShare);
  traces.push(...preferred.livestock.outputs.filter(output => !sheep.has(output.kind)).map(livestockTrace));
  const {local, share, dispersedShare, residents} = source;
  return {local, share, dispersedShare, residents, fixed: preferred.flows.filter(flow => !sheep.has(flow.kind)),
    fish, traces, sheepOutputs, dairy: preferred.dairyOption};
}

function accumulate(target, trace, share, fraction = 1) {
  if (!(share > 0 && fraction > 0)) return;
  for (const key of trace.keys) {
    const item = target[key] ??= {delivered: 0, stored: 0, gross: 0, hectares: 0, forageDry: 0, ewes: 0, contributions: {}};
    item.delivered += trace.edible * share * fraction;
    for (const metric of ["stored", "gross", "hectares", "forageDry", "ewes"]) item[metric] += (trace[metric] ?? 0) * fraction;
    item.contributions[trace.source] = (item.contributions[trace.source] ?? 0) + trace.edible * share * fraction;
  }
}

function dairyFromForage(output, settings) {
  const {dairy} = output;
  const annualFeedKgPerEwe = settings.annualFeedKgPerEwe ?? dairy.annualFeedKgPerEwe;
  const milkKgPerEwe = settings.milkKgPerEwe ?? dairy.milkKgPerEwe;
  const recovery = settings.cheeseRecovery ?? output.recovery;
  const storage = settings.cheeseStorage ?? output.storage;
  const ewes = dairy.forageDryKg / annualFeedKgPerEwe;
  const gross = ewes * milkKgPerEwe;
  const stockLabor = output.stockLabor * ewes / dairy.ewes;
  return {...output, gross, edible: gross * recovery * storage, labor: output.feedLabor + stockLabor,
    dairy: {...dairy, ewes}};
}

function bounded(value, low, high) {
  return Number.isFinite(value) ? Math.max(low, Math.min(high, value)) : undefined;
}

function trialParameters(input = {}) {
  return {
    share: bounded(input.share, 0, 1) ?? 0,
    annualFeedKgPerEwe: bounded(input.annualFeedKgPerEwe, 100, 1200),
    milkKgPerEwe: bounded(input.milkKgPerEwe, 10, 200),
    cheeseRecovery: bounded(input.cheeseRecovery, .05, .30),
    cheeseStorage: bounded(input.cheeseStorage, .10, 1),
    fishRecovery: bounded(input.fishRecovery, 0, 1) ?? 0,
    redirect: bounded(input.redirect, 0, 1) ?? 0,
    oilKg: bounded(input.oilKg, 0, 250000000) ?? 0,
  };
}

function summarize(input) {
  const settings = trialParameters(input);
  const supply = {local: {}, catchment: {}, trade: {}}, dietSupply = {};
  const portions = (value, fraction) => ({...value, edible: value.edible * fraction, labor: value.labor * fraction});
  let redirectedKg = 0;
  for (const plan of plans) {
    const share = plan.dairy ? settings.share : 0;
    const flocks = plan.sheepOutputs.map(output => [output.dairy ? dairyFromForage(output, settings) : output, 1 - share]);
    if (share > 0) flocks.push([dairyFromForage(plan.dairy, settings), share]);
    const fish = plan.fish.map(flow => ({...flow, edible: flow.edible + flow.storageLoss * settings.fishRecovery}));
    const flows = [...plan.fixed, ...fish, ...flocks.map(([flow, fraction]) => portions(flow, fraction))];
    const labor = flows.reduce((sum, flow) => sum + flow.labor, 0);
    const factor = labor ? Math.min(1, plan.residents * S.LABOR_HOURS_PER_PERSON / labor) : 1;
    const extraShare = Math.min(Math.max(0, 1 - plan.share), Math.max(0, plan.dispersedShare ?? 0) * settings.redirect);
    const delivery = (plan.share + extraShare) * factor;
    redirectedKg += flows.reduce((sum, flow) => sum + flow.edible, 0) * extraShare * factor;
    const traceInto = target => {
      for (const trace of plan.traces) accumulate(target, trace, delivery);
      for (const flow of fish) accumulate(target, {keys: ["mixed_fish"], source: flow.name, gross: flow.grossOutput,
        stored: flow.edible, edible: flow.edible}, delivery);
      for (const [output, fraction] of flocks) accumulate(target, livestockTrace(output), delivery, fraction);
    };
    traceInto(supply.catchment);
    if (plan.local) traceInto(supply.local);
    for (const flow of flows) if (flow.edible > 0) {
      dietSupply[flow.foodId] = (dietSupply[flow.foodId] ?? 0) + flow.edible * delivery;
    }
  }
  if (settings.oilKg > 0) {
    dietSupply[importedOil] = settings.oilKg;
    accumulate(supply.trade, {keys: ["edible_oil"], source: "Assumed oil import", gross: 0,
      stored: settings.oilKg, edible: settings.oilKg}, 1);
  }
  const flows = Object.entries(dietSupply).map(([foodId, edible]) => ({foodId, edible, labor: 0}));
  const result = S.evaluate({catalog: diet, supply: dietSupply, flows, labor: 0}, {[human]: 1});
  return {supply, support: result.population, redirectedKg, settings,
    binding: result.bindingNutrients.map(value => value.split(":")[1])};
}

self.onmessage = async ({data: request}) => {
  try {
    if (request.type === "init") {
      const [catalogue, profiles] = await Promise.all([
        json("../../backend/data/species_catalog.json"), json("../../backend/data/settlement_ideal_types/profiles.json"),
      ]);
      const {id, seed, snapshot} = request;
      const registry = catalogue.production_mode_registry;
      L.configureModes(registry);
      if (snapshot && id === snapshot.id && String(snapshot.seed) === seed) {
        data = snapshot;
      } else {
        self.postMessage({type: "status", message: "Loading the world export…"});
        const world = WorldColumns.expand(await json("../../output/world.json"));
        if (seed && String(world.seed) !== seed) throw Error("This link points to a different world export. Choose a settlement on the map.");
        data = FoodSandbox.extract(world, id || FoodSandbox.referenceSite(world, profiles));
      }
      self.postMessage({type: "status", message: `Calculating food from ${data.sources.length} source cells…`});
      const records = [...catalogue.species, ...(catalogue.production_species ?? [])].filter(record => record.products?.length);
      diet = dietCatalog(data.catalog, records);
      plans = data.sources.map(source => prepare(source, data.catalog, records, registry, data.areaHa));
      const {catalog, sources, ...settlement} = data;
      const dairy = plans.filter(plan => plan.dairy);
      const example = dairy[0]?.dairy;
      self.postMessage({type: "ready", settlement, profiles, sourceCount: sources.length, dairyCells: dairy.length,
        fishCells: plans.filter(plan => plan.fish.some(flow => flow.storageLoss > 0)).length,
        dispersedCells: plans.filter(plan => plan.dispersedShare > 0).length,
        dairyDefaults: example ? {annualFeedKgPerEwe: example.dairy.annualFeedKgPerEwe,
          milkKgPerEwe: example.dairy.milkKgPerEwe, cheeseRecovery: example.recovery, cheeseStorage: example.storage} : null,
        baseline: summarize(), maximumDairy: dairy.length ? summarize({share: 1}) : null});
    } else if (request.type === "trial" && plans) {
      self.postMessage({type: "result", id: request.id, results: summarize(request.settings)});
    }
  } catch (error) {
    self.postMessage({type: "error", message: error.message});
  }
};
