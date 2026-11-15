const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { inspect } = require("../frontend/species_inspector.js");

const catalog = JSON.parse(fs.readFileSync(path.join(__dirname,"../backend/data/species_catalog.json"),"utf8"));
assert.equal(catalog.species.length,464);
assert.equal(new Set(catalog.species.map(item=>item.Species_ID)).size,464);
const cell = {
  surface_class_code:2, annual_temperature_c:11, seasonal_temperature_amplitude_c:9,
  annual_precipitation_mm:750, seasonal_precipitation_mm:[180,200,190,180],
  elevation_m:300, slope_m_per_km:20, geomorphic_floodplain_fraction:.12,
  secondary_channel_area_km2:.1, river_segment_id:1, estuary_id:-1,
  soil_salinity:.02, waterlogging_fraction:.65, vegetation_moisture_availability:.6,
  mineral_nutrient_supply:.7, tree_cover_fraction:.65, shrub_cover_fraction:.1,
  grass_cover_fraction:.2, potential_productivity_kg_m2_year:1,
};
const unassigned = inspect(catalog,cell,"UNASSIGNED","wetland");
const heartland = inspect(catalog,cell,"REALM_MAIN_A","wetland");
assert.equal(unassigned.hierarchy.subtype,"floodplain wetland");
assert(unassigned.results.length > heartland.results.length);
assert(heartland.results.every(item=>item.realm==="ALL"||item.realm.split("|").includes("REALM_MAIN_A")));
assert(heartland.results.every(item=>item.score > 0));
const marine = inspect(catalog,{...cell,surface_class_code:0},"REALM_MAIN_A","open_water");
assert.equal(marine.hierarchy.subtype,"marine water");
assert(marine.results.every(item=>item.guild==="AQUATIC"));
console.log(`Species inspector: ${heartland.results.length} heartland candidates; ${marine.results.length} marine candidates`);
