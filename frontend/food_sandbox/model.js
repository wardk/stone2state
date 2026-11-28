"use strict";

(function (root) {
  const cacheKey = "stone2state.foodSandbox.settlement.v2";
  const fields = new Set(("surface_class_code shore_dry_land_fraction annual_temperature_c seasonal_temperature_amplitude_c " +
    "annual_precipitation_mm seasonal_precipitation_mm elevation_m slope_m_per_km soil_depth_m " +
    "vegetation_moisture_availability waterlogging_fraction mineral_nutrient_supply soil_salinity growing_season_fraction " +
    "seasonal_discharge_m3_s seasonal_temperature_c geomorphic_floodplain_fraction seasonally_inundated_fraction " +
    "inundation_duration_fraction clay_fraction estuary_id river_segment_id tree_cover_fraction").split(" "));

  function extract(world, id) {
    const settlements = world.settlement_snapshot?.settlements ?? [];
    const settlement = settlements.find(item => item.candidate_id === id);
    const geography = world.population_geography;
    const candidates = new Map((geography?.candidates ?? []).map(item => [item.id, item]));
    const candidate = candidates.get(id);
    if (!settlement || !candidate) throw Error("This settlement is unavailable in the current world export.");
    const index = (x, y) => y * world.grid_width + x;
    const residents = new Map();
    for (const item of settlements) {
      const centre = candidates.get(item.candidate_id);
      if (!centre) continue;
      const i = index(centre.x_index, centre.y_index);
      residents.set(i, (residents.get(i) ?? 0) + item.population_reference_people);
    }
    const name = world.overworld_names?.names?.[settlement.id];
    const location = [candidate.x_index, candidate.y_index];
    const home = index(...location);
    const columns = world.cell_columns;
    const inputs = Object.entries(columns).filter(([key]) => fields.has(key) || key.startsWith("land_capability_")
      || key.includes("_food_potential_") || key.endsWith("_fishing_entitlement_kg_per_year"));
    const sources = [];
    for (const item of world.settlement_snapshot.source_allocations ?? []) {
      const allocation = item.settlement_allocations.find(([centreId]) => centreId === id);
      if (!allocation || !(item.target_reference_people > 0)) continue;
      const [, x, y] = item.source_id.split(".").map(Number);
      const i = index(x, y);
      if (columns.surface_class_code[i] !== 2) continue;
      sources.push({
        x, y, local: i === home, share: allocation[1] / item.target_reference_people,
        dispersedShare: (item.dispersed_reference_people ?? 0) / item.target_reference_people,
        residents: (residents.get(i) ?? 0) + (columns.settlement_dispersed_reference_people?.[i] ?? 0),
        tile: Object.fromEntries(inputs.map(([key, column]) => [key, column[i]])),
        riceSources: root.ProductionLedger.riceWaterSources(world, i),
      });
    }
    if (!sources.length) throw Error("This settlement has no source allocations in the world export.");
    return {
      seed: world.seed, id, name: name?.endonym ?? name?.familiar ?? `Cell ${location.join(", ")}`, location,
      population: settlement.population_reference_people,
      areaHa: world.cell_width_km * world.cell_height_km * 100,
      cellWidthKm: world.cell_width_km, cellHeightKm: world.cell_height_km,
      catalog: world.carrying_capacity_catalog, sources,
    };
  }

  function referenceSite(world, profiles) {
    const reference = profiles.find(item => item.id === "upland_market_town") ?? profiles[0];
    const [x, y] = reference.counterparts[0].cell;
    const candidate = world.population_geography?.candidates.find(item => item.x_index === x && item.y_index === y);
    const settlements = world.settlement_snapshot?.settlements ?? [];
    return (settlements.find(item => item.candidate_id === candidate?.id) ?? settlements[0])?.candidate_id;
  }

  function profileFor(location, profiles) {
    return profiles.find(p => p.counterparts.some(({cell}) => cell.every((value, i) => value === location[i])))
      ?? profiles.find(p => p.id === "upland_market_town") ?? profiles[0];
  }

  function compare(profile, supply, population) {
    const personDays = population * 365;
    return profile.food_sources.map(row => {
      const portion = row.stored_edible_g_per_person_per_day;
      const trace = supply[row.source]?.[row.food];
      const available = trace?.delivered ?? 0;
      const required = portion.central * personDays / 1000;
      return {...row, portion, available, required, difference: available - required,
        availableDaily: available * 1000 / personDays, trace};
    });
  }

  root.FoodSandbox = {cacheKey, extract, referenceSite, profileFor, compare};
})(globalThis);
