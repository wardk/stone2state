"use strict";

(function (root) {
  const forage = "managed_leafy_browse_forage";
  const moistureFloor = 0.5;
  const landClasses = ["cultivable_fields", "wet_ground", "orchard_ground", "marginal_upland"];
  const clamp = value => Math.max(0, Math.min(1, value));
  const total = (items, key) => items.reduce((sum, item) => sum + item[key], 0);

  function factor(label, value, unit, scale, min, opt, max) {
    let score = null;
    if (Number.isFinite(value) && Number.isFinite(max) && (min === null || Number.isFinite(min))) {
      if (scale === "range") score = Number(value >= (min ?? -Infinity) && value <= max);
      else if (Number.isFinite(opt) && min < opt && opt < max) {
        score = clamp(value <= opt ? (value - min) / (opt - min) : (max - value) / (max - opt));
      }
    }
    return {label, value, unit, scale, min, opt, max, score};
  }

  function habitatFactors(cell, species, mode = null) {
    const seasons = cell.seasonal_precipitation_mm;
    const seasonality = seasons?.length === 4 && seasons.every(Number.isFinite)
      ? 1 - Math.min(...seasons) / Math.max(seasons.reduce((sum, value) => sum + value, 0) / 4, 1)
      : null;
    return [
      factor("Annual mean temperature", cell.annual_temperature_c, "°C", "linear", species.T_avg_Min, species.T_avg_Opt, species.T_avg_Max),
      factor("Seasonal temperature range", 2 * cell.seasonal_temperature_amplitude_c, "°C", "range", species.T_amp_Min, null, species.T_amp_Max),
      ...(!mode?.moisture ? [
        factor("Annual precipitation", cell.annual_precipitation_mm, "mm/year", "linear", species.P_ann_Min, species.P_ann_Opt, species.P_ann_Max),
        factor("Precipitation seasonality", seasonality, "", "range", null, null, species.P_seas_Max),
      ] : []),
      factor("Elevation", cell.elevation_m, "m", "range", species.Elev_Min, null, species.Elev_Max),
      factor(mode?.bench ? "Prepared bench slope" : "Slope", mode?.bench ? 1 : slopeDegrees(cell), "°", "range", species.Slope_Min, null, species.Slope_Max),
    ];
  }

  function settingFactors(cell, species) {
    const settings = species.Habitat_Settings ?? [];
    if (!settings.length) return [];
    const checks = {
      SEASONALLY_WET_CLAY_MEADOW: ["Clay and waterlogging each ≥ 25%", [cell.clay_fraction, cell.waterlogging_fraction],
        cell.clay_fraction >= 0.25 && cell.waterlogging_fraction >= 0.25],
      ESTUARINE_FLOODPLAIN: ["Estuary with ≥ 5% geomorphic floodplain", [cell.estuary_id, cell.geomorphic_floodplain_fraction],
        cell.estuary_id >= 0 && cell.geomorphic_floodplain_fraction >= 0.05],
      RIVER_VALLEY_WATER: ["Mapped major river or ≥ 5% geomorphic floodplain", [cell.river_segment_id, cell.geomorphic_floodplain_fraction],
        cell.river_segment_id >= 0 || cell.geomorphic_floodplain_fraction >= 0.05],
    };
    const alternatives = settings.map(setting => {
      const [rule, inputs, passes] = checks[setting] ?? [setting, [null], false];
      return {rule, score: inputs.every(Number.isFinite) ? Number(passes) : null};
    });
    const score = alternatives.some(item => item.score === 1) ? 1 : alternatives.some(item => item.score === null) ? null : 0;
    return [{label: "Required habitat setting", value: score, score, rule: alternatives.map(item => item.rule).join(" or ")}];
  }

  function cropSoilFactors(cell, species, landClass, system, mode) {
    const wet = landClass === "wet_ground";
    const tileMoisture = cell.vegetation_moisture_availability;
    const availableMoisture = mode?.moisture?.value ?? (Number.isFinite(tileMoisture) && (!wet || Number.isFinite(cell.waterlogging_fraction))
      ? wet ? Math.max(clamp(tileMoisture), 0.8 + 0.2 * clamp(cell.waterlogging_fraction)) : clamp(tileMoisture)
      : null);
    const {Drain_Min: min, Drain_Max: max, Soil_Fert_Min: nutrientMin, Soil_Fert_Opt: nutrientOpt} = species;
    let moistureScore = null;
    if ([availableMoisture, min, max].every(Number.isFinite)) {
      const inBand = availableMoisture >= min && availableMoisture <= max;
      if (inBand) moistureScore = 1;
      else {
        const outsideBand = availableMoisture < min ? availableMoisture / min : (1 - availableMoisture) / (1 - max);
        moistureScore = moistureFloor + (1 - moistureFloor) * clamp(outsideBand);
      }
    }
    const nutrient = cell.mineral_nutrient_supply;
    const nutrientFloor = system.nutrient_response_floor;
    const nutrientScore = [nutrient, nutrientMin, nutrientOpt, nutrientFloor].every(Number.isFinite)
      ? nutrientFloor + (1 - nutrientFloor) * (nutrientOpt === nutrientMin
        ? Number(nutrient >= nutrientOpt) : clamp((nutrient - nutrientMin) / (nutrientOpt - nutrientMin))) : null;
    const moistureBasis = mode?.moisture?.rule ?? (wet ? `max(tile moisture ${tileMoisture}, 0.8 + 0.2 × waterlogging ${cell.waterlogging_fraction})` : "Tile vegetation moisture proxy");
    return [
      {label: "Growing-area moisture", value: availableMoisture, score: moistureScore,
        rule: `${moistureBasis}. Full response within ${min}–${max}, tapering to ${moistureFloor} at the ends of the index.`},
      {label: "Mineral nutrient supply", value: nutrient, score: nutrientScore,
        rule: `Response starts at ${nutrientFloor} through ${nutrientMin}, rises to 1 at ${nutrientOpt}, and stays at 1 above it.`},
    ];
  }

  const slopeDegrees = cell => Math.atan(cell.slope_m_per_km / 1000) * 180 / Math.PI;
  const fourSeasons = values => values?.length === 4 && values.every(Number.isFinite);
  const sourcePool = modeId => ["flood_recession", "sluice_managed_fields"].includes(modeId) ? "wet_ground" : "marginal_upland";
  const seasonDays = 91;

  function modeOpportunity(cell, areaHa, pools, {modeId, irrigableHa}) {
    const land = cell.surface_class_code === 2;
    if (modeId === "flood_recession") {
      const discharge = cell.seasonal_discharge_m3_s;
      const temperatures = cell.seasonal_temperature_c;
      const known = fourSeasons(discharge) && fourSeasons(temperatures)
        && [cell.geomorphic_floodplain_fraction, cell.seasonally_inundated_fraction].every(Number.isFinite);
      const peak = known ? Math.max(...discharge) : 0;
      const peakIndex = known && peak > 0 ? discharge.indexOf(peak) : null;
      const recessionTemperatures = [];
      if (peakIndex !== null) {
        for (const offset of [1, 2]) {
          const index = (peakIndex + offset) % 4;
          if (discharge[index] > 0.75 * peak) break;
          recessionTemperatures.push(temperatures[index]);
        }
      }
      const exposedHa = land && known ? areaHa * clamp(Math.min(cell.geomorphic_floodplain_fraction, cell.seasonally_inundated_fraction)) : 0;
      const windowDays = recessionTemperatures.length * seasonDays;
      return {id: modeId, source: "wet_ground", areaHa: windowDays > 0 ? Math.min(exposedHa, pools.wet_ground) : 0,
        exposedHa, peakIndex, windowDays: known ? windowDays : null, recessionTemperatures,
        discharge: known ? discharge : [], temperatures: known ? temperatures : [],
        moisture: {value: 0.55, rule: "Provisional residual moisture after flood recession"},
        limit: !land ? "No terrestrial land" : !known ? "Seasonal or floodplain inputs unavailable" : !windowDays
          ? "No qualifying post-flood growing window" : exposedHa <= pools.wet_ground ? "Seasonally inundated floodplain proxy" : "Wet-ground hectares"};
    }
    const waterHa = Number.isFinite(irrigableHa) ? Math.max(0, irrigableHa) : 0;
    if (modeId === "sluice_managed_fields") {
      const slope = slopeDegrees(cell);
      const maxSlope = 2;
      const maxSalinity = 0.25;
      const discharge = cell.seasonal_discharge_m3_s;
      const known = fourSeasons(discharge) && [slope, cell.soil_salinity, cell.geomorphic_floodplain_fraction].every(Number.isFinite);
      const suitable = known && slope <= maxSlope && cell.soil_salinity <= maxSalinity && discharge.some(flow => flow > 0);
      const floodplainHa = land && suitable ? areaHa * clamp(cell.geomorphic_floodplain_fraction) : 0;
      const terrainHa = Math.min(floodplainHa, pools.wet_ground);
      return {id: modeId, source: "wet_ground", areaHa: Math.min(terrainHa, waterHa), terrainHa, floodplainHa, waterHa,
        slope, maxSlope, salinity: cell.soil_salinity, maxSalinity,
        moisture: {value: 0.95, rule: "Managed freshwater wet-ground moisture on stated controllable hectares"},
        limit: !land ? "No terrestrial land" : !known ? "Floodplain, slope, salinity, or seasonal flow unavailable" : !suitable
          ? "Gentle, low-salinity land with seasonal channel flow required" : waterHa < terrainHa
            ? "Stated sluice-controlled hectares" : floodplainHa < pools.wet_ground ? "Floodplain hectares" : "Wet-ground hectares"};
    }
    if (!["andean_bench", "irrigated_rice_terrace"].includes(modeId)) throw Error(`Unknown production mode ${modeId}.`);
    const rice = modeId === "irrigated_rice_terrace";
    const slope = slopeDegrees(cell);
    const minSlope = 0.5;
    const maxSlope = 30;
    const minSoilDepth = 0.5;
    const uplandShare = 0.20;
    const known = Number.isFinite(slope) && Number.isFinite(cell.soil_depth_m);
    const buildable = known && slope >= minSlope && slope <= maxSlope && cell.soil_depth_m >= minSoilDepth;
    const terrainHa = land && buildable ? pools.marginal_upland * uplandShare : 0;
    return {id: modeId, source: "marginal_upland", areaHa: rice ? Math.min(terrainHa, waterHa) : terrainHa,
      terrainHa, slope, soilDepth: cell.soil_depth_m, waterHa, bench: true, minSlope, maxSlope, minSoilDepth, uplandShare,
      moisture: rice ? {value: 0.95, rule: "Irrigated paddy moisture on hectares stated as irrigable"} : null,
      limit: !land ? "No terrestrial land" : !known ? "Slope or soil depth unavailable" : !buildable
        ? "Terrain or soil depth outside screening bounds" : terrainHa <= (rice ? waterHa : Infinity)
          ? "Buildable upland proxy" : "Stated irrigable hectares"};
  }

  function seasonFactor(cell, product, system, mode) {
    if (mode?.id === "flood_recession") {
      const days = product.measurements?.find(item => item.metric === "minimum_maturity_days" && item.unit === "days")?.value;
      const minimumTemperature = product.measurements?.find(item => item.metric === "minimum_post_flood_temperature" && item.unit === "degC")?.value ?? 15;
      const known = Number.isFinite(mode.windowDays) && Number.isFinite(days) && days > 0;
      let suitableDays = 0;
      for (const temperature of mode.recessionTemperatures) {
        if (temperature < minimumTemperature) break;
        suitableDays += seasonDays;
      }
      return {label: "Post-flood growing window", value: known ? suitableDays : null, unit: "days",
        rule: Number.isFinite(days) ? `At least ${days} days to maturity at a seasonal mean of ${minimumTemperature} °C or above` : "Crop maturity assumption unavailable",
        score: known ? Number(suitableDays >= days) : null};
    }
    return {label: "Growing-season fraction", value: cell.growing_season_fraction,
      rule: `Tile fraction ÷ ${system.required_growing_season_fraction}, capped at 1`,
      score: Number.isFinite(cell.growing_season_fraction) ? clamp(cell.growing_season_fraction / system.required_growing_season_fraction) : null};
  }

  function scoreFactors(factors) {
    const score = factors.some(item => item.score === null) ? null : Math.min(...factors.map(item => item.score));
    return {score, limits: factors.filter(item => item.score === score).map(item => item.label)};
  }

  function cropFactors(cell, record, product, system, landClass, mode) {
    return [
      ...habitatFactors(cell, record, mode),
      ...settingFactors(cell, record),
      ...cropSoilFactors(cell, record, mode?.bench ? "cultivable_fields" : landClass, system, mode),
      seasonFactor(cell, product, system, mode),
      {label: "Soil salinity", value: cell.soil_salinity,
        rule: `1 − salinity × ${system.salinity_sensitivity}`,
        score: Number.isFinite(cell.soil_salinity) ? clamp(1 - cell.soil_salinity * system.salinity_sensitivity) : null},
    ];
  }

  function projectedLandPools(cell, areaHa, reserved = {}) {
    const land = cell.surface_class_code === 2;
    const dryFraction = cell.shore_dry_land_fraction;
    const fractions = landClasses.map(key => [key, cell[`land_capability_${key}_fraction`]]);
    if (land && (!Number.isFinite(dryFraction) || fractions.some(([, fraction]) => !Number.isFinite(fraction)))) {
      throw Error("This world export is missing the shore or land-capability fractions. Regenerate the export to view the ledger.");
    }
    const dryHa = land ? clamp(dryFraction) * areaHa : 0;
    let remainingDryHa = dryHa;
    const pools = Object.fromEntries(fractions.map(([key, fraction]) => {
      // The export rounds each fraction independently. Keep the hectare budget closed at shores.
      const hectares = land ? Math.min(remainingDryHa, clamp(fraction) * areaHa) : 0;
      remainingDryHa -= hectares;
      return [key, Math.max(0, hectares - (reserved[key] ?? 0))];
    }));
    return {pools, dryHa};
  }

  function productGroups(speciesRecords, portfolio, catalog, modeId) {
    const products = speciesRecords.flatMap(record => (record.products ?? []).map(product => ({record, product})));
    const groups = Object.entries(portfolio.system_shares).map(([systemId, share]) => {
      const system = catalog.production_systems[systemId];
      if (!system) throw Error(`This world export is missing the ${systemId} production system.`);
      const useKind = systemId === forage ? "animal_feed" : "human_food";
      const linked = products.filter(({product}) => (product.production_mode_ids ?? ["baseline"]).includes(modeId)
        && product.production_system_ids?.includes(systemId) && product.food_id === system.output_food_id
        && product.uses.some(use => use.kind === useKind));
      return {systemId, system, share, linked};
    });
    return {products, groups};
  }

  function screenMode(world, speciesRecords, modeId) {
    const catalog = world.carrying_capacity_catalog;
    const portfolio = catalog?.reference_portfolios?.["portfolio.diversified-reference"];
    if (!portfolio) throw Error("This world export is missing the reference food portfolio.");
    const {groups} = productGroups(speciesRecords, portfolio, catalog, modeId);
    const activeGroups = groups.filter(group => group.linked.length && group.share > 0);
    if (!activeGroups.length) throw Error("The runtime catalogue has no crop products for this production mode.");
    const shareTotal = total(activeGroups, "share");
    const areaHa = world.cell_width_km * world.cell_height_km * 100;
    const fields = ["surface_class_code", "shore_dry_land_fraction", ...landClasses.map(key => `land_capability_${key}_fraction`),
      "annual_temperature_c", "seasonal_temperature_amplitude_c", "annual_precipitation_mm", "seasonal_precipitation_mm",
      "elevation_m", "slope_m_per_km", "soil_depth_m", "vegetation_moisture_availability", "waterlogging_fraction",
      "mineral_nutrient_supply", "soil_salinity", "growing_season_fraction", "seasonal_discharge_m3_s", "seasonal_temperature_c",
      "geomorphic_floodplain_fraction", "seasonally_inundated_fraction", "clay_fraction", "estuary_id", "river_segment_id"];
    const columns = fields.map(name => [name, world.cell_columns[name]]);
    const source = sourcePool(modeId);
    const sourceColumn = world.cell_columns[`land_capability_${source}_fraction`];
    const surfaces = world.cell_columns.surface_class_code;
    if (columns.slice(0, 2 + landClasses.length).some(([, column]) => !column)) {
      throw Error("This world export is missing the shore or land-capability fractions. Regenerate the export to use this overlay.");
    }
    const needed = modeId === "flood_recession"
      ? ["seasonal_discharge_m3_s", "seasonal_temperature_c", "geomorphic_floodplain_fraction", "seasonally_inundated_fraction"]
      : modeId === "sluice_managed_fields" ? ["slope_m_per_km", "soil_salinity", "geomorphic_floodplain_fraction", "seasonal_discharge_m3_s"]
        : ["soil_depth_m", "slope_m_per_km"];
    if (needed.some(name => !world.cell_columns[name])) {
      throw Error("This world export is missing inputs for the selected production mode. Regenerate the export to use this overlay.");
    }
    const result = new Float64Array(world.grid_width * world.grid_height);
    for (let index = 0; index < result.length; index++) {
      if (surfaces[index] !== 2 || sourceColumn[index] <= 0) continue;
      const cell = Object.fromEntries(columns.map(([name, values]) => [name, values?.[index]]));
      const {pools} = projectedLandPools(cell, areaHa);
      // Managed-water overlays show the upper bound if all screened hectares can be supplied.
      const mode = modeOpportunity(cell, areaHa, pools, {modeId, irrigableHa: areaHa});
      if (mode.areaHa <= 0) continue;
      const plantedShare = activeGroups.reduce((sum, {system, share, linked}) => {
        const eligible = linked.some(({record, product}) =>
          scoreFactors(cropFactors(cell, record, product, system, mode.source, mode)).score > 0);
        return sum + (eligible ? share / shareTotal : 0);
      }, 0);
      result[index] = mode.areaHa * Math.min(1, plantedShare);
    }
    return result;
  }

  function plantingOptions(candidates, mode) {
    const single = [];
    const mixed = new Map();
    for (const candidate of candidates) {
      if (candidate.rank <= 0) continue;
      const group = mode && candidate.product.intercrop_group;
      if (!group) single.push([candidate]);
      else {
        if (!mixed.has(group)) mixed.set(group, []);
        mixed.get(group).push(candidate);
      }
    }
    const options = [...single, ...mixed.values()].map(members => ({members, rank: total(members, "rank") / members.length}));
    return options.sort((a, b) => b.rank - a.rank || a.members[0].id.localeCompare(b.members[0].id)
      || a.members[0].product.id.localeCompare(b.members[0].product.id));
  }

  function harvest(hectares, yieldPerHa, system, food, technology) {
    const gross = hectares * yieldPerHa;
    const processing = Math.min(1, system.processing_survival * technology.processing_survival_multiplier);
    const storage = Math.min(1, system.storage_survival * technology.storage_survival_multiplier);
    const edible = gross * system.edible_fraction;
    const processed = edible * processing;
    const stored = processed * storage;
    return {
      hectares, yieldPerHa, gross, edibleFraction: system.edible_fraction, processing, storage,
      inedibleLoss: gross - edible, processingLoss: edible - processed, storageLoss: processed - stored,
      stored, energyDensity: food.energy_kcal_per_edible_kg,
      kcal: system.id === forage ? 0 : stored * food.energy_kcal_per_edible_kg,
      laborPerHa: system.labor_hours_per_ha_year * technology.labor_multiplier_by_system[system.id],
      labor: hectares * system.labor_hours_per_ha_year * technology.labor_multiplier_by_system[system.id],
    };
  }

  function build(cell, areaHa, catalog, speciesRecords, options = {}) {
    const portfolio = catalog?.reference_portfolios?.["portfolio.diversified-reference"];
    const technology = catalog?.technologies?.["technology.baseline"];
    if (!portfolio || !technology) throw Error("This world export is missing the reference food portfolio. Regenerate the export to view the ledger.");
    if (!Number.isFinite(areaHa) || areaHa <= 0) throw Error("The exported tile area is unavailable.");

    const land = cell.surface_class_code === 2;
    const {pools, dryHa} = projectedLandPools(cell, areaHa, options.reservedHaByPool);
    const available = {...pools};
    const {modeId = "baseline"} = options;
    const {products, groups: productPlans} = productGroups(speciesRecords, portfolio, catalog, modeId);
    if (!products.some(({product}) => product.production_system_ids?.length)) {
      throw Error("This species catalogue is missing production products. Regenerate the runtime catalogue to view the ledger.");
    }
    const mode = modeId === "baseline" ? null : modeOpportunity(cell, areaHa, pools, options);
    if (mode) mode.label = options.modeLabel ?? modeId.replaceAll("_", " ");
    const totalModeShare = total(productPlans.filter(plan => plan.linked.length), "share");
    const wetGroundReservedForRoots = !mode && portfolio.system_land_capability.roots === "wet_ground"
      ? pools.wet_ground * portfolio.system_shares.roots : 0;
    const groups = productPlans.map(({systemId, system, share, linked}) => {
      const food = catalog.foods[system.output_food_id];
      const genericPool = portfolio.system_land_capability[systemId];
      const genericBudget = pools[genericPool] * share;
      const modeShare = mode && totalModeShare > 0 && linked.length ? share / totalModeShare : 0;
      const budget = mode ? mode.areaHa * modeShare : genericBudget;
      const multiplier = technology.yield_multiplier_by_system[systemId];
      const reference = system.reference_yield_kg_per_ha_year;
      const genericYield = land ? cell[`${systemId}_food_potential_yield_kg_per_ha_year`] : 0;
      if (!Number.isFinite(genericYield)) throw Error(`This world export is missing the ${systemId} yield raster.`);

      const candidates = linked.flatMap(({record, product}) => (mode ? [mode.source] : product.land_capability_ids ?? [genericPool]).map(landClass => {
        const seedAvailable = !options.unavailableCropIds?.has(record.Species_ID);
        const factors = land ? cropFactors(cell, record, product, system, landClass, mode) : [];
        const result = land ? scoreFactors(factors) : {score: 0, limits: ["No terrestrial land"]};
        const yieldPerHa = result.score === null ? null : reference * multiplier * result.score;
        const perHa = harvest(1, yieldPerHa ?? 0, system, food, technology);
        return {id: record.Species_ID, name: record.Name_English ?? record.Name_Common,
          realm: record.Realm_ID, source: record.Source_Record, product, landClass, factors, ...result,
          seedAvailable, yieldPerHa, rank: seedAvailable ? (systemId === forage ? perHa.stored : perHa.kcal) : 0, flow: null};
      }));

      let remaining = budget;
      for (const {members} of plantingOptions(candidates, mode)) {
        const [candidate] = members;
        const reserve = candidate.landClass === "wet_ground" && systemId === "grain" ? wetGroundReservedForRoots : 0;
        const hectares = Math.min(available[candidate.landClass] - reserve, remaining);
        if (hectares <= 0) continue;
        for (const crop of members) {
          crop.flow = harvest(hectares / members.length, crop.yieldPerHa, system, food, technology);
        }
        remaining -= hectares;
        available[candidate.landClass] -= hectares;
      }
      const genericFactors = ["temperature", "growing_season", "moisture", "nutrient", "slope", "waterlogging", "salinity"]
        .map(key => [key.replaceAll("_", " "), cell[`${systemId}_food_potential_${key}_suitability`]])
        .filter(([, value]) => Number.isFinite(value));
      return {systemId, foodId: system.output_food_id, genericPool, share, modeShare, budget, remaining, reference, multiplier, candidates, genericFactors,
        generic: harvest(genericBudget, genericYield * multiplier, system, food, technology)};
    });

    const flows = groups.flatMap(group => group.candidates.flatMap(candidate => candidate.flow ? [candidate.flow] : []));
    const usedHa = total(flows, "hectares");
    const mastProduct = products.find(({record, product}) => record.Species_ID === "FL_002"
      && product.id === "acorn_mast" && product.uses.some(use => use.kind === "animal_feed"));
    const oak = mastProduct?.record;
    const oakFactors = land && oak ? [...habitatFactors(cell, oak),
      factor("Moisture availability", cell.vegetation_moisture_availability, "", "range", oak.Drain_Min, null, oak.Drain_Max),
      factor("Mineral nutrient supply", cell.mineral_nutrient_supply, "", "linear", oak.Soil_Fert_Min, oak.Soil_Fert_Opt, oak.Soil_Fert_Max),
    ] : [];
    const oakHabitat = oakFactors.length ? scoreFactors(oakFactors) : {score: land ? null : 0, limits: []};
    const woodedHa = land && Number.isFinite(cell.tree_cover_fraction) ? dryHa * clamp(cell.tree_cover_fraction) : land ? null : 0;
    const retainedHa = woodedHa === null ? null : Math.max(0, woodedHa - usedHa);
    const measurement = mastProduct?.product.measurements?.find(item => item.metric === "reference_mast_yield" && item.unit === "kg/ha/year");
    const mastReference = measurement?.value ?? null;
    const mastKg = !land ? 0 : retainedHa === null || oakHabitat.score === null || mastReference === null
      ? null : retainedHa * oakHabitat.score * mastReference;
    return {
      areaHa, dryHa, pools, available, usedHa, unusedDryHa: Math.max(0, dryHa - usedHa),
      groups: mode ? groups.filter(group => group.candidates.length) : groups, mode,
      baselineKcal: mode ? build(cell, areaHa, catalog, speciesRecords, {unavailableCropIds: options.unavailableCropIds}).kcal : null,
      genericFoodFlows: groups.filter(group => group.systemId !== forage).map(group => ({foodId: group.foodId, edible: group.generic.stored, labor: group.generic.labor})),
      kcal: total(flows, "kcal"), genericKcal: total(groups.map(group => group.generic), "kcal"), labor: total(flows, "labor"),
      mast: {...oakHabitat, product: mastProduct?.product, factors: oakFactors, woodedHa, retainedHa, mastReference, mastKg},
    };
  }

  root.ProductionLedger = {build, screenMode};
  if (typeof module !== "undefined") module.exports = root.ProductionLedger;
})(typeof window !== "undefined" ? window : globalThis);
