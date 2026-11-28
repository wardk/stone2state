const assert = require("node:assert/strict");
const {test} = require("node:test");
const {build, screenMode, configureModes, riceWaterSources, livestock, prepareLivestock} = require("../frontend/production_ledger.js");
const {markup, markdown} = require("../frontend/production_ledger_view.js");
const {calculate, dailyTargets, daysPerYear, edibleCropFlows, evaluateScenario, prepareCatalogueReference} = require("../frontend/production_population.js");
const {species, production_species, production_mode_registry} = require("../backend/data/species_catalog.json");
const allCrops = [...species, ...production_species];

const systemPools = {
  grain: "cultivable_fields", pulses: "cultivable_fields", roots: "wet_ground",
  fruit: "orchard_ground", managed_leafy_browse_forage: "marginal_upland",
};
const systems = Object.keys(systemPools);
const multipliers = Object.fromEntries(systems.map(id => [id, 1]));
const foodIds = {grain: "food.grain", pulses: "food.pulse", roots: "food.root", fruit: "food.fruit", managed_leafy_browse_forage: "food.leafy_fibrous"};
const catalog = {
  reference_portfolios: {"portfolio.diversified-reference": {
    system_shares: Object.fromEntries(systems.map(id => [id, 0.20])),
    system_land_capability: systemPools,
  }},
  technologies: {"technology.baseline": {
    yield_multiplier_by_system: multipliers, labor_multiplier_by_system: multipliers,
    processing_survival_multiplier: 1, storage_survival_multiplier: 1,
  }},
  foods: Object.fromEntries(Object.values(foodIds).map(id => [id, {energy_kcal_per_edible_kg: 2,
    protein_kg_per_edible_kg: id === foodIds.pulses ? 0.22 : 0.08}])),
  production_systems: Object.fromEntries(systems.map(id => [id, {
    id, output_food_id: foodIds[id], reference_yield_kg_per_ha_year: 100,
    edible_fraction: 0.8, processing_survival: 0.5, storage_survival: 0.5,
    required_growing_season_fraction: 0.5, salinity_sensitivity: 1, labor_hours_per_ha_year: 5, nutrient_response_floor: 0.25,
  }])),
};
const cell = {
  surface_class_code: 2, shore_dry_land_fraction: 0.8,
  land_capability_cultivable_fields_fraction: 0.4, land_capability_wet_ground_fraction: 0.2,
  land_capability_marginal_upland_fraction: 0.1, land_capability_orchard_ground_fraction: 0.1,
  annual_temperature_c: 11, seasonal_temperature_amplitude_c: 12,
  annual_precipitation_mm: 950, seasonal_precipitation_mm: [250, 250, 250, 200],
  elevation_m: 250, slope_m_per_km: 25, vegetation_moisture_availability: 0.65,
  mineral_nutrient_supply: 0.72, growing_season_fraction: 0.7, soil_salinity: 0,
  clay_fraction: 0.3, waterlogging_fraction: 0.3, estuary_id: -1,
  geomorphic_floodplain_fraction: 0, river_segment_id: -1, tree_cover_fraction: 0.6,
  ...Object.fromEntries(systems.map(id => [`${id}_food_potential_yield_kg_per_ha_year`, 60])),
};

