const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const SpeciesInspector = require("../frontend/nature/species_inspector.js");
const Biogeography = require("../frontend/nature/biogeography.js");

const catalog = JSON.parse(fs.readFileSync(path.join(__dirname,"../backend/data/species_catalog.json"),"utf8"));
assert.equal(catalog.species.length,465);
assert.equal(new Set(catalog.species.map(item=>item.Species_ID)).size,catalog.species.length);
assert(catalog.species.every(item=>["LOCAL","REGIONAL","WIDE"].includes(item.Dispersal_Class)));

const cell = {
  surface_class_code:2, annual_temperature_c:11, seasonal_temperature_amplitude_c:9,
  annual_precipitation_mm:750, seasonal_precipitation_mm:[180,200,190,180],
  elevation_m:300, slope_m_per_km:20, geomorphic_floodplain_fraction:.12,
  secondary_channel_area_km2:.1, river_segment_id:1, estuary_id:-1,
  soil_salinity:.02, waterlogging_fraction:.65, vegetation_moisture_availability:.6,
  mineral_nutrient_supply:.7, tree_cover_fraction:.65, shrub_cover_fraction:.1,
  grass_cover_fraction:.2, potential_productivity_kg_m2_year:1,
};
const report = SpeciesInspector.inspect(catalog,cell,"wetland");
assert.equal(report.hierarchy.subtype,"floodplain wetland");
assert(report.results.length>0);
const marine = SpeciesInspector.inspect(catalog,{...cell,surface_class_code:0},"open_water");
assert.equal(marine.hierarchy.subtype,"marine water");
assert(marine.results.every(item=>item.guild==="AQUATIC"));

const species = {...catalog.species.find(item=>item.Species_ID==="FL_001"),
  T_avg_Min:0,T_avg_Opt:11,T_avg_Max:20,P_ann_Min:100,P_ann_Opt:750,P_ann_Max:1500,
  T_amp_Min:0,T_amp_Max:50,P_seas_Max:1,Dispersal_Class:"LOCAL"};
const surface=[2,2,0,2,0],regions=[0,1,-1,2,-1],landmass=[0,0,-1,1,-1];
const columns=Object.fromEntries(Object.keys(cell).map(key=>[key,Array(5).fill(cell[key])]));
columns.surface_class_code=surface;columns.region_feature_index=regions;
columns.landmass_feature_index=landmass;columns.lake_id=Array(5).fill(-1);
columns.sea_feature_index=Array(5).fill(-1);
const world={seed:42,grid_width:5,grid_height:1,cell_columns:columns};
const range=Biogeography.build(world,{species:[species]},SpeciesInspector.screen);
const repeat=Biogeography.build(world,{species:[species]},SpeciesInspector.screen);
assert.equal(range.ranges.get(species.Species_ID).origin,repeat.ranges.get(species.Species_ID).origin);
assert(range.ranges.get(species.Species_ID).regions.size<=2);
assert.equal(range.ranges.get(species.Species_ID).regions.has("region:2") &&
  range.ranges.get(species.Species_ID).regions.has("region:0"),false);
const wide=Biogeography.build(world,{species:[{...species,Dispersal_Class:"WIDE"}]},SpeciesInspector.screen);
assert.equal(wide.ranges.get(species.Species_ID).regions.size,3);
const home=range.ranges.get(species.Species_ID).origin;
const selected=SpeciesInspector.inspect({species:[species]},cell,"wetland",range,home);
assert.equal(selected.results[0].rangeStatus,"within_range");
console.log(`Species inspector: ${report.results.length} climate candidates; deterministic region ranges pass`);
