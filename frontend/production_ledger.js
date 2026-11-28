"use strict";

(function (root) {
  const forage = "managed_leafy_browse_forage";
  const dairy = "upland_dairying";
  const livestockSystems = ["woodland_pigs", "grazing_sheep", dairy, "wetland_ducks"];
  const moistureFloor = 0.5;
  const harvestEffortMultipliers = {1: 0.75, 2: 1, 3: 1.5, 4: 2};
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
      factor(mode?.preparedSlope != null ? "Prepared surface slope" : "Slope", mode?.preparedSlope ?? slopeDegrees(cell), "°", "range", species.Slope_Min, null, species.Slope_Max),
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
    const wet = landClass === "wet_ground" && mode?.moistureCap == null;
    const tileMoisture = cell.vegetation_moisture_availability;
    const availableMoisture = mode?.moisture?.value ?? (Number.isFinite(tileMoisture) && (!wet || Number.isFinite(cell.waterlogging_fraction))
      ? wet ? Math.max(clamp(tileMoisture), 0.8 + 0.2 * clamp(cell.waterlogging_fraction)) : Math.min(clamp(tileMoisture), mode?.moistureCap ?? 1)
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
    const moistureBasis = mode?.moisture?.rule ?? (mode?.moistureCap != null
      ? `Drained-bed proxy: tile moisture capped at ${mode.moistureCap}` : wet ? `max(tile moisture ${tileMoisture}, 0.8 + 0.2 × waterlogging ${cell.waterlogging_fraction})` : "Tile vegetation moisture proxy");
    return [
      {label: "Growing-area moisture", value: availableMoisture, score: moistureScore,
        rule: `${moistureBasis}. Full response within ${min}–${max}, tapering to ${moistureFloor} at the ends of the index.`},
      {label: "Mineral nutrient supply", value: nutrient, score: nutrientScore,
        rule: `Response starts at ${nutrientFloor} through ${nutrientMin}, rises to 1 at ${nutrientOpt}, and stays at 1 above it.`},
    ];
  }

  const slopeDegrees = cell => Math.atan(cell.slope_m_per_km / 1000) * 180 / Math.PI;
  const fourSeasons = values => values?.length === 4 && values.every(Number.isFinite);
  let modeRegistry = typeof module !== "undefined"
    ? require("../backend/data/species_catalog.json").production_mode_registry : null;

  function configureModes(registry) {
    if (registry?.format_version !== 1) throw Error("Rebuild the runtime species catalogue to load the production mode registry.");
    modeRegistry = registry;
  }

  function modeDefinition(modeId) {
    const definition = modeRegistry?.modes?.[modeId];
    if (!definition) throw Error(`Unknown production mode ${modeId}.`);
    return definition;
  }

  function riceWaterSources(world, index) {
    const columns = world.cell_columns;
    const {grid_width: width, grid_height: height} = world;
    const x = index % width;
    const y = Math.floor(index / width);
    const sources = [];
    for (let dy = -1; dy <= 1; dy++) {
      const sy = y + dy;
      if (sy < 0 || sy >= height) continue;
      for (let dx = -1; dx <= 1; dx++) {
        const sx = (x + dx + width) % width;
        const source = sy * width + sx;
        const local = source === index;
        if (local && (dx || dy)) continue;
        if (columns.surface_class_code[source] !== 2 || columns.estuary_id?.[source] >= 0) continue;
        if (!(columns.major_channel?.[source] || columns.river_segment_id?.[source] >= 0
          || columns.secondary_river_reach_id?.[source] >= 0)) continue;
        if (!local && (columns.downstream_x?.[source] !== x || columns.downstream_y?.[source] !== y)) continue;
        sources.push({x: sx, y: sy, local, discharge: columns.seasonal_discharge_m3_s?.[source],
          head: local ? null : columns.elevation_m?.[source] - columns.elevation_m?.[index]});
      }
    }
    return sources;
  }

  function growingWindow(temperatures, discharge, p) {
    if (!fourSeasons(temperatures) || !fourSeasons(discharge)) return null;
    let best = null;
    for (let start = 0; start < 4; start++) {
      const quarters = Array.from({length: p.water_growing_quarters}, (_, offset) => (start + offset) % 4);
      if (!quarters.every(quarter => temperatures[quarter] >= p.water_minimum_temperature_c)) continue;
      const flow = Math.min(...quarters.map(quarter => discharge[quarter]));
      if (flow > (best?.flow ?? 0)) best = {quarters, flow};
    }
    return best;
  }

  function managedWaterEstimate(cell, treatment, sources) {
    const {terrainHa, parameters: p, rule} = treatment;
    const range = {conservativeHa: 0, upperHa: 0, reason: treatment.limit};
    if (!terrainHa) return range;
    const temperatures = cell.seasonal_temperature_c;
    if (!fourSeasons(temperatures)) return {...range, reason: "Seasonal temperature data unavailable"};
    if (rule === "irrigated_bench") {
      if (!sources?.length) return {...range, reason: "No mapped freshwater channel in the cell or directly upstream"};
      const qualifying = sources.flatMap(source => {
        const window = growingWindow(temperatures, source.discharge, p);
        return window ? [{...source, ...window}] : [];
      }).sort((a, b) => b.flow - a.flow);
      const upperSource = qualifying[0];
      if (!upperSource) return {...range, reason: "No mapped source with flow throughout the warm growing window"};
      const conservativeSource = qualifying.find(source => !source.local && source.head >= p.minimum_gravity_head_m);
      const hectares = (source, share) => source ? Math.min(terrainHa, source.flow * 1000 * share / p.irrigation_demand_l_s_per_ha) : 0;
      return {conservativeSource, upperSource,
        conservativeHa: hectares(conservativeSource, p.conservative_diversion_fraction),
        upperHa: hectares(upperSource, p.upper_diversion_fraction),
        reason: conservativeSource ? "Upstream flow and qualifying coarse head found" : "Conservative gravity delivery is unresolved at this scale"};
    }
    const window = growingWindow(temperatures, cell.seasonal_discharge_m3_s, p);
    if (!window) return {...range, reason: "No freshwater flow throughout the warm growing window"};
    const exposure = cell.seasonally_inundated_fraction / cell.geomorphic_floodplain_fraction;
    const duration = cell.inundation_duration_fraction;
    const known = [exposure, duration].every(Number.isFinite);
    return {window, exposure, duration,
      conservativeHa: known ? terrainHa * p.conservative_control_fraction * (1 - clamp(exposure)) * (1 - clamp(duration)) : 0,
      upperHa: terrainHa * p.upper_control_fraction,
      reason: known ? "Screened wet ground, with a flood-exposure penalty in the conservative case" : "Flood exposure unavailable for the conservative case"};
  }

  function treatmentOpportunity(cell, areaHa, pools, id, definition, waterHa) {
    const {rule, parameters: p, land_pool: source} = definition;
    const result = {id, source, rule, label: definition.name, parameters: p,
      extraLabor: definition.annual_extra_labor_hours_per_ha ?? null};
    const land = cell.surface_class_code === 2;
    const slope = slopeDegrees(cell);
    const available = pools[source];
    if (rule === "seasonal_flood_recession") {
      const discharge = cell.seasonal_discharge_m3_s;
      const temperatures = cell.seasonal_temperature_c;
      const known = fourSeasons(discharge) && fourSeasons(temperatures)
        && [cell.geomorphic_floodplain_fraction, cell.seasonally_inundated_fraction].every(Number.isFinite);
      const peak = known ? Math.max(...discharge) : 0;
      const peakIndex = peak > 0 ? discharge.indexOf(peak) : null;
      const recessionTemperatures = [];
      if (peakIndex !== null) {
        for (let offset = 1; offset <= p.max_quarters_after_peak; offset++) {
          const index = (peakIndex + offset) % 4;
          if (discharge[index] > p.max_discharge_fraction_of_peak * peak) break;
          recessionTemperatures.push(temperatures[index]);
        }
      }
      const exposedHa = land && known ? areaHa * clamp(Math.min(cell.geomorphic_floodplain_fraction, cell.seasonally_inundated_fraction)) : 0;
      const windowDays = recessionTemperatures.length * p.days_per_quarter;
      return {...result, areaHa: windowDays > 0 ? Math.min(exposedHa, available) : 0,
        exposedHa, windowDays: known ? windowDays : null, recessionTemperatures,
        discharge: known ? discharge : [], temperatures: known ? temperatures : [],
        moisture: {value: p.moisture, rule: "Provisional residual moisture after flood recession"},
        limit: !land ? "No terrestrial land" : !known ? "Seasonal or floodplain inputs unavailable" : !windowDays
          ? "No qualifying post-flood growing window" : exposedHa <= available ? "Seasonally inundated floodplain proxy" : "Wet-ground hectares"};
    }
    if (rule === "controlled_wetland") {
      const discharge = cell.seasonal_discharge_m3_s;
      const known = fourSeasons(discharge) && [slope, cell.soil_salinity, cell.geomorphic_floodplain_fraction].every(Number.isFinite);
      const suitable = known && slope <= p.max_slope_deg && cell.soil_salinity <= p.max_salinity && discharge.some(flow => flow > 0);
      const floodplainHa = land && suitable ? areaHa * clamp(cell.geomorphic_floodplain_fraction) : 0;
      const terrainHa = Math.min(floodplainHa, available);
      return {...result, areaHa: Math.min(terrainHa, waterHa), terrainHa, waterHa, slope, salinity: cell.soil_salinity,
        moisture: {value: p.moisture, rule: "Managed freshwater wet-ground moisture on stated controllable hectares"},
        limit: !land ? "No terrestrial land" : !known ? "Floodplain, slope, salinity, or seasonal flow unavailable" : !suitable
          ? "Gentle, low-salinity land with seasonal channel flow required" : waterHa < terrainHa
            ? "Stated sluice-controlled hectares" : floodplainHa < available ? "Floodplain hectares" : "Wet-ground hectares"};
    }
    if (rule === "existing_fields" || rule === "pulse_rotation") {
      return {...result, areaHa: available * p.area_fraction,
        limit: land ? "Share of existing cultivable fields" : "No terrestrial land"};
    }
    const raised = rule === "raised_beds";
    const irrigated = rule === "irrigated_bench";
    const depth = cell.soil_depth_m;
    const known = Number.isFinite(slope) && Number.isFinite(depth)
      && (!raised || [cell.soil_salinity, cell.waterlogging_fraction].every(Number.isFinite));
    const suitable = known && slope >= (p.min_slope_deg ?? 0) && slope <= p.max_slope_deg && depth >= p.min_soil_depth_m
      && (!raised || (cell.soil_salinity <= p.max_salinity && cell.waterlogging_fraction >= p.min_waterlogging));
    const terrainHa = land && suitable ? available * p.area_fraction : 0;
    return {...result, areaHa: irrigated ? Math.min(terrainHa, waterHa) : terrainHa, terrainHa, slope, soilDepth: depth,
      waterHa: irrigated ? waterHa : undefined, preparedSlope: p.prepared_slope_deg, moistureCap: p.moisture_cap,
      waterlogging: raised ? cell.waterlogging_fraction : undefined, salinity: raised ? cell.soil_salinity : undefined,
      moisture: irrigated ? {value: p.moisture, rule: "Irrigated paddy moisture on hectares stated as irrigable"} : null,
      limit: !land ? "No terrestrial land" : !known ? "Terrain or soil inputs unavailable" : !suitable
        ? "Terrain or soil outside screening bounds" : irrigated && waterHa < terrainHa ? "Stated irrigable hectares"
          : raised ? "Screened share of wet ground" : "Buildable upland proxy"};
  }

  function modeOpportunity(cell, areaHa, pools, {modeId, irrigableHa, waterCase = "conservative", riceSources}) {
    const definition = modeDefinition(modeId);
    const waterHa = Number.isFinite(irrigableHa) ? Math.max(0, irrigableHa) : 0;
    const treatments = Object.entries(definition.land_treatments ?? {[modeId]: definition}).map(([id, item]) => {
      if (!definition.water_area_label) return treatmentOpportunity(cell, areaHa, pools, id, item, waterHa);
      const terrain = treatmentOpportunity(cell, areaHa, pools, id, item, Infinity);
      const water = managedWaterEstimate(cell, terrain, riceSources);
      const manual = Number.isFinite(irrigableHa);
      const estimate = waterCase === "upper" ? water.upperHa : water.conservativeHa;
      const used = manual ? waterHa : estimate;
      const treatment = treatmentOpportunity(cell, areaHa, pools, id, item, used);
      const bound = estimate >= terrain.terrainHa ? terrain.limit
        : terrain.rule === "irrigated_bench" ? "Seasonal diversion estimate" : "Estimated controllable share of wet ground";
      return {...treatment, water, waterCase: manual ? "manual" : waterCase,
        limit: manual || !terrain.terrainHa ? treatment.limit : estimate > 0 ? bound : water.reason};
    });
    return {...(treatments.length === 1 ? treatments[0] : {}), id: modeId, label: definition.name,
      rule: definition.rule, documentationAnchor: definition.documentation_anchor,
      areaHa: total(treatments, "areaHa"), treatments, pulseRotationTreatment: definition.pulse_rotation_treatment};
  }

  function seasonFactor(cell, product, system, mode) {
    if (mode?.rule === "seasonal_flood_recession") {
      const days = product.measurements?.find(item => item.metric === "minimum_maturity_days" && item.unit === "days")?.value;
      const minimumTemperature = product.measurements?.find(item => item.metric === "minimum_post_flood_temperature" && item.unit === "degC")?.value ?? mode.parameters.default_minimum_temperature_c;
      const known = Number.isFinite(mode.windowDays) && Number.isFinite(days) && days > 0;
      let suitableDays = 0;
      for (const temperature of mode.recessionTemperatures) {
        if (temperature < minimumTemperature) break;
        suitableDays += mode.parameters.days_per_quarter;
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
      ...cropSoilFactors(cell, record, landClass, system, mode),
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

  function effortFor(record, product, operation) {
    const tier = operation?.effort_tier;
    return {name: operation?.name, tier: tier ?? 2, basis: operation?.basis,
      defaulted: tier == null, multiplier: harvestEffortMultipliers[tier ?? 2],
      sharedOutputs: operation ? record.products.filter(item => item !== product && item.harvest_operation_id === operation.id)
        .map(item => item.name) : []};
  }

  const productFoodId = (record, product) => product.nutrition ? `product.${record.Species_ID}.${product.id}` : product.food_id;
  const productFood = (product, fallback) => product.nutrition ? {...fallback, ...product.nutrition, name: product.name} : fallback;
  const grainFeed = flow => flow.feedGrain ?? flow.foodId === "food.grain";

  function dietFoods(baseFoods, records) {
    const foods = {...baseFoods};
    for (const record of records) for (const product of record.products ?? []) {
      if (product.nutrition) foods[productFoodId(record, product)] = productFood(product, baseFoods[product.food_id]);
    }
    return foods;
  }

  function cropCandidate(cell, {record, product}, plan, treatment, food, technology, unavailableCropIds) {
    const {systemId, system} = plan;
    const land = cell.surface_class_code === 2;
    const seedAvailable = !unavailableCropIds?.has(record.Species_ID);
    const factors = land ? cropFactors(cell, record, product, system, treatment.source, treatment) : [];
    const result = land ? scoreFactors(factors) : {score: 0, limits: ["No terrestrial land"]};
    const yieldMeasurement = product.measurements?.find(item => item.metric === "reference_harvest_yield" && item.unit === "kg/ha/year");
    const reference = yieldMeasurement?.value ?? system.reference_yield_kg_per_ha_year;
    const multiplier = technology.yield_multiplier_by_system[systemId];
    const yieldPerHa = result.score === null ? null : reference * multiplier * result.score;
    const nutrition = productFood(product, food);
    const perHa = harvest(1, yieldPerHa ?? 0, system, nutrition, technology, 0, 1, product.post_harvest);
    const operation = record.harvest_operations?.find(item => item.id === product.harvest_operation_id);
    const harvestEffort = effortFor(record, product, operation);
    return {id: record.Species_ID, name: record.Name_English ?? record.Name_Common,
      realm: record.Realm_ID, source: record.Source_Record, product, foodId: productFoodId(record, product), nutrition,
      landClass: treatment.source, treatment, factors, ...result,
      seedAvailable, reference, yieldMeasurement, yieldPerHa, harvestEffort,
      rank: seedAvailable ? (systemId === forage ? perHa.stored : perHa.kcal) : 0, flow: null};
  }

  function rotationPlans(speciesRecords, portfolio, catalog, highlandPlans) {
    const pulses = productGroups(speciesRecords, portfolio, catalog, "pulse_rotation").groups.find(plan => plan.systemId === "pulses");
    const companions = highlandPlans ?? productGroups(speciesRecords, portfolio, catalog, "baseline").groups;
    return [pulses, ...companions.filter(plan => ["grain", "roots"].includes(plan.systemId))].map(plan => ({...plan,
      linked: plan.linked.filter(({product}) => highlandPlans && plan.systemId !== "pulses"
        || (product.land_capability_ids ?? [portfolio.system_land_capability[plan.systemId]]).includes("cultivable_fields")),
    }));
  }

  function planRotation(cell, treatment, plans, catalog, technology, unavailableCropIds) {
    const groups = plans.map(plan => {
      const {systemId, system, linked} = plan;
      const foodId = system.output_food_id;
      const candidates = linked.map(item => cropCandidate(cell, item, plan, treatment, catalog.foods[foodId], technology, unavailableCropIds));
      return {systemId, foodId, budget: 0, remaining: 0, candidates, rotationPhase: systemId === "pulses" ? "Pulse year" : "Grain or tuber year",
        reference: system.reference_yield_kg_per_ha_year, multiplier: technology.yield_multiplier_by_system[systemId]};
    });
    const pulse = plantingOptions(groups[0].candidates)[0]?.members[0];
    const companion = plantingOptions(groups.slice(1).flatMap(group => group.candidates))[0]?.members[0];
    // Alternate two crops on the same ground. Each harvest uses half the physical hectares in an average year.
    const plantedHa = pulse && companion ? treatment.areaHa : 0;
    return {groups, pulse, companion, plantedHa, areaHa: treatment.areaHa};
  }

  function harvestRotation(rotation, catalog, technology) {
    const {groups, pulse, companion, plantedHa} = rotation;
    if (!plantedHa) return rotation;
    let continuous;
    let proteinKg = 0;
    for (const group of groups) {
      const candidate = group.candidates.find(item => item === pulse || item === companion);
      if (!candidate) continue;
      const food = candidate.nutrition;
      const system = catalog.production_systems[group.systemId];
      group.budget = plantedHa / 2;
      candidate.flow = harvest(group.budget, candidate.yieldPerHa, system, food, technology, 0,
        candidate.harvestEffort.multiplier, candidate.product.post_harvest, candidate.product.feed_recovery);
      proteinKg += candidate.flow.stored * food.protein_kg_per_edible_kg;
      if (candidate === companion) {
        const harvestKg = candidate.flow.stored * 2;
        continuous = {kcal: candidate.flow.kcal * 2, proteinKg: harvestKg * food.protein_kg_per_edible_kg};
      }
    }
    return {...rotation, kcal: pulse.flow.kcal + companion.flow.kcal, proteinKg, pulseKg: pulse.flow.stored, continuous};
  }

  function screenMode(world, speciesRecords, modeId, waterCase = "conservative") {
    const catalog = world.carrying_capacity_catalog;
    const portfolio = catalog?.reference_portfolios?.["portfolio.diversified-reference"];
    if (!portfolio) throw Error("This world export is missing the reference food portfolio.");
    const {groups} = productGroups(speciesRecords, portfolio, catalog, modeId);
    const activeGroups = groups.filter(group => group.linked.length && group.share > 0);
    const definition = modeDefinition(modeId);
    const rotation = definition.rule === "pulse_rotation" ? rotationPlans(speciesRecords, portfolio, catalog) : null;
    if (rotation ? !rotation[0].linked.length : !activeGroups.length) {
      throw Error("The runtime catalogue has no crop products for this production mode.");
    }
    const shareTotal = total(activeGroups, "share");
    const areaHa = world.cell_width_km * world.cell_height_km * 100;
    const fields = ["surface_class_code", "shore_dry_land_fraction", ...landClasses.map(key => `land_capability_${key}_fraction`),
      "annual_temperature_c", "seasonal_temperature_amplitude_c", "annual_precipitation_mm", "seasonal_precipitation_mm",
      "elevation_m", "slope_m_per_km", "soil_depth_m", "vegetation_moisture_availability", "waterlogging_fraction",
      "mineral_nutrient_supply", "soil_salinity", "growing_season_fraction", "seasonal_discharge_m3_s", "seasonal_temperature_c",
      "geomorphic_floodplain_fraction", "seasonally_inundated_fraction", "inundation_duration_fraction", "clay_fraction", "estuary_id", "river_segment_id"];
    const columns = fields.map(name => [name, world.cell_columns[name]]);
    const technology = catalog.technologies?.["technology.baseline"];
    if (rotation && !technology) throw Error("This world export is missing the baseline technology.");
    const definitions = Object.values(definition.land_treatments ?? {[modeId]: definition});
    const sources = definitions.map(item => world.cell_columns[`land_capability_${item.land_pool}_fraction`]);
    const surfaces = world.cell_columns.surface_class_code;
    if (columns.slice(0, 2 + landClasses.length).some(([, column]) => !column)) {
      throw Error("This world export is missing the shore or land-capability fractions. Regenerate the export to use this overlay.");
    }
    const fieldsByRule = {
      seasonal_flood_recession: ["seasonal_discharge_m3_s", "seasonal_temperature_c", "geomorphic_floodplain_fraction", "seasonally_inundated_fraction"],
      controlled_wetland: ["slope_m_per_km", "soil_salinity", "geomorphic_floodplain_fraction", "seasonal_discharge_m3_s", "seasonal_temperature_c"],
      drained_bench: ["soil_depth_m", "slope_m_per_km"], irrigated_bench: ["soil_depth_m", "slope_m_per_km", "seasonal_temperature_c", "seasonal_discharge_m3_s"],
      raised_beds: ["soil_depth_m", "slope_m_per_km", "waterlogging_fraction", "soil_salinity"],
    };
    const needed = definitions.flatMap(item => fieldsByRule[item.rule] ?? []);
    if (needed.some(name => !world.cell_columns[name])) {
      throw Error("This world export is missing inputs for the selected production mode. Regenerate the export to use this overlay.");
    }
    const result = new Float64Array(world.grid_width * world.grid_height);
    for (let index = 0; index < result.length; index++) {
      if (surfaces[index] !== 2 || !sources.some(column => column[index] > 0)) continue;
      const cell = Object.fromEntries(columns.map(([name, values]) => [name, values?.[index]]));
      const {pools} = projectedLandPools(cell, areaHa);
      const riceSources = definition.rule === "irrigated_bench" && slopeDegrees(cell) >= definition.parameters.min_slope_deg
        && cell.soil_depth_m >= definition.parameters.min_soil_depth_m ? riceWaterSources(world, index) : undefined;
      const mode = modeOpportunity(cell, areaHa, pools, {modeId, waterCase, riceSources});
      if (mode.areaHa <= 0) continue;
      if (rotation) {
        result[index] = planRotation(cell, mode.treatments[0], rotation, catalog, technology).plantedHa;
        continue;
      }
      result[index] = mode.treatments.reduce((area, treatment) => {
        if (!treatment.areaHa) return area;
        const plantedShare = activeGroups.reduce((shareSum, {system, share, linked}) => {
          const eligible = linked.some(({record, product}) =>
            scoreFactors(cropFactors(cell, record, product, system, treatment.source, treatment)).score > 0);
          return shareSum + (eligible ? share / shareTotal : 0);
        }, 0);
        return area + treatment.areaHa * Math.min(1, plantedShare);
      }, 0);
    }
    return result;
  }

  function plantingOptions(candidates, mode) {
    const single = [];
    const mixed = new Map();
    for (const candidate of candidates) {
      if (candidate.rank <= 0) continue;
      const group = mode && candidate.product.intercrop_group && `${candidate.treatment.id}/${candidate.product.intercrop_group}`;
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

  function harvest(hectares, yieldPerHa, system, food, technology, extraLabor = 0, effortMultiplier = 1, recovery, feedRecovery) {
    const gross = hectares * yieldPerHa;
    const processing = recovery ? 1 : Math.min(1, system.processing_survival * technology.processing_survival_multiplier);
    const storage = Math.min(1, (recovery?.storage_survival ?? system.storage_survival) * technology.storage_survival_multiplier);
    const edibleFraction = recovery?.harvest_to_food_fraction ?? system.edible_fraction;
    const edible = gross * edibleFraction;
    const processed = edible * processing;
    const stored = processed * storage;
    const feedFromProcessing = Math.min(edible - processed, gross * (feedRecovery?.dry_kg_per_kg_harvest ?? 0));
    const feedFromInedible = Math.min(gross - edible, gross * (feedRecovery?.dry_kg_per_kg_harvest ?? 0) - feedFromProcessing);
    const feedKg = feedFromProcessing + feedFromInedible;
    const baseLaborPerHa = system.labor_hours_per_ha_year * technology.labor_multiplier_by_system[system.id];
    const laborPerHa = baseLaborPerHa * effortMultiplier + extraLabor;
    return {
      hectares, yieldPerHa, gross, edibleFraction, processing, storage, recovery,
      inedibleLoss: gross - edible - feedFromInedible, processingLoss: edible - processed - feedFromProcessing,
      storageLoss: processed - stored,
      recoveredFeed: feedKg > 0 ? {name: feedRecovery.name, kg: feedKg, fraction: feedRecovery.dry_kg_per_kg_harvest,
        labor: feedKg * feedRecovery.labor_hours_per_dry_kg, basis: feedRecovery.basis} : null,
      stored, energyDensity: food.energy_kcal_per_edible_kg,
      kcal: system.id === forage ? 0 : stored * food.energy_kcal_per_edible_kg,
      baseLaborPerHa, effortMultiplier, extraLabor, laborPerHa,
      labor: hectares * laborPerHa,
    };
  }

  function genericMeat(cell, ledger, catalog) {
    const id = "browse_raised_meat";
    const system = catalog.production_systems[id];
    if (!system || !catalog.foods[system.output_food_id] || cell.surface_class_code !== 2) return null;
    const portfolio = catalog.reference_portfolios["portfolio.diversified-reference"];
    const pool = portfolio.system_land_capability[forage];
    const hectares = (ledger.pools[pool] ?? 0) * (portfolio.system_shares[forage] ?? 0) * (system.land_capability_weights[pool] ?? 0);
    const tech = catalog.technologies["technology.baseline"];
    const yieldPerHa = cell[`${id}_food_potential_yield_kg_per_ha_year`]
      ?? cell[`${forage}_food_potential_yield_kg_per_ha_year`] * system.conversion_output_mass_fraction;
    const flow = harvest(hectares, yieldPerHa * tech.yield_multiplier_by_system[id], system, catalog.foods[system.output_food_id], tech);
    return {foodId: system.output_food_id, edible: flow.stored, labor: flow.labor, hectares};
  }

  function referenceLedger(cell, areaHa, catalog, scenario) {
    const technology = catalog.technologies[scenario.technology];
    const portfolio = catalog.reference_portfolios[scenario.scenario];
    const dryHa = areaHa * (cell.shore_dry_land_fraction ?? 0);
    const pools = Object.fromEntries(landClasses.map(pool => [pool, areaHa * cell[`land_capability_${pool}_fraction`]]));
    const flexible = Boolean(scenario.options);
    const amounts = cell.local_food_support_allocation;
    const caps = flexible ? Object.fromEntries(Object.entries(scenario.land_caps).map(([pool, fraction]) =>
      [pool, pools[pool] * fraction])) : undefined;
    const options = scenario.options ?? Object.entries(portfolio.system_shares).map(([id, share]) => {
      const system = id === forage ? "browse_raised_meat" : id;
      const pool = portfolio.system_land_capability[id];
      return {system, pool, rate: system, multiplier: 1, share};
    });
    const flows = options.flatMap((option, index) => {
      const {system: systemId, pool} = option;
      if (!pool) return [];
      const system = catalog.production_systems[systemId];
      const hectares = flexible ? amounts[index] : pools[pool] * option.share * (system.land_capability_weights[pool] ?? 0);
      const potential = option.rate === "pearl_millet" ? cell.local_food_support_millet_yield
        : cell[`${option.rate}_food_potential_yield_kg_per_ha_year`];
      const rate = potential * technology.yield_multiplier_by_system[systemId] * option.multiplier;
      const food = catalog.foods[system.output_food_id];
      const flow = harvest(hectares, rate, system, food, technology);
      const input = flow.gross / system.conversion_output_mass_fraction;
      return [{...flow, foodId: system.output_food_id, name: option.name ?? system.name, pool, edible: flow.stored,
        input: system.conversion_input_food_id ? input : null, conversionLoss: input - flow.gross}];
    });
    return {dryHa, pools, caps, flows, technology};
  }

  const emptyLivestock = () => ({outputs: [], grainUsed: 0, grainShare: 0, recoveredFeed: [], recoveredFeedAvailable: 0, recoveredFeedUsed: 0});

  function supplement(capacity, grainLimit, recoveredLimit, maxRecoveredFraction = 0) {
    const weight = Math.min(capacity, grainLimit + recoveredLimit, grainLimit / (1 - maxRecoveredFraction));
    const recovered = Math.min(recoveredLimit, weight * maxRecoveredFraction);
    return {grain: weight - recovered, recovered};
  }

  function livestockCandidates(cell, records, unavailableStockIds, dairyMode = modeRegistry?.modes?.[dairy]) {
    const candidates = [];
    const meatId = "food.terrestrial_meat";
    for (const record of records) {
      if (unavailableStockIds?.has(record.Species_ID)) continue;
      for (const operation of record.harvest_operations ?? []) {
        if (!operation.livestock) continue;
        const milking = operation.livestock.system === dairy;
        if (milking && (dairyMode?.rule !== "grazing_dairy" || !operation.production_mode_ids?.includes(dairy))) continue;
        const foodId = milking ? "food.dairy" : meatId;
        const product = record.products?.find(item => item.harvest_operation_id === operation.id && item.food_id === foodId
          && item.uses.some(use => use.kind === "human_food"));
        if (!product || milking && (!product.post_harvest || !product.nutrition)) continue;
        const habitat = operation.livestock.minimum_slope_deg == null ? record
          : {...record, Slope_Min: operation.livestock.minimum_slope_deg};
        const suitability = scoreFactors([...habitatFactors(cell, habitat), ...settingFactors(cell, habitat)]).score;
        if (suitability > 0) candidates.push({record, product, operation, suitability});
      }
    }

    return candidates;
  }

  function livestockOutput({record, product, operation, suitability}, feed, catalog, feedLabor = 0, forageHa = 0,
    tech = catalog.technologies["technology.baseline"], dairyMode = modeRegistry?.modes?.[dairy]) {
    const feedKg = Object.values(feed).reduce((sum, kg) => sum + kg, 0);
    if (feedKg <= 0) return null;
    const p = operation.livestock;
    const kind = p.system;
    const meatId = "food.terrestrial_meat";
    const system = catalog.production_systems.browse_raised_meat;
    const effort = effortFor(record, product, operation);
    if (kind === dairy) {
      const dryMatterFraction = dairyMode.parameters.forage_dry_matter_fraction;
      const forageDryKg = feed.forage * dryMatterFraction;
      const ewes = forageDryKg / p.annual_forage_dry_kg_per_ewe;
      const gross = ewes * p.milk_kg_per_ewe_year;
      const {harvest_to_food_fraction: recovery, storage_survival: survival} = product.post_harvest;
      const storage = Math.min(1, survival * tech.storage_survival_multiplier);
      const edible = gross * recovery * storage;
      const nutrition = productFood(product, catalog.foods[product.food_id]);
      const stockLabor = ewes * p.labor_hours_per_ewe_year * effort.multiplier;
      return {kind, speciesId: record.Species_ID, name: product.name, foodId: productFoodId(record, product),
        feed, feedKg, effort, suitability, gross, edible, kcal: edible * nutrition.energy_kcal_per_edible_kg,
        labor: stockLabor + feedLabor, stockLabor, feedLabor, storage, recovery,
        dairy: {mode: dairyMode.name,
          forageHa, dryMatterFraction, forageDryKg, ewes,
          annualFeedKgPerEwe: p.annual_forage_dry_kg_per_ewe, milkKgPerEwe: p.milk_kg_per_ewe_year,
          laborHoursPerEwe: p.labor_hours_per_ewe_year, fatKg: edible * nutrition.fat_kg_per_edible_kg,
          proteinKg: edible * nutrition.protein_kg_per_edible_kg}};
    }
    const cuts = harvest(1, feedKg * p.feed_to_gross_meat_fraction, system, catalog.foods[meatId], tech);
    const stockLabor = feedKg * p.labor_hours_per_kg_feed * effort.multiplier;
    return {kind, speciesId: record.Species_ID, name: product.name, foodId: meatId, feed, feedKg, effort,
      suitability, conversion: p.feed_to_gross_meat_fraction, gross: cuts.gross, edible: cuts.stored, kcal: cuts.kcal,
      edibleFraction: cuts.edibleFraction, processing: cuts.processing, storage: cuts.storage,
      labor: stockLabor + feedLabor, stockLabor, feedLabor};
  }

  function prepareLivestock(cell, catalog, records, rainfed, managed, cropFlows, unavailableStockIds) {
    const meatId = "food.terrestrial_meat";
    const meat = catalog.foods[meatId];
    const system = catalog.production_systems.browse_raised_meat;
    if (!system || !meat || cell.surface_class_code !== 2) return emptyLivestock;
    const dryGrain = cropFlows.filter(grainFeed);
    const grainKg = total(dryGrain, "edible");
    const grainLabor = total(dryGrain, "labor");
    const recoveredFeed = [rainfed, managed].filter(Boolean).flatMap(ledger => ledger.groups
      .flatMap(group => group.candidates.flatMap(crop => crop.flow?.recoveredFeed ? [crop.flow.recoveredFeed] : [])));
    const recoveredFeedAvailable = total(recoveredFeed, "kg");
    const recoveredFeedLabor = total(recoveredFeed, "labor");
    const dairyMode = modeRegistry?.modes?.[dairy];
    const forageCrops = [rainfed, managed].filter(Boolean).flatMap(ledger => ledger.groups
      .filter(group => group.systemId === forage).flatMap(group => group.candidates.filter(crop => crop.flow)));
    const forageFlows = forageCrops.map(crop => crop.flow);
    const forageKg = total(forageFlows, "stored");
    const forageLabor = total(forageFlows, "labor");
    const dairyForage = forageCrops.filter(crop => crop.landClass === dairyMode?.land_pool).map(crop => crop.flow);
    const dairyForageKg = total(dairyForage, "stored");
    const dairyForageLabor = total(dairyForage, "labor");
    const dairyForageHa = total(dairyForage, "hectares");
    const {retainedHa, score, mastReference} = rainfed.mast;
    const mastKg = Math.max(0, (retainedHa ?? 0) - (managed?.usedHa ?? 0)) * (score ?? 0) * (mastReference ?? 0);
    const candidates = livestockCandidates(cell, records, unavailableStockIds);

    return function allocate(kinds = livestockSystems) {
      const result = emptyLivestock();
      result.recoveredFeed = recoveredFeed;
      result.recoveredFeedAvailable = recoveredFeedAvailable;
      for (const kind of kinds) {
        // The first dairy model assigns a forage pool to either milking or meat sheep.
        if (kind === dairy && kinds.includes("grazing_sheep")) continue;
        let best = null;
        for (const {record, product, operation, suitability} of candidates) {
          const p = operation.livestock;
          if (p.system !== kind) continue;
          const grainLimit = Math.min(grainKg * (p.max_grain_fraction ?? 0), Math.max(0, grainKg - result.grainUsed));
          const recoveredLimit = Math.max(0, recoveredFeedAvailable - result.recoveredFeedUsed);
          let feed;
          if (kind === "woodland_pigs") {
            const mast = mastKg * p.mast_access_fraction;
            const capacity = mast * p.grain_ration_fraction / (1 - p.grain_ration_fraction);
            const mix = supplement(capacity, grainLimit, recoveredLimit, p.max_recovered_feed_fraction);
            feed = {acorns: (mix.grain + mix.recovered) * (1 - p.grain_ration_fraction) / p.grain_ration_fraction * suitability,
              forage: 0, grain: mix.grain * suitability, recovered: mix.recovered * suitability};
          } else if (kind === "grazing_sheep" || kind === dairy) {
            feed = {acorns: 0, forage: (kind === dairy ? dairyForageKg : forageKg) * suitability, grain: 0};
          } else {
            const wetHa = Number.isFinite(cell.soil_salinity) && cell.soil_salinity <= p.max_salinity ? rainfed.available.wet_ground : 0;
            const mix = supplement(wetHa * p.max_feed_kg_per_wet_ha, grainLimit, recoveredLimit, p.max_recovered_feed_fraction);
            feed = {acorns: 0, forage: 0, grain: mix.grain * suitability, recovered: mix.recovered * suitability};
          }
          const feedLabor = (feed.grain ? grainLabor * feed.grain / grainKg : 0)
            + (feed.forage ? kind === dairy ? dairyForageLabor * suitability : forageLabor * feed.forage / forageKg : 0)
            + (feed.recovered ? recoveredFeedLabor * feed.recovered / recoveredFeedAvailable : 0);
          const output = livestockOutput({record, product, operation, suitability}, feed, catalog, feedLabor, dairyForageHa * suitability);
          if (!output) continue;
          if (!best || output.edible > best.edible) best = output;
        }
        if (best) {
          result.outputs.push(best);
          result.grainUsed += best.feed.grain;
          result.recoveredFeedUsed += best.feed.recovered ?? 0;
        }
      }
      result.grainShare = grainKg > 0 ? clamp(result.grainUsed / grainKg) : 0;
      return result;
    };
  }

  function livestock(...args) { return prepareLivestock(...args)(); }

  function build(cell, areaHa, catalog, speciesRecords, options = {}) {
    const portfolio = catalog?.reference_portfolios?.[options.portfolioId ?? "portfolio.diversified-reference"];
    const technology = catalog?.technologies?.[options.technologyId ?? "technology.baseline"];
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
    const standaloneRotation = mode?.rule === "pulse_rotation";
    const highlandFields = options.pulseRotation && mode?.treatments.find(item => item.id === mode.pulseRotationTreatment);
    const treatments = standaloneRotation ? [] : mode?.treatments;
    if (standaloneRotation || highlandFields) {
      const rotationDefinition = modeDefinition("pulse_rotation");
      const field = standaloneRotation ? mode.treatments[0] : highlandFields;
      const area = standaloneRotation ? field.areaHa : field.areaHa * rotationDefinition.parameters.area_fraction;
      const treatment = {...field, id: "pulse_rotation", label: rotationDefinition.name, areaHa: area};
      const plans = rotationPlans(speciesRecords, portfolio, catalog, highlandFields ? productPlans : null);
      const rotation = planRotation(cell, treatment, plans, catalog, technology, options.unavailableCropIds);
      mode.rotation = harvestRotation(rotation, catalog, technology);
      available[field.source] -= rotation.plantedHa;
      if (highlandFields) highlandFields.areaHa -= rotation.plantedHa;
    }
    const productionArea = treatments ? total(treatments, "areaHa") : 0;
    const totalModeShare = standaloneRotation ? 0 : total(productPlans.filter(plan => plan.linked.length), "share");
    const wetGroundReservedForRoots = !mode && portfolio.system_land_capability.roots === "wet_ground"
      ? pools.wet_ground * portfolio.system_shares.roots : 0;
    const groups = productPlans.map(plan => {
      const {systemId, system, share, linked} = plan;
      const food = catalog.foods[system.output_food_id];
      const genericPool = portfolio.system_land_capability[systemId];
      const genericBudget = pools[genericPool] * share;
      const modeShare = mode && totalModeShare > 0 && linked.length ? share / totalModeShare : 0;
      const budget = mode ? productionArea * modeShare : genericBudget;
      const multiplier = technology.yield_multiplier_by_system[systemId];
      const reference = system.reference_yield_kg_per_ha_year;
      const genericYield = land ? cell[`${systemId}_food_potential_yield_kg_per_ha_year`] : 0;
      if (!Number.isFinite(genericYield)) throw Error(`This world export is missing the ${systemId} yield raster.`);

      const candidates = linked.flatMap(item => (treatments
        ?? (item.product.land_capability_ids ?? [genericPool]).map(source => ({source})))
        .map(treatment => cropCandidate(cell, item, plan, treatment, food, technology, options.unavailableCropIds)));

      let remaining = budget;
      const treatmentRemaining = new Map(treatments?.map(item => [item.id, item.areaHa * modeShare]) ?? []);
      for (const {members} of options.flexible ? [] : plantingOptions(candidates, mode)) {
        const [candidate] = members;
        const treatment = candidate.treatment;
        const reserve = candidate.landClass === "wet_ground" && systemId === "grain" ? wetGroundReservedForRoots : 0;
        const hectares = Math.min(available[candidate.landClass] - reserve, remaining, treatmentRemaining.get(treatment.id) ?? Infinity);
        if (hectares <= 0) continue;
        for (const crop of members) {
          crop.flow = harvest(hectares / members.length, crop.yieldPerHa, system, crop.nutrition, technology,
            treatment.extraLabor ?? 0, crop.harvestEffort.multiplier, crop.product.post_harvest, crop.product.feed_recovery);
        }
        remaining -= hectares;
        available[candidate.landClass] -= hectares;
        if (mode) treatmentRemaining.set(treatment.id, treatmentRemaining.get(treatment.id) - hectares);
      }
      const genericFactors = ["temperature", "growing_season", "moisture", "nutrient", "slope", "waterlogging", "salinity"]
        .map(key => [key.replaceAll("_", " "), cell[`${systemId}_food_potential_${key}_suitability`]])
        .filter(([, value]) => Number.isFinite(value));
      const catalogueMissing = !mode && !linked.length && Boolean(catalog.reference_human);
      const compatiblePools = Object.keys(system.land_capability_weights ?? {[genericPool]: 1})
        .filter(pool => (system.land_capability_weights?.[pool] ?? 1) > 0);
      const fallbackPools = !mode && (options.allowGenericFallbacks || options.allowUplandForageFallback && systemId === forage)
        ? (options.allowGenericFallbacks ? compatiblePools : [genericPool]).filter(pool => pools[pool] > 0
          && candidates.filter(candidate => candidate.landClass === pool).every(candidate => candidate.yieldPerHa === 0))
        : [];
      const fallbackHa = catalogueMissing && !options.flexible ? Math.min(remaining, available[genericPool])
        * (system.land_capability_weights?.[genericPool] ?? 1) : 0;
      if (!options.allowGenericFallbacks && catalogueMissing && !fallbackPools.includes(genericPool)
        && (fallbackHa > 0 || options.flexible)) fallbackPools.push(genericPool);
      for (const pool of genericYield > 0 ? fallbackPools : []) {
        const yieldPerHa = genericYield * multiplier;
        const use = systemId === forage ? "animal_feed" : "human_food";
        const name = food.name ?? system.name ?? systemId;
        const hectares = pool === genericPool ? fallbackHa : 0;
        candidates.push({
          id: "generic", name: systemId === forage && pool === "marginal_upland" && (options.allowGenericFallbacks || options.allowUplandForageFallback)
            ? "Generic upland forage" : `Generic ${name.toLowerCase()}`,
          product: {name, uses: [{kind: use}]},
          foodId: system.output_food_id, landClass: pool, nutrition: food,
          treatment: {source: pool}, score: genericYield / reference, yieldPerHa, factors: [],
          limits: [catalogueMissing ? "No named product is authored for this production system"
            : "No named option has a positive modeled yield on this land pool"],
          flow: hectares > 0 ? harvest(hectares, yieldPerHa, system, food, technology) : null,
        });
        remaining -= hectares;
        available[pool] -= hectares;
      }
      return {systemId, foodId: system.output_food_id, genericPool, share, modeShare, budget, remaining, reference, multiplier, candidates, genericFactors, catalogueMissing,
        generic: harvest(genericBudget, genericYield * multiplier, system, food, technology)};
    });

    const rotationGroups = mode?.rotation?.groups.filter(group => group.candidates.length) ?? [];
    const flows = [...groups, ...rotationGroups].flatMap(group => group.candidates.flatMap(candidate => candidate.flow ? [candidate.flow] : []));
    const usedHa = total(flows, "hectares");
    const plantedByPool = Object.fromEntries(landClasses.filter(key => pools[key] > available[key])
      .map(key => [key, pools[key] - available[key]]));
    if (mode) for (const treatment of mode.treatments) {
      const rotatedHa = highlandFields === treatment ? mode.rotation.plantedHa : 0;
      treatment.plantedHa = (plantedByPool[treatment.source] ?? 0) - rotatedHa;
    }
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
      groups: mode ? [...groups.filter(group => group.candidates.length), ...rotationGroups] : groups, mode, plantedByPool,
      baselineKcal: mode ? build(cell, areaHa, catalog, speciesRecords, {unavailableCropIds: options.unavailableCropIds}).kcal : null,
      genericFoodFlows: groups.filter(group => group.systemId !== forage).map(group => ({foodId: group.foodId, edible: group.generic.stored, labor: group.generic.labor})),
      kcal: total(flows, "kcal"), genericKcal: total(groups.map(group => group.generic), "kcal"), labor: total(flows, "labor"),
      mast: {...oakHabitat, product: mastProduct?.product, factors: oakFactors, woodedHa, retainedHa, mastReference, mastKg},
    };
  }

  function cropHarvest(candidate, group, hectares, catalog, technology = catalog.technologies["technology.baseline"]) {
    return harvest(hectares, candidate.yieldPerHa, catalog.production_systems[group.systemId],
      candidate.nutrition, technology, 0, candidate.harvestEffort?.multiplier ?? 1,
      candidate.product.post_harvest, candidate.product.feed_recovery);
  }

  function applyRainfedPlan(ledger, catalog, planting, technology) {
    const plantedByPool = Object.fromEntries(landClasses.map(pool => [pool, 0]));
    const flows = [];
    for (const group of ledger.groups) {
      let usedHa = 0;
      for (const candidate of group.candidates) {
        const hectares = planting.get(candidate) ?? 0;
        candidate.flow = hectares > 0 ? cropHarvest(candidate, group, hectares, catalog, technology) : null;
        if (!candidate.flow) continue;
        flows.push(candidate.flow);
        usedHa += hectares;
        plantedByPool[candidate.landClass] += hectares;
      }
      group.flexibleHa = usedHa;
    }
    const usedHa = total(flows, "hectares");
    const available = Object.fromEntries(landClasses.map(pool => [pool, Math.max(0, ledger.pools[pool] - plantedByPool[pool])]));
    const retainedHa = ledger.mast.woodedHa === null ? null : Math.max(0, ledger.mast.woodedHa - usedHa);
    const mastKg = retainedHa === null || ledger.mast.score === null || ledger.mast.mastReference === null
      ? null : retainedHa * ledger.mast.score * ledger.mast.mastReference;
    return {...ledger, flexible: true, plantedByPool, available, usedHa, unusedDryHa: Math.max(0, ledger.dryHa - usedHa),
      kcal: total(flows, "kcal"), labor: total(flows, "labor"), mast: {...ledger.mast, retainedHa, mastKg}};
  }

  root.ProductionLedger = {build, screenMode, configureModes, riceWaterSources, genericMeat, referenceLedger, livestock,
    prepareLivestock, livestockSystems, dietFoods, grainFeed, livestockCandidates, livestockOutput, cropHarvest, applyRainfedPlan};
  if (typeof module !== "undefined") module.exports = root.ProductionLedger;
})(typeof window !== "undefined" ? window : globalThis);