test("reference and trial reports share their main sections on screen and in Markdown", () => {
  const world = {seed: 1, cell_width_km: 25, cell_height_km: 25,
    reference_food_support: {scenario: "portfolio.diversified-reference", technology: "technology.baseline", version: "test"},
    carrying_capacity_catalog: {...catalog, reference_labor_hours_per_person: 1700,
      reference_human: {fibre_requirement_g_per_day: 30}}};
  const tile = {...cell, x_index: 1, y_index: 2};
  const diet = {population: 0, storedKg: 0, storedKcal: 0, activeLabor: 0, laborCapacity: 0,
    diet: [], missingNutrients: ["fibre"], nutrientCeilings: {fibre: 0}};
  const reference = {reference: true, people: 0, dryHa: 50000, stored: 100,
    pools: {marginal_upland: 100}, flows: [{name: "Browse-fed pastoral meat", pool: "marginal_upland", hectares: 12, stored: 100}],
    constraints: ["fibre"], diet, nutrientCeilings: diet.nutrientCeilings, laborHoursPerPerson: 2000};
  const trial = build(tile, 62500, catalog, species);
  const population = {grounded: diet, laborHoursPerPerson: 2000};
  const headings = ["Population support", "Land budget", "Annual production and losses", "Nutrition and labour"];
  for (const [ledger, result] of [[reference, undefined], [trial, population]]) {
    const html = markup(ledger, result, world);
    assert.deepEqual([...html.matchAll(/<h2>([^<]+)<\/h2>/g)].map(match => match[1]), headings);
    assert.match(html, /<h2>Population support<\/h2>[\s\S]+<details class="ledger-group"><summary>Scenario assumptions<\/summary>/);
    assert.doesNotMatch(html.split("<h2>Land budget")[0], /Daily diet targets|Food labour allowance|Unallocated dry land|Model version/);
    assert.match(html, /<h2>Land budget[\s\S]+Unallocated dry land/);
    const doc = markdown(ledger, world, tile, [], result);
    assert.deepEqual([...doc.matchAll(/^## (.+)$/gm)].slice(0, 5).map(match => match[1]), ["Reference human assumptions", ...headings]);
    assert.match(doc, /## Reference human assumptions[\s\S]*30 g fibre[\s\S]*h\/person\/year\n\n## Population support/);
    assert.doesNotMatch(doc.split("## Land budget")[0].split("## Population support")[1], /Dry land|Daily diet targets|Model version/);
    assert.match(doc, /Nutrient ceilings before labour/);
    assert.match(doc, /One person, one day/);
  }
  assert.doesNotMatch(markdown(reference, world, tile), /Pearl millet seed/);
  const flexibleWorld = {...world, reference_food_support: {...world.reference_food_support, options: [{id: "pearl_millet"}]}};
  const referenceDoc = markdown(reference, flexibleWorld, tile);
  assert.match(referenceDoc, /### Seed and stock assumptions[\s\S]*Pearl millet seed[\s\S]*Generic browse-fed livestock[\s\S]*Fixed when the world is generated/);
  assert.doesNotMatch(markdown(trial, flexibleWorld, tile, [], population), /Fixed when the world is generated/);
});

test("large ledger totals use K, M and B in the report and Markdown", () => {
  const ledger = build(cell, 62500, catalog, species);
  ledger.groups.find(group => group.systemId === "roots").generic.kcal = 9_842_305_112.96;
  const world = {carrying_capacity_catalog: catalog, cell_width_km: 25, cell_height_km: 25};
  const tile = {...cell, x_index: 1, y_index: 2};
  const grounded = {population: 86_523, storedKg: 31_576_886, diet: [], nutrientCeilings: {}, bindingNutrients: []};
  const population = {grounded};
  const html = markup(ledger, population, world);
  assert.match(html, /Local food support<\/dt><dd>86[.,]52K people/);
  assert.match(html, /Stored edible food<\/dt><dd>31[.,]58M kg\/year/);
  assert.match(html, /Generic comparison<\/strong><span>9[.,]84B kcal\/yr/);
  assert.match(markdown(ledger, world, tile, [], population), /9[.,]84B kcal\/yr/);
});

test("wet-ground camas and generic roots reconcile independently through storage", () => {
  const cropRecords = species.filter(record => ["FL_246", "FL_041", "FL_002"].includes(record.Species_ID));
  const ledger = build(cell, 62500, catalog, cropRecords);
  const roots = ledger.groups.find(group => group.systemId === "roots");
  const camas = roots.candidates.find(candidate => candidate.id === "FL_246");
  assert.equal(camas.landClass, "wet_ground");
  assert.equal(camas.product.id, "camas_bulb");
  assert.equal(camas.flow.hectares, 2500);
  assert.ok(camas.flow.gross < 250000 && camas.flow.gross > 200000);
  assert.equal(camas.flow.gross, camas.flow.inedibleLoss + camas.flow.processingLoss + camas.flow.storageLoss + camas.flow.stored);
  assert.equal(camas.flow.kcal, camas.flow.stored * 2);
  assert.equal(roots.generic.kcal, 60000);
  assert.equal(ledger.dryHa, 50000);
  assert.equal(ledger.usedHa + ledger.unusedDryHa, ledger.dryHa);
  const forage = ledger.groups.find(group => group.systemId === "managed_leafy_browse_forage");
  assert.ok(forage.candidates[0].flow.stored > 0);
  assert.equal(forage.candidates[0].flow.kcal, 0);
  assert.ok(ledger.mast.mastKg > 0);
  assert.match(markup(ledger), /Camas bulbs.*Bulb.*Fresh/);
  const rich = build({...cell, mineral_nutrient_supply: 0.99}, 62500, catalog, cropRecords);
  const richCamas = rich.groups.find(group => group.systemId === "roots").candidates[0];
  assert.equal(richCamas.factors.find(item => item.label === "Mineral nutrient supply").score, 1);
});

test("rain-fed upland forage falls back only when named upland forage yields zero", () => {
  const clover = allCrops.filter(record => record.Species_ID === "FL_041");
  const dry = {...cell, annual_precipitation_mm: 303.5};
  const forage = ledger => ledger.groups.find(group => group.systemId === "managed_leafy_browse_forage").candidates;
  const baseline = (tile, unavailableCropIds) => evaluateScenario(tile, 62500, catalog, clover,
    {modeId: "baseline", unavailableCropIds}).ledger;
  const dryChoices = forage(baseline(dry));
  assert.equal(dryChoices.find(candidate => candidate.id === "FL_041").yieldPerHa, 0);
  assert.ok(dryChoices.some(candidate => candidate.name === "Generic upland forage" && candidate.yieldPerHa > 0));
  const wetChoices = forage(baseline(cell));
  assert.ok(wetChoices.some(candidate => candidate.id === "FL_041" && candidate.yieldPerHa > 0 && !candidate.flow));
  assert.ok(wetChoices.every(candidate => candidate.id !== "generic"));
  assert.ok(forage(baseline(cell, new Set(["FL_041"]))).every(candidate => candidate.id !== "generic"));
  assert.ok(forage(baseline({...dry, managed_leafy_browse_forage_food_potential_yield_kg_per_ha_year: 0}))
    .every(candidate => candidate.id !== "generic"));
  assert.ok(forage(baseline({...dry, land_capability_marginal_upland_fraction: 0})).every(candidate => candidate.id !== "generic"));
  const snapshot = {catalogue_records: clover, technology: "technology.baseline", scenario: "portfolio.diversified-reference"};
  const selectReference = version => prepareCatalogueReference(62500, catalog, {...snapshot, version})(dry).ledger;
  assert.ok(forage(selectReference("reference-human-food-4")).every(candidate => candidate.id !== "generic"));
  assert.ok(forage(selectReference("reference-human-food-5")).some(candidate => candidate.name === "Generic upland forage"));
});

test("dry-ground roots draw on spare fields without spending the wet budget twice", () => {
  const warm = {...cell, annual_temperature_c: 26, seasonal_temperature_amplitude_c: 4,
    annual_precipitation_mm: 1500, seasonal_precipitation_mm: [375, 375, 375, 375],
    vegetation_moisture_availability: 0.55, mineral_nutrient_supply: 0.65};
  const ledger = build(warm, 62500, catalog, species.filter(record => record.Species_ID === "FL_117"));
  const roots = ledger.groups.find(group => group.systemId === "roots");
  const allocated = roots.candidates.filter(candidate => candidate.flow);
  assert.equal(allocated.length, 1);
  assert.equal(allocated[0].landClass, "cultivable_fields");
  assert.equal(allocated[0].flow.hectares, roots.budget);
  assert.equal(ledger.available.wet_ground, ledger.pools.wet_ground);
});

test("root fallback eligibility is determined separately for each compatible land pool", () => {
  const warm = {...cell, annual_temperature_c: 26, seasonal_temperature_amplitude_c: 4,
    annual_precipitation_mm: 1500, seasonal_precipitation_mm: [375, 375, 375, 375],
    vegetation_moisture_availability: 0.55, mineral_nutrient_supply: 0.65};
  const sys = catalog.production_systems.roots;
  const foodCatalog = {...catalog, production_systems: {...catalog.production_systems, roots: {
    ...sys, land_capability_weights: {cultivable_fields: 1, wet_ground: 1},
  }}};
  const records = species.filter(record => record.Species_ID === "FL_117");
  const {ledger} = evaluateScenario(warm, 62500, foodCatalog, records, {unavailableCropIds: new Set(["FL_117"])});
  const roots = ledger.groups.find(group => group.systemId === "roots");
  assert.ok(roots.candidates.some(crop => crop.id === "FL_117" && crop.landClass === "cultivable_fields" && crop.yieldPerHa > 0));
  assert.deepEqual(roots.candidates.filter(crop => crop.id === "generic").map(crop => crop.landClass), ["wet_ground"]);
});

test("human-reference ledgers fill catalogue gaps within the remaining land budget", () => {
  const cropRecords = species.filter(record => record.Species_ID === "FL_246");
  const ledger = build(cell, 62500, {...catalog, reference_human: {id: "reference_human"}}, cropRecords, {
    reservedHaByPool: {cultivable_fields: 10000}, unavailableCropIds: new Set(["FL_246"]),
  });
  const grain = ledger.groups.find(group => group.systemId === "grain");
  const roots = ledger.groups.find(group => group.systemId === "roots");
  assert.equal(grain.candidates[0].id, "generic");
  assert.equal(grain.candidates[0].flow.hectares, 3000);
  assert.equal(roots.candidates.some(candidate => candidate.flow), false);
  assert.ok(edibleCropFlows(ledger).some(flow => flow.foodId === "food.grain"));
  assert.match(markup(ledger), /No named product is authored for this production system/);
});

test("wet-ground rice uses a wet proxy and leaves the root reserve available", () => {
  const humid = {...cell, annual_temperature_c: 25, seasonal_temperature_amplitude_c: 6,
    annual_precipitation_mm: 2100, seasonal_precipitation_mm: [525, 525, 525, 525],
    elevation_m: 20, slope_m_per_km: 5, vegetation_moisture_availability: 0.5,
    mineral_nutrient_supply: 0.3, land_capability_wet_ground_fraction: 0.05};
  const cropRecords = species.filter(record => ["FL_067", "FL_213"].includes(record.Species_ID));
  const ledger = build(humid, 62500, catalog, cropRecords);
  const rice = ledger.groups.find(group => group.systemId === "grain").candidates[0];
  const roots = ledger.groups.find(group => group.systemId === "roots");
  assert.equal(rice.flow.hectares, 2500);
  assert.equal(roots.candidates[0].flow.hectares, roots.budget);
  assert.equal(ledger.available.wet_ground, 0);
  assert.ok(rice.factors.find(item => item.label === "Growing-area moisture").value > humid.vegetation_moisture_availability);
  assert.equal(rice.factors.find(item => item.label === "Mineral nutrient supply").score, 0.25);
});

test("open water has no land allocation or production even with inherited inputs", () => {
  for (const surface_class_code of [0, 1]) {
    const ledger = build({...cell, surface_class_code}, 62500, catalog, species);
    assert.equal(ledger.usedHa, 0);
    assert.equal(ledger.kcal, 0);
    assert.equal(ledger.genericKcal, 0);
    assert.equal(ledger.mast.mastKg, 0);
  }
});

test("Markdown contains the ledger calculations and the alternatives, independent of inspector expansion", () => {
  const ledger = build(cell, 62500, catalog, species);
  const world = {seed: 280880, cell_width_km: 25, cell_height_km: 25, biome_names: ["open_water", "temperate_grassland"]};
  const tile = {...cell, x_index: 8, y_index: 13, biome_code: 1};
  const text = markdown(ledger, world, tile, ["Rain-fed hand cultivation."]);
  assert.match(text, /^# Production ledger\n\n- \*\*World seed\*\* — 280880/m);
  assert.match(text, /\*\*Tile\*\* — 8, 13/);
  assert.match(text, /\*\*Potential biome\*\* — temperate grassland/);
  assert.match(markdown(ledger, world, {...tile, biome_code: 0}), /\*\*Potential biome\*\* — open water/);
  assert.match(markdown(ledger, world, {...tile, biome_code: 9}), /\*\*Potential biome\*\* — Unavailable/);
  assert.match(text, /## Scenario assumptions\n\nRain-fed hand cultivation\./);
  assert.match(text, /## Land budget/);
  assert.match(text, /#### Generic comparison/);
  assert.match(text, /#### Blue camas \(FL\\_246\)/);
  assert.match(text, /- \*\*Allocation\*\* — Outside suitability limits/);
  assert.match(text, /\| Environmental input \| Tile value \| Rule \| Response \|/);
  assert.match(text, /\*\*Stored food energy\*\* — .* × .* kcal\/kg = .* kcal\/yr/);
  assert.match(text, /## Woodland pig feed[\s\S]+\*\*Mast formula\*\*/);
});

const scenario = (tile, modeId, options = {}) => build(tile, 62500, catalog, allCrops, {modeId, ...options});
const hillside = {...cell, slope_m_per_km: 100, soil_depth_m: 0.8};

test("the flexible baseline moves field area to the crop that supplies more limiting fat", () => {
  const tile = {...cell, annual_temperature_c: 25.22, seasonal_temperature_amplitude_c: 3.37,
    annual_precipitation_mm: 355.9, seasonal_precipitation_mm: [35.5, 89, 142.5, 89],
    elevation_m: 57.2, slope_m_per_km: 1.55, vegetation_moisture_availability: 0.2254,
    growing_season_fraction: 1, soil_salinity: 0.1707, pulses_food_potential_yield_kg_per_ha_year: 0,
    roots_food_potential_yield_kg_per_ha_year: 0, fruit_food_potential_yield_kg_per_ha_year: 0,
    managed_leafy_browse_forage_food_potential_yield_kg_per_ha_year: 0};
  const nutrition = {energy_kcal_per_edible_kg: 3450, protein_kg_per_edible_kg: 0.11, fibre_kg_per_edible_kg: 0.08};
  const foodCatalog = {...catalog, foods: {...catalog.foods,
    [foodIds.grain]: {...nutrition, name: "Dry grain", fat_kg_per_edible_kg: 0.045},
    [foodIds.pulses]: {...nutrition, name: "Dry pulses", fat_kg_per_edible_kg: 0.08}},
    production_systems: {...catalog.production_systems,
      grain: {...catalog.production_systems.grain, reference_yield_kg_per_ha_year: 3200}}};
  const records = allCrops.filter(record => ["FL_070", "FL_079"].includes(record.Species_ID));
  const fixed = build(tile, 62500, foodCatalog, records);
  const flexible = evaluateScenario(tile, 62500, foodCatalog, records, {modeId: "baseline"});
  const {ledger, population} = flexible;
  assert.ok(population.grounded.population > calculate(fixed, tile, foodCatalog, records).grounded.population);
  assert.equal(ledger.pools.cultivable_fields, 25000);
  assert.ok(Math.abs(ledger.plantedByPool.cultivable_fields - 25000) < 1e-7);
  assert.ok(ledger.groups.find(group => group.systemId === "pulses").candidates.every(crop => !crop.flow));
  const excluded = evaluateScenario(tile, 62500, foodCatalog, records, {modeId: "baseline", unavailableCropIds: new Set(["FL_070"])});
  assert.ok(excluded.population.grounded.population < population.grounded.population);
  assert.ok(excluded.ledger.groups.find(group => group.systemId === "grain").candidates.every(crop => !crop.flow));
  const snapshot = {catalogue_records: records, technology: "technology.baseline", scenario: "portfolio.diversified-reference", version: "test"};
  const reference = prepareCatalogueReference(62500, foodCatalog, snapshot)(tile, true);
  assert.equal(reference.population.grounded.population, population.grounded.population);
  assert.deepEqual(reference.population.grounded.supply, population.grounded.supply);
  assert.ok(reference.reference.flows.some(flow => flow.name === "Pearl millet" && flow.hectares > 0));
  const legacy = prepareCatalogueReference(62500, foodCatalog, {...snapshot, version: "reference-human-food-3"})(tile);
  assert.ok(Math.abs(legacy.ledger.plantedByPool.cultivable_fields - 10000) < 1e-7);
  assert.ok(reference.population.grounded.population > legacy.population.grounded.population);
  const improvedId = "technology.improved_preindustrial";
  const improvedCatalog = {...foodCatalog, technologies: {...foodCatalog.technologies, [improvedId]: {
    ...foodCatalog.technologies["technology.baseline"], yield_multiplier_by_system: {...multipliers, grain: 1.18},
  }}};
  const improved = prepareCatalogueReference(62500, improvedCatalog, {...snapshot, technology: improvedId})(tile);
  assert.ok(improved.population.grounded.population > population.grounded.population);
  const reportWorld = {seed: 1, cell_width_km: 25, cell_height_km: 25, reference_food_support: snapshot};
  const html = markup(reference.ledger, reference.population, reportWorld);
  const doc = markdown(reference.ledger, reportWorld, tile, [], reference.population);
  assert.match(html, /Livestock and fishing/);
  assert.match(html, /Available ha<\/th><th scope="col">Used ha<\/th><th scope="col">Unused ha/);
  assert.match(doc, /All catalogue crop seeds/);
  assert.doesNotMatch(doc, /Production cap \(ha\)/);
});

test("oil palm counts recovered oil once and carries its nutrition into the diet on an existing world catalogue", () => {
  const tile = {...cell, annual_temperature_c: 27, seasonal_temperature_amplitude_c: 3,
    annual_precipitation_mm: 2500, seasonal_precipitation_mm: [625, 625, 625, 625],
    elevation_m: 40, slope_m_per_km: 5, vegetation_moisture_availability: 0.75};
  const ledger = scenario(tile, "baseline");
  const fruit = ledger.groups.find(group => group.systemId === "fruit");
  const palm = fruit.candidates.find(candidate => candidate.id === "FL_077");
  assert.ok(palm.flow?.stored > 0);
  const {flow} = palm;
  assert.equal(flow.stored, flow.gross * 0.10 * 0.80);
  assert.equal(flow.kcal, flow.stored * 8840);
  assert.equal(fruit.candidates.filter(crop => crop.flow).length, 1);
  assert.equal(flow.hectares, fruit.budget);
  const population = calculate(ledger, tile, catalog, allCrops);
  assert.equal(population.grounded.supply[palm.foodId], flow.stored);
  assert.equal(population.grounded.supply[foodIds.fruit], undefined);
  assert.equal(population.generic.supply[foodIds.fruit], fruit.generic.stored);
  assert.equal(population.generic.supply[palm.foodId], undefined);
  assert.match(markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, tile, [], population), /Harvest-to-food recovery/);
});

test("oilseed fields reserve cropland and split one harvest into food and dry feed", () => {
  const tile = {...cell, annual_temperature_c: 13, annual_precipitation_mm: 750,
    seasonal_precipitation_mm: [190, 190, 190, 180], seasonal_temperature_amplitude_c: 9};
  const ledger = scenario(tile, "oilseed_fields");
  const flax = ledger.groups.find(group => group.systemId === "grain").candidates[0];
  assert.equal(flax.id, "FL_026");
  assert.equal(flax.reference, 700);
  const {flow} = flax;
  assert.equal(flow.hectares, 62500 * 0.4 * 0.05);
  assert.equal(flow.stored, flow.gross * 0.24 * 0.8);
  assert.equal(flow.recoveredFeed.kg, flow.gross * 0.35);
  assert.ok(Math.abs(flow.gross - flow.stored - flow.recoveredFeed.kg - flow.inedibleLoss - flow.processingLoss - flow.storageLoss) < 1e-8);
  const rainfed = build(tile, 62500, catalog, allCrops, {reservedHaByPool: ledger.plantedByPool});
  assert.equal(rainfed.pools.cultivable_fields + flow.hectares, 62500 * 0.4);
  assert.equal(edibleCropFlows(ledger)[0].feedGrain, false);
  const pop = calculate(ledger, tile, catalog, allCrops);
  assert.equal(pop.grounded.supply[flax.foodId], flow.stored);
  const exported = markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, tile, [], pop);
  assert.match(exported, /Linseed press cake/);
  assert.match(exported, /700 kg\/ha/);
  assert.match(markup(ledger, pop), /Existing fields/);
  assert.equal(scenario(tile, "oilseed_fields", {unavailableCropIds: new Set(["FL_026"])}).usedHa, 0);
});

test("livestock consumes feed once and shares the duck allowance across catalogue alternatives", () => {
  const pastoral = "browse_raised_meat";
  const meat = "food.terrestrial_meat";
  const baseTech = catalog.technologies["technology.baseline"];
  const dietFood = (name, energy, protein, fat, fibre) => ({name, energy_kcal_per_edible_kg: energy,
    protein_kg_per_edible_kg: protein, fat_kg_per_edible_kg: fat, fibre_kg_per_edible_kg: fibre});
  const stockCatalog = {...catalog, foods: {...catalog.foods,
    [foodIds.grain]: dietFood("Dry grain", 3450, 0.11, 0.045, 0.08),
    [foodIds.pulses]: dietFood("Dry pulses", 3400, 0.22, 0.08, 0.15),
    [foodIds.roots]: dietFood("Roots", 800, 0.015, 0.003, 0.025),
    [foodIds.fruit]: dietFood("Fruit", 600, 0.007, 0.004, 0.02),
    [meat]: dietFood("Fresh terrestrial meat", 2200, 0.26, 0.16, 0)},
    production_systems: {...catalog.production_systems, [pastoral]: {id: pastoral, output_food_id: meat,
      edible_fraction: 0.72, processing_survival: 0.88, storage_survival: 0.55, labor_hours_per_ha_year: 150,
      land_capability_weights: {marginal_upland: 1}}},
    technologies: {"technology.baseline": {...baseTech, yield_multiplier_by_system: {...multipliers, [pastoral]: 1},
      labor_multiplier_by_system: {...multipliers, [pastoral]: 1}}}};
  const tile = {...cell, annual_temperature_c: 19, seasonal_temperature_amplitude_c: 6, annual_precipitation_mm: 1000,
    elevation_m: 500, slope_m_per_km: 30, browse_raised_meat_food_potential_yield_kg_per_ha_year: 200};
  const ledger = build(tile, 62500, stockCatalog, allCrops);
  const population = calculate(ledger, tile, stockCatalog, allCrops);
  assert.deepEqual(population.livestock.outputs, []);
  assert.equal(population.livestockOptions.length, 4);
  assert.deepEqual(population.livestockOptions.find(option => option.selected).kinds, []);
  assert.equal(population.genericMeat.hectares, ledger.pools.marginal_upland * 0.20);
  const crops = ledger.groups.find(group => group.systemId === "grain").candidates;
  const flows = crops.filter(crop => crop.flow).map(({flow}) => ({foodId: foodIds.grain, edible: flow.stored, labor: flow.labor}));
  const allStock = livestock(tile, stockCatalog, allCrops, ledger, null, flows);
  assert.deepEqual(allStock.outputs.map(row => row.kind), ["woodland_pigs", "wetland_ducks"]);
  const [pig, duck] = allStock.outputs;
  const grain = flows.reduce((sum, flow) => sum + flow.edible, 0);
  assert.ok(pig.feed.acorns > 0 && pig.feed.acorns <= ledger.mast.mastKg * 0.5);
  assert.ok(duck.feed.grain > 0 && duck.feed.grain <= ledger.available.wet_ground * 60);
  assert.ok(allStock.grainUsed <= grain * 0.10);
  assert.ok(Math.abs(allStock.grainUsed - pig.feed.grain - duck.feed.grain) < 1e-8);
  const recovery = {name: "Trial recovered feed", kg: 10, labor: 1};
  const residueLedger = {...ledger, groups: [{
    systemId: "grain", candidates: [{flow: {recoveredFeed: recovery}}],
  }]};
  const allocate = prepareLivestock(tile, stockCatalog, allCrops, residueLedger, null, flows);
  for (const kinds of [["woodland_pigs", "wetland_ducks"], ["wetland_ducks", "woodland_pigs"]]) {
    const shared = allocate(kinds);
    const recovered = shared.outputs.reduce((sum, output) => sum + output.feed.recovered, 0);
    assert.ok(recovered > 0 && recovered <= recovery.kg);
    assert.equal(shared.recoveredFeedUsed, recovered);
    assert.ok(shared.outputs.find(row => row.kind === "woodland_pigs").feed.acorns > 0);
  }
  const wetland = {...residueLedger, available: {...ledger.available, wet_ground: 1}};
  const withoutRecovery = {...wetland, groups: []};
  const oldDuck = prepareLivestock(tile, stockCatalog, allCrops, withoutRecovery, null, flows)(["wetland_ducks"]);
  const newDuck = prepareLivestock(tile, stockCatalog, allCrops, wetland, null, flows)(["wetland_ducks"]);
  assert.equal(oldDuck.outputs[0].edible, newDuck.outputs[0].edible);
  assert.ok(newDuck.grainUsed < oldDuck.grainUsed);
  assert.equal(population.grounded.supply[foodIds.grain], grain);
  assert.equal(population.grounded.supply[meat], undefined);
  assert.deepEqual(pig.effort.sharedOutputs,["Pork fat for lard"]);
  assert.match(markdown(ledger, {seed: 1, cell_width_km:25, cell_height_km:25}, tile, [], population), /Grain diverted from human food/);
  assert.match(markdown(ledger, {seed: 1, cell_width_km:25, cell_height_km:25}, tile, [], population), /No livestock · selected/);
  const blocked = calculate(ledger, tile, stockCatalog, allCrops, new Set(["FA_015", "FA_006", "FA_055"]));
  assert.equal(blocked.livestock.grainUsed, 0);
  assert.equal(blocked.grounded.supply[meat], undefined);

  const upland = {...tile, annual_temperature_c:12, seasonal_temperature_amplitude_c:9,
    annual_precipitation_mm:650, slope_m_per_km:270, elevation_m:1200};
  const grazed = build(upland, 62500, stockCatalog, allCrops);
  const stock = livestock(upland, stockCatalog, allCrops, grazed, null, []);
  assert.deepEqual(stock.outputs.map(row => row.kind), ["grazing_sheep"]);
  assert.ok(stock.outputs[0].feed.forage > 0);
  assert.ok(stock.outputs[0].feedLabor > 0);
  const grazerDiet = calculate(grazed, upland, stockCatalog, allCrops, new Set(["FA_015", "FA_006", "FA_055"]));
  const flexibleGrazer = evaluateScenario(upland, 62500, stockCatalog, allCrops,
    {modeId: "baseline", unavailableCropIds: new Set(["FA_015", "FA_006", "FA_055"])});
  const forageHarvest = flexibleGrazer.ledger.groups.find(group => group.systemId === "managed_leafy_browse_forage")
    .candidates.reduce((total, crop) => total + (crop.flow?.stored ?? 0), 0);
  const selectedStock = flexibleGrazer.population.livestock.outputs;
  assert.ok(selectedStock.some(output => output.feed.forage > 0));
  assert.ok(selectedStock.reduce((total, output) => total + output.feed.forage, 0) <= forageHarvest + 1e-7);
  const plannedDiet = flexibleGrazer.population.grounded;
  assert.ok(plannedDiet.activeLabor <= plannedDiet.laborCapacity + 1e-7);
  assert.deepEqual(grazerDiet.livestock.outputs.map(row => row.kind), ["grazing_sheep"]);
  const cheese = grazerDiet.dairyOption;
  assert.equal(cheese.dairy.mode, "Upland dairying");
  assert.equal(cheese.feed.forage, stock.outputs[0].feed.forage);
  assert.equal(cheese.dairy.ewes, cheese.feed.forage * 0.25 / 450);
  assert.equal(cheese.gross, cheese.dairy.ewes * 65);
  assert.equal(cheese.edible, cheese.gross * 0.18 * 0.90);
  assert.equal(cheese.dairy.fatKg, cheese.edible * 0.32);
  assert.equal(cheese.dairy.proteinKg, cheese.edible * 0.25);
  assert.equal(cheese.stockLabor, cheese.dairy.ewes * 45);
  assert.ok(grazerDiet.livestockOptions.some(option => option.kinds.includes("upland_dairying")));
  assert.ok(grazerDiet.livestockOptions.every(option => !option.kinds.includes("upland_dairying") || !option.kinds.includes("grazing_sheep")));
  assert.match(markdown(grazed, {seed: 1, cell_width_km: 25, cell_height_km: 25}, upland, [], grazerDiet), /kg dry matter\/year[\s\S]+stored cheese\/year/);

  const reserved = build(upland, 62500, stockCatalog, allCrops, {reservedHaByPool: {marginal_upland: 3000}});
  const lessCheese = calculate(reserved, upland, stockCatalog, allCrops).dairyOption;
  assert.ok(lessCheese.edible < cheese.edible);
  assert.equal(calculate(grazed, upland, stockCatalog, allCrops, new Set(["FA_016"])).dairyOption, null);

  const onlyDairy = allCrops.map(record => record.Species_ID === "FA_016" ? {...record,
    harvest_operations: record.harvest_operations.filter(operation => operation.livestock.system === "upland_dairying")} : record);
  const cheeseDiet = calculate(grazed, upland, stockCatalog, onlyDairy, new Set(["FA_015", "FA_006", "FA_055"]));
  assert.equal(cheeseDiet.grounded.supply[cheese.foodId], cheese.edible);
  assert.equal(cheeseDiet.generic.supply[cheese.foodId], undefined);
});

test("wild common bean extends pulse coverage and the rotation reserves each field only once", () => {
  const tile = {...hillside, annual_temperature_c: 19, seasonal_temperature_amplitude_c: 8,
    annual_precipitation_mm: 1650, seasonal_precipitation_mm: [400, 400, 450, 400], elevation_m: 850};
  const baseline = build(tile, 62500, catalog, allCrops);
  assert.deepEqual(baseline.groups.find(group => group.systemId === "pulses").candidates
    .filter(crop => crop.flow).map(crop => crop.id), ["FL_123"]);
  const ledger = scenario(tile, "pulse_rotation");
  const {pulse, companion, plantedHa, kcal, proteinKg, pulseKg, continuous} = ledger.mode.rotation;
  assert.equal(pulse.id, "FL_123");
  assert.equal(plantedHa, 7500);
  assert.equal(pulse.flow.hectares, plantedHa / 2);
  assert.equal(companion.flow.hectares, plantedHa / 2);
  assert.equal(ledger.usedHa, plantedHa);
  assert.equal(ledger.plantedByPool.cultivable_fields, plantedHa);
  assert.equal(ledger.labor, pulse.flow.labor + companion.flow.labor);
  assert.equal(ledger.kcal, kcal);
  assert.equal(pulseKg, pulse.flow.stored);
  assert.equal(proteinKg, pulse.flow.stored * 0.22 + companion.flow.stored * 0.08);
  assert.equal(continuous.kcal, 2 * companion.flow.kcal);
  const denied = new Set(["FL_123"]);
  assert.equal(scenario(tile, "pulse_rotation", {unavailableCropIds: denied}).usedHa, 0);
  const onlyPulses = allCrops.filter(crop => ["FL_024", "FL_025", "FL_079", "FL_123"].includes(crop.Species_ID));
  assert.equal(build(tile, 62500, catalog, onlyPulses, {modeId: "pulse_rotation"}).usedHa, 0);
  const world = {grid_width: 1, grid_height: 1, cell_width_km: 25, cell_height_km: 25,
    cell_columns: Object.fromEntries(Object.entries(tile).map(([key, value]) => [key, [value]])), carrying_capacity_catalog: catalog};
  assert.equal(screenMode(world, allCrops, "pulse_rotation")[0], plantedHa);
  assert.match(markdown(ledger, world, tile), /Same fields with the companion crop every year/);
  assert.match(markup(ledger), /Average harvest on rotated fields.*kg protein\/year.*kg stored pulses\/year/);
});

test("Andean rotation uses only a share of its existing fields and falls back when a pulse is unavailable", () => {
  const tile = {...hillside, slope_m_per_km: 15, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 2000};
  const standard = scenario(tile, "andean_bench");
  const rotated = scenario(tile, "andean_bench", {pulseRotation: true});
  const rotation = rotated.mode.rotation;
  const fields = rotated.mode.treatments.find(treatment => treatment.id === "fields");
  assert.ok(Math.abs(rotation.plantedHa - 4350) < 1e-8);
  assert.ok(["FL_120", "FL_250", "FL_251"].includes(rotation.companion.id));
  assert.ok(Math.abs(fields.areaHa + rotation.plantedHa - standard.mode.treatments.find(treatment => treatment.id === "fields").areaHa) < 1e-8);
  assert.ok(Math.abs(fields.plantedHa + rotation.plantedHa - rotated.plantedByPool.cultivable_fields) < 1e-8);
  for (const pool of ["marginal_upland", "wet_ground"]) {
    assert.ok(Math.abs(rotated.plantedByPool[pool] - standard.plantedByPool[pool]) < 1e-8);
  }
  const fallback = scenario(tile, "andean_bench", {pulseRotation: true, unavailableCropIds: new Set(["FL_024", "FL_025", "FL_079", "FL_123"])});
  assert.equal(fallback.mode.rotation.plantedHa, 0);
  assert.deepEqual(fallback.plantedByPool, standard.plantedByPool);
  assert.equal(fallback.kcal, standard.kcal);
});

test("rice terrace manual override debits upland when inferred water is unavailable", () => {
  const tile = {...hillside, annual_temperature_c: 22, elevation_m: 500};
  assert.equal(scenario(tile, "irrigated_rice_terrace").kcal, 0);
  const ledger = scenario(tile, "irrigated_rice_terrace", {irrigableHa: 100});
  assert.equal(ledger.usedHa, 100);
  assert.equal(ledger.mode.limit, "Stated irrigable hectares");
  assert.equal(ledger.available.marginal_upland, ledger.pools.marginal_upland - 100);
  assert.equal(ledger.groups[0].candidates[0].id, "FL_249");
  assert.equal(ledger.baselineKcal, build(tile, 62500, catalog, allCrops).kcal);
  const text = markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, {...tile, x_index: 2, y_index: 3});
  assert.match(text, /Irrigated rice terraces/);
  assert.match(text, /Assumed irrigable hectares.*100 ha/);
  assert.match(text, /Whole-tile fixed rain-fed comparison/);
});

test("Andean highland crops share a portfolio across disjoint fields, benches and raised beds", () => {
  const tile = {...hillside, slope_m_per_km: 15, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 3000};
  const ledger = scenario(tile, "andean_bench");
  const candidates = ledger.groups.flatMap(group => group.candidates);
  assert.deepEqual([...new Set(candidates.map(crop => crop.id))].sort(), ["FL_120", "FL_250", "FL_251"]);
  assert.ok(candidates.find(crop => crop.id === "FL_251").flow);
  assert.ok(Math.abs(ledger.usedHa - ledger.mode.areaHa) < 1e-8);
  for (const treatment of ledger.mode.treatments) {
    assert.ok(treatment.plantedHa > 0);
    const definition = production_mode_registry.modes.andean_bench.land_treatments[treatment.id];
    assert.ok(Math.abs(treatment.plantedHa - ledger.pools[treatment.source] * definition.parameters.area_fraction) < 1e-8);
    assert.equal(treatment.plantedHa, ledger.plantedByPool[treatment.source]);
  }
  const flat = scenario({...tile, slope_m_per_km: 5.9}, "andean_bench");
  assert.equal(flat.mode.treatments.find(treatment => treatment.id === "benches").plantedHa, 0);
  assert.ok(flat.plantedByPool.cultivable_fields > 0);
  assert.match(markup(ledger), /Production modes guide/);
});

test("changing a registry area cap changes both Andean allocation and screening", () => {
  const tile = {...hillside, slope_m_per_km: 5.9, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 3000};
  const world = {grid_width: 1, grid_height: 1, cell_width_km: 25, cell_height_km: 25,
    cell_columns: Object.fromEntries(Object.entries(tile).map(([key, value]) => [key, [value]])), carrying_capacity_catalog: catalog};
  const revised = structuredClone(production_mode_registry);
  revised.modes.andean_bench.land_treatments.fields.parameters.area_fraction = 0.10;
  try {
    configureModes(revised);
    const ledger = scenario(tile, "andean_bench");
    assert.equal(ledger.plantedByPool.cultivable_fields, ledger.pools.cultivable_fields * 0.10);
    assert.ok(Math.abs(screenMode(world, allCrops, "andean_bench")[0] - ledger.usedHa) < 1e-8);
  } finally {
    configureModes(production_mode_registry);
  }
});

test("flood-recession crops require a warm post-peak window and share the exposed land pool", () => {
  const tile = {...cell, annual_temperature_c: 26, elevation_m: 50, geomorphic_floodplain_fraction: 0.12,
    seasonally_inundated_fraction: 0.08, seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [25, 29, 26, 24]};
  const ledger = scenario(tile, "flood_recession");
  assert.equal(ledger.mode.windowDays, 182);
  assert.equal(ledger.mode.areaHa, 5000);
  assert.deepEqual(ledger.groups.flatMap(group => group.candidates).map(crop => crop.id).sort(), ["FL_079", "FL_244", "FL_245", "FL_252"]);
  assert.ok(Math.abs(ledger.usedHa - ledger.mode.areaHa) < 1e-8);
  assert.equal(scenario({...tile, seasonal_temperature_c: [25, 29, 10, 24]}, "flood_recession").kcal, 0);
});

const coolFloodplain = {...cell, annual_temperature_c: 13, elevation_m: 100, geomorphic_floodplain_fraction: 0.12,
  seasonally_inundated_fraction: 0.08, inundation_duration_fraction: 0.25,
  seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [6, 17, 13, 11]};

test("the cool floodplain seed mix divides one grain budget between marsh elder and goosefoot", () => {
  const ledger = scenario(coolFloodplain, "flood_recession");
  const grain = ledger.groups.find(group => group.systemId === "grain");
  const planted = grain.candidates.filter(candidate => candidate.flow);
  assert.deepEqual(planted.map(crop => crop.id).sort(), ["FL_244", "FL_245"]);
  assert.ok(planted.every(crop => crop.flow.hectares === grain.budget / 2));
  const elder = planted.find(crop => crop.id === "FL_244");
  const goosefoot = planted.find(crop => crop.id === "FL_245");
  assert.equal(elder.nutrition.fat_kg_per_edible_kg, 0.25);
  assert.equal(elder.flow.kcal, elder.flow.stored * 3250);
  assert.equal(goosefoot.foodId, foodIds.grain);
  assert.equal(calculate(ledger, coolFloodplain, catalog, allCrops).grounded.supply[elder.foodId], elder.flow.stored);
  assert.equal(ledger.available.wet_ground, ledger.pools.wet_ground - ledger.usedHa);
  assert.match(markup(ledger), /Mixed sowing/);
});

test("sluice estimates discount exposed floodplain and allow a manual override", () => {
  const mode = "sluice_managed_fields";
  assert.ok(Math.abs(scenario(coolFloodplain, mode).usedHa - 187.5) < 1e-8);
  assert.equal(scenario(coolFloodplain, mode, {waterCase: "upper"}).usedHa, 2250);
  assert.equal(scenario({...coolFloodplain, seasonal_discharge_m3_s: [20, 3, 0, 6]}, mode).usedHa, 0);
  assert.equal(scenario({...coolFloodplain, inundation_duration_fraction: undefined}, mode).usedHa, 0);
  const ledger = scenario(coolFloodplain, mode, {irrigableHa: 120});
  assert.equal(ledger.usedHa, 120);
  assert.equal(ledger.mode.limit, "Stated sluice-controlled hectares");
  assert.equal(ledger.groups[0].candidates[0].id, "FL_243");
  assert.equal(ledger.labor, 120 * 5 * 1.5);
  assert.deepEqual(ledger.groups[0].candidates[0].harvestEffort.sharedOutputs, ["Cattail rhizome fibre"]);
  assert.equal(ledger.available.wet_ground, ledger.pools.wet_ground - 120);
  assert.equal(scenario({...coolFloodplain, soil_salinity: 0.4}, mode, {irrigableHa: 120}).usedHa, 0);
  const doc = markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, {...coolFloodplain, x_index: 1, y_index: 1});
  assert.match(doc, /Assumed sluice-controlled hectares.*120 ha/);
  assert.match(doc, /Estimated workable area.*187[.,]5 ha conservative.*2[.,]25K ha upper/);
  assert.match(doc, /Cattail starch proxy/);
  assert.match(doc, /Shared harvest outputs.*Cattail rhizome fibre/);
});

test("terrace water uses minimum flow across a warm window and separates uncertain head", () => {
  const mode = "irrigated_rice_terrace";
  const tile = {...hillside, annual_temperature_c: 22, elevation_m: 500, seasonal_temperature_c: [15, 20, 25, 16]};
  const local = {x: 0, y: 0, local: true, head: null, discharge: [50, 6, 9, 50]};
  const upstream = {x: 1, y: 0, local: false, head: 100, discharge: [50, 3, 4, 50]};
  const riceSources = [local, upstream];
  assert.equal(scenario(tile, mode, {riceSources}).usedHa, 40);
  assert.equal(scenario(tile, mode, {riceSources, waterCase: "upper"}).usedHa, 320);
  assert.equal(scenario(tile, mode, {riceSources: [local]}).usedHa, 0);
  assert.equal(scenario(tile, mode, {riceSources: [local], waterCase: "upper"}).usedHa, 320);
  assert.equal(scenario({...tile, seasonal_temperature_c: [22, 12, 24, 10]}, mode, {riceSources, waterCase: "upper"}).usedHa, 0);
});

test("both overlay cases match planted hectares in the corresponding ledger", () => {
  const rice = {...hillside, annual_temperature_c: 22, elevation_m: 500, seasonal_temperature_c: [15, 20, 25, 16]};
  const bench = {...hillside, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 3000};
  const flood = {...cell, annual_temperature_c: 26, elevation_m: 50, geomorphic_floodplain_fraction: 0.12,
    seasonally_inundated_fraction: 0.08, seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [25, 29, 26, 24]};
  // Place the source across the east–west seam from the rice cell.
  const source = {...bench, river_segment_id: 1, downstream_x: 5, downstream_y: 0, seasonal_discharge_m3_s: [2, 3, 4, 5]};
  const ocean = {...flood, surface_class_code: 0};
  const tiles = [source, bench, flood, coolFloodplain, ocean, rice];
  const keys = new Set(tiles.flatMap(tile => Object.keys(tile)));
  const world = {grid_width: tiles.length, grid_height: 1, cell_width_km: 25, cell_height_km: 25,
    cell_columns: Object.fromEntries([...keys].map(key => [key, tiles.map(tile => tile[key])])), carrying_capacity_catalog: catalog};
  assert.equal(riceWaterSources(world, tiles.indexOf(rice))[0].x, 0);
  for (const [tileWithCrops, mode] of [[rice, "irrigated_rice_terrace"], [bench, "andean_bench"],
    [flood, "flood_recession"], [coolFloodplain, "sluice_managed_fields"]]) {
    for (const waterCase of ["conservative", "upper"]) {
      const screened = screenMode(world, allCrops, mode, waterCase);
      assert.ok(screened[tiles.indexOf(tileWithCrops)] > 0);
      assert.equal(screened[tiles.indexOf(ocean)], 0);
      for (const [i, tile] of tiles.entries()) {
        const riceSources = riceWaterSources(world, i);
        assert.ok(Math.abs(screened[i] - scenario(tile, mode, {waterCase, riceSources}).usedHa) < 1e-8);
      }
    }
  }
});

test("population comparison gives both solver runs the same fishing and reserves managed hectares", () => {
  const foods = Object.fromEntries(Object.keys(catalog.foods).map(id => [id, {name: id, energy_kcal_per_edible_kg: 3000,
    protein_kg_per_edible_kg: 0.1, fat_kg_per_edible_kg: 0.08, fibre_kg_per_edible_kg: 0.12}]));
  foods["food.fish"] = {name: "Fish", energy_kcal_per_edible_kg: 1500, protein_kg_per_edible_kg: 0.2,
    fat_kg_per_edible_kg: 0.07, fibre_kg_per_edible_kg: 0, is_animal_derived: true};
  const foodCatalog = {...catalog, foods};
  const tile = {...cell, slope_m_per_km: 15, annual_temperature_c: 24, elevation_m: 50,
    geomorphic_floodplain_fraction: 0.12, seasonally_inundated_fraction: 0.08,
    seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [25, 29, 26, 24],
    secondary_river_fishing_entitlement_kg_per_year: 100, population_support_conservative_people: 250};
  const baseline = build(tile, 62500, foodCatalog, allCrops);
  const options = {modeId: "flood_recession"};
  const ledger = build(tile, 62500, foodCatalog, allCrops, options);
  const result = calculate(ledger, tile, foodCatalog, allCrops);
  assert.equal(result.worldPeople, 250);
  assert.ok(result.fishKg > 0);
  assert.equal(result.generic.supply["food.fish"], result.grounded.supply["food.fish"]);
  assert.equal(result.generic.supply["food.leafy_fibrous"], undefined);
  assert.equal(result.grounded.supply["food.leafy_fibrous"], undefined);
  assert.equal(result.managedHa, ledger.usedHa);
  const remaining = build(tile, 62500, foodCatalog, allCrops, {reservedHaByPool: {wet_ground: result.managedHa}});
  assert.equal(result.rainfedHa, remaining.usedHa);
  assert.equal(remaining.pools.wet_ground, baseline.pools.wet_ground - result.managedHa);
  const denied = new Set(["FL_244", "FL_245", "FL_252", "FL_079"]);
  const noSeed = build(tile, 62500, foodCatalog, allCrops, {...options, unavailableCropIds: denied});
  assert.equal(noSeed.usedHa, 0);
  const noSeedResult = calculate(noSeed, tile, foodCatalog, allCrops, denied);
  assert.deepEqual(noSeedResult.generic.supply, result.generic.supply);
  assert.notDeepEqual(noSeedResult.grounded.supply, result.grounded.supply);
  const fishless = {...tile, secondary_river_fishing_entitlement_kg_per_year: 0};
  const noFish = calculate(ledger, fishless, foodCatalog, allCrops);
  assert.ok(noFish.grounded.population > 0);
  assert.ok(Math.abs(noFish.grounded.diet.reduce((sum, food) => sum + food.kcal, 0) - dailyTargets.energy) < 1e-6);
  assert.ok(Math.abs(noFish.grounded.diet.reduce((sum, food) => sum + food.grams, 0) - 750) < 1e-6);
  assert.ok(Object.values(noFish.grounded.allocation.reference_human).reduce((sum, value) => sum + value, 0)
    <= noFish.grounded.storedKcal / 3000);
  assert.equal(daysPerYear * dailyTargets.energy, 821250);
  const fatless = {...foodCatalog, foods: Object.fromEntries(Object.entries(foods)
    .map(([id, food]) => [id, {...food, fat_kg_per_edible_kg: 0}]))};
  const noDiet = calculate(ledger, fishless, fatless, allCrops);
  assert.equal(noDiet.grounded.population, 0);
  assert.deepEqual(noDiet.grounded.missingNutrients, ["fat"]);
  assert.ok(noDiet.grounded.storedKcal > 0);
  assert.deepEqual(noDiet.grounded.diet, []);
  const doc = markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, {...tile, x_index: 1, y_index: 2}, [],
    {...result, seedNote: "All linked crops assumed available"}, 100);
  assert.match(doc, /## Population support/);
  assert.match(doc, /\*\*Managed hectares reserved\*\*/);
  assert.match(doc, /Lore-grounded population support/);
  assert.match(doc, /### One person, one day/);
  assert.match(doc, /Usable kcal\/person\/day/);
  assert.match(doc, /Energy target for 100 people/);
  const trial = evaluateScenario(tile, 62500, foodCatalog, allCrops, options);
  const managed = trial.population;
  assert.equal(managed.managedHa, ledger.usedHa);
  assert.ok(managed.rainfedHa > result.rainfedHa);
  assert.ok(managed.grounded.activeLabor >= ledger.labor);
  assert.ok(managed.grounded.activeLabor <= managed.grounded.laborCapacity);
  for (const [pool, used] of Object.entries(managed.plantedByPool)) {
    assert.ok(used <= trial.ledger.pools[pool] + 1e-6);
  }
  assert.ok(managed.rainfedPlantings.length > 0);
  const trialHtml = markup(trial.ledger, managed);
  assert.match(trialHtml, /Managed ha<\/th><th scope="col">Rain-fed ha/);
  assert.match(trialHtml, /Managed crops<\/h3>[\s\S]*Rain-fed crops on remaining land<\/h3>[\s\S]*Livestock and fishing<\/h3>[\s\S]*Combined food supply<\/h3>/);
  const trialDoc = markdown(trial.ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, {...tile, x_index: 1, y_index: 2}, [], managed);
  assert.match(trialDoc, /### .*Managed crops[\s\S]*### Rain-fed crops on remaining land[\s\S]*### Combined food supply/);
  const noManaged = evaluateScenario(tile, 62500, foodCatalog, allCrops, {...options, unavailableCropIds: denied});
  const flexibleBaseline = evaluateScenario(tile, 62500, foodCatalog, allCrops, {unavailableCropIds: denied});
  assert.equal(noManaged.population.managedHa, 0);
  assert.match(markup(noManaged.ledger, noManaged.population), /The managed practice planted 0 ha/);
  assert.deepEqual(noManaged.population.grounded, flexibleBaseline.population.grounded);
  assert.deepEqual(noManaged.population.plantedByPool, flexibleBaseline.population.plantedByPool);
});

test("managed allocation takes priority over population when they compete", () => {
  const {maximizeProduction} = require("../frontend/settlement_solver.js");
  const rows = [[0, 1], [0.5, 1], [1, 0]];
  assert.deepEqual(maximizeProduction(rows, [1, 1, 1], [0, 1], [1, 0]), [1, 0.5]);
  assert.deepEqual(maximizeProduction(rows, [1, 1, 1], [0, 1]), [0, 1]);
});
