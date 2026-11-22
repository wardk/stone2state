const assert = require("node:assert/strict");
const {test} = require("node:test");
const {build, screenMode} = require("../frontend/production_ledger.js");
const {markup, markdown} = require("../frontend/production_ledger_view.js");
const {calculate, dailyTargets, daysPerYear} = require("../frontend/production_population.js");
const {species, production_species, production_modes} = require("../backend/data/species_catalog.json");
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
  foods: Object.fromEntries(Object.values(foodIds).map(id => [id, {energy_kcal_per_edible_kg: 2}])),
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
  assert.match(text, /## Assumptions and method\n\nRain-fed hand cultivation\./);
  assert.match(text, /## Land budget/);
  assert.match(text, /#### Generic comparison/);
  assert.match(text, /#### Blue camas \(FL\\_246\)/);
  assert.match(text, /- \*\*Allocation\*\* — Outside suitability limits/);
  assert.match(text, /\| Environmental input \| Tile value \| Rule \| Response \|/);
  assert.match(text, /\*\*Stored food energy\*\* — .* × .* kcal\/kg = .* kcal\/yr/);
  assert.match(text, /## Woodland pig feed[\s\S]+\*\*Mast formula\*\*/);
});

const scenario = (tile, modeId, options = {}) => build(tile, 62500, catalog, allCrops,
  {modeId, modeLabel: production_modes[modeId], ...options});
const hillside = {...cell, slope_m_per_km: 100, soil_depth_m: 0.8};

test("rice terraces require a water assumption and debit their planted hectares from upland", () => {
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
  assert.match(text, /Whole-tile rain-fed baseline/);
});

test("Andean maize, potato and quinoa share the prepared bench budget", () => {
  const tile = {...hillside, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 3000};
  const ledger = scenario(tile, "andean_bench");
  const candidates = ledger.groups.flatMap(group => group.candidates);
  assert.deepEqual(candidates.map(crop => crop.id).sort(), ["FL_120", "FL_250", "FL_251"]);
  assert.ok(candidates.find(crop => crop.id === "FL_251").flow);
  assert.ok(Math.abs(ledger.usedHa - ledger.mode.areaHa) < 1e-8);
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
  seasonally_inundated_fraction: 0.08, seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [6, 17, 13, 11]};

test("the cool floodplain seed mix divides one grain budget between marsh elder and goosefoot", () => {
  const ledger = scenario(coolFloodplain, "flood_recession");
  const grain = ledger.groups.find(group => group.systemId === "grain");
  const planted = grain.candidates.filter(candidate => candidate.flow);
  assert.deepEqual(planted.map(crop => crop.id).sort(), ["FL_244", "FL_245"]);
  assert.ok(planted.every(crop => crop.flow.hectares === grain.budget / 2));
  assert.equal(ledger.available.wet_ground, ledger.pools.wet_ground - ledger.usedHa);
  assert.match(markup(ledger), /Mixed sowing/);
});

test("sluice-managed cattail uses only explicitly controllable wet-ground hectares", () => {
  const mode = "sluice_managed_fields";
  assert.equal(scenario(coolFloodplain, mode).usedHa, 0);
  const ledger = scenario(coolFloodplain, mode, {irrigableHa: 120});
  assert.equal(ledger.usedHa, 120);
  assert.equal(ledger.mode.limit, "Stated sluice-controlled hectares");
  assert.equal(ledger.groups[0].candidates[0].id, "FL_243");
  assert.equal(ledger.available.wet_ground, ledger.pools.wet_ground - 120);
  assert.equal(scenario({...coolFloodplain, soil_salinity: 0.4}, mode, {irrigableHa: 120}).usedHa, 0);
  const doc = markdown(ledger, {seed: 1, cell_width_km: 25, cell_height_km: 25}, {...coolFloodplain, x_index: 1, y_index: 1});
  assert.match(doc, /Assumed sluice-controlled hectares.*120 ha/);
  assert.match(doc, /Cattail starch proxy/);
});

test("overlay screens match planted hectares in the corresponding ledger", () => {
  const rice = {...hillside, annual_temperature_c: 22, elevation_m: 500};
  const bench = {...hillside, annual_temperature_c: 12, annual_precipitation_mm: 750, elevation_m: 3000};
  const flood = {...cell, annual_temperature_c: 26, elevation_m: 50, geomorphic_floodplain_fraction: 0.12,
    seasonally_inundated_fraction: 0.08, seasonal_discharge_m3_s: [4, 20, 8, 6], seasonal_temperature_c: [25, 29, 26, 24]};
  const tiles = [rice, bench, flood, coolFloodplain, {...flood, surface_class_code: 0}];
  const keys = new Set(tiles.flatMap(tile => Object.keys(tile)));
  const world = {grid_width: tiles.length, grid_height: 1, cell_width_km: 25, cell_height_km: 25,
    cell_columns: Object.fromEntries([...keys].map(key => [key, tiles.map(tile => tile[key])])), carrying_capacity_catalog: catalog};
  for (const [index, mode] of ["irrigated_rice_terrace", "andean_bench", "flood_recession", "sluice_managed_fields"].entries()) {
    const screened = screenMode(world, allCrops, mode);
    assert.ok(screened[index] > 0);
    assert.equal(screened.at(-1), 0);
    for (const [i, tile] of tiles.entries()) {
      assert.ok(Math.abs(screened[i] - scenario(tile, mode, {irrigableHa: 62500}).usedHa) < 1e-8);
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
});
