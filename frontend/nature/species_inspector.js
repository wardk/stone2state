/* Coarse habitat screening. Scores are relative evidence, never occurrence or abundance. */
(function (root) {
  "use strict";
  const guilds = ["CANOPY", "GROUND", "CROP_WILD", "AQUATIC", "HERB_SMALL", "HERB_LARGE", "PREDATOR", "DECOMPOSER", "ANOMALY"];
  const terrestrial = new Set(guilds.filter(guild => guild !== "AQUATIC"));
  function response(value, min, opt, max) {
    if (value <= min || value >= max) return 0;
    return value <= opt ? 1 - ((opt - value) / (opt - min)) ** 2 : 1 - ((value - opt) / (max - opt)) ** 2;
  }
  function hierarchy(cell, biome) {
    if (biome === "open_water") return { biome, subtype: cell.surface_class_code === 1 ? "lake water" : "marine water", habitats: [] };
    const habitats = [];
    if (cell.geomorphic_floodplain_fraction >= .05) habitats.push("floodplain");
    if (cell.secondary_channel_area_km2 > 0 || cell.river_segment_id >= 0) habitats.push("river corridor");
    if (cell.estuary_id >= 0) habitats.push("estuary");
    if (cell.soil_salinity >= .35) habitats.push("saline ground");
    if (cell.waterlogging_fraction >= .55) habitats.push("waterlogged ground");
    if (cell.elevation_m >= 1800) habitats.push("highland");
    if (cell.slope_m_per_km >= 150) habitats.push("steep terrain");
    let subtype = biome.replaceAll("_", " ");
    if (biome === "wetland") subtype = cell.soil_salinity >= .35 ? "saline wetland" : cell.geomorphic_floodplain_fraction >= .05 ? "floodplain wetland" : "freshwater wetland";
    else if (biome.includes("forest") || biome.includes("woodland")) {
      if (cell.geomorphic_floodplain_fraction >= .10 && cell.waterlogging_fraction >= .35) subtype = "floodplain " + subtype;
      else if (cell.elevation_m >= 1800) subtype = "montane " + subtype;
    } else if (biome.includes("steppe") || biome.includes("grassland") || biome.includes("savanna")) {
      if (cell.soil_salinity >= .35) subtype = "saline " + subtype;
      else if (cell.elevation_m >= 1800) subtype = "upland " + subtype;
    }
    return { biome, subtype, habitats };
  }
  function screen(species, cell) {
    const water = cell.surface_class_code !== 2;
    const aquaticAccess = water || cell.secondary_channel_area_km2 > 0 || cell.geomorphic_floodplain_fraction >= .03 || cell.estuary_id >= 0;
    if (terrestrial.has(species.Guild_ID) && water || species.Guild_ID === "AQUATIC" && !aquaticAccess) return null;
    const temperature = response(cell.annual_temperature_c, species.T_avg_Min, species.T_avg_Opt, species.T_avg_Max);
    const rain = response(cell.annual_precipitation_mm, species.P_ann_Min, species.P_ann_Opt, species.P_ann_Max);
    // The model stores the half-range of seasonal temperature; the workbook uses a full range.
    const amplitude = 2 * cell.seasonal_temperature_amplitude_c;
    const seasons = cell.seasonal_precipitation_mm || [];
    const seasonality = seasons.length === 4 ? 1 - Math.min(...seasons) / Math.max(seasons.reduce((a, b) => a + b, 0) / 4, 1) : 0;
    if (!temperature || !rain || amplitude < species.T_amp_Min || amplitude >= species.T_amp_Max || seasonality > species.P_seas_Max) return null;
    const climate = Math.sqrt(temperature * rain);
    const cover = species.Guild_ID === "CANOPY" ? cell.tree_cover_fraction :
      species.Guild_ID === "GROUND" || species.Guild_ID === "HERB_LARGE" ? cell.grass_cover_fraction :
      species.Guild_ID === "AQUATIC" ? aquaticAccess ? 1 : 0 :
      species.Guild_ID === "CROP_WILD" ? Math.max(cell.grass_cover_fraction, cell.shrub_cover_fraction) :
      Math.max(cell.tree_cover_fraction, cell.grass_cover_fraction, cell.shrub_cover_fraction);
    const habitat = Math.max(.15, Math.min(1, .3 + cover + .2 * cell.potential_productivity_kg_m2_year));
    const flags = [];
    if (cell.elevation_m < species.Elev_Min || cell.elevation_m > species.Elev_Max) flags.push("mean elevation outside range; local pockets unresolved");
    const slope = Math.atan(cell.slope_m_per_km / 1000) * 180 / Math.PI;
    if (slope < species.Slope_Min || slope > species.Slope_Max) flags.push("coarse slope outside range");
    const moisture = cell.vegetation_moisture_availability;
    if (moisture < species.Drain_Min || moisture > species.Drain_Max) flags.push("moisture proxy outside range");
    if (cell.mineral_nutrient_supply < species.Soil_Fert_Min || cell.mineral_nutrient_supply > species.Soil_Fert_Max) flags.push("nutrient proxy outside range");
    if (species.Req_Geo_Tag !== "ANY") flags.push(`${species.Req_Geo_Tag.replaceAll("_", " ").toLowerCase()} niche unverified`);
    if (species.Req_Guild !== "NONE") flags.push("food or host dependency unverified");
    return { id: species.Species_ID, name: species.Name_Common, role: species.Archetype_Role,
      guild: species.Guild_ID, realm: species.Realm_ID, score: climate * habitat,
      flags, geoTag: species.Req_Geo_Tag, drainOpt: species.Drain_Opt,
      resourceTags: species.Resource_Tags, notes: species.Lore_Notes };
  }
  function inspect(catalog, cell, biome, biogeography, region) {
    const results = catalog.species.map(species => screen(species, cell)).filter(Boolean)
      .map(item => {
        const range=biogeography?.ranges.get(item.id);
        return {...item,rangeStatus:range?.regions.has(region)?"within_range":"outside_range",origin:range?.origin||null};
      }).sort((a, b) => (a.rangeStatus===b.rangeStatus?0:a.rangeStatus==="within_range"?-1:1)
        || b.score - a.score || a.id.localeCompare(b.id));
    const landscape = hierarchy(cell, biome);
    const indicators = results.filter(item => landscape.biome === "open_water" ? item.guild === "AQUATIC" :
      landscape.subtype.includes("saline") ? item.geoTag === "SALINE" :
      landscape.subtype.includes("floodplain") || landscape.subtype.includes("wetland") ? item.drainOpt >= .7 :
      landscape.subtype.includes("forest") || landscape.subtype.includes("woodland") ? item.guild === "CANOPY" :
      landscape.subtype.includes("grassland") || landscape.subtype.includes("steppe") || landscape.subtype.includes("savanna") ? item.guild === "GROUND" : false).slice(0,3);
    return { hierarchy: landscape, results, indicators, guilds };
  }
  root.SpeciesInspector = { inspect, screen, hierarchy, response, guilds };
  if (typeof module !== "undefined") module.exports = root.SpeciesInspector;
})(typeof window !== "undefined" ? window : globalThis);
