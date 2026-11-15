"use strict";

const canvas = document.getElementById("mapCanvas");
const ctx = canvas.getContext("2d");
const defaultSettlementMix = {"species.harefolk":64,"species.pigfolk":0,"species.goatfolk":16,"species.catfolk":20,"species.otterfolk":0};
const settlementMixColors = ["#c49a59","#9c6f63","#78966f","#657f9b","#88749a","#5f9990","#a77d4e","#7f8d91"];
const state = { world: null, view: "map", layer: "elevation", resourceId: "iron", seaLevel: 0, seam: 0, zoom: 1, panX: 0, panY: 0, dragging: false, dragX: 0, dragY: 0, startX: 0, startY: 0, measurementActive: false, measurementStart: null, measurementEnd: null, measurementPreview: null, selectedIndex: null, hoveredIndex: null, hoveredRiver: null, selectedRiverSegmentId: null, selectedRiverReachIndex: null, riverPreviousCellIndex: null, hoveredConnectionId: null, selectedConnectionId: null, connectionPreviousCellIndex: null, atlasSubsystem: "all", atlasNode: null, inspectorTab: "summary", capacitySpecies: "species.harefolk", capacityScenario: "scenario.mixed_fields", capacityTechnology: "technology.baseline", settlementScenario: "scenario.mixed_fields_browse_and_meat", settlementTechnology: "technology.baseline", settlementMix: {...defaultSettlementMix}, settlementMixLocks: new Set() };
let speciesCatalog = null;
state.selectedCentreId = null;
state.selectedExchangeIndex = null;
state.hoveredGeographicFeatureId = null;
state.selectedGeographicFeatureId = null;
const geographicLabelHits = [];
const geographicMaskCache = new Map();
const sailingSelection={active:false,origin:null,destination:null,routes:null,variant:"outward"};
let sailingRouter=null;
const rasters = {};
const statisticsCache = new Map();
const platePalette = ["#bb6b4b","#c29b52","#7f9a63","#4c8c82","#567b9b","#706f9d","#9b668b","#a25f58","#9a865d","#648b73","#497d8b","#74698c"];
const bedrockPalette = [[185,154,126],[69,78,75],[164,111,91],[61,74,70],[83,100,72],[157,126,91],[187,178,132],[112,105,104],[91,83,88]];
const parentMaterialPalette = [[22,59,75],[111,105,91],[130,105,77],[126,91,66],[174,140,84],[153,126,73],[94,121,119],[137,83,65]];
const surfaceMaterialLabels = {
  submerged_bedrock:"Seafloor bedrock",
  exposed_bedrock:"Exposed bedrock",
  residual_regolith:"Rock weathered in place",
  colluvium:"Material moved downslope",
  alluvium:"River-deposited sediment",
  floodplain:"Floodplain-influenced surface",
  lacustrine_sediment:"Lake-bed sediment",
  volcanic_deposit:"Volcanic material"
};
const soilPalette = [[20,56,72],[64,106,117],[112,100,80],[132,91,64],[158,126,68],[91,112,108],[130,79,58],[173,158,112],[95,77,61],[173,143,91],[115,88,61],[129,104,73],[76,128,112]];
const drainagePalette = [[20,56,72],[55,91,111],[65,112,121],[91,126,105],[135,132,82],[159,113,66]];
const biomePalette = [[18,57,78],[224,222,211],[171,181,150],[143,158,138],[170,145,104],[198,164,97],[214,178,91],[159,145,92],[144,155,75],[150,165,65],[75,109,79],[103,132,74],[57,113,72],[92,126,59],[38,104,67],[57,119,112]];
const productivityPalette = [[0,32,76],[0,55,96],[34,79,108],[74,101,109],[113,122,103],[154,143,92],[196,165,78],[234,190,63],[253,234,69]];
const foodCategoryLabels = {grain:"Grain",pulses:"Pulses",roots:"Roots",fruit:"Fruit",managed_leafy_browse_forage:"Managed leafy browse / forage"};
const suitabilityLabels = {temperature:"Temperature",growing_season:"Growing season",moisture:"Moisture",nutrient:"Nutrients",slope:"Slope",waterlogging:"Waterlogging",salinity:"Salinity"};
const boundaryColors = { convergent: "#ef6c59", divergent: "#4ac1da", transform: "#e4b04d", weak: "#b2b4ae" };
const $ = id => document.getElementById(id);
const geothermalResources = new Set(["abandoned_tower_aggregate","shed_lithothermes_plates","spent_cocoon_fibre"]);

const layerDefinitions = {
  elevation:{label:"Elevation",field:"elevation_m",unit:"m",category:"terrain",legend:"Modelled surface height · metres relative to model sea level"},
  base_elevation:{label:"Crust-related height",field:"base_elevation_m",unit:"m",category:"terrain",legend:"Crust-related starting height · metres"},
  tectonic_elevation:{label:"Plate-boundary height change",field:"tectonic_effect_m",unit:"m",category:"terrain",diverging:true,legend:"Plate-boundary contribution · metres"},
  regional_elevation:{label:"Broad elevation variation",field:"regional_variation_m",unit:"m",category:"terrain",diverging:true,legend:"Broad regional contribution · metres"},
  terrain_detail:{label:"Local terrain detail",field:"terrain_detail_m",unit:"m",category:"terrain",diverging:true,legend:"Multiscale local terrain contribution · metres"},
  land:{label:"Land / water",field:"surface_class_code",unit:"class",category:"terrain",legend:"Model ocean, lake, or land; sea-level slider previews a height threshold"},
  plates:{label:"Tectonic plates",field:"plate_id",category:"terrain",categorical:true,legend:"Plate identity"},
  crust:{label:"Crust type",field:"crust",category:"terrain",categorical:true,legend:"Continental / oceanic crust"},
  temperature:{label:"Annual temperature",field:"annual_temperature_c",unit:"°C",category:"climate",legend:"Modelled annual mean · °C"},
  continentality:{label:"Distance from ocean (continentality)",field:"continentality",unit:"index",category:"climate",legend:"Distance from ocean · 120 km bands · ocean cells dark blue"},
  precipitation:{label:"Annual precipitation",field:"annual_precipitation_mm",unit:"mm/yr",category:"climate",legend:"Modelled annual precipitation · mm/year"},
  hydrology:{label:"Rivers and flow",field:"discharge_m3_s",unit:"m³/s",category:"water",legend:"Channel color: mean flow · m³/s (log scale, 0–10,000); smaller-channel width: estimated metres, exaggerated for visibility · dots: river-mouth habitat"},
  secondary_rivers:{label:"Smaller river channel area",field:"secondary_channel_area_km2",unit:"km²",category:"water",legend:"Estimated channel water area · km²"},
  floodplains:{label:"Floodplain habitat",field:"geomorphic_floodplain_fraction",unit:"fraction",category:"water",legend:"Geomorphic floodplain · cell fraction"},
  estuaries:{label:"Estuary habitat",field:"estuary_area_km2",unit:"km²",category:"water",legend:"River-mouth symbols · allocated habitat km²; not mapped extent"},
  watersheds:{label:"Watersheds",field:"watershed_id",category:"water",categorical:true,legend:"Shared terminal outlet"},
  bedrock:{label:"Bedrock",field:"lithology_code",category:"terrain",categorical:true,legend:"Fixed landscape foundation · lithology class"},
  volcanism:{label:"Volcanic systems",field:"volcanic_potential",unit:"index",category:"terrain",legend:"Recent-capable magmatic setting · markers are candidate systems, not eruptions"},
  hydrothermal:{label:"Hydrothermal hotspots",field:"hydrothermal_potential",unit:"index",category:"terrain",legend:"Heat, recharge and fractured-rock suitability · markers are candidate complexes"},
  lithothermes_eligible:{label:"Lithothermes eligible sites",field:"ecology_lithothermes_eligible",unit:"index",category:"ecology",legend:"Hydrothermal and vegetation screen · chemistry is lore"},
  lithothermes_range:{label:"Lithothermes connected range",field:"ecology_lithothermes_range",unit:"fraction",category:"ecology",legend:"Seeded range along connected land · not occupied throughout"},
  lithothermes:{label:"Possible Lithothermes colonies",field:"ecology_lithothermes_presence",unit:"index",category:"ecology",legend:"Sparse selected colony sites · not surveyed nests"},
  glyptoryctes:{label:"Glyptoryctes foraging range",field:"ecology_glyptoryctes_presence",unit:"index",category:"ecology",legend:"Vegetated surroundings near selected colonies · not animal counts"},
  slope:{label:"Terrain slope",field:"slope_m_per_km",unit:"m/km",category:"terrain",diagnostic:true,legend:"Coarse terrain gradient · m/km"},
  erosion:{label:"Erosion potential",field:"erosion_potential",unit:"fraction",category:"soil",diagnostic:true,legend:"Relative surface erosion potential · no elevation change"},
  sediment:{label:"Sediment transport",field:"sediment_flux_index",unit:"index",category:"soil",diagnostic:true,legend:"Incoming sediment load · world-normalized log index"},
  deposition:{label:"Deposition",field:"deposition_index",unit:"index",category:"soil",diagnostic:true,legend:"Deposited sediment · world-normalized log index"},
  coarse_fragments:{label:"Coarse fragments",field:"coarse_fragment_fraction",unit:"fraction",category:"soil",diagnostic:true,soilOnly:true,legend:"Rock fragments · fraction of mineral soil"},
  soil_ph:{label:"Soil pH",field:"soil_ph",unit:"pH",category:"soil",diagnostic:true,soilOnly:true,legend:"Mineral-soil acidity · ocean has no soil"},
  permeability:{label:"Soil permeability",field:"soil_permeability_mm_h",unit:"mm/h",category:"soil",diagnostic:true,soilOnly:true,legend:"Mineral-soil permeability · mm/hour"},
  water_capacity:{label:"Soil water capacity",field:"available_water_capacity_mm",unit:"mm",category:"soil",diagnostic:true,soilOnly:true,legend:"Plant-available mineral-soil water storage · mm"},
  waterlogging:{label:"Persistent waterlogging",field:"waterlogging_fraction",unit:"fraction",category:"soil",diagnostic:true,soilOnly:true,legend:"Background soil saturation · separate from seasonal flooding"},
  salinity:{label:"Soil salinity",field:"soil_salinity",unit:"fraction",category:"soil",diagnostic:true,soilOnly:true,legend:"Relative salt-accumulation risk"},
  erosion_risk:{label:"Soil erosion risk",field:"soil_erosion_risk",unit:"fraction",category:"soil",diagnostic:true,soilOnly:true,legend:"Relative soil-loss vulnerability · not an annual loss rate"},
  seasonal_flood_exposure:{label:"Seasonal flood exposure",field:"seasonal_flood_exposure_fraction",unit:"fraction",category:"soil",diagnostic:true,legend:"Fraction of one cell-area-year exposed to flooding"},
  carbon_capacity:{label:"Carbon storage capacity",field:"carbon_storage_capacity_kg_m2",unit:"kg/m²",category:"soil",diagnostic:true,soilOnly:true,legend:"Physical carbon-storage capacity · not stored carbon"},
  parent_material:{label:"Surface material",field:"parent_material_code",category:"soil",categorical:true,legend:"Modelled material at the ground surface · soil-science term: parent material"},
  soil:{label:"Soil class",field:"soil_class_code",category:"soil",categorical:true,legend:"Ordered soil classification"},
  soil_depth:{label:"Soil depth",field:"soil_depth_m",unit:"m",category:"soil",soilOnly:true,legend:"Mineral soil depth · metres"},
  fertility:{label:"Mineral fertility",field:"mineral_nutrient_supply",unit:"fraction",category:"soil",soilOnly:true,legend:"Mineral nutrient supply · normalized"},
  drainage:{label:"Soil drainage",field:"soil_drainage_code",category:"soil",categorical:true,legend:"Drainage class"},
  biome:{label:"Potential biome",field:"biome_code",category:"ecology",categorical:true,legend:"Potential natural vegetation"},
  productivity:{label:"Potential productivity",field:"potential_productivity_kg_m2_year",unit:"kg/m²/yr",category:"ecology",legend:"Potential productivity · kg/m²/year"},
  population_support:{label:"Population support",field:"population_support_conservative_people",unit:"people",category:"people",legend:"Conservative supported population · people/cell"},
  freshwater_access:{label:"Freshwater access",field:"population_support_freshwater_access",unit:"fraction",category:"people",legend:"Dependable freshwater access · normalized"},
  wagon_cost:{label:"Wagon travel difficulty",field:"movement_wagon_unimproved_hours_per_km",unit:"h/km",category:"people",legend:"Unimproved wagon travel · terrain time cost"},
  local_catchments:{label:"Local catchments",field:"local_catchment_centre_index",category:"people",categorical:true,legend:"Winning local candidate centre"},
  bulk_catchments:{label:"Bulk catchments",field:"bulk_catchment_centre_index",category:"people",categorical:true,legend:"Winning bulk candidate centre"},
  unassigned_support:{label:"Unassigned support",field:"unassigned_support_fraction",unit:"fraction",category:"people",legend:"Support outside candidate catchments"}
};

function activeLayerDefinition() {
  if(state.layer.startsWith("food_")) {
    const category=state.layer.slice(5);
    return {label:`${foodCategoryLabels[category]} potential`,field:`${foodPotentialPrefix(category)}_yield_kg_per_ha_year`,unit:"kg/ha/yr",category:"ecology",legend:"Potential gross yield · kg/ha/year"};
  }
  if(state.layer==="resource") {
    const definition=state.world?.resource_potential?.definitions?.[state.resourceId];
    return {label:definition?.name||humanize(state.resourceId),field:`resource_potential_${state.resourceId}`,unit:"fraction",category:"soil",legend:"Normalized natural opportunity"};
  }
  return layerDefinitions[state.layer]||{label:humanize(state.layer),field:null,legend:"Active layer"};
}

function elevationColor(e, sea) {
  if (e < sea) {
    const d = Math.max(0, Math.min(1, (sea - e) / 6000));
    return [Math.round(20 - d * 13), Math.round(93 - d * 55), Math.round(112 - d * 50)];
  }
  const h = e - sea;
  if (h < 250) return [74 + h * .1, 117 + h * .08, 72 - h * .06];
  if (h < 1400) { const t = (h - 250) / 1150; return [Math.round(99 + 70*t), Math.round(137 - 22*t), Math.round(69 + 9*t)]; }
  if (h < 3500) { const t = (h - 1400) / 2100; return [Math.round(169 - 25*t), Math.round(115 - 30*t), Math.round(78 - 10*t)]; }
  const t = Math.min(1, (h - 3500) / 2500); return [Math.round(150 + 90*t), Math.round(145 + 92*t), Math.round(137 + 98*t)];
}
function modelOcean(index) { return state.world.cell_columns.surface_class_code[index]===0; }
function modelOceanCell(cell) { return cell.surface_class_code===0; }
function modelLand(index) { return state.world.cell_columns.surface_class_code[index]===2; }
function modelLandCell(cell) { return cell.surface_class_code===2; }
function displayOcean(index) {
  return state.seaLevel===state.world.sea_level_m
    ?modelOcean(index):state.world.cell_columns.elevation_m[index]<state.seaLevel;
}

function mixColor(a, b, t) { t=Math.max(0,Math.min(1,t)); return a.map((v,i)=>Math.round(v+(b[i]-v)*t)); }
function paletteColor(palette,t) {
  t=Math.max(0,Math.min(1,t));
  const position=t*(palette.length-1),lower=Math.floor(position),upper=Math.min(palette.length-1,lower+1);
  return mixColor(palette[lower],palette[upper],position-lower);
}
function elevationContributionColor(value,maxAbs) {
  const neutral=[80,78,68],strength=Math.min(1,Math.abs(value)/Math.max(maxAbs,1));
  return value<0?mixColor(neutral,[31,116,151],strength):mixColor(neutral,[220,166,77],strength);
}
function temperatureColor(value) {
  if(value < 0) return mixColor([37,67,112],[192,226,225],(value+35)/35);
  if(value < 18) return mixColor([192,226,225],[119,167,93],value/18);
  return mixColor([119,167,93],[190,70,48],(value-18)/17);
}
function precipitationColor(value) {
  if(value < 300) return mixColor([103,74,49],[190,161,94],value/300);
  if(value < 1200) return mixColor([190,161,94],[59,126,91],(value-300)/900);
  return mixColor([59,126,91],[42,109,151],(value-1200)/2200);
}
function marinePrecipitationColor(value) {
  if(value < 600) return mixColor([17,50,76],[31,104,125],value/600);
  return mixColor([31,104,125],[92,190,178],(value-600)/2200);
}
function hydrologyColor(index) {
  const cells=state.world.cell_columns;
  if(modelOcean(index)) return [18,57,78];
  return [66,69,55];
}
function aquaticHabitatColor(index, field, maxValue, wet=[53,174,189]) {
  const cells=state.world.cell_columns;
  if(modelOcean(index)) return [18,57,78];
  const value=Math.max(0,cells[field][index]||0), strength=Math.min(1,Math.log1p(value)/Math.log1p(maxValue));
  return mixColor([66,69,55],wet,strength);
}
function watershedColor(id) {
  if(id < 0) return [18,57,78];
  const hue=(id*137.508)%360, s=.38, l=.42;
  const c=(1-Math.abs(2*l-1))*s, hp=hue/60, x=c*(1-Math.abs(hp%2-1));
  let rgb=hp<1?[c,x,0]:hp<2?[x,c,0]:hp<3?[0,c,x]:hp<4?[0,x,c]:hp<5?[x,0,c]:[c,0,x];
  const m=l-c/2; return rgb.map(v=>Math.round((v+m)*255));
}
function soilDepthColor(index) {
  const cells=state.world.cell_columns;
  if(modelOcean(index)) return [18,57,78];
  return mixColor([94,78,64],[191,158,91],cells.soil_depth_m[index]/3.5);
}
function fertilityColor(index) {
  const cells=state.world.cell_columns;
  if(modelOcean(index)) return [18,57,78];
  return mixColor([104,71,54],[111,153,77],cells.mineral_nutrient_supply[index]);
}
function productivityColorForValue(value,stats) {
  const range=Math.max(1e-9,stats.max-stats.min);
  return paletteColor(productivityPalette,(value-stats.min)/range);
}
function productivityColor(index,stats) {
  const cells=state.world.cell_columns;
  if(cells.biome_code[index]===0) return [18,57,78];
  return productivityColorForValue(cells.potential_productivity_kg_m2_year[index],stats);
}
function foodSystem(category) { return state.world.config.agriculture.production_systems.find(system=>system.id===category); }
function foodPotentialPrefix(category) { return `${category}_food_potential`; }
function foodPotentialColor(index, category) {
  const cells=state.world.cell_columns;
  if(modelOcean(index)) return [18,57,78];
  const reference=foodSystem(category).reference_yield_kg_per_ha_year;
  const yieldValue=cells[`${foodPotentialPrefix(category)}_yield_kg_per_ha_year`][index];
  return mixColor([73,59,49],[216,188,99],yieldValue/reference);
}
function populationSupportColor(index) {
  const c=state.world.cell_columns,v=c.population_support_conservative_people[index];
  if(modelOcean(index))return [18,57,78];
  return mixColor([65,58,48],[230,177,70],Math.min(1,Math.log1p(v)/Math.log(50001)));
}
function scalarOpportunityColor(index,field,good=[62,170,116]) {
  const c=state.world.cell_columns;if(modelOcean(index))return [18,57,78];
  return mixColor([70,58,52],good,Math.max(0,Math.min(1,c[field][index])));
}
function catchmentColor(index,field) {
  const c=state.world.cell_columns,id=c[field][index];
  if(modelOcean(index))return [18,57,78];
  if(id<0)return [63,60,53];return watershedColor(id+901);
}
function resourcePotentialColor(index) {
  const value=state.world.cell_columns[`resource_potential_${state.resourceId}`][index]||0;
  return value<=0?[18,43,49]:value<.5?mixColor([39,48,45],[139,111,55],value*2):mixColor([139,111,55],[241,198,89],(value-.5)*2);
}

const wagonCostStops = [
  [.3125,[47,126,91]],
  [.36,[86,151,91]],
  [.45,[151,166,80]],
  [.60,[207,167,70]],
  [.85,[205,113,59]],
  [1.20,[174,67,58]],
  [2.00,[105,48,63]]
];

function colorFromStops(value,stops) {
  if(value<=stops[0][0])return stops[0][1];
  for(let i=1;i<stops.length;i++)if(value<=stops[i][0]){
    const [lowValue,lowColor]=stops[i-1],[highValue,highColor]=stops[i];
    return mixColor(lowColor,highColor,(value-lowValue)/(highValue-lowValue));
  }
  return stops[stops.length-1][1];
}

function wagonCostColor(value) { return value<0?[18,57,78]:colorFromStops(value,wagonCostStops); }

function wagonTravelBand(value) {
  if(value<0)return "Ocean";
  if(value<=.34)return "Fast going";
  if(value<=.45)return "Fair going";
  if(value<=.65)return "Slow going";
  if(value<=1)return "Difficult";
  if(value<=1.5)return "Severe";
  return "Near-impassable";
}

function formatDuration(hours) {
  if(!Number.isFinite(hours))return "—";
  if(hours<1)return `${Math.round(hours*60)} min`;
  const whole=Math.floor(hours),minutes=Math.round((hours-whole)*60);
  return minutes===60?`${whole+1} hr`:minutes?`${whole} hr ${minutes} min`:`${whole} hr`;
}

function wagonTravelSummary(value) {
  if(value<0)return "Ocean · no wagon travel";
  const speed=1/value,cellHours=value*state.world.cell_width_km;
  return `${wagonTravelBand(value)} · ${speed.toFixed(speed<1?2:1)} km/h · ${formatDuration(cellHours)} per ${state.world.cell_width_km} km cell`;
}

function makeRaster(layer) {
  const w = state.world.grid_width, h = state.world.grid_height;
  const cells = state.world.cell_columns;
  const off = document.createElement("canvas"); off.width = w; off.height = h;
  const octx = off.getContext("2d"), image = octx.createImageData(w, h), definition=layerDefinitions[layer], stats=definition?.diverging||layer==="productivity"?statisticsForField(definition.field):null, maxAbs=stats?Math.max(Math.abs(stats.min),Math.abs(stats.max)):1;
  for (let index=0; index<w*h; index++) {
    let rgb;
    if (layer === "elevation") rgb = elevationColor(cells.elevation_m[index], state.seaLevel);
    else if (layer === "base_elevation") rgb = elevationColor(cells.base_elevation_m[index], 0);
    else if (definition?.diverging) rgb = elevationContributionColor(cells[definition.field][index],maxAbs);
    else if (layer === "land") rgb = displayOcean(index) ? [29,82,104] :
      state.seaLevel===state.world.sea_level_m&&cells.surface_class_code[index]===1?[55,145,173]:[124,139,94];
    else if (layer === "crust") rgb = cells.crust[index] === "continental" ? [181,139,76] : [44,105,123];
    else if (layer === "continentality") rgb = continentalityColor(cells.continentality[index],modelOcean(index));
    else if (layer === "temperature") rgb = temperatureColor(cells.annual_temperature_c[index]);
    else if (layer === "precipitation") rgb = modelOcean(index) ? marinePrecipitationColor(cells.annual_precipitation_mm[index]) : precipitationColor(cells.annual_precipitation_mm[index]);
    else if (layer === "hydrology") rgb = hydrologyColor(index);
    else if (layer === "secondary_rivers") rgb = aquaticHabitatColor(index,"secondary_channel_area_km2",2,[55,169,194]);
    else if (layer === "floodplains") rgb = aquaticHabitatColor(index,"geomorphic_floodplain_fraction",.35,[72,169,125]);
    else if (layer === "estuaries") rgb = modelOcean(index) ? [18,57,78] : [66,69,55];
    else if (layer === "watersheds") rgb = watershedColor(cells.watershed_id[index]);
    else if (layer === "bedrock") rgb = bedrockPalette[cells.lithology_code[index]];
    else if (layer === "volcanism") rgb = scalarOpportunityColor(index,"volcanic_potential",[235,103,58]);
    else if (layer === "hydrothermal") rgb = scalarOpportunityColor(index,"hydrothermal_potential",[67,207,205]);
    else if (["lithothermes_eligible","lithothermes_range","lithothermes","glyptoryctes"].includes(layer)) rgb = scalarOpportunityColor(index,layerDefinitions[layer].field,[192,223,112]);
    else if (layer === "parent_material") rgb = parentMaterialPalette[cells.parent_material_code[index]];
    else if (layer === "soil") rgb = soilPalette[cells.soil_class_code[index]];
    else if (layer === "soil_depth") rgb = soilDepthColor(index);
    else if (layer === "fertility") rgb = fertilityColor(index);
    else if (layer === "drainage") rgb = drainagePalette[cells.soil_drainage_code[index]];
    else if (layer === "biome") rgb = biomePalette[cells.biome_code[index]];
    else if (layer === "productivity") rgb = productivityColor(index,stats);
    else if (layer === "population_support") rgb = populationSupportColor(index);
    else if (layer === "freshwater_access") rgb = scalarOpportunityColor(index,"population_support_freshwater_access",[54,173,196]);
    else if (layer === "wagon_cost") rgb=wagonCostColor(cells.movement_wagon_unimproved_hours_per_km[index]);
    else if (layer === "local_catchments") rgb = catchmentColor(index,"local_catchment_centre_index");
    else if (layer === "bulk_catchments") rgb = catchmentColor(index,"bulk_catchment_centre_index");
    else if (layer === "unassigned_support") rgb = scalarOpportunityColor(index,"unassigned_support_fraction",[205,83,57]);
    else if (layer === "resource") rgb = resourcePotentialColor(index);
    else if (layer.startsWith("food_")) rgb = foodPotentialColor(index,layer.slice(5));
    else if (layer === "plates") { const hex = platePalette[cells.plate_id[index] % platePalette.length]; rgb = [parseInt(hex.slice(1,3),16),parseInt(hex.slice(3,5),16),parseInt(hex.slice(5,7),16)]; }
    else if (layerDefinitions[layer]?.diagnostic) rgb = diagnosticColor(index,layerDefinitions[layer]);
    else throw new Error(`Unknown map layer: ${layer}`);
    const i = index * 4; image.data[i]=rgb[0]; image.data[i+1]=rgb[1]; image.data[i+2]=rgb[2]; image.data[i+3]=255;
  }
  octx.putImageData(image, 0, 0); return off;
}

function diagnosticColor(index,definition) {
  const cells=state.world.cell_columns;
  if(modelOcean(index))return [18,57,78];
  const stats=statisticsForField(definition.field),value=cells[definition.field][index];
  const fraction=stats&&stats.max>stats.min?(value-stats.min)/(stats.max-stats.min):0;
  return mixColor([74,57,48],[213,189,117],Math.max(0,Math.min(1,fraction)));
}

function makeLandOceanTintRaster() {
  const w=state.world.grid_width,h=state.world.grid_height,cells=state.world.cell_columns;
  const off=document.createElement("canvas");off.width=w;off.height=h;
  const octx=off.getContext("2d"),image=octx.createImageData(w,h);
  for(let index=0;index<w*h;index++){
    const land=!displayOcean(index),i=index*4;
    const rgba=land?[226,190,112,24]:[21,91,116,48];
    image.data[i]=rgba[0];image.data[i+1]=rgba[1];image.data[i+2]=rgba[2];image.data[i+3]=rgba[3];
  }
  octx.putImageData(image,0,0);return off;
}

function rebuildRasters() { Object.keys(rasters).forEach(k => delete rasters[k]); rasters[state.layer] = makeRaster(state.layer); }
function resize() { const dpr = devicePixelRatio || 1, r = canvas.getBoundingClientRect(); canvas.width = Math.round(r.width*dpr); canvas.height = Math.round(r.height*dpr); draw(); }

function transform() {
  const worldAspect = state.world.width_km / state.world.height_km, viewAspect = canvas.width / canvas.height;
  const baseW = viewAspect > worldAspect ? canvas.height * worldAspect : canvas.width;
  const baseH = baseW / worldAspect;
  const drawW = baseW * state.zoom, drawH = baseH * state.zoom;
  return { drawW, drawH, left: (canvas.width-drawW)/2 + state.panX, top: (canvas.height-drawH)/2 + state.panY };
}

function draw() {
  if (!state.world) return;
  ctx.fillStyle="#080c0b"; ctx.fillRect(0,0,canvas.width,canvas.height);
  const t = transform(), raster = rasters[state.layer] || (rasters[state.layer]=makeRaster(state.layer));
  const seamCells = Math.round(state.seam * state.world.grid_width);
  const shifted = document.createElement("canvas"); shifted.width=raster.width; shifted.height=raster.height;
  const s=shifted.getContext("2d"); const cut=raster.width-seamCells;
  s.drawImage(raster,seamCells,0,cut,raster.height,0,0,cut,raster.height); if(seamCells)s.drawImage(raster,0,0,seamCells,raster.height,cut,0,seamCells,raster.height);
  const cellPixels=t.drawW/state.world.grid_width;
  ctx.imageSmoothingEnabled=cellPixels<5;
  const normalizedPan = ((t.left % t.drawW) + t.drawW) % t.drawW;
  const firstLeft = normalizedPan - t.drawW;
  for(let copy=-1; copy<=2; copy++) ctx.drawImage(shifted, firstLeft+copy*t.drawW, t.top, t.drawW, t.drawH);
  if($("showCoastline").checked){
    const tint=rasters.landOceanTint||(rasters.landOceanTint=makeLandOceanTintRaster());
    const shiftedTint=document.createElement("canvas");shiftedTint.width=tint.width;shiftedTint.height=tint.height;
    const tintContext=shiftedTint.getContext("2d");
    tintContext.drawImage(tint,seamCells,0,cut,tint.height,0,0,cut,tint.height);
    if(seamCells)tintContext.drawImage(tint,0,0,seamCells,tint.height,cut,0,seamCells,tint.height);
    for(let copy=-1;copy<=2;copy++)ctx.drawImage(shiftedTint,firstLeft+copy*t.drawW,t.top,t.drawW,t.drawH);
    drawCoastline(t,firstLeft);
  }
  if($("showLakes").checked) drawLakes(t, firstLeft);
  if(state.layer==="hydrology") drawSmallerChannels(t, firstLeft);
  if($("showRivers").checked) drawRivers(t, firstLeft);
  if(state.layer==="hydrology") drawEstuaries(t, firstLeft);
  if($("showBoundaries").checked) drawBoundaries(t, firstLeft);
  if($("showWinds").checked) drawWinds(t, firstLeft);
  if($("showPotentialConnections").checked) drawPotentialConnections(t, firstLeft);
  if($("showDevelopedLinks").checked||state.selectedExchangeIndex!==null) drawDevelopedLinks(t, firstLeft);
  if($("showCandidateCentres").checked) drawCandidateCentres(t, firstLeft);
  if($("showOccupiedSettlements").checked) drawOccupiedSettlements(t, firstLeft);
  if($("showGrid").checked || cellPixels>=7) drawGrid(t, firstLeft);
  if(state.layer==="volcanism"||state.layer==="hydrothermal") drawGeologicalSites(t,firstLeft);
  if(["lithothermes_eligible","lithothermes_range","lithothermes","glyptoryctes"].includes(state.layer)||state.layer==="resource"&&geothermalResources.has(state.resourceId)) drawLithothermesSites(t,firstLeft);
  drawGeographicFeatureHighlight(t, firstLeft);
  if($("showPlaceNames").checked) drawPlaceNames(t, firstLeft);
  else geographicLabelHits.length=0;
  drawSailingRoute(t,firstLeft);
  if(state.selectedIndex!==null && state.selectedRiverSegmentId===null && state.selectedConnectionId===null) drawSelectedCell(t,firstLeft);
  drawMeasurement(t,firstLeft);
  $("zoomLabel").textContent = `${Math.round(state.zoom*100)}%`;
  if($("resolutionLabel")) $("resolutionLabel").textContent=`${state.world.cell_width_km.toLocaleString()} × ${state.world.cell_height_km.toLocaleString()} km cells · ${cellPixels.toFixed(1)} px wide`;
}

function wrappedMapPoint(xKm,yKm,t,firstLeft,copy) {
  const f=((xKm/state.world.width_km-state.seam)%1+1)%1;
  return [firstLeft+copy*t.drawW+f*t.drawW,t.top+yKm/state.world.height_km*t.drawH];
}

function drawGeologicalSites(t,firstLeft) {
  const sites=state.layer==="volcanism"?state.world.volcanism?.volcanic_systems:state.world.volcanism?.hydrothermal_complexes;
  if(!sites)return;
  ctx.save();ctx.lineWidth=Math.max(1,devicePixelRatio||1);
  for(const site of sites)for(let copy=-1;copy<=2;copy++){
    const [x,y]=wrappedMapPoint(site.x_km,site.y_km,t,firstLeft,copy);
    if(x<0||x>canvas.width||y<0||y>canvas.height)continue;
    ctx.beginPath();ctx.arc(x,y,Math.max(3,3*(devicePixelRatio||1)),0,Math.PI*2);
    ctx.fillStyle=state.layer==="volcanism"?"#ffb078":"#91f4e8";ctx.fill();
    ctx.strokeStyle="#172b2e";ctx.stroke();
  }
  ctx.restore();
}

function drawLithothermesSites(t,firstLeft) {
  const candidates=state.world.ecological_features?.geothermal_candidates||[];
  ctx.save();ctx.lineWidth=Math.max(1,devicePixelRatio||1);
  for(const candidate of candidates){
    if(candidate.status==="ineligible")continue;
    if(state.layer==="resource"&&candidate.status!=="selected")continue;
    for(let copy=-1;copy<=2;copy++){
      const [x,y]=wrappedMapPoint((candidate.x_index+.5)*state.world.cell_width_km,(candidate.y_index+.5)*state.world.cell_height_km,t,firstLeft,copy);
      if(x<0||x>canvas.width||y<0||y>canvas.height)continue;
      ctx.beginPath();ctx.arc(x,y,Math.max(3,3*(devicePixelRatio||1)),0,Math.PI*2);
      ctx.fillStyle=candidate.status==="selected"?"#e8ee82":candidate.status==="unselected"?"#90d2a4":"#788b89";ctx.fill();
      ctx.strokeStyle="#172b2e";ctx.stroke();
    }
  }
  ctx.restore();
}

function geographicName(id) { return state.world?.overworld_names?.names?.[id]||null; }
function geographicFeature(id) { return state.world?.geographic_features?.features.find(feature=>feature.id===id)||null; }
function geographicFeatureColor(kind) {
  return ({river:[93,218,237],lake:[90,209,236],sea:[73,183,217],ocean:[74,151,203],
    mountain_range:[244,169,113],island:[242,207,132],continent:[246,219,161],region:[188,165,233]})[kind]||[225,220,190];
}
function geographicFeatureMask(id) {
  if(geographicMaskCache.has(id))return geographicMaskCache.get(id);
  const catalogue=state.world.geographic_features,columns=state.world.cell_columns,w=state.world.grid_width,h=state.world.grid_height;
  const feature=geographicFeature(id),kind=feature?.kind||geographicName(id)?.kind;
  let field=null,target=-1;
  if(kind==="lake"){field=columns.lake_id;target=Number(id.split(":")[1]);}
  else if(kind==="sea"){field=columns.sea_feature_index;target=catalogue.sea_ids.indexOf(id);}
  else if(kind==="ocean"){field=columns.ocean_feature_index;target=catalogue.ocean_ids.indexOf(id);}
  else if(kind==="mountain_range"){field=columns.mountain_feature_index;target=catalogue.mountain_ids.indexOf(id);}
  else if(kind==="island"||kind==="continent"){field=columns.landmass_feature_index;target=catalogue.landmass_ids.indexOf(id);}
  else if(kind==="region"){field=columns.region_feature_index;target=catalogue.region_ids.indexOf(id);}
  if(!field||target<0)return null;
  const mask=document.createElement("canvas");mask.width=w;mask.height=h;
  const context=mask.getContext("2d"),data=context.createImageData(w,h),rgb=geographicFeatureColor(kind);
  const marine=kind==="sea"||kind==="ocean";
  let distance=null,feather=0;
  if(marine){
    // Fade at conventional boundaries between named waters. Land shores are
    // already visible on the map and need no artificial outline.
    distance=new Int16Array(w*h);distance.fill(-1);
    const queue=new Int32Array(w*h);let head=0,tail=0;
    for(let index=0;index<w*h;index++){
      if(field[index]!==target)continue;
      const x=index%w,y=Math.floor(index/w);
      const openEdge=[[-1,0],[1,0],[0,-1],[0,1]].some(([dx,dy])=>{
        const ny=y+dy;if(ny<0||ny>=h)return false;
        const other=ny*w+(x+dx+w)%w;
        return columns.surface_class_code[other]===2&&field[other]!==target;
      });
      if(openEdge){distance[index]=0;queue[tail++]=index;}
    }
    let deepest=0;
    while(head<tail){
      const index=queue[head++],x=index%w,y=Math.floor(index/w),next=distance[index]+1;
      deepest=Math.max(deepest,next);
      for(const [dx,dy] of [[-1,0],[1,0],[0,-1],[0,1]]){
        const ny=y+dy;if(ny<0||ny>=h)continue;
        const other=ny*w+(x+dx+w)%w;
        if(field[other]!==target||distance[other]>=0)continue;
        distance[other]=next;queue[tail++]=other;
      }
    }
    feather=Math.min(kind==="ocean"?14:6,Math.max(2,Math.ceil(deepest*.6)));
  }
  for(let index=0;index<w*h;index++){
    const x=index%w,y=Math.floor(index/w);
    const match=field[index]===target;
    if(!match)continue;
    const offset=index*4;data.data[offset]=rgb[0];data.data[offset+1]=rgb[1];data.data[offset+2]=rgb[2];
    if(marine){
      const progress=distance[index]<0?1:Math.min(1,distance[index]/feather);
      const fade=progress*progress*(3-2*progress);
      data.data[offset+3]=Math.round((kind==="sea"?12:8)+(kind==="sea"?76:60)*fade);
    }else{
      const edge=[[-1,0],[1,0],[0,-1],[0,1]].some(([dx,dy])=>{const ny=y+dy;if(ny<0||ny>=h)return true;return field[ny*w+(x+dx+w)%w]!==target;});
      data.data[offset+3]=edge?225:125;
    }
  }
  context.putImageData(data,0,0);geographicMaskCache.set(id,mask);return mask;
}
function drawGeographicFeatureHighlight(t,firstLeft) {
  const id=state.hoveredGeographicFeatureId||state.selectedGeographicFeatureId;
  if(!id)return;
  const feature=geographicFeature(id),kind=feature?.kind||geographicName(id)?.kind;
  const marine=kind==="sea"||kind==="ocean";
  ctx.save();
  if(!marine){ctx.fillStyle="rgba(5,12,14,.36)";const veilTop=Math.max(0,t.top),veilHeight=Math.max(0,Math.min(canvas.height,t.top+t.drawH)-veilTop);ctx.fillRect(0,veilTop,canvas.width,veilHeight);}
  if(kind==="river"){
    const segments=new Set(feature?.source_ids||[]);ctx.lineCap="round";ctx.lineJoin="round";
    for(const segment of state.world.river_segments){if(!segments.has(segment.id))continue;
      ctx.strokeStyle="#082a34";ctx.lineWidth=8*(devicePixelRatio||1);drawRiverSegmentPath(segment,t,firstLeft);
      ctx.strokeStyle="#83efff";ctx.lineWidth=4*(devicePixelRatio||1);drawRiverSegmentPath(segment,t,firstLeft);
    }
  }else{
    const mask=geographicFeatureMask(id);
    if(mask){const seamCells=Math.round(state.seam*state.world.grid_width),shifted=document.createElement("canvas");shifted.width=mask.width;shifted.height=mask.height;
      const context=shifted.getContext("2d"),cut=mask.width-seamCells;
      context.drawImage(mask,seamCells,0,cut,mask.height,0,0,cut,mask.height);
      if(seamCells)context.drawImage(mask,0,0,seamCells,mask.height,cut,0,seamCells,mask.height);
      ctx.imageSmoothingEnabled=marine;
      for(let copy=-1;copy<=2;copy++)ctx.drawImage(shifted,firstLeft+copy*t.drawW,t.top,t.drawW,t.drawH);
    }
  }
  ctx.restore();
}
function featureIdAtCell(c) {
  const catalogue=state.world?.geographic_features;if(!catalogue)return [];
  const result=[];
  if(c.lake_id>=0)result.push(`lake:${c.lake_id}`);
  if(c.river_segment_id>=0){const id=catalogue.river_by_segment[String(c.river_segment_id)];if(id)result.push(id);}
  const index=c.y_index*state.world.grid_width+c.x_index,columns=state.world.cell_columns;
  const land=columns.landmass_feature_index?.[index],ocean=columns.ocean_feature_index?.[index],sea=columns.sea_feature_index?.[index],mountain=columns.mountain_feature_index?.[index];
  if(mountain>=0&&catalogue.mountain_ids[mountain])result.push(catalogue.mountain_ids[mountain]);
  if(land>=0)result.push(catalogue.landmass_ids[land]);
  if(sea>=0&&catalogue.sea_ids[sea]){
    const seaId=catalogue.sea_ids[sea];result.push(seaId);
    const parent=geographicFeature(seaId)?.parent_id;if(parent)result.push(parent);
  }
  if(ocean>=0&&catalogue.ocean_ids[ocean])result.push(catalogue.ocean_ids[ocean]);
  const region=columns.region_feature_index?.[index];
  if(region>=0&&catalogue.region_ids[region])result.push(catalogue.region_ids[region]);
  return result;
}
function renderFeatureNames(c,selectedRiverId=null) {
  const panel=$("featureNames");if(!panel)return;
  const ids=selectedRiverId?[state.world.geographic_features?.river_by_segment[String(selectedRiverId)]]:featureIdAtCell(c);
  const rows=ids.filter(Boolean).map(id=>[id,geographicName(id)]).filter(([,name])=>name);
  panel.hidden=!rows.length;
  panel.innerHTML=rows.map(([id,name])=>`<button type="button" class="feature-name-row ${state.selectedGeographicFeatureId===id?"active":""}" data-feature-id="${escapeHtml(id)}" aria-pressed="${state.selectedGeographicFeatureId===id}"><strong>${escapeHtml(name.endonym)}</strong><span>${escapeHtml(humanize(name.kind))}</span><small>${name.familiar!==name.endonym?`Familiar: ${escapeHtml(name.familiar)} · `:""}${escapeHtml(name.ipa)}</small></button>`).join("");
}
function inspectGeographicFeature(hit) {
  if(!hit?.id||!geographicName(hit.id))return;
  if(state.selectedRiverSegmentId!==null)clearRiverSelection(false);
  if(state.selectedConnectionId!==null)clearConnectionSelection(false);
  state.selectedGeographicFeatureId=hit.id;
  state.hoveredGeographicFeatureId=null;
  const feature=geographicFeature(hit.id),index=hit.index??(feature?feature.y_index*state.world.grid_width+feature.x_index:state.selectedIndex);
  if(index!==null)inspectCell(index);
  setInspectorTab("summary");draw();
}
function drawPlaceNames(t,firstLeft) {
  const catalogue=state.world.geographic_features,names=state.world.overworld_names?.names;
  geographicLabelHits.length=0;
  if(!catalogue||!names)return;
  const candidates=new Map(),rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1;
  const add=(id,x,y,index)=>{
    if(!id||!names[id])return;
    const current=candidates.get(id),distance=Math.hypot(x-canvas.width/2,y-canvas.height/2);
    if(!current||distance<current.distance)candidates.set(id,{id,x,y,index,distance});
  };
  // Anchor-based labels remain useful for narrow features such as rivers.
  for(const feature of catalogue.features){
    if(!names[feature.id]||(feature.area_km2||0)<50000&&(feature.length_km||0)<300)continue;
    const xKm=(feature.x_index+.5)*state.world.cell_width_km,yKm=(feature.y_index+.5)*state.world.cell_height_km;
    for(let copy=-1;copy<=2;copy++){
      const [x,y]=wrappedMapPoint(xKm,yKm,t,firstLeft,copy);
      if(x>=40*dpr&&x<=canvas.width-40*dpr&&y>=35*dpr&&y<=canvas.height-35*dpr)add(feature.id,x,y,feature.y_index*state.world.grid_width+feature.x_index);
    }
  }
  // At high zoom a large feature's single anchor can be off-screen. Sample
  // visible cells so its name still appears in the portion being viewed.
  for(let y=65*dpr;y<canvas.height-40*dpr;y+=110*dpr)for(let x=80*dpr;x<canvas.width-40*dpr;x+=160*dpr){
    const index=screenToCell(rect.left+x/dpr,rect.top+y/dpr);if(index===null)continue;
    const columns=state.world.cell_columns,w=state.world.grid_width,c={x_index:index%w,y_index:Math.floor(index/w),lake_id:columns.lake_id[index],river_segment_id:columns.river_segment_id[index]};
    for(const id of featureIdAtCell(c).slice(0,4))add(id,x,y,index);
  }
  const priority=state.zoom<2
    ?{continent:8,island:7,ocean:7,sea:6,mountain_range:5,river:4,lake:3,region:0}
    :{lake:8,river:7,mountain_range:6,sea:5,continent:4,island:4,ocean:2,region:0};
  const ranked=[...candidates.values()].sort((a,b)=>(priority[names[b.id].kind]||0)-(priority[names[a.id].kind]||0)||a.distance-b.distance);
  const maxLabels=Math.max(8,Math.min(24,Math.round(canvas.width*canvas.height/(65000*dpr*dpr)*Math.sqrt(state.zoom))));
  const occupied=[];ctx.save();ctx.textAlign="center";ctx.textBaseline="middle";
  for(const {id,x,y,index} of ranked){
    if(occupied.length>=maxLabels)break;
    const name=names[id],kind=name.kind,label=name.endonym;
    const large=kind==="continent"||kind==="ocean";
    ctx.font=`${kind==="river"?"italic ":large?"bold ":""}${(large?13:12)*dpr}px Georgia, serif`;
    const width=Math.max(ctx.measureText(label).width+18*dpr,70*dpr),height=32*dpr;
    if(occupied.some(([ox,oy,ow])=>Math.abs(x-ox)<(width+ow)/2+10*dpr&&Math.abs(y-oy)<height+5*dpr))continue;
    occupied.push([x,y,width]);geographicLabelHits.push({id,index,x,y,width,height});
    const active=id===(state.hoveredGeographicFeatureId||state.selectedGeographicFeatureId),rgb=geographicFeatureColor(kind);
    const muted=rgb.map(channel=>Math.round(channel*.55+192*.45));
    ctx.beginPath();ctx.roundRect(x-width/2,y-height/2,width,height,4*dpr);
    ctx.fillStyle=active?"rgba(9,22,23,.82)":"rgba(9,22,23,.44)";ctx.fill();
    if(active){ctx.strokeStyle=`rgba(${rgb.join(",")},.75)`;ctx.lineWidth=1.5*dpr;ctx.stroke();}
    ctx.fillStyle=`rgb(${(active?rgb:muted).join(",")})`;ctx.fillText(label,x,y-5*dpr);
    ctx.font=`${9*dpr}px Arial, sans-serif`;ctx.fillStyle=active?"#d5e2dd":"rgba(220,230,225,.78)";ctx.fillText(humanize(kind),x,y+8*dpr);
  }ctx.restore();
}
function geographicLabelHitAt(clientX,clientY) {
  if(!$("showPlaceNames").checked)return null;
  const rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1,x=(clientX-rect.left)*dpr,y=(clientY-rect.top)*dpr;
  return geographicLabelHits.findLast(hit=>Math.abs(x-hit.x)<=hit.width/2&&Math.abs(y-hit.y)<=hit.height/2)||null;
}
function drawPotentialConnections(t,firstLeft) {
  const pg=state.world.population_geography;if(!pg)return;
  const selectedId=state.selectedConnectionId,hoveredId=state.hoveredConnectionId;
  ctx.save();ctx.globalAlpha=.72;ctx.lineCap="round";
  for(const edge of pg.connections){
    ctx.strokeStyle=connectionColor(edge);ctx.globalAlpha=selectedId===null?.72:edge.id===selectedId?.32:.16;
    ctx.lineWidth=Math.max(1,edge.bulk_capacity_index*3*devicePixelRatio);
    drawConnectionPath(edge,t,firstLeft);
  }ctx.restore();
  if(hoveredId&&hoveredId!==selectedId){const edge=connectionById(hoveredId);if(edge){ctx.save();ctx.strokeStyle="#fff0b3";ctx.globalAlpha=.9;ctx.lineWidth=5*devicePixelRatio;ctx.lineCap="round";drawConnectionPath(edge,t,firstLeft);ctx.restore();}}
  if(selectedId){const edge=connectionById(selectedId);if(edge){ctx.save();ctx.lineCap="round";ctx.strokeStyle="#2b2110";ctx.globalAlpha=.95;ctx.lineWidth=(6+edge.bulk_capacity_index*3)*devicePixelRatio;drawConnectionPath(edge,t,firstLeft);ctx.strokeStyle="#ffe49a";ctx.lineWidth=(2+edge.bulk_capacity_index*3)*devicePixelRatio;drawConnectionPath(edge,t,firstLeft);ctx.restore();}}
}

function developedCentreById(id) { return state.world.network_development?.centres.find(item=>item.candidate_id===id)||null; }
function settlementByCandidateId(id) { return state.world.settlement_snapshot?.settlements.find(item=>item.candidate_id===id)||null; }
function occupationByCandidateId(id) { return state.world.settlement_snapshot?.candidate_decisions.find(item=>item.candidate_id===id)||null; }
function developedLinkById(id) { return state.world.network_development?.links.find(item=>item.connection_id===id)||null; }
function renderNetworkSummary() {
  const network=state.world?.network_development,snapshot=state.world?.settlement_snapshot,element=$("networkOverlayLegend");
  element.hidden=!network||!snapshot;if(!network||!snapshot)return;
  const urban=snapshot.settlements.filter(item=>item.tier==="regional urban centre").length;
  const villages=(snapshot.rural_place_estimates||[]).reduce((sum,item)=>sum+item.estimated_villages,0);
  const hamlets=(snapshot.rural_place_estimates||[]).reduce((sum,item)=>sum+item.estimated_hamlets,0);
  element.textContent=`Amber dots: ${urban} regional urban and ${snapshot.settlements.length-urban} local rural centres. ${compactNumber(snapshot.urban_reference_people??0,0)} urban reference people; ${compactNumber(snapshot.dispersed_reference_people,0)} remain dispersed. The dispersed field provisionally represents about ${compactNumber(villages,0)} villages and ${compactNumber(hamlets,0)} hamlets without placed sites. Orange lines: ${network.links.filter(item=>item.selected).length} high-activity network links, not built infrastructure.`;
}
function drawDevelopedLinks(t,firstLeft) {
  const network=state.world.network_development;if(!network)return;
  ctx.save();ctx.lineCap="round";
  for(const link of $("showDevelopedLinks").checked?network.links:[]){if(!link.selected)continue;const edge=connectionById(link.connection_id);if(!edge)continue;
    ctx.strokeStyle=link.connection_id===state.selectedConnectionId?"#fff0b3":"#ec9b48";
    ctx.globalAlpha=link.connection_id===state.selectedConnectionId?1:.85;
    ctx.lineWidth=(2+Math.min(4,link.sustained_activity_index*20))*devicePixelRatio;
    drawConnectionPath(edge,t,firstLeft);
  }
  const exchange=network.exchanges[state.selectedExchangeIndex];
  if(exchange){ctx.strokeStyle="#fff2a9";ctx.globalAlpha=1;ctx.lineWidth=5*devicePixelRatio;
    for(const leg of exchange.path){const edge=connectionById(leg.connection_id);if(edge)drawConnectionPath(edge,t,firstLeft);}}
  ctx.restore();
}
function drawOccupiedSettlements(t,firstLeft) {
  const settlements=state.world.settlement_snapshot?.settlements;if(!settlements)return;
  ctx.save();
  for(const item of settlements){const centre=candidateById(item.candidate_id);if(!centre)continue;
    const radius=(2+Math.min(3,Math.log10(1+item.population_reference_people)/2))*devicePixelRatio;
    for(let copy=-1;copy<=2;copy++){const [x,y]=wrappedMapPoint(centre.x_km,centre.y_km,t,firstLeft,copy);
      ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=item.candidate_id===state.selectedCentreId?"#fff3b0":item.tier==="regional urban centre"?"#f1ae62":"#ab754f";ctx.fill();
      ctx.strokeStyle="#18201d";ctx.lineWidth=devicePixelRatio;ctx.stroke();}
  }ctx.restore();
}

function drawCoastline(t,firstLeft) {
  const cells=state.world.cell_columns,w=state.world.grid_width,h=state.world.grid_height;
  const land=index=>!displayOcean(index);
  const cellW=t.drawW/w,cellH=t.drawH/h,dpr=devicePixelRatio||1;
  const trace=()=>{
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const index=y*w+x,current=land(index),right=land(y*w+(x+1)%w);
      if(current!==right){
        const fraction=((((x+1)/w-state.seam)%1)+1)%1;
        for(let copy=-1;copy<=2;copy++){
          const px=firstLeft+copy*t.drawW+fraction*t.drawW,py=t.top+y*cellH;
          ctx.moveTo(px,py);ctx.lineTo(px,py+cellH);
        }
      }
      if(y<h-1&&current!==land((y+1)*w+x)){
        const fraction=(((x/w-state.seam)%1)+1)%1;
        for(let copy=-1;copy<=2;copy++){
          const px=firstLeft+copy*t.drawW+fraction*t.drawW,py=t.top+(y+1)*cellH;
          ctx.moveTo(px,py);ctx.lineTo(px+cellW,py);
        }
      }
    }
  };
  ctx.save();ctx.lineCap="square";ctx.lineJoin="miter";
  ctx.beginPath();trace();ctx.strokeStyle="#071416b8";ctx.lineWidth=3*dpr;ctx.stroke();
  ctx.strokeStyle="#d9c795e8";ctx.lineWidth=1.25*dpr;ctx.stroke();
  ctx.restore();
}

function connectionColor(edge) { return edge.eligible_modes.includes("coastal_sailing")?"#5ed0d3":edge.eligible_modes.includes("river_or_lake")?"#5c9fd5":"#e3b765"; }
function connectionById(id) { return state.world.population_geography?.connections.find(edge=>edge.id===id)||null; }
function candidateById(id) { return state.world.population_geography?.candidates.find(candidate=>candidate.id===id)||null; }
function connectionSelectionEnabled() { return Boolean(state.world?.population_geography)&&($("showPotentialConnections").checked||$("showDevelopedLinks").checked); }

function connectionPoints(edge,t,firstLeft,copy) {
  const a=candidateById(edge.origin_id),b=candidateById(edge.destination_id);if(!a||!b)return null;
  let af=((a.x_km/state.world.width_km-state.seam)%1+1)%1,bf=((b.x_km/state.world.width_km-state.seam)%1+1)%1;
  if(bf-af>.5)bf-=1;else if(bf-af<-.5)bf+=1;
  return [firstLeft+copy*t.drawW+af*t.drawW,t.top+a.y_km/state.world.height_km*t.drawH,firstLeft+copy*t.drawW+bf*t.drawW,t.top+b.y_km/state.world.height_km*t.drawH];
}

function drawConnectionPath(edge,t,firstLeft) {
  for(let copy=-1;copy<=2;copy++){const points=connectionPoints(edge,t,firstLeft,copy);if(!points)continue;ctx.beginPath();ctx.moveTo(points[0],points[1]);ctx.lineTo(points[2],points[3]);ctx.stroke();}
}
function drawCandidateCentres(t,firstLeft) {
  const pg=state.world.population_geography;if(!pg)return;ctx.save();
  for(const centre of pg.candidates){const radius=Math.max(2.5,Math.min(8,2+Math.log1p(centre.conservative_local_support_people)/2))*devicePixelRatio;
    for(let copy=-1;copy<=2;copy++){const [x,y]=wrappedMapPoint(centre.x_km,centre.y_km,t,firstLeft,copy);ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=centre.coastal_access?"#62d1cc":"#f3cf77";ctx.fill();ctx.strokeStyle="#201d18";ctx.lineWidth=devicePixelRatio;ctx.stroke();}
  }ctx.restore();
}

function channelFlowColor(flow) {
  const strength=Math.max(0,Math.min(1,Math.log10(1+flow)/4));
  return `rgb(${mixColor([47,112,139],[120,231,224],strength).join(",")})`;
}

function drawSmallerChannels(t, firstLeft) {
  ctx.save();ctx.lineCap="round";ctx.globalAlpha=.85;
  for(const reach of state.world.secondary_river_reaches || []) {
    let af=((reach.upstream_x+.5)/state.world.grid_width-state.seam+1)%1;
    let bf=((reach.downstream_x+.5)/state.world.grid_width-state.seam+1)%1;
    if(bf-af>.5)bf-=1;else if(bf-af<-.5)bf+=1;
    ctx.strokeStyle=channelFlowColor(reach.mean_discharge_m3_s);
    ctx.lineWidth=devicePixelRatio*(.6+1.4*Math.min(1,reach.effective_width_m/60));
    for(let copy=-1;copy<=2;copy++) {
      ctx.beginPath();
      ctx.moveTo(firstLeft+copy*t.drawW+af*t.drawW,t.top+(reach.upstream_y+.5)/state.world.grid_height*t.drawH);
      ctx.lineTo(firstLeft+copy*t.drawW+bf*t.drawW,t.top+(reach.downstream_y+.5)/state.world.grid_height*t.drawH);
      ctx.stroke();
    }
  }
  ctx.restore();
}

function drawEstuaries(t, firstLeft) {
  const cellW=t.drawW/state.world.grid_width, cellH=t.drawH/state.world.grid_height;
  const cellArea=state.world.cell_width_km*state.world.cell_height_km;
  ctx.save();
  for(const estuary of state.world.estuaries || []) {
    if(estuary.allocated_area_km2<=0) continue;
    // A mouth symbol, not a resolved estuary polygon or a whole coastal cell.
    const radius=Math.min(.32*Math.min(cellW,cellH),Math.max(devicePixelRatio,Math.sqrt(estuary.allocated_area_km2/(Math.PI*cellArea))*Math.min(cellW,cellH)));
    const strength=Math.min(1,Math.log1p(estuary.allocated_area_km2)/Math.log1p(150));
    ctx.fillStyle=`rgb(${mixColor([47,114,105],[58,188,164],strength).join(",")})`;
    for(let copy=-1;copy<=2;copy++) {
      const [x,y]=wrappedMapPoint((estuary.mouth_x+.5)*state.world.cell_width_km,(estuary.mouth_y+.5)*state.world.cell_height_km,t,firstLeft,copy);
      ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fill();
    }
  }
  ctx.restore();
}

function drawLakes(t, firstLeft) {
  const cellW=t.drawW/state.world.grid_width, cellH=t.drawH/state.world.grid_height;
  const cells=state.world.cell_columns, w=state.world.grid_width;
  ctx.save();ctx.fillStyle="#3194b5";ctx.globalAlpha=.82;
  for(let index=0;index<cells.lake_id.length;index++) if(cells.lake_id[index]>=0) {
    const xIndex=index%w, yIndex=Math.floor(index/w);
    const fraction=((xIndex/w-state.seam)%1+1)%1;
    const y=t.top+yIndex/state.world.grid_height*t.drawH;
    for(let copy=-1;copy<=2;copy++) ctx.fillRect(firstLeft+copy*t.drawW+fraction*t.drawW,y,cellW+1,cellH+1);
  }
  ctx.restore();
}

function drawRivers(t, firstLeft) {
  const selectedId=state.selectedRiverSegmentId,hovered=state.hoveredRiver;
  ctx.save();ctx.lineCap="round";ctx.lineJoin="round";
  for(const segment of state.world.river_segments) {
    const width=1+Math.min(3,Math.log10(1+segment.max_discharge_m3_s)*.55);
    ctx.strokeStyle="#66d1e4";ctx.globalAlpha=selectedId===null?.92:segment.id===selectedId?.35:.2;ctx.lineWidth=Math.max(devicePixelRatio*.65,width*devicePixelRatio*.55);
    if(state.layer==="hydrology") {
      for(let r=0;r<segment.cells.length-1;r++) {
        const [x,y]=segment.cells[r];
        ctx.strokeStyle=channelFlowColor(state.world.cell_columns.discharge_m3_s[y*state.world.grid_width+x]);
        drawRiverReachPath(segment,r,t,firstLeft);
      }
    } else drawRiverSegmentPath(segment,t,firstLeft);
  }
  if(hovered && hovered.segmentId!==selectedId){const segment=riverSegmentById(hovered.segmentId);if(segment){ctx.strokeStyle="#9bedf4";ctx.globalAlpha=.9;ctx.lineWidth=5*devicePixelRatio;drawRiverReachPath(segment,hovered.reachIndex,t,firstLeft);}}
  if(selectedId!==null){const segment=riverSegmentById(selectedId);if(segment){const width=1+Math.min(3,Math.log10(1+segment.max_discharge_m3_s)*.55);ctx.strokeStyle="#082d34";ctx.globalAlpha=.95;ctx.lineWidth=(width+5)*devicePixelRatio;drawRiverSegmentPath(segment,t,firstLeft);ctx.strokeStyle="#8be3ee";ctx.lineWidth=(width+1.5)*devicePixelRatio;drawRiverSegmentPath(segment,t,firstLeft);drawSelectedRiverReach(segment,state.selectedRiverReachIndex,t,firstLeft);}}
  ctx.restore();
}

function riverSegmentById(id) { return state.world.river_segments.find(segment=>segment.id===id)||null; }

function riverSelectionEnabled() { return state.layer==="hydrology" && $("showRivers").checked; }

function riverReachPoints(segment,reachIndex,t,firstLeft,copy) {
  const [a,b]=[segment.cells[reachIndex],segment.cells[reachIndex+1]], [ax,ay]=a,[bx,by]=b;
  let af=((ax+.5)/state.world.grid_width-state.seam+1)%1,bf=((bx+.5)/state.world.grid_width-state.seam+1)%1;
  const delta=bf-af;if(delta>.5)bf-=1;else if(delta<-.5)bf+=1;
  return [firstLeft+copy*t.drawW+af*t.drawW,t.top+(ay+.5)/state.world.grid_height*t.drawH,firstLeft+copy*t.drawW+bf*t.drawW,t.top+(by+.5)/state.world.grid_height*t.drawH];
}

function drawRiverReachPath(segment,reachIndex,t,firstLeft) {
  if(reachIndex<0||reachIndex>=segment.cells.length-1)return;
  for(let copy=-1;copy<=2;copy++){const [x1,y1,x2,y2]=riverReachPoints(segment,reachIndex,t,firstLeft,copy);ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();}
}

function drawRiverSegmentPath(segment,t,firstLeft) {
  for(let reachIndex=0;reachIndex<segment.cells.length-1;reachIndex++)drawRiverReachPath(segment,reachIndex,t,firstLeft);
}

function drawSelectedRiverReach(segment,reachIndex,t,firstLeft) {
  if(reachIndex===null||reachIndex<0||reachIndex>=segment.cells.length-1)return;
  ctx.strokeStyle="#fff0b3";ctx.fillStyle="#fff0b3";ctx.globalAlpha=1;ctx.lineWidth=4*devicePixelRatio;drawRiverReachPath(segment,reachIndex,t,firstLeft);
  for(let copy=-1;copy<=2;copy++){
    const [x1,y1,x2,y2]=riverReachPoints(segment,reachIndex,t,firstLeft,copy),dx=x2-x1,dy=y2-y1,length=Math.hypot(dx,dy);if(length<1)continue;
    const ux=dx/length,uy=dy/length,mx=(x1+x2)/2,my=(y1+y2)/2,size=6*devicePixelRatio;
    ctx.beginPath();ctx.moveTo(mx+ux*size,my+uy*size);ctx.lineTo(mx-ux*size*.65-uy*size*.65,my-uy*size*.65+ux*size*.65);ctx.lineTo(mx-ux*size*.65+uy*size*.65,my-uy*size*.65-ux*size*.65);ctx.closePath();ctx.fill();
  }
}

function pointToReachDistance(px,py,x1,y1,x2,y2) {
  const dx=x2-x1,dy=y2-y1,lengthSquared=dx*dx+dy*dy;if(lengthSquared===0)return Math.hypot(px-x1,py-y1);
  const u=Math.max(0,Math.min(1,((px-x1)*dx+(py-y1)*dy)/lengthSquared)),x=x1+u*dx,y=y1+u*dy;return Math.hypot(px-x,py-y);
}

function connectionHitsAt(clientX,clientY,toleranceCssPixels=10) {
  if(!connectionSelectionEnabled())return [];
  const rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1,px=(clientX-rect.left)*dpr,py=(clientY-rect.top)*dpr,t=transform(),normalizedPan=((t.left%t.drawW)+t.drawW)%t.drawW,firstLeft=normalizedPan-t.drawW,tolerance=toleranceCssPixels*dpr,hits=[];
  for(const edge of state.world.population_geography.connections){if(!$("showPotentialConnections").checked&&!developedLinkById(edge.id)?.selected)continue;let best=Infinity;for(let copy=-1;copy<=2;copy++){const points=connectionPoints(edge,t,firstLeft,copy);if(!points)continue;const [x1,y1,x2,y2]=points;if(px<Math.min(x1,x2)-tolerance||px>Math.max(x1,x2)+tolerance||py<Math.min(y1,y2)-tolerance||py>Math.max(y1,y2)+tolerance)continue;best=Math.min(best,pointToReachDistance(px,py,x1,y1,x2,y2));}if(best<=tolerance)hits.push({connectionId:edge.id,distance:best});}
  return hits.sort((a,b)=>a.distance-b.distance);
}

function riverHitsAt(clientX,clientY,toleranceCssPixels=10) {
  if(!riverSelectionEnabled())return [];
  const rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1,px=(clientX-rect.left)*dpr,py=(clientY-rect.top)*dpr,t=transform(),normalizedPan=((t.left%t.drawW)+t.drawW)%t.drawW,firstLeft=normalizedPan-t.drawW,tolerance=toleranceCssPixels*dpr,bestBySegment=new Map();
  for(const segment of state.world.river_segments){for(let reachIndex=0;reachIndex<segment.cells.length-1;reachIndex++){for(let copy=-1;copy<=2;copy++){const [x1,y1,x2,y2]=riverReachPoints(segment,reachIndex,t,firstLeft,copy);if(px<Math.min(x1,x2)-tolerance||px>Math.max(x1,x2)+tolerance||py<Math.min(y1,y2)-tolerance||py>Math.max(y1,y2)+tolerance)continue;const distance=pointToReachDistance(px,py,x1,y1,x2,y2);if(distance<=tolerance&&(!bestBySegment.has(segment.id)||distance<bestBySegment.get(segment.id).distance))bestBySegment.set(segment.id,{segmentId:segment.id,reachIndex,distance});}}}
  return [...bestBySegment.values()].sort((a,b)=>a.distance-b.distance);
}

function hideRiverChooser() { $("riverChooser").hidden=true; }
function hideConnectionChooser() { $("connectionChooser").hidden=true; }

function showRiverChooser(hits,event) {
  const chooser=$("riverChooser"),rect=canvas.getBoundingClientRect();chooser.replaceChildren();const title=document.createElement("strong");title.textContent="Choose a river segment";chooser.appendChild(title);
  hits.forEach(hit=>{const segment=riverSegmentById(hit.segmentId),button=document.createElement("button"),label=document.createElement("span"),distance=document.createElement("em"),detail=document.createElement("small");label.textContent=`Segment ${segment.id}`;distance.textContent=`${compactNumber(segment.mean_discharge_m3_s,1)} m³/s`;detail.textContent=`Basin ${segment.watershed_id} · reach ${hit.reachIndex+1} of ${segment.cells.length-1}`;button.append(label,distance,detail);button.addEventListener("click",()=>{hideRiverChooser();inspectRiver(hit);});chooser.appendChild(button);});
  chooser.hidden=false;const x=Math.max(12,Math.min(rect.width-282,event.clientX-rect.left+12)),y=Math.max(12,Math.min(rect.height-chooser.offsetHeight-12,event.clientY-rect.top+12));chooser.style.transform=`translate(${x}px,${y}px)`;
}

function showConnectionChooser(hits,event) {
  const chooser=$("connectionChooser"),rect=canvas.getBoundingClientRect();chooser.replaceChildren();const title=document.createElement("strong");title.textContent="Choose a potential connection";chooser.appendChild(title);
  hits.forEach(hit=>{const edge=connectionById(hit.connectionId),a=candidateById(edge.origin_id),b=candidateById(edge.destination_id),button=document.createElement("button"),label=document.createElement("span"),distance=document.createElement("em"),detail=document.createElement("small");label.textContent=`${a.x_index}, ${a.y_index} → ${b.x_index}, ${b.y_index}`;distance.textContent=`${compactNumber(edge.distance_km,0)} km`;detail.textContent=edge.eligible_modes.map(humanize).join(" · ");button.append(label,distance,detail);button.addEventListener("click",()=>{hideConnectionChooser();inspectConnection(edge.id);});chooser.appendChild(button);});
  chooser.hidden=false;const x=Math.max(12,Math.min(rect.width-282,event.clientX-rect.left+12)),y=Math.max(12,Math.min(rect.height-chooser.offsetHeight-12,event.clientY-rect.top+12));chooser.style.transform=`translate(${x}px,${y}px)`;
}

function updateRiverInteractionState() {
  const enabled=riverSelectionEnabled();
  if(!enabled){state.hoveredRiver=null;canvas.classList.remove("river-target");hideRiverChooser();}
  if(!connectionSelectionEnabled()){state.hoveredConnectionId=null;canvas.classList.remove("connection-target");hideConnectionChooser();}
  updatePointerHelp();
}

function drawWinds(t, firstLeft) {
  const step=Math.max(6,Math.round(state.world.grid_width/40));
  const length=Math.max(4,Math.min(12,t.drawW/state.world.grid_width*step*.35));
  const cells=state.world.cell_columns;
  ctx.save();ctx.strokeStyle="#e9f2dfb8";ctx.fillStyle="#e9f2dfb8";ctx.lineWidth=Math.max(1,devicePixelRatio*.65);
  for(let copy=-1;copy<=2;copy++) for(let y=Math.floor(step/2);y<state.world.grid_height;y+=step) for(let x=Math.floor(step/2);x<state.world.grid_width;x+=step){
    const index=y*state.world.grid_width+x;
    const fraction=(cells.world_x_km[index]/state.world.width_km-state.seam+1)%1;
    const px=firstLeft+copy*t.drawW+fraction*t.drawW, py=t.top+cells.world_y_km[index]/state.world.height_km*t.drawH;
    const windX=cells.wind_x[index], windY=cells.wind_y[index];
    const ex=px+windX*length, ey=py+windY*length;
    ctx.beginPath();ctx.moveTo(px-windX*length*.45,py-windY*length*.45);ctx.lineTo(ex,ey);ctx.stroke();
    ctx.beginPath();ctx.moveTo(ex,ey);ctx.lineTo(ex-windX*3-windY*2,ey-windY*3+windX*2);ctx.lineTo(ex-windX*3+windY*2,ey-windY*3-windX*2);ctx.closePath();ctx.fill();
  } ctx.restore();
}

function drawBoundaries(t, firstLeft) {
  const colorByType = $("showBoundaryTypes").checked;
  ctx.save(); ctx.lineCap="round";
  for(let copy=-1;copy<=2;copy++) for(const b of state.world.boundaries) {
    let fraction=(b.x_km/state.world.width_km-state.seam+1)%1;
    const x=firstLeft+copy*t.drawW+fraction*t.drawW, y=t.top+b.y_km/state.world.height_km*t.drawH;
    const half=Math.max(1.2, Math.min(4, t.drawW/state.world.grid_width*.55));
    ctx.strokeStyle=colorByType?boundaryColors[b.type]:"#f2e4bd"; ctx.globalAlpha=.88; ctx.lineWidth=Math.max(1,devicePixelRatio*0.75);
    ctx.beginPath();
    ctx.moveTo(x-b.tangent_x*half,y-b.tangent_y*half);
    ctx.lineTo(x+b.tangent_x*half,y+b.tangent_y*half);
    ctx.stroke();
  } ctx.restore();
}

function drawGrid(t, firstLeft) { ctx.save();ctx.strokeStyle="#ffffff18";ctx.lineWidth=1;for(let copy=-1;copy<=2;copy++){const left=firstLeft+copy*t.drawW;for(let x=0;x<=state.world.grid_width;x++){const px=left+x/state.world.grid_width*t.drawW;ctx.beginPath();ctx.moveTo(px,t.top);ctx.lineTo(px,t.top+t.drawH);ctx.stroke();}for(let y=0;y<=state.world.grid_height;y++){const py=t.top+y/state.world.grid_height*t.drawH;ctx.beginPath();ctx.moveTo(left,py);ctx.lineTo(left+t.drawW,py);ctx.stroke();}}ctx.restore(); }

function drawSailingRoute(t,firstLeft) {
  const selected=sailingSelection.routes?.[sailingSelection.variant],width=state.world.grid_width,height=state.world.grid_height;
  const point=index=>{const x=index%width,y=Math.floor(index/width);return [((x+.5)/width-state.seam+1)%1,(y+.5)/height];};
  ctx.save();ctx.lineCap="round";ctx.lineJoin="round";
  if(selected?.status==="found"){
    const indices=[selected.origin,...selected.path,selected.destination],color=selected.windAware?"#ffe09b":"#86d8de";
    const points=[];for(const index of indices){const [fx,fy]=point(index);let unwrapped=fx;if(points.length){const previous=points[points.length-1][0];while(unwrapped-previous>.5)unwrapped-=1;while(unwrapped-previous<-.5)unwrapped+=1;}points.push([unwrapped,fy]);}
    const minimum=Math.floor(Math.min(...points.map(p=>p[0]))),maximum=Math.ceil(Math.max(...points.map(p=>p[0])));
    for(let copy=-2-maximum;copy<=3-minimum;copy++){
      ctx.beginPath();points.forEach(([fx,fy],index)=>{const px=firstLeft+(copy+fx)*t.drawW,py=t.top+fy*t.drawH;if(index)ctx.lineTo(px,py);else ctx.moveTo(px,py);});
      ctx.strokeStyle="#081716";ctx.lineWidth=5*(devicePixelRatio||1);ctx.stroke();ctx.strokeStyle=color;ctx.lineWidth=2.5*(devicePixelRatio||1);ctx.stroke();
    }
  }
  for(const [index,color] of [[sailingSelection.origin,"#ffe09b"],[sailingSelection.destination,"#86d8de"]]){
    if(index===null)continue;const [fx,fy]=point(index);for(let copy=-1;copy<=2;copy++){ctx.beginPath();ctx.arc(firstLeft+copy*t.drawW+fx*t.drawW,t.top+fy*t.drawH,5*(devicePixelRatio||1),0,2*Math.PI);ctx.fillStyle=color;ctx.fill();ctx.strokeStyle="#081716";ctx.lineWidth=2*(devicePixelRatio||1);ctx.stroke();}
  }
  ctx.restore();
}

function updateSailingRoutePrompt(message=null) {
  $("sailingRouteTool").setAttribute("aria-pressed",String(sailingSelection.active));
  $("sailingRouteTool").textContent=sailingSelection.active?"Routing":"Sail route";
  $("sailingRoutePrompt").hidden=!sailingSelection.active;
  $("sailingRoutePromptText").textContent=message||(sailingSelection.origin===null?"Choose a coastal departure cell":sailingSelection.destination===null?"Choose a coastal destination cell":"Click a new coastal departure cell");
  updatePointerHelp();
}

function renderSailingRouteDetails() {
  const panel=$("sailingRouteDetails"),routes=sailingSelection.routes;
  panel.hidden=!routes;if(!routes)return;
  const names={outward:"Outward · wind",return:"Return · wind",outwardNeutral:"Outward · neutral",returnNeutral:"Return · neutral"};
  const route=routes[sailingSelection.variant],found=route.status==="found";
  panel.innerHTML=`<div class="sailing-route-head"><span>SAILING OPPORTUNITY</span><strong>Coast ${sailingSelection.origin%state.world.grid_width}, ${Math.floor(sailingSelection.origin/state.world.grid_width)} → ${sailingSelection.destination%state.world.grid_width}, ${Math.floor(sailingSelection.destination/state.world.grid_width)}</strong></div><div class="sailing-route-variants">${Object.entries(names).map(([key,label])=>`<button type="button" data-sailing-variant="${key}" aria-pressed="${key===sailingSelection.variant}">${label}</button>`).join("")}</div>${found?`<dl class="sailing-route-metrics"><div><dt>Open water</dt><dd>${compactNumber(route.openWaterKm,1)} km</dd></div><div><dt>With coastal access</dt><dd>${compactNumber(route.totalKm,1)} km</dd></div><div><dt>Relative difficulty</dt><dd>${compactNumber(route.totalDifficulty,1)} km equivalent</dd></div><div><dt>Ocean moves</dt><dd>${Math.max(0,route.path.length-1)}</dd></div><div><dt>Departure harbour</dt><dd>${route.departureHarbour.toFixed(2)} / 1</dd></div><div><dt>Arrival harbour</dt><dd>${route.arrivalHarbour.toFixed(2)} / 1</dd></div></dl>`:`<p class="sailing-route-note">${route.status==="invalid_endpoint"?"One endpoint has no adjacent generated ocean cell.":"These coasts are not connected by the generated ocean graph."}</p>`}<p class="sailing-route-note">Generated ocean mask and prevailing winds. Difficulty is comparative, not travel time; harbour scores are endpoint opportunities.</p><button class="quiet-button" id="sailingCausalModel" type="button">Inspect sailing causes</button>`;
  panel.querySelectorAll("[data-sailing-variant]").forEach(button=>button.addEventListener("click",()=>{sailingSelection.variant=button.dataset.sailingVariant;renderSailingRouteDetails();if(!$("atlasPanel").hidden)renderAtlas();draw();}));
  $("sailingCausalModel").addEventListener("click",()=>{setWorkspaceView("atlas");state.atlasSubsystem="sailing";state.atlasNode="sailing.route";renderAtlas();});
}

function chooseSailingCoast(index) {
  if(index===null)return;
  if(!sailingRouter.access(index).length){updateSailingRoutePrompt("Choose land directly beside the generated ocean");return;}
  if(state.selectedRiverSegmentId!==null)clearRiverSelection(false);
  if(state.selectedConnectionId!==null)clearConnectionSelection(false);
  if(sailingSelection.origin===null||sailingSelection.destination!==null){sailingSelection.origin=index;sailingSelection.destination=null;sailingSelection.routes=null;renderSailingRouteDetails();updateSailingRoutePrompt();inspectCell(index);return;}
  if(index===sailingSelection.origin){updateSailingRoutePrompt("Choose a different coastal destination");return;}
  sailingSelection.destination=index;updateSailingRoutePrompt("Calculating four directional routes…");
  setTimeout(()=>{const a=sailingSelection.origin,b=sailingSelection.destination;if(a===null||b===null)return;
    sailingSelection.routes={outward:sailingRouter.route(a,b,true),return:sailingRouter.route(b,a,true),outwardNeutral:sailingRouter.route(a,b,false),returnNeutral:sailingRouter.route(b,a,false)};
    sailingSelection.variant="outward";inspectCell(index);renderSailingRouteDetails();updateSailingRoutePrompt();draw();
  },0);
}

function setSailingRouteActive(active) {
  sailingSelection.active=active;if(active&&state.measurementActive)setMeasurementActive(false);
  updateSailingRoutePrompt();draw();
}

function clearSailingRoute() {
  sailingSelection.active=false;sailingSelection.origin=null;sailingSelection.destination=null;sailingSelection.routes=null;
  renderSailingRouteDetails();updateSailingRoutePrompt();draw();
}

function drawSelectedCell(t,firstLeft) {
  const x=state.selectedIndex%state.world.grid_width,y=Math.floor(state.selectedIndex/state.world.grid_width);
  const cellW=t.drawW/state.world.grid_width,cellH=t.drawH/state.world.grid_height;
  const fraction=((x/state.world.grid_width-state.seam)%1+1)%1;
  ctx.save();ctx.strokeStyle="#fff0b3";ctx.fillStyle="#fff0b318";ctx.lineWidth=Math.max(2,devicePixelRatio*1.25);ctx.shadowColor="#000";ctx.shadowBlur=4*devicePixelRatio;
  for(let copy=-1;copy<=2;copy++){
    const px=firstLeft+copy*t.drawW+fraction*t.drawW,py=t.top+y/state.world.grid_height*t.drawH;
    ctx.fillRect(px,py,cellW,cellH);ctx.strokeRect(px+.5,py+.5,Math.max(1,cellW-1),Math.max(1,cellH-1));
  }
  ctx.restore();
}

function screenToCell(clientX, clientY) {
  const r=canvas.getBoundingClientRect(), dpr=devicePixelRatio||1, px=(clientX-r.left)*dpr, py=(clientY-r.top)*dpr, t=transform();
  const normalizedPan=((t.left%t.drawW)+t.drawW)%t.drawW, firstLeft=normalizedPan-t.drawW;
  const fy=(py-t.top)/t.drawH; if(fy<0||fy>=1)return null;
  let fx=((px-firstLeft)/t.drawW)%1; if(fx<0)fx+=1; fx=(fx+state.seam)%1;
  const x=Math.min(state.world.grid_width-1,Math.floor(fx*state.world.grid_width)), y=Math.min(state.world.grid_height-1,Math.floor(fy*state.world.grid_height));
  return y*state.world.grid_width+x;
}

function materializeCell(index) {
  if(index===null)return null;
  return Object.fromEntries(Object.entries(state.world.cell_columns).map(([name, values])=>[name, values[index]]));
}

function signed(n) { return `${n>=0?"+":""}${Math.round(n).toLocaleString()} m`; }
function signedDegrees(n) { return `${n>=0?"+":""}${n.toFixed(1)} °C`; }
function signedMetres(n) { return `${n<0?"−":""}${Math.abs(n).toLocaleString()} m`; }
function compass(x,y) { const names=["E","SE","S","SW","W","NW","N","NE"]; const angle=(Math.atan2(y,x)+Math.PI*2)%(Math.PI*2); return names[Math.round(angle/(Math.PI/4))%8]; }
function terrainDiagnostics(c) {
  const w=state.world.grid_width,h=state.world.grid_height,values=[],origin=c.elevation_m;
  let bestDrop=0,bestX=0,bestY=0,bestSlope=0;
  for(let oy=-1;oy<=1;oy++)for(let ox=-1;ox<=1;ox++){
    const ny=c.y_index+oy;if(ny<0||ny>=h)continue;
    const nx=(c.x_index+ox+w)%w,value=state.world.cell_columns.elevation_m[ny*w+nx];values.push(value);
    if(ox===0&&oy===0)continue;
    const distance=Math.hypot(ox*state.world.cell_width_km,oy*state.world.cell_height_km),drop=origin-value,slope=drop/distance;
    if(drop>bestDrop){bestDrop=drop;bestX=ox;bestY=oy;bestSlope=slope;}
  }
  return {relief:Math.max(...values)-Math.min(...values),direction:bestDrop>0?compass(bestX,bestY):null,slope:Math.max(0,bestSlope)};
}

function screenToWorldPoint(clientX,clientY) {
  const r=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1,px=(clientX-r.left)*dpr,py=(clientY-r.top)*dpr,t=transform();
  const fy=(py-t.top)/t.drawH;if(fy<0||fy>1)return null;
  const normalizedPan=((t.left%t.drawW)+t.drawW)%t.drawW,firstLeft=normalizedPan-t.drawW;
  let fx=((px-firstLeft)/t.drawW)%1;if(fx<0)fx+=1;fx=(fx+state.seam)%1;
  return {x:fx*state.world.width_km,y:fy*state.world.height_km};
}

function measurementVector(start,end) {
  let dx=end.x-start.x;const width=state.world.width_km;
  if(dx>width/2)dx-=width;else if(dx<-width/2)dx+=width;
  return {dx,dy:end.y-start.y,distance:Math.hypot(dx,end.y-start.y)};
}

function formatMapDistance(distance) {
  if(distance<1)return `${Math.round(distance*1000).toLocaleString()} m`;
  if(distance<10)return `${distance.toFixed(2)} km`;
  if(distance<100)return `${distance.toFixed(1)} km`;
  return `${Math.round(distance).toLocaleString()} km`;
}

function measurementDirection(dx,dy) {
  const horizontal=Math.abs(dx)<.05?null:`${formatMapDistance(Math.abs(dx))} ${dx>=0?"E":"W"}`;
  const vertical=Math.abs(dy)<.05?null:`${formatMapDistance(Math.abs(dy))} ${dy>=0?"S":"N"}`;
  return [horizontal,vertical].filter(Boolean).join(" · ")||"Same point";
}

function updateMeasurementPanel() {
  const panel=$("measurementPanel");panel.hidden=!state.measurementActive&&!state.measurementStart;
  if(!state.measurementStart){$("measurementValue").textContent="Choose a starting point";$("measurementDetail").textContent="Click anywhere on the map.";return;}
  const target=state.measurementEnd||state.measurementPreview;
  if(!target){$("measurementValue").textContent="Choose an end point";$("measurementDetail").textContent="Move across the map, then click again.";return;}
  const vector=measurementVector(state.measurementStart,target);$("measurementValue").textContent=formatMapDistance(vector.distance);
  $("measurementDetail").textContent=`${measurementDirection(vector.dx,vector.dy)} · straight-line map distance${state.measurementEnd?"":" · preview"}`;
}

function updatePointerHelp() {
  if(sailingSelection.active)$("mouseHelp").textContent="Click two coastal land cells to compare sailing routes · Drag to pan";
  else if(state.measurementActive)$("mouseHelp").textContent=state.measurementStart&&!state.measurementEnd?"Move to preview · Click to finish · Drag to pan · Esc to exit":"Click two points to measure · Drag to pan · Esc to exit";
  else if(connectionSelectionEnabled()&&riverSelectionEnabled())$("mouseHelp").textContent="Drag to pan · Wheel to zoom · Click a connection or river to inspect";
  else if(connectionSelectionEnabled())$("mouseHelp").textContent="Drag to pan · Wheel to zoom · Click a connection to inspect";
  else $("mouseHelp").textContent=riverSelectionEnabled()?"Drag to pan · Wheel to zoom · Click a river to inspect its model reach":"Drag to pan · Wheel to zoom · Click to inspect a cell";
}

function setMeasurementActive(active) {
  if(active&&sailingSelection.active)setSailingRouteActive(false);
  state.measurementActive=active;state.measurementPreview=null;if(!active&&!state.measurementEnd)state.measurementStart=null;const button=$("measureDistance");button.setAttribute("aria-pressed",String(active));button.textContent=active?"Measuring":"Measure";canvas.classList.toggle("measuring",active);canvas.classList.toggle("river-target",!active&&Boolean(state.hoveredRiver));canvas.classList.toggle("connection-target",!active&&Boolean(state.hoveredConnectionId));hideRiverChooser();hideConnectionChooser();updateMeasurementPanel();updatePointerHelp();draw();
}

function clearMeasurement(deactivate=false) {
  state.measurementStart=state.measurementEnd=state.measurementPreview=null;if(deactivate)setMeasurementActive(false);else{updateMeasurementPanel();updatePointerHelp();draw();}
}

function handleMeasurementClick(clientX,clientY) {
  const point=screenToWorldPoint(clientX,clientY);if(!point)return;
  if(!state.measurementStart||state.measurementEnd){state.measurementStart=point;state.measurementEnd=null;state.measurementPreview=null;}
  else{state.measurementEnd=point;state.measurementPreview=null;}
  updateMeasurementPanel();updatePointerHelp();draw();
}

function drawMeasurement(t,firstLeft) {
  if(!state.measurementStart)return;const end=state.measurementEnd||state.measurementPreview,dpr=devicePixelRatio||1;
  const af=((state.measurementStart.x/state.world.width_km-state.seam)%1+1)%1,ay=t.top+state.measurementStart.y/state.world.height_km*t.drawH;
  let bf=end?((end.x/state.world.width_km-state.seam)%1+1)%1:af;if(bf-af>.5)bf-=1;else if(bf-af<-.5)bf+=1;
  const by=end?t.top+end.y/state.world.height_km*t.drawH:ay;ctx.save();ctx.lineCap="round";
  for(let copy=-1;copy<=2;copy++){
    const x1=firstLeft+copy*t.drawW+af*t.drawW,x2=firstLeft+copy*t.drawW+bf*t.drawW;
    if(end){ctx.setLineDash([]);ctx.strokeStyle="#050806cc";ctx.lineWidth=5*dpr;ctx.beginPath();ctx.moveTo(x1,ay);ctx.lineTo(x2,by);ctx.stroke();ctx.setLineDash([7*dpr,5*dpr]);ctx.strokeStyle=state.measurementEnd?"#ffe08a":"#d9c781";ctx.lineWidth=2*dpr;ctx.beginPath();ctx.moveTo(x1,ay);ctx.lineTo(x2,by);ctx.stroke();}
    ctx.setLineDash([]);ctx.fillStyle="#ffe8a9";ctx.strokeStyle="#17140c";ctx.lineWidth=2*dpr;ctx.beginPath();ctx.arc(x1,ay,4*dpr,0,Math.PI*2);ctx.fill();ctx.stroke();
    if(end){ctx.beginPath();ctx.arc(x2,by,4*dpr,0,Math.PI*2);ctx.fill();ctx.stroke();const label=formatMapDistance(measurementVector(state.measurementStart,end).distance),mx=(x1+x2)/2,my=(ay+by)/2;ctx.font=`600 ${11*dpr}px ui-monospace, monospace`;ctx.textAlign="center";ctx.textBaseline="middle";const width=ctx.measureText(label).width+14*dpr,height=22*dpr;if(mx-width/2>=0&&mx+width/2<=canvas.width&&my-height/2>=0&&my+height/2<=canvas.height){ctx.fillStyle="#101611ed";ctx.fillRect(mx-width/2,my-height/2,width,height);ctx.strokeStyle="#9b8247";ctx.lineWidth=dpr;ctx.strokeRect(mx-width/2+.5*dpr,my-height/2+.5*dpr,width-dpr,height-dpr);ctx.fillStyle="#ffe3a0";ctx.fillText(label,mx,my);}}
  }
  ctx.restore();
}
function humanize(value) { return value.replaceAll("_", " "); }
function climateLabel(c) { if(modelOceanCell(c))return `${c.annual_temperature_c<-2?"polar":c.annual_temperature_c<16?"cool":"warm"} marine`; const thermal=c.annual_temperature_c<-5?"polar":c.annual_temperature_c<6?"cold":c.annual_temperature_c<18?"temperate":"warm"; const moisture=c.annual_precipitation_mm<250?"arid":c.annual_precipitation_mm<600?"dry":c.annual_precipitation_mm<1400?"humid":"wet"; return `${thermal} ${moisture}`; }
function renderFoodPotential(c,ocean) {
  const holder=$("foodPotentialCategories");holder.replaceChildren();
  if(ocean){$("foodPotentialSummary").textContent="Ocean cell · zero potential yield";return;}
  $("foodPotentialSummary").textContent="Gross kg/ha/year · expand a category for its environmental limits";
  const limitingNames=state.world.food_production_limiting_factor_names;
  state.world.config.agriculture.production_systems.forEach((system,index)=>{
    const category=system.id,prefix=foodPotentialPrefix(category),yieldValue=c[`${prefix}_yield_kg_per_ha_year`];
    const limiting=limitingNames[c[`${prefix}_limiting_factor_code`]];
    const details=document.createElement("details");details.className="food-potential-item";
    details.open=state.layer===`food_${category}` || (!state.layer.startsWith("food_")&&index===0);
    const summary=document.createElement("summary");
    const name=document.createElement("span");name.className="food-potential-name";name.textContent=foodCategoryLabels[category]||humanize(category);
    const value=document.createElement("strong");value.className="food-potential-yield";value.textContent=`${Math.round(yieldValue).toLocaleString()} kg/ha/yr`;
    const limit=document.createElement("small");limit.className="food-potential-limit";limit.textContent=`${Math.round(yieldValue/system.reference_yield_kg_per_ha_year*100)}% of reference · limited by ${humanize(limiting)}`;
    summary.append(name,value,limit);details.appendChild(summary);
    const body=document.createElement("div");body.className="food-potential-detail";
    const reference=document.createElement("div");reference.className="food-reference";reference.innerHTML=`<span>Provisional reference</span><span>${Math.round(system.reference_yield_kg_per_ha_year).toLocaleString()} kg/ha/yr</span>`;body.appendChild(reference);
    Object.entries(suitabilityLabels).forEach(([factor,label])=>{
      const score=c[`${prefix}_${factor}_suitability`],row=document.createElement("div");row.className=`suitability-row${factor===limiting?" limiting":""}`;
      const factorLabel=document.createElement("span");factorLabel.textContent=label;
      const track=document.createElement("span");track.className="suitability-track";const bar=document.createElement("i");bar.style.width=`${Math.round(score*100)}%`;track.appendChild(bar);
      const factorValue=document.createElement("span");factorValue.className="suitability-value";factorValue.textContent=`${Math.round(score*100)}%`;
      row.append(factorLabel,track,factorValue);body.appendChild(row);
    });
    details.appendChild(body);holder.appendChild(details);
  });
}

const capacityNutrientDefinitions = [
  ["energy","Energy","energy_kcal_per_year","energy_requirement_kcal_per_day",false],
  ["protein","Protein","protein_kg_per_year","protein_requirement_g_per_day",true],
  ["fat","Fat","fat_kg_per_year","fat_requirement_g_per_day",true],
  ["fibre","Fibre","fibre_kg_per_year","fibre_requirement_g_per_day",true],
  ["animal_derived_protein","Animal-derived protein","animal_derived_protein_kg_per_year","animal_derived_protein_requirement_g_per_day",true],
];

function carryingCapacityForCell(index) {
  const c=materializeCell(index), catalog=state.world.carrying_capacity_catalog;
  const species=catalog.species[state.capacitySpecies], scenario=catalog.scenarios[state.capacityScenario], technology=catalog.technologies[state.capacityTechnology];
  const usableLand=modelLandCell(c)?state.world.cell_width_km*state.world.cell_height_km:0;
  const production=[];
  const totals={energy_kcal_per_year:0,protein_kg_per_year:0,fat_kg_per_year:0,fibre_kg_per_year:0,animal_derived_protein_kg_per_year:0};
  let laborHours=0;
  const allocationEntries=Object.keys(scenario.land_class_allocation_fraction||{}).length
    ? Object.entries(scenario.land_class_allocation_fraction).flatMap(([landClass,allocations])=>Object.entries(allocations).map(([systemId,allocation])=>[systemId,allocation,landClass]))
    : Object.entries(scenario.land_allocation_fraction).map(([systemId,allocation])=>[systemId,allocation,null]);
  allocationEntries.forEach(([systemId,allocation,landClass])=>{
    const system=catalog.production_systems[systemId], food=catalog.foods[system.output_food_id], prefix=foodPotentialPrefix(systemId);
    const capabilityEntries=Object.entries(system.land_capability_weights||{all_usable:1});
    const compatibleFraction=landClass
      ? (c[`land_capability_${landClass}_fraction`]||0)*(system.land_capability_weights[landClass]||0)
      : capabilityEntries.reduce((total,[name,weight])=>total+weight*(name==="all_usable"?(usableLand?1:0):(c[`land_capability_${name}_fraction`]||0)),0);
    const areaHa=state.world.cell_width_km*state.world.cell_height_km*compatibleFraction*100*allocation, baseYield=c[`${prefix}_yield_kg_per_ha_year`], realizedYield=baseYield*technology.yield_multiplier_by_system[systemId], grossFood=realizedYield*areaHa;
    const conversionFraction=system.conversion_output_mass_fraction||1, conversionInput=system.conversion_input_food_id?grossFood/conversionFraction:grossFood, conversionLoss=conversionInput-grossFood;
    const processing=Math.min(1,system.processing_survival*technology.processing_survival_multiplier), storage=Math.min(1,system.storage_survival*technology.storage_survival_multiplier);
    const edibleBeforeProcessing=grossFood*system.edible_fraction, afterProcessing=edibleBeforeProcessing*processing, edibleFood=afterProcessing*storage, digestibility=species.food_digestibility[food.id];
    const usable={energy_kcal_per_year:edibleFood*food.energy_kcal_per_edible_kg*digestibility,protein_kg_per_year:edibleFood*food.protein_kg_per_edible_kg*digestibility,fat_kg_per_year:edibleFood*food.fat_kg_per_edible_kg*digestibility,fibre_kg_per_year:edibleFood*food.fibre_kg_per_edible_kg*digestibility,animal_derived_protein_kg_per_year:food.is_animal_derived?edibleFood*food.protein_kg_per_edible_kg*digestibility:0};
    Object.keys(totals).forEach(key=>totals[key]+=usable[key]);
    const factorValues=Object.fromEntries(Object.keys(suitabilityLabels).map(name=>[name,c[`${prefix}_${name}_suitability`]])), minimum=Math.min(...Object.values(factorValues));
    const limitingEnvironment=Object.keys(factorValues).filter(name=>Math.abs(factorValues[name]-minimum)<=Math.max(1e-12,1e-9*Math.max(Math.abs(factorValues[name]),Math.abs(minimum))));
    const labor=areaHa*system.labor_hours_per_ha_year*technology.labor_multiplier_by_system[systemId];laborHours+=labor;
    production.push({systemId,system,food,allocation,landClass,compatibleFraction,areaHa,realizedYield,grossFood,conversionFraction,conversionInput,conversionLoss,edibleFood,digestibility,processing,storage,usable,environmentFactor:minimum,limitingEnvironment,labor});
  });
  const capacities={};
  capacityNutrientDefinitions.forEach(([id,,totalKey,requirementKey,grams])=>{const requirement=species[requirementKey];capacities[id]=requirement===0?null:totals[totalKey]/(requirement*365/(grams?1000:1));});
  const binding=Object.entries(capacities).filter(([,value])=>value!==null), population=Math.min(...binding.map(([,value])=>value));
  const limiting=binding.filter(([,value])=>Math.abs(value-population)<=Math.max(1e-12,1e-9*Math.max(Math.abs(value),Math.abs(population)))).map(([name])=>name);
  let warning="Food ceiling only";
  if(usableLand===0)warning="Marine production is not implemented";else if(production.every(item=>item.grossFood===0))warning="The scenario produces no food here";else if(population===0)warning="The selected foods are nutritionally infeasible";
  return {c,catalog,species,scenario,technology,usableLand,production,totals,capacities,population,limiting,laborHours,warning};
}

function compactNumber(value,digits=1) { return Number.isFinite(value)?value.toLocaleString(undefined,{maximumFractionDigits:digits}):"—"; }

function renderCapacity() {
  if(!state.world?.carrying_capacity_catalog)return;
  const empty=state.selectedIndex===null;$("capacityEmpty").hidden=!empty;$("capacityResults").hidden=empty;
  if(empty){$("capacityCellLabel").textContent="Select a world cell to begin.";return;}
  const result=carryingCapacityForCell(state.selectedIndex), c=result.c;
  $("capacityCellLabel").textContent=`Cell ${c.x_index}, ${c.y_index} · ${c.world_x_km.toFixed(0)} km E · ${c.world_y_km.toFixed(0)} km S · ${climateLabel(c)}`;
  $("capacityPopulation").textContent=Math.floor(result.population).toLocaleString();
  $("capacityPopulationDetail").textContent=`${compactNumber(result.population,1)} fractional people across ${compactNumber(result.usableLand,0)} km² usable land`;
  $("capacityDensity").textContent=result.usableLand?compactNumber(result.population/result.usableLand,1):"0";
  $("capacityLimiting").textContent=result.limiting.map(humanize).join(" + ");$("capacityWarning").textContent=result.warning;
  $("capacityLabor").textContent=result.population?compactNumber(result.laborHours/result.population,0):"—";
  const allocatedArea=result.production.reduce((sum,item)=>sum+item.areaHa/100,0);
  $("capacityAllocatedLand").textContent=`${compactNumber(allocatedArea,1)} km² allocated on compatible land`;
  $("capacityCalibration").textContent=`${result.catalog.calibration_status[0].toUpperCase()+result.catalog.calibration_status.slice(1)} values · ${result.technology.name}`;
  const nutrientHolder=$("capacityNutrients");nutrientHolder.replaceChildren();const finite=Object.values(result.capacities).filter(value=>value!==null), maximum=Math.max(...finite,1);
  capacityNutrientDefinitions.forEach(([id,label,totalKey])=>{const value=result.capacities[id],row=document.createElement("div");row.className=`capacity-nutrient${result.limiting.includes(id)?" limiting":""}`;const heading=document.createElement("div");heading.innerHTML=`<span>${escapeHtml(label)}</span><strong>${value===null?"Non-binding":`${compactNumber(value,1)} people`}</strong>`;const track=document.createElement("div");track.className="capacity-track";const bar=document.createElement("i");bar.style.width=`${value===null?100:Math.max(2,value/maximum*100)}%`;track.appendChild(bar);const total=document.createElement("small"),unit=totalKey==="energy_kcal_per_year"?"kcal/year":"kg/year";total.textContent=`${compactNumber(result.totals[totalKey],totalKey==="energy_kcal_per_year"?0:1)} ${unit} usable`;row.append(heading,track,total);nutrientHolder.appendChild(row);});
  const productionHolder=$("capacityProduction");productionHolder.replaceChildren();
  result.production.forEach(item=>{const card=document.createElement("article");card.className="capacity-production-card";const landClasses=item.landClass?humanize(item.landClass):Object.keys(item.system.land_capability_weights||{all_usable:1}).map(humanize).join(" + "),conversion=item.system.conversion_input_food_id?`<div><dt>Biomass conversion</dt><dd>${Math.round(item.conversionFraction*100)}% · ${compactNumber(item.conversionInput,0)} kg input → ${compactNumber(item.grossFood,0)} kg output</dd></div>`:"";card.innerHTML=`<div class="capacity-production-head"><div><span>${escapeHtml(item.system.name)}</span><small>${Math.round(item.allocation*100)}% of ${escapeHtml(landClasses)} · ${compactNumber(item.areaHa,0)} ha</small></div><strong>${compactNumber(item.realizedYield,0)}<small> kg/ha/yr</small></strong></div><div class="capacity-flow"><span><small>Gross output</small><strong>${compactNumber(item.grossFood,0)} kg</strong></span><i>→</i><span><small>Edible after losses</small><strong>${compactNumber(item.edibleFood,0)} kg</strong></span><i>→</i><span><small>${escapeHtml(result.species.name)}-usable energy</small><strong>${compactNumber(item.usable.energy_kcal_per_year,0)} kcal</strong></span></div><dl><div><dt>Compatible cell area</dt><dd>${Math.round(item.compatibleFraction*100)}%</dd></div>${conversion}<div><dt>Environmental potential</dt><dd>${Math.round(item.environmentFactor*100)}% · ${escapeHtml(item.limitingEnvironment.map(humanize).join(", "))}</dd></div><div><dt>Processing / storage survival</dt><dd>${Math.round(item.processing*100)}% / ${Math.round(item.storage*100)}%</dd></div><div><dt>Species digestibility</dt><dd>${Math.round(item.digestibility*100)}%</dd></div><div><dt>Annual labor</dt><dd>${compactNumber(item.labor,0)} hours</dd></div></dl>`;productionHolder.appendChild(card);});
}

function populateCapacityControls() {
  const catalog=state.world.carrying_capacity_catalog;
  const populate=(id,records,current)=>{const select=$(id);select.replaceChildren();Object.entries(records).forEach(([key,value])=>{const option=document.createElement("option");option.value=key;option.textContent=value.name;option.selected=key===current;select.appendChild(option);});};
  populate("capacitySpecies",catalog.species,state.capacitySpecies);populate("capacityScenario",catalog.scenarios,state.capacityScenario);populate("capacityTechnology",catalog.technologies,state.capacityTechnology);
}

function settlementProductionLedger(index) {
  const c=materializeCell(index),catalog=state.world.carrying_capacity_catalog,scenario=catalog.scenarios[state.settlementScenario],technology=catalog.technologies[state.settlementTechnology],cellArea=state.world.cell_width_km*state.world.cell_height_km;
  const terrestrial=modelLandCell(c),flows=[],unusedLand={};
  state.world.land_capability_names.forEach(name=>unusedLand[name]=cellArea*(c[`land_capability_${name}_fraction`]||0));
  const allocations=Object.keys(scenario.land_class_allocation_fraction||{}).length
    ? Object.entries(scenario.land_class_allocation_fraction).flatMap(([landClass,values])=>Object.entries(values).map(([systemId,fraction])=>[systemId,fraction,landClass]))
    : Object.entries(scenario.land_allocation_fraction).map(([systemId,fraction])=>[systemId,fraction,null]);
  allocations.forEach(([systemId,fraction,landClass])=>{
    const system=catalog.production_systems[systemId],food=catalog.foods[system.output_food_id],prefix=foodPotentialPrefix(systemId);
    const compatible=landClass
      ? cellArea*(c[`land_capability_${landClass}_fraction`]||0)*(system.land_capability_weights[landClass]||0)
      : cellArea*Object.entries(system.land_capability_weights).reduce((sum,[name,weight])=>sum+weight*(name==="all_usable"?(terrestrial?1:0):(c[`land_capability_${name}_fraction`]||0)),0);
    const allocatedArea=compatible*fraction,grossOutput=(c[`${prefix}_yield_kg_per_ha_year`]||0)*technology.yield_multiplier_by_system[systemId]*allocatedArea*100;
    const grossInput=system.conversion_input_food_id?grossOutput/system.conversion_output_mass_fraction:grossOutput,processing=Math.min(1,system.processing_survival*technology.processing_survival_multiplier),storage=Math.min(1,system.storage_survival*technology.storage_survival_multiplier),edibleBefore=grossOutput*system.edible_fraction,afterProcessing=edibleBefore*processing,edible=afterProcessing*storage;
    flows.push({systemId,name:system.name,domain:"Terrestrial",landClass,foodId:food.id,allocation:fraction,sourceArea:landClass?cellArea*(c[`land_capability_${landClass}_fraction`]||0):compatible,allocatedArea,grossInput,grossOutput,conversionLoss:grossInput-grossOutput,inedibleLoss:grossOutput-edibleBefore,processingLoss:edibleBefore-afterProcessing,storageLoss:afterProcessing-edible,edible,labor:allocatedArea*100*system.labor_hours_per_ha_year*technology.labor_multiplier_by_system[systemId]});
    if(landClass)unusedLand[landClass]=Math.max(0,(unusedLand[landClass]||0)-allocatedArea);
  });
  if(terrestrial) {
    const fishing=catalog.fishing||{edible_fraction:.78,processing_survival:.9,storage_survival:.64,labor_hours_per_kg_catch:.75};
    [["lake",c.lake_fishing_entitlement_kg_per_year||0],["coastal",c.coastal_fishing_entitlement_kg_per_year||0],["river",c.river_fishing_entitlement_kg_per_year||0]].forEach(([kind,entitlement])=>{
      if(entitlement<=0)return;const systemId=`${kind}_fishing`,efficiency=(technology.aquatic_yield_multiplier_by_system||{})[systemId]??1,laborMultiplier=(technology.aquatic_labor_multiplier_by_system||{})[systemId]??1,grossOutput=entitlement*efficiency,processing=Math.min(1,fishing.processing_survival*technology.processing_survival_multiplier),storage=Math.min(1,fishing.storage_survival*technology.storage_survival_multiplier),edibleBefore=grossOutput*fishing.edible_fraction,afterProcessing=edibleBefore*processing,edible=afterProcessing*storage,laborCost=kind==="river"?(fishing.river_labor_hours_per_kg_catch??.9):fishing.labor_hours_per_kg_catch;
      flows.push({systemId,name:`${humanize(kind)} fishing`,domain:"Aquatic",landClass:null,foodId:"food.fish",allocation:efficiency,sourceArea:0,allocatedArea:0,grossInput:grossOutput,grossOutput,conversionLoss:0,inedibleLoss:grossOutput-edibleBefore,processingLoss:edibleBefore-afterProcessing,storageLoss:afterProcessing-edible,edible,labor:grossOutput*laborCost*laborMultiplier,unusedAquatic:entitlement-grossOutput});
    });
  }
  const supply={},losses={conversion:0,inedible:0,processing:0,storage:0};let labor=0;
  flows.forEach(flow=>{supply[flow.foodId]=(supply[flow.foodId]||0)+flow.edible;losses.conversion+=flow.conversionLoss;losses.inedible+=flow.inedibleLoss;losses.processing+=flow.processingLoss;losses.storage+=flow.storageLoss;labor+=flow.labor;});
  return {c,catalog,scenario,technology,cellArea,terrestrial,flows,unusedLand,supply,losses,labor};
}

function simplexMaximize(a,b,c) {
  const rows=a.length,variables=c.length,width=variables+rows+1,tableau=Array.from({length:rows+1},()=>Array(width).fill(0)),basis=Array.from({length:rows},(_,i)=>variables+i),epsilon=1e-10;
  for(let row=0;row<rows;row++){for(let col=0;col<variables;col++)tableau[row][col]=a[row][col];tableau[row][variables+row]=1;tableau[row][width-1]=b[row];}
  c.forEach((value,col)=>tableau[rows][col]=-value);
  for(let iteration=0;iteration<10000;iteration++){
    const entering=tableau[rows].slice(0,-1).findIndex(value=>value < -epsilon);
    if(entering<0){const solution=Array(variables).fill(0);basis.forEach((basic,row)=>{if(basic<variables)solution[basic]=Math.max(0,tableau[row][width-1]);});return {value:tableau[rows][width-1],solution};}
    const candidates=[];for(let row=0;row<rows;row++)if(tableau[row][entering]>epsilon)candidates.push([tableau[row][width-1]/tableau[row][entering],basis[row],row]);
    if(!candidates.length)throw Error("Settlement allocation is unbounded");candidates.sort((left,right)=>left[0]-right[0]||left[1]-right[1]);const leaving=candidates[0][2],pivot=tableau[leaving][entering];tableau[leaving]=tableau[leaving].map(value=>value/pivot);
    for(let row=0;row<=rows;row++){if(row===leaving)continue;const factor=tableau[row][entering];if(Math.abs(factor)>epsilon)tableau[row]=tableau[row].map((value,col)=>value-factor*tableau[leaving][col]);}basis[leaving]=entering;
  }
  throw Error("Settlement allocation did not converge");
}

function settlementFoodNutrient(food,nutrient) {
  if(nutrient==="energy")return food.energy_kcal_per_edible_kg;
  if(nutrient==="protein")return food.protein_kg_per_edible_kg;
  if(nutrient==="fat")return food.fat_kg_per_edible_kg;
  if(nutrient==="fibre")return food.fibre_kg_per_edible_kg;
  return food.is_animal_derived?food.protein_kg_per_edible_kg:0;
}

function settlementRequirement(species,nutrient) {
  const values={energy:species.energy_requirement_kcal_per_day,protein:species.protein_requirement_g_per_day/1000,fat:species.fat_requirement_g_per_day/1000,fibre:species.fibre_requirement_g_per_day/1000,animal_derived_protein:species.animal_derived_protein_requirement_g_per_day/1000};return values[nutrient]*365;
}

function evaluateSettlementInBrowser(ledger,mix) {
  const speciesIds=Object.keys(mix).filter(id=>mix[id]>0).sort(),foodIds=Object.keys(ledger.supply).filter(id=>ledger.supply[id]>0).sort(),nutrients=["energy","protein","fat","fibre","animal_derived_protein"],variables=speciesIds.flatMap(speciesId=>foodIds.map(foodId=>[speciesId,foodId])),populationIndex=variables.length,count=populationIndex+1,a=[],b=[];
  const laborCapacityPerPerson=2000,laborRate={};foodIds.forEach(foodId=>{const matching=ledger.flows.filter(flow=>flow.foodId===foodId),edible=matching.reduce((sum,flow)=>sum+flow.edible,0);laborRate[foodId]=edible?matching.reduce((sum,flow)=>sum+flow.labor,0)/edible:0;});
  foodIds.forEach(foodId=>{const row=Array(count).fill(0);variables.forEach((entry,index)=>{if(entry[1]===foodId)row[index]=1;});a.push(row);b.push(ledger.supply[foodId]);});
  speciesIds.forEach(speciesId=>{const species=ledger.catalog.species[speciesId];nutrients.forEach(nutrient=>{const requirement=settlementRequirement(species,nutrient);if(requirement<=0)return;const row=Array(count).fill(0);variables.forEach(([owner,foodId],index)=>{if(owner===speciesId)row[index]=-settlementFoodNutrient(ledger.catalog.foods[foodId],nutrient)*(species.food_digestibility[foodId]||0);});row[populationIndex]=requirement*mix[speciesId];a.push(row);b.push(0);});});
  const laborRow=Array(count).fill(0);variables.forEach(([,foodId],index)=>laborRow[index]=laborRate[foodId]||0);laborRow[populationIndex]=-laborCapacityPerPerson;a.push(laborRow);b.push(0);
  if(!a.length)return {population:0,allocation:{},unused:{},bindingNutrients:[],bindingFoods:[],activeLabor:0,laborCapacity:0,laborCapacityUtilization:null};const primaryObjective=Array(count).fill(0);primaryObjective[populationIndex]=1;const primary=simplexMaximize(a,b,primaryObjective),primaryPopulation=Math.max(0,primary.solution[populationIndex]),objective=Array(count).fill(0),potentialLabor=Math.max(ledger.labor,1);variables.forEach(([,foodId],index)=>objective[index]=-((laborRate[foodId]||0)/potentialLabor+.001/ledger.supply[foodId]));objective[populationIndex]=1e6;const secondary=simplexMaximize(a,b,objective),secondaryPopulation=Math.max(0,secondary.solution[populationIndex]),solved=Math.abs(secondaryPopulation-primaryPopulation)<=Math.max(1e-6,primaryPopulation*1e-9)?secondary:primary,population=Math.max(0,solved.solution[populationIndex]),allocation={};speciesIds.forEach(id=>allocation[id]={});variables.forEach(([speciesId,foodId],index)=>allocation[speciesId][foodId]=Math.max(0,solved.solution[index]));
  const unused={},bindingFoods=[];foodIds.forEach(foodId=>{const used=speciesIds.reduce((sum,id)=>sum+(allocation[id][foodId]||0),0);unused[foodId]=Math.max(0,ledger.supply[foodId]-used);if(unused[foodId]<1e-7)bindingFoods.push(foodId);});
  const bindingNutrients=[];speciesIds.forEach(speciesId=>{const species=ledger.catalog.species[speciesId];nutrients.forEach(nutrient=>{const requirement=settlementRequirement(species,nutrient);if(requirement<=0)return;const total=foodIds.reduce((sum,foodId)=>sum+(allocation[speciesId][foodId]||0)*(species.food_digestibility[foodId]||0)*settlementFoodNutrient(ledger.catalog.foods[foodId],nutrient),0),target=requirement*mix[speciesId]*population;if(Math.abs(total-target)<=Math.max(1e-7,Math.abs(target)*1e-8))bindingNutrients.push(`${speciesId}:${nutrient}`);});});
  const activeLabor=variables.reduce((sum,[speciesId,foodId])=>sum+(allocation[speciesId][foodId]||0)*(laborRate[foodId]||0),0),laborCapacity=population*laborCapacityPerPerson;
  return {population,allocation,unused,bindingNutrients,bindingFoods,speciesIds,activeLabor,laborCapacity,laborCapacityUtilization:laborCapacity?activeLabor/laborCapacity:null};
}

function renderSettlement() {
  if(!state.world?.carrying_capacity_catalog)return;const empty=state.selectedIndex===null;$("settlementEmpty").hidden=!empty;$("settlementResults").hidden=empty;if(empty){$("settlementCellLabel").textContent="Select a world cell to begin.";return;}
  const ledger=settlementProductionLedger(state.selectedIndex),totalPercent=Object.values(state.settlementMix).reduce((sum,value)=>sum+value,0),valid=Math.abs(totalPercent-100)<1e-9&&Object.values(state.settlementMix).some(value=>value>0)&&Object.values(state.settlementMix).every(value=>value>=0);$("settlementMixTotal").textContent=`${compactNumber(totalPercent,1)}% total`;$("settlementMixTotal").style.color=valid?"":"#e1ab91";$("settlementInvalid").hidden=valid;
  const c=ledger.c;$("settlementCellLabel").textContent=`Cell ${c.x_index}, ${c.y_index} · ${c.world_x_km.toFixed(0)} km E · ${c.world_y_km.toFixed(0)} km S · ${ledger.terrestrial?climateLabel(c):"open water"}`;
  if(!valid){$("settlementPopulation").textContent="—";return;}const mix=Object.fromEntries(Object.entries(state.settlementMix).map(([id,value])=>[id,value/100])),result=evaluateSettlementInBrowser(ledger,mix),population=result.population,totalSupply=Object.values(ledger.supply).reduce((a,b)=>a+b,0),totalUnused=Object.values(result.unused).reduce((a,b)=>a+b,0),binding=result.bindingNutrients.map(item=>{const [species,nutrient]=item.split(":");return `${ledger.catalog.species[species].name} ${humanize(nutrient)}`;});
  $("settlementPopulation").textContent=Math.floor(population).toLocaleString();$("settlementPopulationDetail").textContent=`${compactNumber(population,1)} people · fixed requested composition`;$("settlementBinding").textContent=binding.length?binding.slice(0,2).join(" + "):"No positive capacity";$("settlementWarning").textContent=population?`${result.bindingFoods.length} food stream${result.bindingFoods.length===1?"":"s"} fully allocated · ${compactNumber((result.laborCapacityUtilization||0)*100,1)}% labor capacity used`:"This composition is nutritionally or labor infeasible here";$("settlementUtilization").textContent=totalSupply?`${compactNumber((totalSupply-totalUnused)/totalSupply*100,1)}%`:"0%";$("settlementLabor").textContent=population?compactNumber(result.activeLabor/population,0):"—";
  const speciesHolder=$("settlementPopulationBySpecies");speciesHolder.replaceChildren();result.speciesIds.forEach(speciesId=>{const species=ledger.catalog.species[speciesId],card=document.createElement("div");card.className="capacity-nutrient";card.innerHTML=`<div><span>${escapeHtml(species.name)}</span><strong>${compactNumber(population*mix[speciesId],1)} people</strong></div><div class="capacity-track"><i style="width:${mix[speciesId]*100}%"></i></div><small>${compactNumber(mix[speciesId]*100,1)}% fixed share</small>`;speciesHolder.appendChild(card);});
  const activeFoods=Object.keys(ledger.supply).filter(foodId=>ledger.supply[foodId]>0),foodHolder=$("settlementFoods");foodHolder.innerHTML=`<table><thead><tr><th>Food</th><th>Supply kg</th>${result.speciesIds.map(id=>`<th>${escapeHtml(ledger.catalog.species[id].name)} kg</th>`).join("")}<th>Unused kg</th></tr></thead><tbody>${activeFoods.map(foodId=>`<tr><td>${escapeHtml(ledger.catalog.foods[foodId].name)}</td><td>${compactNumber(ledger.supply[foodId],1)}</td>${result.speciesIds.map(id=>`<td>${compactNumber(result.allocation[id][foodId]||0,1)}</td>`).join("")}<td class="unused">${compactNumber(result.unused[foodId]||0,1)}</td></tr>`).join("")||`<tr><td colspan="4">No food production in this cell.</td></tr>`}</tbody></table>`;$("settlementFoodSummary").textContent=`${compactNumber(totalSupply,0)} kg stored edible supply`;
  const flowHolder=$("settlementFlows");flowHolder.replaceChildren();ledger.flows.filter(flow=>flow.grossOutput>0).forEach(flow=>{const card=document.createElement("article");card.className="capacity-production-card";card.innerHTML=`<div class="capacity-production-head"><div><span>${escapeHtml(flow.name)}</span><small>${escapeHtml(flow.domain)}${flow.landClass?` · ${escapeHtml(humanize(flow.landClass))}`:""}</small></div><strong>${compactNumber(flow.edible,0)}<small> edible kg/yr</small></strong></div><div class="capacity-flow"><span><small>Gross input</small><strong>${compactNumber(flow.grossInput,0)} kg</strong></span><i>→</i><span><small>Gross output</small><strong>${compactNumber(flow.grossOutput,0)} kg</strong></span><i>→</i><span><small>After processing & storage</small><strong>${compactNumber(flow.edible,0)} kg</strong></span></div><dl><div><dt>Conversion loss</dt><dd>${compactNumber(flow.conversionLoss,0)} kg</dd></div><div><dt>Processing + storage loss</dt><dd>${compactNumber(flow.processingLoss+flow.storageLoss,0)} kg</dd></div><div><dt>Annual labor</dt><dd>${compactNumber(flow.labor,0)} hours</dd></div></dl>`;flowHolder.appendChild(card);});
  $("settlementResourceSummary").textContent=`${ledger.flows.filter(flow=>flow.domain==="Aquatic"&&flow.grossOutput>0).length?"Aquatic access present":"No aquatic access"} · ${ledger.flows.length} flows`;const fillDl=(id,values,suffix)=>{$(id).innerHTML=Object.entries(values).map(([name,value])=>`<div><dt>${escapeHtml(humanize(name))}</dt><dd>${compactNumber(value,1)} ${suffix}</dd></div>`).join("");};fillDl("settlementUnusedLand",ledger.unusedLand,"km²");fillDl("settlementLosses",ledger.losses,"kg");$("settlementInterpretation").textContent=population?`This portfolio supports ${compactNumber(population,1)} people while preserving the requested mix. ${totalUnused>0?`${compactNumber(totalUnused,0)} kg of stored food remains stranded by the binding nutritional allocation.`:"All stored food is allocated."}`:"At least one folk has a positive nutrient requirement that the available food streams cannot satisfy at the requested share.";
}

function allocateSettlementUnits(ids,totalUnits,weights={}) {
  if(!ids.length)return {};
  const weightTotal=ids.reduce((sum,id)=>sum+Math.max(0,weights[id]||0),0),shares=ids.map((id,index)=>{const raw=weightTotal?totalUnits*Math.max(0,weights[id]||0)/weightTotal:totalUnits/ids.length,units=Math.floor(raw);return {id,index,units,fraction:raw-units};}),assigned=shares.reduce((sum,item)=>sum+item.units,0);
  shares.sort((a,b)=>b.fraction-a.fraction||a.index-b.index);for(let i=0;i<totalUnits-assigned;i++)shares[i%shares.length].units+=1;
  return Object.fromEntries(shares.map(item=>[item.id,item.units]));
}

function setSettlementShare(speciesId,value) {
  if(!Number.isFinite(value))return;
  const ids=Object.keys(state.world.carrying_capacity_catalog.species),lockedOthers=ids.filter(id=>id!==speciesId&&state.settlementMixLocks.has(id)),adjustableOthers=ids.filter(id=>id!==speciesId&&!state.settlementMixLocks.has(id)),lockedUnits=lockedOthers.reduce((sum,id)=>sum+Math.round((state.settlementMix[id]||0)*10),0),availableUnits=Math.max(0,1000-lockedUnits);
  let requestedUnits=Math.max(0,Math.min(availableUnits,Math.round(value*10)));
  if(!adjustableOthers.length)requestedUnits=availableUnits;
  state.settlementMix[speciesId]=requestedUnits/10;
  const distributed=allocateSettlementUnits(adjustableOthers,availableUnits-requestedUnits,Object.fromEntries(adjustableOthers.map(id=>[id,Math.round((state.settlementMix[id]||0)*10)])));
  adjustableOthers.forEach(id=>state.settlementMix[id]=(distributed[id]||0)/10);
}

function equalizeSettlementMix() {
  const ids=Object.keys(state.world.carrying_capacity_catalog.species),adjustable=ids.filter(id=>!state.settlementMixLocks.has(id));if(!adjustable.length)return;
  const lockedUnits=ids.filter(id=>state.settlementMixLocks.has(id)).reduce((sum,id)=>sum+Math.round((state.settlementMix[id]||0)*10),0),distributed=allocateSettlementUnits(adjustable,Math.max(0,1000-lockedUnits));
  adjustable.forEach(id=>state.settlementMix[id]=(distributed[id]||0)/10);updateSettlementMixControls();renderSettlement();
}

function resetSettlementMix() {
  Object.keys(state.world.carrying_capacity_catalog.species).forEach(id=>state.settlementMix[id]=defaultSettlementMix[id]||0);state.settlementMixLocks.clear();updateSettlementMixControls();renderSettlement();
}

function displaySettlementShare(value) {const rounded=Math.round((value||0)*10)/10;return Number.isInteger(rounded)?rounded.toFixed(0):rounded.toFixed(1);}

function updateSettlementMixControls(activeSpeciesId=null) {
  const catalog=state.world.carrying_capacity_catalog,bar=$("settlementMixBar");bar.replaceChildren();const description=[];
  Object.entries(catalog.species).forEach(([speciesId,species],index)=>{const value=state.settlementMix[speciesId]||0,row=$("settlementMix").querySelector(`[data-species-id="${speciesId}"]`),input=row?.querySelector("input"),button=row?.querySelector("button");if(input){if(speciesId!==activeSpeciesId)input.value=displaySettlementShare(value);input.disabled=state.settlementMixLocks.has(speciesId);}if(button){const locked=state.settlementMixLocks.has(speciesId);button.textContent=locked?"Locked":"Lock";button.setAttribute("aria-pressed",String(locked));button.title=locked?`Unlock ${species.name}`:`Keep ${species.name} fixed while other shares change`;}
    if(value>0){const segment=document.createElement("i");segment.style.width=`${value}%`;segment.style.background=settlementMixColors[index%settlementMixColors.length];segment.title=`${species.name}: ${displaySettlementShare(value)}%`;bar.appendChild(segment);}description.push(`${species.name} ${displaySettlementShare(value)}%`);
  });bar.setAttribute("aria-label",description.join(", "));
}

function populateSettlementControls() {
  const catalog=state.world.carrying_capacity_catalog,populate=(id,records,current)=>{const select=$(id);select.replaceChildren();Object.entries(records).forEach(([key,value])=>{const option=document.createElement("option");option.value=key;option.textContent=value.name;option.selected=key===current;select.appendChild(option);});};populate("settlementScenario",catalog.scenarios,state.settlementScenario);populate("settlementTechnology",catalog.technologies,state.settlementTechnology);const holder=$("settlementMix");holder.replaceChildren();Object.entries(catalog.species).forEach(([speciesId,species])=>{if(!(speciesId in state.settlementMix))state.settlementMix[speciesId]=0;const row=document.createElement("div"),label=document.createElement("label"),name=document.createElement("span"),field=document.createElement("span"),input=document.createElement("input"),lock=document.createElement("button");row.className="settlement-mix-row";row.dataset.speciesId=speciesId;name.textContent=species.name;label.appendChild(name);field.className="settlement-mix-field";input.type="number";input.min="0";input.max="100";input.step="0.1";input.setAttribute("aria-label",`${species.name} percentage`);input.addEventListener("input",()=>{setSettlementShare(speciesId,Number(input.value));updateSettlementMixControls(speciesId);renderSettlement();});input.addEventListener("change",()=>updateSettlementMixControls());field.appendChild(input);label.appendChild(field);lock.type="button";lock.className="settlement-lock";lock.addEventListener("click",()=>{if(state.settlementMixLocks.has(speciesId))state.settlementMixLocks.delete(speciesId);else state.settlementMixLocks.add(speciesId);updateSettlementMixControls();});row.append(label,lock);holder.appendChild(row);});updateSettlementMixControls();
}

function renderSpeciesInspector(cell, biome) {
  if (!cell || !speciesCatalog) return;
  const realm=$("speciesRealm").value, report=SpeciesInspector.inspect(speciesCatalog,cell,realm,biome);
  $("biomeSubtype").textContent=report.hierarchy.subtype;
  $("biomeHabitats").textContent=report.hierarchy.habitats.length?`Possible habitat patches: ${report.hierarchy.habitats.join(" · ")}`:"No additional habitat patch identified at 25 km resolution";
  $("biomeIndicators").textContent=report.indicators.length?`Illustrative ${report.hierarchy.subtype} candidates: ${report.indicators.map(item=>item.name).join(" · ")}`:"No characteristic species identified by this coarse screen";
  const guild=$("speciesGuild").value, search=$("speciesSearch").value.trim().toLowerCase();
  const shown=report.results.filter(item=>(guild==="ALL"||item.guild===guild)&&(!search||`${item.name} ${item.role} ${item.resourceTags} ${item.id}`.toLowerCase().includes(search)));
  $("speciesCount").textContent=`${shown.length} climate candidates${realm==="UNASSIGNED"?" across unassigned realms":" in this realm scenario"} · showing ${Math.min(shown.length,30)} ranked matches`;
  const list=$("speciesResults");list.replaceChildren();
  for(const item of shown.slice(0,30)){
    const details=document.createElement("details"),summary=document.createElement("summary"),meta=document.createElement("small"),notes=document.createElement("p"),limits=document.createElement("p");
    details.className="species-result";summary.textContent=`${item.name} · ${item.score.toFixed(2)}`;
    meta.textContent=`${item.guild.replaceAll("_"," ")} · ${item.id} · ${item.role}`;summary.appendChild(meta);
    notes.textContent=item.notes;limits.textContent=item.flags.length?`Unresolved: ${item.flags.join("; ")}`:"Broad habitat screen passes; local presence remains unresolved.";
    details.append(summary,notes,limits);list.appendChild(details);
  }
}

function inspectCell(index) {
  const c=materializeCell(index);
  if(!c)return; state.selectedCentreId=null;state.selectedIndex=index; const p=state.world.plates[c.plate_id], b=c.nearest_boundary_id>=0?state.world.boundaries[c.nearest_boundary_id]:null;
  const selectedName=geographicName(state.selectedGeographicFeatureId);
  $("selectionKindLabel").textContent=selectedName?`SELECTED ${humanize(selectedName.kind).toUpperCase()}`:"SELECTED CELL";
  $("cellIntro").hidden=true; $("cellDetails").hidden=false; $("cellTitle").textContent=selectedName?selectedName.endonym:`${c.world_x_km.toFixed(0)} km E · ${c.world_y_km.toFixed(0)} km S`;
  renderFeatureNames(c);
  $("finalElevation").textContent=elevationPosition(c.elevation_m); $("landState").textContent=`${Math.round(c.elevation_m).toLocaleString()} m elevation · ${state.seaLevel===state.world.sea_level_m?["ocean","lake","land"][c.surface_class_code]:c.elevation_m>=state.seaLevel?"above":"below"} ${state.seaLevel===state.world.sea_level_m?"in the model":"the displayed sea level"}`;
  $("worldCoords").textContent=`${c.world_x_km.toFixed(1)}, ${c.world_y_km.toFixed(1)} km`; $("gridCoords").textContent=`${c.x_index}, ${c.y_index}`; $("plateId").textContent=`Plate ${p.id}`;
  const seaAccess=[];
  if(c.surface_class_code===2){for(const [dx,dy] of [[-1,0],[1,0],[0,-1],[0,1]]){const nx=(c.x_index+dx+state.world.grid_width)%state.world.grid_width,ny=c.y_index+dy;if(ny>=0&&ny<state.world.grid_height&&state.world.cell_columns.surface_class_code[ny*state.world.grid_width+nx]===0)seaAccess.push(`(${nx}, ${ny})`);}}
  $("sailingCoastAccess").textContent=seaAccess.length?`${seaAccess.length} adjacent ocean cell${seaAccess.length===1?"":"s"}: ${seaAccess.join(", ")}. Sheltered harbour opportunity ${(c.resource_potential_sheltered_harbour||0).toFixed(2)}. Routes use the sailing opportunity layer.`:"No direct ocean-cell access in the generated world.";
  $("plateMotion").textContent=`${p.motion_x>=0?"+":""}${p.motion_x.toFixed(2)}, ${p.motion_y>=0?"+":""}${p.motion_y.toFixed(2)}`; $("crustType").textContent=c.crust[0].toUpperCase()+c.crust.slice(1);
  $("baseElevation").textContent=signed(c.base_elevation_m); $("tectonicEffect").textContent=signed(c.tectonic_effect_m); $("regionalVariation").textContent=signed(c.regional_variation_m); $("terrainDetail").textContent=signed(c.terrain_detail_m);
  const terrain=terrainDiagnostics(c);$("neighbourhoodRelief").textContent=`${Math.round(terrain.relief).toLocaleString()} m`;$("steepestDescent").textContent=terrain.direction||"No lower neighbouring cell";$("coarseDownhillSlope").textContent=`${terrain.slope.toFixed(1)} m/km`;
  $("boundaryType").textContent=b?b.type:"None nearby"; $("boundaryPlates").textContent=b?`Plate ${b.plate_a} / Plate ${b.plate_b}`:"Outside tectonic influence radius";
  $("climateDescription").parentElement.classList.toggle("precipitation-active",state.layer==="precipitation");
  if(state.layer==="precipitation"){
    $("climateCardLabel").textContent="ANNUAL PRECIPITATION";
    $("climateDescription").textContent=`${Math.round(c.annual_precipitation_mm).toLocaleString()} mm in a typical model year`;
    $("climateSummary").textContent="Estimated water reaching this cell from the atmosphere; the model does not distinguish rain from snow.";
  }else{
    $("climateCardLabel").textContent="COARSE CLIMATE";
    $("climateDescription").textContent=climateLabel(c); $("climateSummary").textContent=`${c.annual_temperature_c.toFixed(1)} °C annual mean · ${Math.round(c.annual_precipitation_mm).toLocaleString()} mm/year`;
  }
  $("latitude").textContent=`${Math.abs(c.latitude_deg).toFixed(1)}° ${c.latitude_deg>=0?"N":"S"}`; $("temperatureRange").textContent=`±${c.seasonal_temperature_amplitude_c.toFixed(1)} °C`;
  $("continentality").textContent=oceanDistanceBand(c); $("prevailingWind").textContent=`${compass(c.wind_x,c.wind_y)} (${c.wind_x.toFixed(2)}, ${c.wind_y.toFixed(2)})`;
  $("latitudeTemperature").textContent=`${c.temperature_latitude_c.toFixed(1)} °C`; $("elevationCooling").textContent=signedDegrees(c.temperature_elevation_effect_c); $("oceanModeration").textContent=signedDegrees(c.temperature_ocean_effect_c);
  $("backgroundPrecipitation").textContent=`${Math.round(c.background_precipitation_mm).toLocaleString()} mm`; $("orographicPrecipitation").textContent=`+${Math.round(c.orographic_precipitation_mm).toLocaleString()} mm`;
  const ocean=modelOceanCell(c), river=c.river_segment_id>=0, lake=c.lake_id>=0?state.world.lakes[c.lake_id]:null;
  $("hydrologyFeature").textContent=ocean?"Ocean outlet":c.lake_id>=0?`Lake ${c.lake_id}`:river?`River segment ${c.river_segment_id}`:c.secondary_channel_area_km2>0?"Estimated smaller river channel":"Drainage outside mapped channels";
  $("hydrologySummary").textContent=ocean?"Land outlet flow is recorded on the adjacent land cell":lake?`${lake.max_depth_m.toFixed(1)} m maximum depth · ${Math.round(lake.area_km2).toLocaleString()} km²`:`${compactNumber(c.flow_accumulation_cells*state.world.cell_width_km*state.world.cell_height_km,0)} km² contributing land · includes this cell`;
  $("watershedId").textContent=c.watershed_id>=0?`Basin ${c.watershed_id}`:"Ocean";
  const area=c.flow_accumulation_cells*state.world.cell_width_km*state.world.cell_height_km;
  $("upstreamArea").textContent=`${Math.round(area).toLocaleString()} km²`;
  $("discharge").textContent=ocean?"Not calculated in ocean":`${c.discharge_m3_s.toLocaleString(undefined,{maximumFractionDigits:1})} m³/s annual mean`;
  $("seasonalFlowRegime").textContent=ocean?"Not applicable in ocean":c.discharge_m3_s>0?`wettest ${c.high_flow_ratio.toFixed(2)}× mean · driest ${c.low_flow_ratio.toFixed(2)}× mean · ${flowReliabilityText(c)}`:"No modelled flow — ratios not applicable";
  $("streamOrder").textContent=c.stream_order>0?`${c.stream_order}`:"—";
  $("riverFishingEntitlement").textContent=c.river_fishing_entitlement_kg_per_year>0?`${compactNumber(c.river_fishing_entitlement_kg_per_year,0)} kg/yr · ${c.river_fishing_reach_count||0} reach${c.river_fishing_reach_count===1?"":"es"}`:"None";
  $("secondaryRiverHabitat").textContent=modelOceanCell(c)?"Not applicable in ocean":c.lake_id>=0?"Lake water is represented separately":c.secondary_channel_area_km2>0?`${c.secondary_channel_area_km2.toFixed(3)} km² of water · ${c.secondary_channel_length_km.toFixed(1)} km × ${c.secondary_channel_width_m.toFixed(1)} m estimate; not a creek count`:"No qualifying channel estimated; smaller streams may exist";
  $("secondaryFishingEntitlement").textContent=c.secondary_river_fishing_entitlement_kg_per_year>0?`${compactNumber(c.secondary_river_fishing_entitlement_kg_per_year,0)} kg/yr`:"None";
  const geomorphicArea=c.geomorphic_floodplain_fraction*state.world.cell_width_km*state.world.cell_height_km;
  $("floodplainHabitat").textContent=c.geomorphic_floodplain_fraction>0?`${geomorphicArea.toFixed(1)} km² · ${(c.geomorphic_floodplain_fraction*100).toFixed(1)}% of cell`:"None";
  $("floodplainInundation").textContent=`${c.floodplain_aquatic_area_equivalent_km2.toFixed(2)} km²-year`;
  $("floodplainFishingEntitlement").textContent=c.floodplain_fishing_entitlement_kg_per_year>0?`${compactNumber(c.floodplain_fishing_entitlement_kg_per_year,0)} kg/yr`:"None";
  $("estuaryHabitat").textContent=c.estuary_id>=0?`Mouth ${c.estuary_id} · ${c.estuary_area_km2.toFixed(1)} km² estimated habitat`:"None";
  $("estuaryFishingEntitlement").textContent=c.estuary_fishing_entitlement_kg_per_year>0?`${compactNumber(c.estuary_fishing_entitlement_kg_per_year,0)} kg/yr`:"None";
  $("localRunoff").textContent=`${Math.round(c.local_runoff_mm).toLocaleString()} mm/year`;
  $("downstreamCell").textContent=c.downstream_x>=0?`${c.downstream_x}, ${c.downstream_y}`:"Outlet";
  const province=state.world.bedrock_provinces[c.bedrock_province_index], zone=c.tectonic_zone_index>=0?state.world.tectonic_zones[c.tectonic_zone_index]:null;
  const lithology=state.world.lithology_names[c.lithology_code], parent=state.world.parent_material_names[c.parent_material_code];
  $("lithologyName").textContent=humanize(lithology); $("geologySummary").textContent=`Fixed bedrock · ${c.slope_m_per_km.toFixed(1)} m/km slope`;
  $("geologyProvince").textContent=province.id; $("provinceOrigin").textContent=humanize(province.origin); $("provinceAge").textContent=`${Math.round(province.age_myr).toLocaleString()} million years`;
  $("tectonicSetting").textContent=zone?humanize(zone.setting):"Plate interior"; $("parentMaterial").textContent=surfaceMaterialLabel(parent);
  $("floodplainSoilInfluence").textContent=c.floodplain_soil_influence_fraction>0?`${(c.floodplain_soil_influence_fraction*100).toFixed(1)}% of cell blended toward floodplain alluvium`:"None";
  $("sedimentFlux").textContent=`${c.sediment_flux_index.toFixed(3)} / 1 · world-normalized incoming load`;
  $("rockProperties").textContent=`${Math.round(c.bedrock_hardness*100)}% / ${Math.round(c.chemical_weatherability*100)}%`;
  $("volcanicPotential").textContent=`${(c.volcanic_potential||0).toFixed(3)} / 1 · candidate setting, not an eruption`;
  $("hydrothermalPotential").textContent=`${(c.hydrothermal_potential||0).toFixed(3)} / 1 · candidate district, not a surveyed spring`;
  $("hydrothermalCauses").textContent=`${(c.hydrothermal_heat||0).toFixed(2)} / ${(c.hydrothermal_recharge||0).toFixed(2)} / ${(c.hydrothermal_circulation||0).toFixed(2)}`;
  const geoSites=[...(state.world.volcanism?.volcanic_systems||[]),...(state.world.volcanism?.hydrothermal_complexes||[])].filter(site=>site.x_index===c.x_index&&site.y_index===c.y_index);
  $("geologicalSites").textContent=geoSites.length?geoSites.map(site=>`${humanize(site.kind)} (${site.setting.replaceAll("_"," ")}; ${site.strength.toFixed(2)}): ${site.explanation}`).join(" · "):"No candidate site anchored in this cell";
  const insectSites=(state.world.ecological_features?.geothermal_candidates||[]).filter(site=>site.x_index===c.x_index&&site.y_index===c.y_index);
  $("lithothermesSite").textContent=insectSites.length?insectSites.map(site=>`${site.status.replaceAll("_"," ")} · ${site.complex_id} · ${site.explanation}`).join(" · "):"No hydrothermal colony candidate in this cell";
  $("surfaceProcesses").textContent=`${Math.round(c.erosion_potential*100)}% / ${Math.round(c.deposition_index*100)}%`;
  const soilName=state.world.soil_class_names[c.soil_class_code], noSoil=ocean;
  $("soilClass").textContent=humanize(soilName); $("soilSummary").textContent=noSoil?"No terrestrial mineral soil":`${c.soil_depth_m.toFixed(2)} m deep · pH ${c.soil_ph.toFixed(1)}`;
  $("soilTexture").textContent=noSoil?"—":`${Math.round(c.sand_fraction*100)} / ${Math.round(c.silt_fraction*100)} / ${Math.round(c.clay_fraction*100)}% sand/silt/clay`;
  $("soilCoarseFragments").textContent=noSoil?"—":`${(c.coarse_fragment_fraction*100).toFixed(1)}%`;
  $("soilPermeability").textContent=noSoil?"—":`${c.soil_permeability_mm_h.toFixed(1)} mm/hour`;
  $("soilErosionRisk").textContent=noSoil?"—":`${(c.soil_erosion_risk*100).toFixed(1)}% relative risk`;
  $("soilFertility").textContent=noSoil?"—":`${Math.round(c.mineral_nutrient_supply*100)}%`;
  $("soilDrainage").textContent=noSoil?"—":humanize(state.world.drainage_names[c.soil_drainage_code]);
  $("soilWaterCapacity").textContent=noSoil?"—":`${Math.round(c.available_water_capacity_mm).toLocaleString()} mm`;
  $("soilWaterStress").textContent=noSoil?"—":`${Math.round(c.waterlogging_fraction*100)}% / ${Math.round(c.soil_salinity*100)}%`;
  $("seasonalFloodExposure").textContent=noSoil?"—":c.seasonal_flood_exposure_fraction>0?`${(c.seasonal_flood_exposure_fraction*100).toFixed(2)}% cell-area-year · separate from waterlogging`:"None";
  $("carbonCapacity").textContent=noSoil?"—":`${c.carbon_storage_capacity_kg_m2.toFixed(1)} kg/m²`;
  const openWater=c.biome_code===0, biome=state.world.biome_names[c.biome_code];
  $("biomeName").textContent=humanize(biome); $("vegetationSummary").textContent=openWater?"No terrestrial vegetation":`${c.potential_productivity_kg_m2_year.toFixed(2)} kg/m²/year potential productivity`;
  renderSpeciesInspector(c,biome);
  $("growingSeason").textContent=openWater?"—":`${Math.round(c.growing_season_fraction*12)} months`;
  $("plantResources").textContent=openWater?"—":`${Math.round(c.vegetation_moisture_availability*100)}% moisture · ${Math.round(c.vegetation_nutrient_availability*100)}% nutrients`;
  $("growthFormCover").textContent=openWater?"—":`${Math.round(c.tree_cover_fraction*100)} / ${Math.round(c.shrub_cover_fraction*100)} / ${Math.round(c.grass_cover_fraction*100)}% tree/shrub/grass`;
  $("potentialBiomass").textContent=openWater?"—":`${c.potential_biomass_kg_m2.toFixed(1)} kg/m²`;
  $("flammability").textContent=openWater?"—":`${Math.round(c.vegetation_flammability*100)}%`;
  renderFoodPotential(c,ocean);
  renderResourcePotential(c);
  renderExplainability();
  updateMapLegend();
  draw();
  if(!$("atlasPanel").hidden) renderAtlas();
  if(!$("capacityPanel").hidden) renderCapacity();
  if(!$("settlementPanel").hidden) renderSettlement();
}

function clearRiverSelection(restorePrevious=false) {
  const previous=state.riverPreviousCellIndex;
  state.selectedRiverSegmentId=null;state.selectedRiverReachIndex=null;state.riverPreviousCellIndex=null;state.hoveredRiver=null;
  if(restorePrevious&&previous!==null)state.selectedIndex=previous;
  $("riverChooser").hidden=true;canvas.classList.remove("river-target");
}

function riverCellIndex(segment,reachIndex) {
  const cell=segment.cells[Math.min(segment.cells.length-1,Math.max(0,reachIndex+1))];
  return cell[1]*state.world.grid_width+cell[0];
}

function inspectRiver(hit) {
  const segment=riverSegmentById(hit.segmentId);if(!segment)return;
  state.selectedGeographicFeatureId=null;
  const previous=state.selectedRiverSegmentId===null?state.selectedIndex:state.riverPreviousCellIndex,index=riverCellIndex(segment,hit.reachIndex);
  if(state.selectedConnectionId!==null)clearConnectionSelection(false);
  inspectCell(index);
  state.selectedRiverSegmentId=segment.id;state.selectedRiverReachIndex=hit.reachIndex;state.riverPreviousCellIndex=previous;
  renderRiverInspector();draw();
}

function renderRiverInspector() {
  const segment=riverSegmentById(state.selectedRiverSegmentId);if(!segment)return;
  const reachIndex=state.selectedRiverReachIndex,cell=materializeCell(state.selectedIndex),from=segment.cells[reachIndex],to=segment.cells[reachIndex+1],nodeById=id=>state.world.river_nodes.find(node=>node.id===id),upstreamNode=nodeById(segment.upstream_node_id),downstreamNode=nodeById(segment.downstream_node_id);
  let dx=to[0]-from[0];if(dx>state.world.grid_width/2)dx-=state.world.grid_width;else if(dx<-state.world.grid_width/2)dx+=state.world.grid_width;const direction=compass(dx,to[1]-from[1]),upstreamArea=cell.flow_accumulation_cells*state.world.cell_width_km*state.world.cell_height_km;
  $("selectionKindLabel").textContent="SELECTED MODEL RIVER";$("cellTitle").textContent=`${geographicName(state.world.geographic_features?.river_by_segment[String(segment.id)])?.endonym||"River"} · segment ${segment.id}`;
  renderFeatureNames(cell,segment.id);
  $("riverDetails").innerHTML=`<div class="river-hero"><span>MAJOR RIVER SEGMENT</span><strong>${compactNumber(segment.mean_discharge_m3_s,1)} m³/s mean</strong><small>Coarse centerline through ${segment.cells.length} model cells · not surveyed banks or a precise channel course</small></div><div class="river-direction"><div><span>FROM</span><strong>${escapeHtml(humanize(upstreamNode?.kind||"upstream"))} · ${from[0]}, ${from[1]}</strong></div><i>→</i><div><span>TO · ${escapeHtml(direction)}</span><strong>${escapeHtml(humanize(downstreamNode?.kind||"downstream"))} · ${to[0]}, ${to[1]}</strong></div></div><dl class="river-metrics"><div><dt>Selected reach</dt><dd>${reachIndex+1} of ${segment.cells.length-1}</dd></div><div><dt>Segment length</dt><dd>${compactNumber(segment.length_km,1)} km</dd></div><div><dt>Watershed</dt><dd>Basin ${segment.watershed_id}</dd></div><div><dt>Stream order here</dt><dd>${cell.stream_order||"—"}</dd></div><div><dt>Discharge here</dt><dd>${compactNumber(cell.discharge_m3_s,1)} m³/s</dd></div><div><dt>Segment maximum</dt><dd>${compactNumber(segment.max_discharge_m3_s,1)} m³/s</dd></div><div><dt>Upstream drainage area</dt><dd>${compactNumber(upstreamArea,0)} km²</dd></div><div><dt>Seasonal regime</dt><dd>wettest ${cell.high_flow_ratio.toFixed(2)}× mean · driest ${cell.low_flow_ratio.toFixed(2)}× mean</dd></div><div><dt>Flow reliability</dt><dd>${flowReliabilityText(cell)}</dd></div><div><dt>Fishing entitlement</dt><dd>${cell.river_fishing_entitlement_kg_per_year>0?`${compactNumber(cell.river_fishing_entitlement_kg_per_year,0)} kg/yr`:"None"}</dd></div></dl><div class="river-actions"><button id="inspectRiverCell" type="button">Inspect underlying cell ${cell.x_index}, ${cell.y_index}</button></div><p class="river-scope">The highlighted reach records one routed connection between coarse cells. The arrow shows the modeled downstream direction.</p>`;
  $("inspectRiverCell").addEventListener("click",()=>{const index=state.selectedIndex;clearRiverSelection(false);inspectCell(index);setInspectorTab("summary");draw();});
  renderRiverExplainability(segment,cell,upstreamArea);
  setInspectorTab(state.inspectorTab);
}

function renderRiverExplainability(segment,cell,upstreamArea) {
  renderHydrologyExplanation(cell,atlasNodeById("hydrology.rivers"),true);
  const segmentRows=[["segment.id",segment.id],["segment.upstream_node_id",segment.upstream_node_id],["segment.downstream_node_id",segment.downstream_node_id],["segment.watershed_id",segment.watershed_id],["segment.length_km",segment.length_km],["segment.mean_discharge_m3_s",segment.mean_discharge_m3_s],["segment.max_discharge_m3_s",segment.max_discharge_m3_s],["reach.index",state.selectedRiverReachIndex],["reach.from_cell",segment.cells[state.selectedRiverReachIndex].join(", ")],["reach.to_cell",segment.cells[state.selectedRiverReachIndex+1].join(", ")]];
  const fields=["river_segment_id","watershed_id","stream_order","downstream_x","downstream_y","local_runoff_mm","flow_accumulation_cells","discharge_m3_s","seasonal_discharge_m3_s","high_flow_ratio","low_flow_ratio","perenniality_index","river_fishing_entitlement_kg_per_year","river_fishing_reach_count"],rows=[...segmentRows,...fields.map(field=>[`cell.${field}`,cell[field]])].map(([field,value])=>`<tr><td>${escapeHtml(field)}</td><td>${escapeHtml(Array.isArray(value)?value.map(item=>formatFieldValue(field,item)).join(", "):formatFieldValue(field,value))}</td></tr>`).join("");
  $("rawPanel").innerHTML=`<table class="raw-table"><thead><tr><th>River / reach field</th><th>Exact value</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderResourcePotential(c) {
  const catalog=state.world.resource_potential, definition=catalog?.definitions?.[state.resourceId];
  if(!definition)return;
  const value=c[`resource_potential_${state.resourceId}`]||0;
  $("resourcePotentialName").textContent=definition.name;
  $("resourcePotentialValue").textContent=`${(value*100).toFixed(1)}% normalized opportunity · ${humanize(definition.family)}`;
  $("resourceInterpretation").textContent=definition.interpretation;
  // The stage's declared formula, access signals, and formation reach, as exported; nothing is re-derived here.
  $("resourceCauses").textContent=catalog.formulas?.[state.resourceId]?.text||"—";
  const access=[
    `${Math.round(c.resource_signal_workable_terrain*100)}% workable terrain`,
    `${Math.round((1-c.waterlogging_fraction)*100)}% dry ground`,
    `${Math.round(c.resource_signal_surface_water_access*100)}% surface-water access`
  ];
  $("resourceAccessibility").textContent=access.join(" · ");
  const index=c.y_index*state.world.grid_width+c.x_index;
  const formations=(catalog.exceptional_formations||[]).filter(item=>item.resource_id===state.resourceId&&(catalog.formation_influence_cells?.[item.id]||[]).some(([cell])=>cell===index));
  $("resourceExceptional").textContent=formations.length?formations.map(item=>item.id).join(" · "):"None at this coarse cell";
  $("resourceOmissions").textContent=catalog.omitted_constraints.slice(0,2).join("; ");
}

function formatFieldValue(field,value,unit="") {
  if(value===undefined||value===null)return "—";
  if(field==="lithology_code")return humanize(state.world.lithology_names[value]);
  if(field==="parent_material_code")return surfaceMaterialLabel(state.world.parent_material_names[value]);
  if(field==="soil_class_code")return humanize(state.world.soil_class_names[value]);
  if(field==="soil_drainage_code")return humanize(state.world.drainage_names[value]);
  if(field==="biome_code")return humanize(state.world.biome_names[value]);
  if(field==="plate_id")return `Plate ${value}`;
  if(field==="watershed_id")return value<0?"Ocean":`Basin ${value}`;
  if(field?.endsWith("centre_index"))return value<0?"Unassigned":`Cell ${value}`;
  if(typeof value==="string")return humanize(value);
  if(typeof value!=="number"||!Number.isFinite(value))return String(value);
  if(unit==="fraction")return `${(value*100).toFixed(value<.1?1:0)}%`;
  const digits=Math.abs(value)<1?3:Math.abs(value)<10?2:Math.abs(value)<100?1:0;
  return `${value.toLocaleString(undefined,{maximumFractionDigits:digits})}${unit?` ${unit}`:""}`;
}

function statisticsForField(field) {
  if(!field)return null;
  if(statisticsCache.has(field))return statisticsCache.get(field);
  const source=state.world.cell_columns[field]||[],terrestrialOnly=field==="potential_productivity_kg_m2_year"||field.startsWith("movement_")||Object.values(layerDefinitions).some(definition=>definition.field===field&&definition.soilOnly);
  const values=source.filter((value,index)=>typeof value==="number"&&Number.isFinite(value)&&(!terrestrialOnly||modelLand(index))).sort((a,b)=>a-b);
  if(!values.length)return null;
  const at=f=>values[Math.min(values.length-1,Math.max(0,Math.round((values.length-1)*f)))];
  const stats={values,min:values[0],median:at(.5),max:values[values.length-1]};statisticsCache.set(field,stats);return stats;
}

function clearConnectionSelection(restorePrevious=false) {
  const previous=state.connectionPreviousCellIndex;
  state.selectedConnectionId=null;state.connectionPreviousCellIndex=null;state.hoveredConnectionId=null;
  state.selectedExchangeIndex=null;
  if(restorePrevious&&previous!==null)state.selectedIndex=previous;
  hideConnectionChooser();canvas.classList.remove("connection-target");
}

function connectionCellIndex(edge) {
  const cell=edge.corridor_cells[Math.floor((edge.corridor_cells.length-1)/2)];
  return cell[1]*state.world.grid_width+cell[0];
}

function inspectConnection(connectionId) {
  const edge=connectionById(connectionId);if(!edge)return;
  state.selectedGeographicFeatureId=null;
  if(state.selectedExchangeIndex!==null&&!state.world.network_development?.exchanges[state.selectedExchangeIndex]?.path.some(leg=>leg.connection_id===connectionId))state.selectedExchangeIndex=null;
  const previous=state.selectedConnectionId===null?state.selectedIndex:state.connectionPreviousCellIndex,index=connectionCellIndex(edge);
  if(state.selectedRiverSegmentId!==null)clearRiverSelection(false);
  inspectCell(index);state.selectedConnectionId=edge.id;state.connectionPreviousCellIndex=previous;renderConnectionInspector();draw();
}

function renderConnectionInspector() {
  const edge=connectionById(state.selectedConnectionId);if(!edge)return;
  const a=candidateById(edge.origin_id),b=candidateById(edge.destination_id),pg=state.world.population_geography,flow=pg.potential_flows.find(item=>item.connection_id===edge.id);
  // The shares the eligibility rules tested, as population geography measured them.
  const landShare=edge.corridor_land_fraction,navigableShare=edge.corridor_navigable_fraction;
  const water=edge.eligible_modes.includes("coastal_sailing")||edge.eligible_modes.includes("river_or_lake"),kind=edge.eligible_modes.includes("coastal_sailing")?"COASTAL CONNECTION":edge.eligible_modes.includes("river_or_lake")?"INLAND-WATER CONNECTION":"LAND CONNECTION";
  const costs=Object.entries(edge.cost_hours_by_mode).map(([mode,hours])=>{const direction=edge.directional_cost_multiplier[mode]||[1,1],directionText=direction[0]===1&&direction[1]===1?"":` · ${compactNumber(hours*direction[0],1)} / ${compactNumber(hours*direction[1],1)} h by direction`;return `<div><dt>${escapeHtml(humanize(mode))}</dt><dd>${compactNumber(hours,1)} h${directionText}</dd></div>`;}).join("");
  const list=value=>value.length?value.map(humanize).join(" · "):"None identified";
  $("selectionKindLabel").textContent="SELECTED POTENTIAL CONNECTION";$("cellTitle").textContent=`${a.x_index}, ${a.y_index} to ${b.x_index}, ${b.y_index}`;
  $("featureNames").hidden=true;
  const routeDistance=edge.coastal_route_distance_km?` · ${compactNumber(edge.coastal_route_distance_km,0)} km routed by sea`:"";
  $("connectionDetails").innerHTML=`<div class="connection-hero ${water?"water":"land"}"><span>${kind}</span><strong>${compactNumber(edge.distance_km,0)} km</strong><small>${escapeHtml(edge.eligible_modes.map(humanize).join(" · "))}${routeDistance} · coarse geographic corridor, not constructed infrastructure</small></div><div class="river-direction"><div><span>ORIGIN CANDIDATE</span><strong>Cell ${a.x_index}, ${a.y_index}</strong><small>${compactNumber(a.conservative_local_support_people,0)} locally supported people</small></div><i>↔</i><div><span>DESTINATION CANDIDATE</span><strong>Cell ${b.x_index}, ${b.y_index}</strong><small>${compactNumber(b.conservative_local_support_people,0)} locally supported people</small></div></div><dl class="river-metrics">${costs}<div><dt>Seasonal reliability</dt><dd>${Math.round(edge.seasonal_reliability*100)}%</dd></div><div><dt>Bulk capacity index</dt><dd>${edge.bulk_capacity_index.toFixed(3)}</dd></div><div><dt>Potential flow index</dt><dd>${flow?`${compactNumber(flow.potential_flow_index,1)} · ${escapeHtml(humanize(flow.least_cost_mode))}`:"—"}</dd></div><div><dt>Sampled corridor</dt><dd>${edge.corridor_cells.length} cells · ${Math.round(landShare*100)}% land · ${Math.round(navigableShare*100)}% navigable inland water</dd></div><div><dt>Obstacles</dt><dd>${escapeHtml(list(edge.obstacles))}</dd></div><div><dt>Transfers</dt><dd>${escapeHtml(list(edge.transfers))}</dd></div><div><dt>Potential improvements</dt><dd>${escapeHtml(list(edge.potential_improvements))}</dd></div></dl><div class="river-actions connection-actions"><button id="inspectConnectionOrigin" type="button">Inspect origin cell ${a.x_index}, ${a.y_index}</button><button id="inspectConnectionDestination" type="button">Inspect destination cell ${b.x_index}, ${b.y_index}</button></div><p class="river-scope">This edge says a connection is geographically plausible. It does not assert that a road, bridge, ferry, canal, port, or regular shipping service exists.</p>`;
  const inspectEndpoint=candidate=>{clearConnectionSelection(false);inspectCell(candidate.y_index*state.world.grid_width+candidate.x_index);setInspectorTab("summary");draw();};
  $("inspectConnectionOrigin").addEventListener("click",()=>inspectEndpoint(a));$("inspectConnectionDestination").addEventListener("click",()=>inspectEndpoint(b));
  renderConnectionExplainability(edge,a,b,flow,landShare,navigableShare);setInspectorTab(state.inspectorTab);
  const developed=developedLinkById(edge.id);
  if(developed){
    const uses=(state.world.network_development.exchanges||[]).map((item,index)=>({item,index})).filter(({item})=>item.path.some(leg=>leg.connection_id===edge.id));
    const direction=developed.effective_freight_hours_by_direction;
    const details=`<div class="explain-block"><h3>NETWORK DEVELOPMENT</h3><p>${developed.selected?"Selected developed link":"Potential link below sustained-use threshold"} · ${escapeHtml(developed.used_mode?humanize(developed.used_mode):"no used mode")} · sustained activity ${compactNumber(developed.sustained_activity_index,3)} of endpoint support.</p><p>Effective freight cost ${direction?`${compactNumber(direction[0],1)} h origin → destination / ${compactNumber(direction[1],1)} h return`:"—"} · ${escapeHtml(developed.reasons.join("; "))}.</p><h3>SELECTED EXCHANGE PATHS</h3>${uses.length?uses.slice(-12).map(({item,index})=>`<button class="network-path-button" data-exchange-index="${index}" type="button">Round ${item.round_index} · ${compactNumber(item.realized_activity_index,1)} opportunity · ${escapeHtml(item.path.map(leg=>humanize(leg.mode)).join(" → "))}</button>`).join(""):"<p>No selected exchange used this connection.</p>"}</div>`;
    $("connectionDetails").insertAdjacentHTML("beforeend",details);
    $("connectionDetails").querySelectorAll("[data-exchange-index]").forEach(button=>button.addEventListener("click",()=>{state.selectedExchangeIndex=Number(button.dataset.exchangeIndex);renderConnectionInspector();draw();}));
    if(state.selectedExchangeIndex!==null){const chosen=state.world.network_development.exchanges[state.selectedExchangeIndex];
      if(chosen?.path.some(leg=>leg.connection_id===edge.id))$("connectionDetails").insertAdjacentHTML("beforeend",`<div class="explain-block"><h3>HIGHLIGHTED PATH</h3><p>${escapeHtml(chosen.path.map(leg=>`${leg.origin_id} → ${leg.destination_id} (${humanize(leg.mode)}, ${compactNumber(leg.effective_freight_hours,1)} h)`).join(" · "))}</p><p>Market ${compactNumber(chosen.market_index,1)} · resource contrast ${compactNumber(chosen.resource_contrast,3)} · bottleneck ${compactNumber(chosen.bottleneck_capacity_index,3)} · freight ${compactNumber(chosen.freight_hours,1)} h · gross ${compactNumber(chosen.gross_score,1)} · burden ${compactNumber(chosen.participation_burden,1)} · realized ${compactNumber(chosen.realized_activity_index,1)}.</p></div>`);}
  }
}

function inspectSettlementSite(id) {
  const item=developedCentreById(id),candidate=candidateById(id),settlement=settlementByCandidateId(id),decision=occupationByCandidateId(id);if(!item||!candidate)return;
  state.selectedGeographicFeatureId=null;
  if(state.selectedConnectionId!==null)clearConnectionSelection(false);
  if(state.selectedRiverSegmentId!==null)clearRiverSelection(false);
  state.selectedCentreId=id;state.selectedIndex=candidate.y_index*state.world.grid_width+candidate.x_index;
  $("selectionKindLabel").textContent=settlement?"OCCUPIED SETTLEMENT":"CANDIDATE CENTRE";
  const placeName=state.world.overworld_names?.names?.[settlement?.id];
  $("cellTitle").textContent=placeName?.familiar||placeName?.endonym||`Cell ${candidate.x_index}, ${candidate.y_index}`;
  $("featureNames").hidden=true;
  $("centreDetails").innerHTML=`<div class="connection-hero"><span>${settlement?escapeHtml(humanize(settlement.size_class)):"CANDIDATE CENTRE"}</span><strong>${settlement?compactNumber(settlement.population_reference_people,0):"Unoccupied"}</strong><small>${settlement?`${escapeHtml(humanize(settlement.tier))} · reference-person estimate`:"Possible site"}</small></div><dl class="river-metrics"><div><dt>Accessible target</dt><dd>${compactNumber(decision?.accessible_target_people??0,0)} reference people</dd></div><div><dt>Assigned support</dt><dd>${compactNumber(item.assigned_support_people,0)} reference people</dd></div><div><dt>Cluster</dt><dd>${escapeHtml(item.cluster_id)}</dd></div><div><dt>Network strength</dt><dd>${compactNumber(item.development_strength,3)}</dd></div><div><dt>Sustained activity</dt><dd>${compactNumber(item.sustained_activity_index,3)}</dd></div></dl><div class="explain-block"><h3>OCCUPATION DECISION</h3><p>${escapeHtml(decision?.reasons.join("; ")||"No snapshot decision")}</p><p>Site score ${compactNumber(decision?.site_score??0,2)}. ${settlement?`Roles: ${escapeHtml(settlement.roles.map(humanize).join(", ")||"local service")}.`:""}</p><h3>RESOURCE OPPORTUNITIES</h3><p>${escapeHtml(Object.entries(item.resource_opportunity).map(([key,value])=>`${humanize(key)} ${value.toFixed(2)}`).join(" · "))}</p></div>`;
  const cluster=state.world.network_development.clusters.find(group=>group.id===item.cluster_id);
  if(cluster)$("centreDetails").insertAdjacentHTML("beforeend",`<div class="explain-block"><h3>LOCAL CLUSTER</h3><p>${cluster.centre_ids.length} candidate centre${cluster.centre_ids.length===1?"":"s"} · ${compactNumber(cluster.assigned_support_people,0)} assigned support · ${cluster.local_connection_ids.length} local connections.</p><p>${escapeHtml(cluster.centre_ids.join(" · "))}</p></div>`);
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SETTLEMENT SNAPSHOT</span><strong>${escapeHtml(decision?.reasons.join("; ")||"No decision")}</strong><small>Population is allocated from conserved source-cell targets. Network activity informs site ranking; it is not population.</small></div><div class="explain-block"><h3>METHOD</h3><p>This is a present-day scenario without simulated dated history. The reference-person estimate has no folk composition. Potential connections are not built roads or ports.</p></div>`;
  $("rawPanel").textContent=JSON.stringify({candidate,network:item,decision,settlement},null,2);
  setInspectorTab(state.inspectorTab);draw();
}

function renderConnectionExplainability(edge,a,b,flow,landShare,navigableShare) {
  const cfg=state.world.config.population_geography,modes=edge.eligible_modes.map(humanize).join(", "),omissions=edge.omitted_constraints.join("; ");
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>PLAUSIBLE CORRIDOR</span><strong>${escapeHtml(modes)}</strong><small>${compactNumber(edge.distance_km,0)} km between candidate centres · ${Math.round(edge.seasonal_reliability*100)}% modeled seasonal reliability</small></div><div class="explain-block"><h3>WHY THESE CENTRES ARE LINKED</h3><p>Each centre proposes nearby neighbours overall and additional neighbours that share an applicable coastal or inland-water mode. This pair survived because at least one coarse movement corridor is physically eligible.</p><p>This sampled corridor is ${Math.round(landShare*100)}% land and ${Math.round(navigableShare*100)}% navigable inland water. Land links require at least ${Math.round(cfg.connection_min_land_fraction*100)}% land and no more than ${compactNumber(cfg.maximum_land_link_km,0)} km. River or lake links require navigable endpoints in one watershed and at least ${Math.round(cfg.connection_min_navigable_fraction*100)}% navigable corridor. Coastal links require land centres adjacent to ocean and a routed ocean-cell path no longer than ${compactNumber(cfg.maximum_water_link_km,0)} km.</p></div><div class="explain-block"><h3>COST, RELIABILITY, AND CAPACITY</h3><p>Land hours combine distance with slope, wet ground, and vegetation obstruction; wagon travel is more sensitive than foot or pack travel. The coastal path comes from the sailing opportunity layer; this connection's legacy hours estimate still converts its neutral routed distance with a fixed assumed speed. Wind-aware difficulty is a separate relative score, not hours. Other water modes use simplified speeds, with directional multipliers retained for inland water. Reliability is averaged across the selected corridor. The bulk-capacity index uses the strongest eligible mode and discounts it by that reliability.</p><p>${flow?`The potential-flow diagnostic combines the geometric mean of both centres’ local support, this edge’s capacity, and the least travel cost. Its value of ${compactNumber(flow.potential_flow_index,1)} is comparative, not a count of people or tonnes.`:"No potential-flow diagnostic is available for this edge."}</p></div><details class="explain-block"><summary>Scope and omitted constraints</summary><p>Coastal corridors route through coarse ocean cells; land and inland-water corridors remain topology-first straight samples. Regional refinement may bend them through a pass, valley, shoreline, ford, portage, or harbour while preserving endpoints and important mode constraints.</p><p>Not included: ${escapeHtml(omissions)}.</p></details>`;
  const rows=[["connection.id",edge.id],["connection.origin_id",edge.origin_id],["connection.destination_id",edge.destination_id],...[...Object.entries(edge)].filter(([field])=>!["id","origin_id","destination_id"].includes(field)).map(([field,value])=>[`connection.${field}`,value]),["origin.reasons",a.reasons],["destination.reasons",b.reasons],["diagnostic.potential_flow_index",flow?.potential_flow_index??null],["diagnostic.least_cost_mode",flow?.least_cost_mode??null]].map(([field,value])=>`<tr><td>${escapeHtml(field)}</td><td>${escapeHtml(value===null?"—":typeof value==="object"?JSON.stringify(value):value)}</td></tr>`).join("");
  $("rawPanel").innerHTML=`<table class="raw-table"><thead><tr><th>Connection field</th><th>Exact value</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function percentileForValue(stats,value) {
  if(!stats||typeof value!=="number"||!Number.isFinite(value))return null;
  let lo=0,hi=stats.values.length;while(lo<hi){const mid=(lo+hi)>>1;if(stats.values[mid]<=value)lo=mid+1;else hi=mid;}return Math.round(lo/stats.values.length*100);
}

function percentileForCell(field,index,stats,value) {
  if(index===null||index===undefined)return null;
  if((field==="potential_productivity_kg_m2_year"||field.startsWith("movement_")||Object.values(layerDefinitions).some(definition=>definition.field===field&&definition.soilOnly))&&!modelLand(index))return null;
  return percentileForValue(stats,value);
}

function activeLayerValue(index) {
  if(index===null||index===undefined)return "—";
  const definition=activeLayerDefinition(),value=definition.field?state.world.cell_columns[definition.field]?.[index]:null;
  if(state.layer==="continentality")return oceanDistanceBand(materializeCell(index));
  if(state.layer==="wagon_cost")return wagonTravelSummary(value);
  if(definition.soilOnly&&!modelLand(index))return "No terrestrial mineral soil";
  return formatFieldValue(definition.field,value,definition.unit);
}

function colorCss(rgb) { return `rgb(${rgb.join(",")})`; }

function paletteLegendGradient(palette) {
  return `linear-gradient(90deg,${palette.map((color,index)=>`${colorCss(color)} ${(index/(palette.length-1)*100).toFixed(2)}%`).join(",")})`;
}

function continuousLegendGradient(colorFunction,stats,breakpoints=[]) {
  if(!stats)return "";
  const range=Math.max(1e-9,stats.max-stats.min),values=[stats.min,...breakpoints.filter(value=>value>stats.min&&value<stats.max),stats.max];
  return `linear-gradient(90deg,${values.map(value=>`${colorCss(colorFunction(value))} ${((value-stats.min)/range*100).toFixed(2)}%`).join(",")})`;
}

function updateMapLegend() {
  if(!state.world)return;
  const definition=activeLayerDefinition(),field=definition.field,value=state.selectedIndex===null?null:state.world.cell_columns[field]?.[state.selectedIndex];
  $("activeLayerLabel").textContent=definition.label;
  $("legendUnit").textContent=definition.legend;
  const stats=definition.categorical?null:statisticsForField(field),percentile=percentileForCell(field,state.selectedIndex,stats,value);
  const precipitationSurface=state.layer==="precipitation"&&state.selectedIndex!==null?(modelOcean(state.selectedIndex)?"ocean":"land"):null;
  $("legendSelected").textContent=state.selectedIndex===null?"Select a cell":state.layer==="wagon_cost"?`${formatFieldValue(field,value,definition.unit)} · ${wagonTravelSummary(value)}${percentile===null?"":` · land P${percentile}`}`:`${activeLayerValue(state.selectedIndex)}${precipitationSurface?` · ${precipitationSurface}`:""}${percentile===null?"":` · P${percentile}`}`;
  if(stats){$("legendMin").textContent=formatFieldValue(field,stats.min,definition.unit);$("legendMedian").textContent=`${definition.soilOnly||state.layer==="productivity"||state.layer==="wagon_cost"?"land":"world"} median ${formatFieldValue(field,stats.median,definition.unit)}`;$("legendMax").textContent=formatFieldValue(field,stats.max,definition.unit);}else{$("legendMin").textContent="categories";$("legendMedian").textContent="exact class on hover";$("legendMax").textContent="";}
  const ramps={terrain:"linear-gradient(90deg,#082f49,#1c7685,#6e925d,#b58c5d,#eee7d4)",climate:"linear-gradient(90deg,#284775,#bde0df,#76a65e,#bd4534)",water:"linear-gradient(90deg,#252e2b,#256b7c,#65d0d5)",soil:"linear-gradient(90deg,#4a3930,#9b734d,#d5bd75)",ecology:"linear-gradient(90deg,#4b3b2d,#9f9a4d,#2c8b4e)",people:"linear-gradient(90deg,#3f3931,#c98b37,#f4d577)"};
  $("legendRampCaption").hidden=state.layer!=="precipitation"&&state.layer!=="productivity";
  $("legendSecondary").hidden=state.layer!=="precipitation";
  if(state.layer==="continentality"){
    const limit=state.world.config.climate.continentality_distance_km, count=Math.ceil(limit/120)+1;
    $("legendSelected").textContent=state.selectedIndex===null?"Select a cell":activeLayerValue(state.selectedIndex);
    $("legendMin").textContent="<120 km";
    $("legendMedian").textContent="120 km distance bands";
    $("legendMax").textContent=`≥${limit.toLocaleString()} km`;
    $("legendRamp").style.background=`linear-gradient(90deg,${Array.from({length:count},(_,band)=>{const color=colorCss(continentalityColor(Math.min(band*120/limit,1)));return `${color} ${band/count*100}%,${color} ${(band+1)/count*100}%`;}).join(",")})`;
  }else if(state.layer==="hydrology"){
    $("legendMin").textContent="0 m³/s";
    $("legendMedian").textContent="logarithmic flow scale";
    $("legendMax").textContent="≥10,000 m³/s";
    $("legendRamp").style.background=`linear-gradient(90deg,${[0,10,100,1000,10000].map(flow=>channelFlowColor(flow)).join(",")})`;
  }else if(state.layer==="precipitation"&&stats){
    $("legendRamp").style.background=continuousLegendGradient(precipitationColor,stats,[300,1200]);
    $("legendSecondaryRamp").style.background=continuousLegendGradient(marinePrecipitationColor,stats,[600]);
  }else if(state.layer==="temperature"&&stats){
    $("legendRamp").style.background=continuousLegendGradient(temperatureColor,stats,[0,18]);
  }else if(state.layer==="productivity"&&stats){
    $("legendRamp").style.background=paletteLegendGradient(productivityPalette);
  }else if(state.layer==="wagon_cost"){
    $("legendMin").textContent="fast · 0.31 h/km";
    $("legendMedian").textContent=stats?`land median ${formatFieldValue(field,stats.median,definition.unit)}`:"fair going";
    $("legendMax").textContent="near-impassable · ≥2 h/km";
    $("legendRamp").style.background=`linear-gradient(90deg,${wagonCostStops.map(([cost,color])=>`${colorCss(color)} ${((cost-wagonCostStops[0][0])/(wagonCostStops.at(-1)[0]-wagonCostStops[0][0])*100).toFixed(2)}%`).join(",")})`;
  }else if(definition.diagnostic&&stats){
    $("legendRamp").style.background="linear-gradient(90deg,#4a3930,#d5bd75)";
  }else if(definition.diverging&&stats){
    const maxAbs=Math.max(Math.abs(stats.min),Math.abs(stats.max));
    $("legendRamp").style.background=`linear-gradient(90deg,${colorCss(elevationContributionColor(-maxAbs,maxAbs))},${colorCss(elevationContributionColor(0,maxAbs))},${colorCss(elevationContributionColor(maxAbs,maxAbs))})`;
  }else{
    $("legendRamp").style.background=ramps[definition.category]||ramps.terrain;
  }
}

function selectedAtlasNode() {
  if(state.selectedRiverSegmentId!==null)return atlasNodeById("hydrology.rivers");
  if(state.selectedCentreId!==null)return atlasNodeById("settlement_snapshot.settlements");
  if(state.selectedConnectionId!==null)return atlasNodeById("network_development.links");
  const definition=activeLayerDefinition();
  return state.world.model_atlas.nodes.find(node=>node.output_field===definition.field)||null;
}

// Fixed model numbers come from the stage that uses them (world.rule_parameters), never from copies here.
function rule(id) {
  const parameter=state.world.rule_parameters?.[id];
  if(!parameter)throw new Error(`Missing rule parameter ${id}`);
  return parameter.value;
}

function oppositeCompass(x,y) { return compass(-x,-y); }

function flowReliabilityText(c) {
  return modelOceanCell(c)?"Not applicable in ocean":c.discharge_m3_s<=0?"No modelled flow":`${c.perenniality_index.toFixed(2)} / 1 score${c.perenniality_index>=1?" (at ceiling)":""}`;
}

function surfaceMaterialLabel(name) {
  return surfaceMaterialLabels[name]||humanize(name);
}

function routingStory(c) {
  if(c.downstream_x<0||c.downstream_y<0)return "This cell is a terminal outlet; it has no downstream cell.";
  if(c.lake_id>=0)return `Water is routed toward cell ${c.downstream_x}, ${c.downstream_y} along the modelled lake's single-outlet path.`;
  const index=c.downstream_y*state.world.grid_width+c.downstream_x,downstreamElevation=state.world.cell_columns.filled_elevation_m[index],drop=c.filled_elevation_m-downstreamElevation;
  if(modelOcean(index))return `The steepest neighbouring descent routes water directly to ocean cell ${c.downstream_x}, ${c.downstream_y}.`;
  if(drop>.05)return `Water is routed toward cell ${c.downstream_x}, ${c.downstream_y}, the steepest neighbouring descent on the depression-filled surface (${drop.toFixed(1)} m lower).`;
  return `Water is routed toward cell ${c.downstream_x}, ${c.downstream_y} across equal-height filled terrain. An outlet-directed flood rank resolves the flat without creating a cycle.`;
}

function renderHydrologyExplanation(c,node,riverSelection=false) {
  const cfg=state.world.config.hydrology, ocean=modelOceanCell(c);
  const area=c.flow_accumulation_cells*state.world.cell_width_km*state.world.cell_height_km;
  const q=compactNumber(c.discharge_m3_s,2), drainage=compactNumber(area,0);
  const enclosed=c.enclosed_basin_id>=0?state.world.enclosed_basins?.[c.enclosed_basin_id]:null;
  const feature=enclosed?`Enclosed low basin ${enclosed.id}${c.lake_id>=0?` · lake ${c.lake_id}`:""}`:ocean?"Ocean outlet":c.lake_id>=0?`Modelled lake ${c.lake_id}`:c.river_segment_id>=0?"Mapped major river":"Drainage outside the mapped major rivers";
  const summary=enclosed?`This basin is below sea level but has no modeled connection to the ocean. Its ${enclosed.spill_elevation_m.toFixed(1)} m spill level and lake extent are provisional until water balance is solved.`:ocean?"Ocean flow is not calculated: exported zeros do not mean that the sea is still.":c.discharge_m3_s<=0?"No water flow is estimated here because this contributing land receives no modelled runoff.":`${q} m³/s on average across the model year. This is routed water, not today's flow or a measured channel.`;
  const routing=routingStory(c);
  const thresholds=[
    ["Water flow",c.discharge_m3_s,cfg.river_min_discharge_m3_s,"m³/s"],
    ["Contributing land area",area,cfg.river_min_drainage_area_km2,"km²"],
    ["Branching rank (stream order)",c.stream_order,cfg.river_min_stream_order,""]
  ].map(([label,actual,minimum,unit])=>`<li><strong>${label}</strong><em>${compactNumber(actual,2)} ${unit}</em><span>${actual>=minimum?"Meets":"Below"} the map's ${compactNumber(minimum,2)} ${unit} minimum.</span></li>`).join("");
  const majorStory=ocean?"Ocean cells are excluded from the major-river map.":c.lake_id>=0?"Lake cells are excluded from river centerlines; water still follows the lake's outlet route.":c.river_segment_id>=0?"This cell lies on an extracted major-river segment. More contributing land and greater water flow favour inclusion; branching rank also sets a minimum.":"No extracted major-river segment crosses this cell. Water may still drain here; a missing line does not mean a dry landscape. Even qualifying cells can be absent where no segment is extracted.";
  const seasonal=ocean?"Seasonal river ratios and reliability do not apply in the ocean.":c.discharge_m3_s<=0?"Seasonal ratios have no useful reference where annual flow is zero.":`The wettest season averages ${c.high_flow_ratio.toFixed(2)} times annual mean flow; the driest averages ${c.low_flow_ratio.toFixed(2)} times that mean. Reliability is ${flowReliabilityText(c)}: a higher score means stronger low-season flow relative to the annual mean, not a chance of year-round water.`;
  const basin=c.watershed_id<0?"Ocean cells have no land watershed identifier.":`Basin ${c.watershed_id} groups land cells whose water follows the same terminal outlet. The number identifies a basin; it does not rank its size or wetness.`;
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(riverSelection?`Mapped major river · segment ${c.river_segment_id}`:state.layer==="watersheds"?c.watershed_id<0?"Ocean — no land watershed":`Land draining to a shared outlet · basin ${c.watershed_id}`:feature)}</strong><small>${escapeHtml(state.layer==="watersheds"&&!riverSelection?basin:summary)}</small></div><div class="explain-block"><h3>WHY HERE</h3><ul class="cause-list"><li><strong>Water from precipitation here</strong><em>${compactNumber(c.local_runoff_mm,1)} mm/year</em><span>${escapeHtml(ocean?"The model supplies no local land runoff to ocean cells.":`This cell receives ${compactNumber(c.annual_precipitation_mm,1)} mm/year of precipitation. The model sends ${(cfg.runoff_coefficient*100).toFixed(1)}% into runoff, supplying water to the downstream route.`)}</span></li><li><strong>Water collected from contributing land</strong><em>${drainage} km²</em><span>${escapeHtml(ocean?"Land runoff stops accumulating before entering the ocean; outlet discharge must be inspected on the adjacent land cell.":`Water from this area, including the selected cell itself, combines here. A larger area can supply more water, but its precipitation also matters.`)}</span></li><li><strong>Connected terrain and outlet</strong><span>${escapeHtml(routing)} ${escapeHtml(basin)}</span></li><li><strong>Wet and dry parts of the year</strong><span>${escapeHtml(seasonal)}</span></li></ul></div><div class="explain-block"><h3>MAJOR RIVER ON THE MAP</h3><p>${escapeHtml(majorStory)}</p>${ocean||c.lake_id>=0?"":`<ul class="cause-list">${thresholds}</ul>`}</div><div class="explain-block"><h3>INTERPRET CAREFULLY</h3><p>A reliability score of 1 does not prove continuous water: short dry periods and groundwater support are not simulated. Lake depths describe terrain filled to an outlet, not a measured or water-balanced lake. The display-only shoreline control does not reroute water.</p></div><details class="explain-block"><summary>Method, units, and limitations</summary><p>Scientific terms: discharge (water volume passing per second), runoff, watershed, Strahler stream order, and perenniality index. 1 m³/s means 1,000 litres each second; 100 mm runoff over 1 km² supplies 100,000 m³ in a year. Drainage area equals contributing cell count × cell area and includes this cell.</p><p>Annual runoff = annual precipitation × ${cfg.runoff_coefficient}. Land runoff volumes are summed downstream and divided by ${rule("hydrology.days_per_year")} days in seconds. Four seasonal totals follow the same routes and are divided by configured season durations. Reliability = min(1, max(0, lowest seasonal/annual flow ratio ÷ ${cfg.perennial_reference_ratio})); 1 means the reference was reached or exceeded, not that seasons are equal.</p><p>Stream order starts at 1 and rises when equal highest-order tributaries join; it is a branching rank, not width or depth. Major-river extraction uses all three minima above, excludes lakes and ocean, and creates segments between graph nodes. These configurable map thresholds are separate from the physical major/secondary habitat classification.</p><p>Priority-flood first raises enclosed depressions to their outlet height. Each non-flat cell then drains to the neighbour with the steepest drop per kilometre on that filled surface. Equal-height filled areas use an outlet-directed flood rank, with deterministic coordinate tie-breaking. This keeps routes acyclic but still restricts them to eight grid directions. Connected filled patches qualify as lakes if their deepest cell reaches ${cfg.lake_min_depth_m} m; each lake then receives one routed outlet. Without ocean, bounded north/south edges serve as outlets. The model omits lake evaporation balance, snow storage, soil-dependent runoff, groundwater delay, and individual flood peaks.</p></details><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function renderPrecipitationExplanation(c,node,value,percentile) {
  const total=Math.round(c.annual_precipitation_mm).toLocaleString(), background=Math.round(c.background_precipitation_mm).toLocaleString(), terrain=Math.round(c.orographic_precipitation_mm).toLocaleString();
  const ceiling=rule("climate.precipitation_ceiling_mm"), ocean=modelOceanCell(c), capped=c.annual_precipitation_mm>=ceiling-.05;
  const terrainStory=ocean
    ? "This is an ocean cell. Submarine relief does not create terrain-driven rain in the model, so rising terrain adds 0 mm here."
    : c.orographic_precipitation_mm<0.05
      ? "Terrain adds no measurable precipitation here in the annual model: the air is not forced up enough along its incoming path."
      : `Air arrives from the ${oppositeCompass(c.wind_x,c.wind_y)}. Rising ground along that path pushes the air upward, adding about ${terrain} mm of precipitation here.`;
  const capNotice=capped?` The displayed total reaches the model's ${ceiling.toLocaleString()} mm/year ceiling; it should not be read as an uncapped physical estimate.`:"";
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(value)}</strong><small>About ${total} mm of water reaches this cell from the atmosphere in a typical model year${percentile===null?"":` · P${percentile} across the world`}.</small></div><div class="explain-block"><h3>WHY HERE</h3><ul class="cause-list"><li><strong>Ocean-sourced moisture and broad circulation</strong><em>${background} mm/year</em><span>Winds carry moisture from the ocean. Broad rain bands produce most of this background share; the model also adds a simplified allowance for moisture recycled over land.</span></li><li><strong>Rain caused by rising terrain</strong><em>${terrain} mm/year</em><span>${escapeHtml(terrainStory)}</span></li></ul></div><div class="explain-block"><h3>METHOD</h3><p><strong>Scientific term:</strong> orographic precipitation is the terrain-driven share. The model carries a normalized moisture field along prevailing winds, removes a bounded share where terrain rises, then adds background and terrain-driven precipitation. Land recycling is an added proximity-based approximation, not a traced or conserved source of water.${escapeHtml(capNotice)}</p></div><div class="explain-block"><h3>INTERPRET CAREFULLY</h3><p>This is a coarse model estimate, not an observation. It does not simulate individual storms or conserve atmospheric water as a full weather model would. Seasonal totals are distributed from the annual value, and precipitation is not separated into rain and snow.</p></div><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function elevationPosition(value, seaLevel=state.world.sea_level_m) {
  const difference=value-seaLevel, distance=Math.abs(Math.round(difference)).toLocaleString();
  if(Math.abs(difference)<.05)return "at model sea level";
  return `${distance} m ${difference>0?"above":"below"} model sea level`;
}

function elevationBoundaryStory(c,boundary) {
  const amount=Math.abs(Math.round(c.tectonic_effect_m)).toLocaleString(), direction=c.tectonic_effect_m>0?"raises":"lowers";
  if(!boundary||Math.abs(c.tectonic_effect_m)<.05){
    return boundary
      ? `The nearest ${boundary.type} boundary makes no measurable height change at this cell under the model's rule.`
      : "No modeled plate boundary lies within the elevation layer's influence distance, so this contribution is 0 m here.";
  }
  const plates=state.world.plates, a=plates[boundary.plate_a], b=plates[boundary.plate_b], pair=a&&b?`${a.crust}-${b.crust}`:"unknown-crust";
  let mechanism;
  if(boundary.type==="convergent"&&pair==="continental-continental")mechanism="Two continental plates converge, so the model builds a mountain belt";
  else if(boundary.type==="convergent"&&pair==="oceanic-oceanic")mechanism=c.tectonic_effect_m>0?"Two oceanic plates converge, and this cell lies on the model's overriding-side island arc":"Two oceanic plates converge, and this cell lies on the modeled trench side";
  else if(boundary.type==="convergent")mechanism=c.tectonic_effect_m>0?"Oceanic and continental crust converge, raising the modeled continental margin":"Oceanic and continental crust converge, lowering the modeled oceanic side into a trench";
  else if(boundary.type==="divergent")mechanism=c.tectonic_effect_m>0?"The plates spread apart beneath oceanic crust, building a modeled mid-ocean ridge":"The plates spread apart beneath continental crust, forming a modeled rift";
  else if(boundary.type==="transform")mechanism="The plates slide past one another, to which the model assigns modest uplift";
  else mechanism="This weak boundary receives no large modeled landform";
  return `${mechanism}. Its contribution ${direction} the surface by about ${amount} m here.`;
}

function renderElevationExplanation(c,node,value,percentile) {
  const boundary=c.nearest_boundary_id>=0?state.world.boundaries[c.nearest_boundary_id]:null;
  const base=Math.round(c.base_elevation_m).toLocaleString(), tectonic=Math.round(c.tectonic_effect_m), regional=Math.round(c.regional_variation_m), detail=Math.round(c.terrain_detail_m), final=Math.round(c.elevation_m);
  const crustStory=c.crust==="continental"
    ? "Continental crust in and around this coarse cell gives the surface a higher starting position than oceanic crust would. Neighboring crust classes are smoothed at plate margins."
    : "Oceanic crust in and around this coarse cell gives the surface a deeper starting position than continental crust would. Neighboring crust classes are smoothed at plate margins.";
  const regionalStory=Math.abs(c.regional_variation_m)<.05
    ? "The seeded broad-scale variation adds no measurable height here."
    : `Broad model variation ${c.regional_variation_m>0?"raises":"lowers"} the surface by about ${Math.abs(regional).toLocaleString()} m here. This is procedural variation standing in for unresolved regional structure and landscape history, not a simulated erosion event.`;
  const detailStory=Math.abs(c.terrain_detail_m)<.05
    ? "The combined multiscale terrain field adds no measurable height here."
    : `Multiscale model terrain ${c.terrain_detail_m>0?"raises":"lowers"} the surface by about ${Math.abs(detail).toLocaleString()} m here. It represents unresolved hills and valleys, not measured topography or simulated erosion.`;
  const cap=Math.abs(c.elevation_clip_adjustment_m)>=.05?` The component sum is ${Math.round(c.unclipped_elevation_m).toLocaleString()} m; the configured elevation limit adjusts it by ${Math.round(c.elevation_clip_adjustment_m).toLocaleString()} m.`:"";
  const displayNotice=state.seaLevel===state.world.sea_level_m
    ? ""
    : ` The map currently uses ${Math.round(state.seaLevel).toLocaleString()} m as a display-only shoreline; changing that control does not rerun the model.`;
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(elevationPosition(c.elevation_m))}</strong><small>The model places this coarse cell's surface at ${escapeHtml(value)}${percentile===null?"":` · P${percentile} across the world`}.${escapeHtml(displayNotice)}</small></div><div class="explain-block"><h3>WHY HERE</h3><ul class="cause-list"><li><strong>Height set by crust type</strong><em>${base} m</em><span>${escapeHtml(crustStory)}</span></li><li><strong>Change near plate boundaries</strong><em>${tectonic>=0?"+":"−"}${Math.abs(tectonic).toLocaleString()} m</em><span>${escapeHtml(elevationBoundaryStory(c,boundary))}</span></li><li><strong>Broad regional variation</strong><em>${regional>=0?"+":"−"}${Math.abs(regional).toLocaleString()} m</em><span>${escapeHtml(regionalStory)}</span></li><li><strong>Local terrain detail</strong><em>${detail>=0?"+":"−"}${Math.abs(detail).toLocaleString()} m</em><span>${escapeHtml(detailStory)}</span></li></ul></div><div class="explain-block"><h3>METHOD</h3><p><strong>Scientific term:</strong> elevation above sea level; negative values are bathymetric depth. The model smooths crust type into a starting height, adds a boundary-dependent height change, broad regional variation, and multiscale terrain detail, then limits the total to ${signedMetres(rule("elevation.minimum_m"))} through ${signedMetres(rule("elevation.maximum_m"))}.${escapeHtml(cap)}</p></div><div class="explain-block"><h3>INTERPRET CAREFULLY</h3><p>This is a modeled value for one coarse cell, not a measured height or a resolved mountain peak, valley, or seabed. Plate-boundary relief, regional variation, and local terrain detail are heuristics; erosion, glaciers, sediment loading, crustal flexure, and evolving landforms are not simulated.</p></div><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function renderSurfaceMaterialExplanation(c,node) {
  const internal=state.world.parent_material_names[c.parent_material_code], label=surfaceMaterialLabel(internal);
  const lithology=humanize(state.world.lithology_names[c.lithology_code]), ocean=modelOceanCell(c);
  const floodplainPercent=c.geomorphic_floodplain_fraction*100;
  const exposedSlope=rule("surface.exposed_bedrock_min_slope_m_per_km"), colluviumSlope=rule("surface.colluvium_min_slope_m_per_km");
  const alluviumDeposition=rule("surface.alluvium_min_deposition_index"), alluviumSlope=rule("surface.alluvium_max_slope_m_per_km"), alluviumConcentration=rule("surface.alluvium_min_flow_concentration");
  const aliases={submerged_bedrock:"submerged bedrock",exposed_bedrock:"exposed bedrock",residual_regolith:"residual regolith",colluvium:"colluvium",alluvium:"alluvium",floodplain:"floodplain parent material",lacustrine_sediment:"lacustrine sediment",volcanic_deposit:"volcanic parent material"};
  const summaries={
    submerged_bedrock:"The model treats the seafloor here as bedrock rather than as terrestrial soil-forming material.",
    exposed_bedrock:"Steep ground leaves little loose material over the underlying rock in this coarse classification.",
    residual_regolith:"The surface is represented as material formed mainly by weathering of the local rock in place.",
    colluvium:"The surface is represented as loose rock and soil material moved downslope by gravity.",
    alluvium:"The surface is represented as sediment carried and deposited by flowing water.",
    floodplain:`The surface class records river-deposited influence because ${(floodplainPercent).toFixed(1)}% of this cell is potential floodplain.`,
    lacustrine_sediment:"The surface is represented as fine material accumulated on a modelled lake bed.",
    volcanic_deposit:"The surface is represented as material derived from local volcanic rock."
  };
  const reasons={
    submerged_bedrock:`The generated elevation is ${Math.abs(Math.round(c.elevation_m-state.world.sea_level_m)).toLocaleString()} m below model sea level. Ocean cells receive this class and have no terrestrial mineral soil in the soil layer.`,
    exposed_bedrock:`The coarse slope is ${c.slope_m_per_km.toFixed(1)} m/km, above the model's ${exposedSlope} m/km exposed-rock threshold. Steeper ground is assumed to retain less loose material.`,
    residual_regolith:`This cell is not a modelled lake or floodplain and does not meet the rules for exposed rock, downslope-moved material, volcanic material, or river deposition. The remaining surface is treated as weathered local rock.`,
    colluvium:`The coarse slope is ${c.slope_m_per_km.toFixed(1)} m/km, within the model's ${colluviumSlope}–${exposedSlope} m/km band for material moved downslope.`,
    alluvium:`The ground is flat enough (${c.slope_m_per_km.toFixed(1)} m/km, below ${alluviumSlope}), receives enough routed flow (${c.flow_accumulation_cells.toLocaleString()} contributing cells; concentration ${c.flow_concentration_index.toFixed(2)} / 1, above ${alluviumConcentration}), and has a ${c.deposition_index.toFixed(2)} / 1 relative deposition score, above ${alluviumDeposition}.`,
    floodplain:`The hydrology layer identifies ${(floodplainPercent).toFixed(1)}% of this coarse cell as land capable of flooding. That presence overrides the broader surface label, but only that fraction is blended toward flood-deposited soil properties.`,
    lacustrine_sediment:`This cell belongs to modelled lake ${c.lake_id}. Lake status overrides the other surface-material rules because sediment can settle beneath standing water.`,
    volcanic_deposit:`The underlying rock is ${lithology}, and the coarse slope is ${c.slope_m_per_km.toFixed(1)} m/km—at most ${colluviumSlope} m/km, gentle enough for the model to retain a volcanic surface deposit. River deposition, floodplain, and lake rules would override it.`
  };
  const processNote=internal==="alluvium"?` The routed-flow concentration score used by the rule is ${c.flow_concentration_index.toFixed(2)} / 1; it is a world-relative index, not a physical fraction.`:"";
  const displayNotice=state.seaLevel===state.world.sea_level_m?"":` The map's shoreline control is currently ${Math.round(state.seaLevel).toLocaleString()} m, but this class was generated using ${Math.round(state.world.sea_level_m).toLocaleString()} m model sea level and does not change with the display.`;
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(label)}</strong><small>${escapeHtml(summaries[internal]||"The model assigns one coarse surface-material class to this cell.")}</small></div><div class="explain-block"><h3>WHY HERE</h3><p>${escapeHtml(reasons[internal]||"This class follows the model's ordered surface-material rules.")}</p><ul class="cause-list"><li><strong>Underlying rock</strong><em>${escapeHtml(lithology)}</em><span>Rock type supplies the local mineral character. Its hardness and weatherability also influence erosion and the sediment available for transport.</span></li><li><strong>Terrain and water movement</strong><em>${c.slope_m_per_km.toFixed(1)} m/km slope</em><span>Erosion score ${c.erosion_potential.toFixed(2)} / 1 · deposition score ${c.deposition_index.toFixed(2)} / 1. These are relative model indices, not measured rates.</span></li></ul></div><div class="explain-block"><h3>METHOD</h3><p><strong>Scientific term:</strong> soil parent material—the loose mineral material in which soil develops. This map uses the broader name <strong>surface material</strong> because it also includes exposed and submerged bedrock, where soil-forming material may be thin or absent.</p><p>The model starts with rock weathered in place, then applies ordered rules for ocean, steep slopes, volcanic rock, routed deposition, potential floodplain presence, and lakes. Later rules override earlier ones.${escapeHtml(processNote)}</p></div><div class="explain-block"><h3>INTERPRET CAREFULLY</h3><p>One colour represents one coarse class, not a surveyed deposit, its thickness, or a layered sediment column. Transported sediment is not traced to its source rock and is not sorted by grain size.${internal==="floodplain"?` The floodplain colour does not mean the entire cell is flood-deposited; the modelled share here is ${floodplainPercent.toFixed(1)}%.`:""}${escapeHtml(displayNotice)}</p></div><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function continentalityColor(value,ocean=false) {
  if(ocean)return [18,57,78];
  const limit=state.world.config.climate.continentality_distance_km;
  const count=Math.ceil(limit/120);
  const band=value>=1?count:Math.floor(value*limit/120);
  return mixColor([91,190,176],[183,103,57],band/count);
}

function oceanDistanceBand(c) {
  if(modelOceanCell(c))return "Ocean cell";
  const limit=state.world.config.climate.continentality_distance_km;
  if(c.continentality>=1)return `≥${limit.toLocaleString()} km`;
  const distance=c.continentality*limit, lower=Math.floor(distance/120)*120;
  return lower===0?`<${Math.min(120,limit).toLocaleString()} km`:`${lower.toLocaleString()}–${Math.min(lower+120,limit).toLocaleString()} km`;
}

function renderTemperatureExplanation(c,node,value) {
  const config=state.world.config.climate, ocean=modelOceanCell(c);
  const oceanMinimum=rule("climate.ocean_minimum_moderation"), landWeight=config.ocean_moderation_strength*(1-c.continentality), weight=ocean?Math.max(landWeight,oceanMinimum):landWeight;
  const effect=c.temperature_ocean_effect_c, direction=Math.abs(effect)<0.05?"leaves the baseline effectively unchanged":effect>0?"warms this place":"cools this place";
  const story=weight===0?"At or beyond the inland distance limit, the ocean adds no temperature adjustment.":`The ocean ${direction} toward the ${config.ocean_temperature_c.toFixed(1)} °C reference, closing ${(weight*100).toFixed(1)}% of the gap from the latitude baseline.`;
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(value)} annual mean</strong><small>Modelled average across the year, not today's weather.</small></div><div class="explain-block"><h3>WHY HERE</h3><ul class="cause-list"><li><strong>Latitude baseline</strong><em>${c.temperature_latitude_c.toFixed(1)} °C</em><span>Sunlight generally makes places nearer the equator warmer.</span></li><li><strong>Cooling above sea level</strong><em>${signedDegrees(c.temperature_elevation_effect_c)}</em><span>${c.temperature_elevation_effect_c===0?"No elevation cooling applies at or below model sea level.":`Higher ground lowers temperature by ${config.lapse_rate_c_per_km} °C per kilometre above model sea level.`}</span></li><li><strong>Ocean warming or cooling</strong><em>${signedDegrees(effect)}</em><span>${escapeHtml(story)}</span></li></ul></div><details class="explain-block"><summary>Method and continentality</summary><p>Continentality is an inland-distance index: 0 means ocean proximity; 1 means ${config.continentality_distance_km} km from the nearest ocean or farther. Here it is ${c.continentality.toFixed(2)} / 1. It is not a physical percentage or probability.</p><p>Ocean adjustment = (ocean reference − latitude baseline) × weight. Land weight = ${config.ocean_moderation_strength} × (1 − continentality). Ocean cells use at least ${oceanMinimum}. Here the weight is ${weight.toFixed(4)}.</p><p>${escapeHtml(node.approximation)}</p><p>This coarse estimate does not simulate daily weather, ocean currents, or local temperature inversions. Seasonal range is a separate modelled swing around the annual mean, not daily extremes.</p></details><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function renderSecondaryRiverExplanation(c,node) {
  const cfg=state.world.config.hydrology, ocean=modelOceanCell(c), lake=c.lake_id>=0;
  const area=c.flow_accumulation_cells*state.world.cell_width_km*state.world.cell_height_km;
  // Hydrology records every secondary-channel rule a cell fails; the panel only words them.
  const failed=new Set(state.world.secondary_channel_exclusion_names.filter((name,bit)=>c.secondary_channel_exclusion_flags&(1<<bit)));
  const exclusionText={
    no_downstream_cell:"There is no valid downstream connection for a channel reach.",
    major_channel_edge:"This connection belongs to the physical major-river class, which is excluded here. That class is separate from the major-river lines drawn on the map.",
    small_drainage_area:"Too little contributing land meets this layer's minimum drainage area; smaller streams may still exist.",
    low_discharge:"Estimated mean water flow is below this layer's minimum.",
    low_perenniality:"Estimated dry-season flow reliability is below this layer's minimum."
  };
  const present=c.secondary_channel_area_km2>0, reasons=Object.keys(exclusionText).filter(name=>failed.has(name)).map(name=>exclusionText[name]);
  const summary=ocean?"Not applicable in ocean cells":lake?"Lake water is represented separately":present?`${c.secondary_channel_area_km2.toFixed(3)} km² of estimated smaller-river water area`:"No qualifying smaller-river channel estimated here";
  const why=ocean?"Land channels can end at the coast, but their area is assigned to the upstream land cell.":lake?"This layer excludes lake cells; channels entering a lake are assigned to their upstream land cells.":present?`Water collected from ${compactNumber(area,0)} km² of land supplies ${compactNumber(c.discharge_m3_s,1)} m³/s on average. The drainage area, mean flow, and dry-season reliability meet the layer's minima, and this connection is outside the physical major-river class.`:reasons.join(" ");
  const bound=present&&c.secondary_channel_width_m>=cfg.secondary_maximum_width_m?" The width estimate has reached its upper limit; more flow cannot increase width beyond that limit.":present&&c.secondary_channel_width_m<=cfg.secondary_minimum_width_m?" The width estimate is held at its lower limit.":"";
  $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(summary)}</strong><small>Secondary rivers: estimated channel water area, not a count of rivers or creeks. Brighter cyan means more estimated water area; zero does not prove there are no streams.</small></div><div class="explain-block"><h3>WHY HERE</h3><p>${escapeHtml(why)}</p>${ocean||lake?"":`<p>Contributing land: ${compactNumber(area,0)} km² (minimum ${compactNumber(cfg.secondary_min_drainage_area_km2,0)}). Mean flow: ${compactNumber(c.discharge_m3_s,1)} m³/s (minimum ${cfg.secondary_min_discharge_m3_s}). Dry-season reliability: ${c.perenniality_index.toFixed(2)} / 1 (minimum ${cfg.secondary_min_perenniality}); this score is not a probability or the fraction of days with water.</p>`}${present?`<p>The generalized channel is ${c.secondary_channel_length_km.toFixed(1)} km long with an estimated width of ${c.secondary_channel_width_m.toFixed(1)} m. Greater flow increases estimated width within configured limits; a longer or wider channel gives more water area.${escapeHtml(bound)}</p>`:""}</div><details class="explain-block"><summary>Method, units, and limitations</summary><p>Scientific/model alias: secondary rivers. The model estimates one channel along each qualifying directed connection between cell centres, allowing for the world's east–west wrap. Its area is assigned to the upstream cell; it is not a surveyed water polygon contained inside that cell.</p><p>Width = ${cfg.secondary_reference_width_m} m × (mean flow / ${cfg.secondary_reference_discharge_m3_s} m³/s)^${cfg.secondary_width_discharge_exponent}, bounded between ${cfg.secondary_minimum_width_m} and ${cfg.secondary_maximum_width_m} m. Channel area = length in km × width in m / 1,000. For example, 25 km × 12 m = 0.300 km², or 30 hectares of water surface. This is area, not a river count or a measure of flooding duration.</p><p>A connection is excluded as major when its upstream cell meets all physical major-channel minima and its downstream cell is also major, lake, or ocean. Physical minima are ${cfg.major_channel_min_drainage_area_km2} km² of drainage, ${cfg.major_channel_min_discharge_m3_s} m³/s of mean flow, and branching rank (Strahler stream order) ${cfg.major_channel_min_stream_order}. Separate display thresholds select the drawn major-river network.</p><p>Dry-season reliability is the lowest seasonal/annual mean flow ratio divided by ${cfg.perennial_reference_ratio}, capped at 1. It does not prove continuous flow. Tiny headwater streams, multiple channels within one cell, surveyed banks, groundwater support, and short dry periods are unresolved. Cyan colour saturates at 2 km²; that display ceiling does not cap the exported area. The display-only shoreline control does not recalculate channels.</p></details><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function renderExplainability() {
  if(!state.world||state.selectedIndex===null)return;
  if(state.selectedCentreId!==null){inspectSettlementSite(state.selectedCentreId);return;}
  if(state.selectedConnectionId!==null){renderConnectionInspector();return;}
  if(state.selectedRiverSegmentId!==null){renderRiverInspector();return;}
  const definition=activeLayerDefinition(),node=selectedAtlasNode(),value=activeLayerValue(state.selectedIndex),fieldValue=state.world.cell_columns[definition.field]?.[state.selectedIndex],stats=statisticsForField(definition.field),percentile=percentileForCell(definition.field,state.selectedIndex,stats,fieldValue);
  const cell=materializeCell(state.selectedIndex);
  const percentileDescription=definition.soilOnly&&!modelLandCell(cell)
    ? "Ocean · excluded from mineral-soil statistics"
    : definition.field==="potential_productivity_kg_m2_year"&&cell.biome_code===0
    ? "Open water · excluded from terrestrial productivity statistics"
    : percentile===null?"Categorical result":`Percentile ${percentile} across ${definition.soilOnly||definition.field==="potential_productivity_kg_m2_year"?"terrestrial":"all world"} cells`;
  if(state.layer==="continentality"&&node){
    const limit=state.world.config.climate.continentality_distance_km;
    $("causesPanel").innerHTML=`<div class="explain-hero"><span>SUMMARY</span><strong>${escapeHtml(value)}</strong><small>Approximate distance to the nearest ocean cell in the model.</small></div><div class="explain-block"><h3>WHY IT MATTERS</h3><p>Farther inland, ocean warming or cooling weakens, seasonal temperature swings increase, and the model's added land-recycled precipitation decreases.</p></div><details class="explain-block"><summary>Method and limitations</summary><p>Scientific term: continentality. The model divides nearest-ocean distance by ${limit.toLocaleString()} km and caps the index at 1. The map translates that index into 120 km bands. The final band means ${limit.toLocaleString()} km or farther; the exact distance beyond the limit is not retained. Ocean cells are dark blue. Distances are approximate on this coarse grid; the display-only sea-level control does not recalculate them.</p></details>`;
  }else if(state.layer==="elevation"&&node){
    renderElevationExplanation(cell,node,value,percentile);
  } else if(state.layer==="parent_material"&&node){
    renderSurfaceMaterialExplanation(cell,node);
  } else if(state.layer==="temperature"&&node){
    renderTemperatureExplanation(cell,node,value);
  } else if((state.layer==="hydrology"||state.layer==="watersheds")&&node){
    renderHydrologyExplanation(cell,node);
    if(state.layer==="hydrology") {
      const channel=cell.secondary_channel_area_km2>0?`${cell.secondary_channel_width_m.toFixed(1)} m estimated width · ${cell.secondary_channel_area_km2.toFixed(3)} km² channel water area`:"No qualifying smaller channel estimated; smaller streams may exist.";
      $("causesPanel").innerHTML+=`<div class="explain-block"><h3>CHANNEL AND SURROUNDING HABITAT</h3><p>${escapeHtml(channel)}</p><p>Potential floodplain: ${(cell.geomorphic_floodplain_fraction*100).toFixed(1)}% of cell. River-mouth habitat: ${cell.estuary_area_km2.toFixed(1)} km².</p><p>Channel colors show annual mean flow. Smaller-channel widths are exaggerated for visibility; mouth dots are symbols, not mapped habitat boundaries. Select Floodplain habitat to inspect surrounding wetland extent.</p></div>`;
    }
  } else if(state.layer==="secondary_rivers"&&node){
    renderSecondaryRiverExplanation(cell,node);
  } else if(state.layer==="floodplains"&&node){
    const area=cell.geomorphic_floodplain_fraction*state.world.cell_width_km*state.world.cell_height_km,cfg=state.world.config.hydrology;
    $("causesPanel").innerHTML=`<div class="explain-hero"><span>FLOODPLAINS</span><strong>${area.toFixed(1)} km² of potential floodplain</strong><small>${(cell.geomorphic_floodplain_fraction*100).toFixed(1)}% of this cell. The map shows potential physical extent; exact banks and flood boundaries are unresolved.</small></div><div class="explain-block"><h3>WHY HERE</h3><p>${escapeHtml(node.approximation)}</p></div><div class="explain-block"><h3>SEASONAL FLOODING</h3><p>Annual flooded area-time here: <strong>${cell.floodplain_aquatic_area_equivalent_km2.toFixed(2)} km²-year</strong>. This combines how much land floods with how long it remains flooded. For example, 40 km² flooded for three months contributes 10 km²-year.</p><p>The model divides each season's mean river flow by annual mean flow. Flooding response starts above ${cfg.floodplain_overbank_ratio_start} times mean flow and rises to full response at ${(cfg.floodplain_overbank_ratio_start+cfg.floodplain_overbank_ratio_range).toFixed(1)} times mean flow. Here, the wettest season averages ${cell.high_flow_ratio.toFixed(2)} times mean flow.</p><p>Calculation: cell area × potential floodplain fraction × average seasonal flooding response. The response is a modeled area-and-duration weight, not a measured number of flooded days. Seasonal averages miss brief flood peaks.</p></div><div class="explain-block"><h3>WHAT IT AFFECTS</h3><p>Potential extent influences river-deposited soil properties. Annual flooded area-time contributes floodplain fishing resources and seasonal wet-ground exposure in agriculture. These calculations continue even without a separate inundation map layer.</p></div>`;
  } else if(state.layer==="precipitation"&&node){
    renderPrecipitationExplanation(cell,node,value,percentile);
  } else if(node){
    const incoming=state.world.model_atlas.relations.filter(relation=>relation.target===node.id);
    const causes=incoming.map(relation=>{const source=atlasNodeById(relation.source);return `<li><strong>${escapeHtml(source.label)}</strong><em>${escapeHtml(atlasValue(source)??"derived")}</em><span>${escapeHtml(relation.description)}</span></li>`;}).join("");
    $("causesPanel").innerHTML=`<div class="explain-hero"><span>ACTIVE RESULT</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(percentileDescription)} · ${escapeHtml(node.label)}</small></div><div class="explain-block"><h3>MODEL RULE</h3><p>${escapeHtml(node.approximation)}</p></div><div class="explain-block"><h3>DIRECT CAUSES</h3><ul class="cause-list">${causes||"<li><strong>Generated source field</strong><span>This result has no registered incoming relation.</span></li>"}</ul></div><div class="explain-block"><h3>KNOWN LIMITATIONS</h3><p>${escapeHtml(node.limitations.join(" · ")||"No limitations are registered for this node.")}</p></div><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
  } else {
    $("causesPanel").innerHTML=`<div class="explain-hero"><span>ACTIVE RESULT</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(percentileDescription)}</small></div><div class="explain-block"><h3>TRACE STATUS</h3><p>This display layer combines or classifies exported fields and does not yet have a single atlas node. Open Trace model to inspect its contributing subsystem.</p></div>`;
  }
  const rows=Object.entries(cell).sort(([a],[b])=>a.localeCompare(b)).map(([field,raw])=>`<tr><td>${escapeHtml(field)}</td><td>${escapeHtml(formatFieldValue(field,raw))}</td></tr>`).join("");
  const elevationAudit=state.layer==="elevation"&&node?`<div class="explain-block"><h3>ELEVATION FIELDS</h3><p><code>elevation_m</code> = ${escapeHtml(String(cell.elevation_m))} m · <code>unclipped_elevation_m</code> = ${escapeHtml(String(cell.unclipped_elevation_m))} m · <code>elevation_clip_adjustment_m</code> = ${escapeHtml(String(cell.elevation_clip_adjustment_m))} m · <code>base_elevation_m</code> = ${escapeHtml(String(cell.base_elevation_m))} m · <code>tectonic_effect_m</code> = ${escapeHtml(String(cell.tectonic_effect_m))} m · <code>regional_variation_m</code> = ${escapeHtml(String(cell.regional_variation_m))} m · <code>terrain_detail_m</code> = ${escapeHtml(String(cell.terrain_detail_m))} m · <code>nearest_boundary_id</code> = ${cell.nearest_boundary_id<0?"none":escapeHtml(String(cell.nearest_boundary_id))} · configured <code>sea_level_m</code> = ${escapeHtml(String(state.world.sea_level_m))} m · displayed sea level = ${escapeHtml(String(state.seaLevel))} m</p><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a></div>`:"";
  const precipitationAudit=state.layer==="precipitation"&&node?`<div class="explain-block"><h3>PRECIPITATION FIELDS</h3><p><code>annual_precipitation_mm</code> = ${escapeHtml(String(cell.annual_precipitation_mm))} mm/year · <code>background_precipitation_mm</code> = ${escapeHtml(String(cell.background_precipitation_mm))} mm/year · <code>orographic_precipitation_mm</code> = ${escapeHtml(String(cell.orographic_precipitation_mm))} mm/year · <code>atmospheric_moisture</code> = ${escapeHtml(String(cell.atmospheric_moisture))} (normalized model index, not humidity or probability)</p><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a></div>`:"";
  const surfaceMaterialAudit=state.layer==="parent_material"&&node?`<div class="explain-block"><h3>SURFACE-MATERIAL FIELDS</h3><p><code>parent_material_code</code> = ${escapeHtml(String(cell.parent_material_code))} (${escapeHtml(state.world.parent_material_names[cell.parent_material_code])}) · <code>lithology_code</code> = ${escapeHtml(String(cell.lithology_code))} (${escapeHtml(state.world.lithology_names[cell.lithology_code])}) · <code>slope_m_per_km</code> = ${escapeHtml(String(cell.slope_m_per_km))} m/km · <code>erosion_potential</code> = ${escapeHtml(String(cell.erosion_potential))} (relative index) · <code>deposition_index</code> = ${escapeHtml(String(cell.deposition_index))} (world-normalized index) · <code>flow_accumulation_cells</code> = ${escapeHtml(String(cell.flow_accumulation_cells))} cells · <code>geomorphic_floodplain_fraction</code> = ${escapeHtml(String(cell.geomorphic_floodplain_fraction))} · <code>lake_id</code> = ${cell.lake_id<0?"none":escapeHtml(String(cell.lake_id))}</p><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a></div>`:"";
  $("rawPanel").innerHTML=`${elevationAudit}${precipitationAudit}${surfaceMaterialAudit}<table class="raw-table"><thead><tr><th>Exported field</th><th>Exact value</th></tr></thead><tbody>${rows}</tbody></table>`;
  setInspectorTab(state.inspectorTab);
}

function setInspectorTab(tab) {
  state.inspectorTab=tab;
  const riverSelected=state.selectedRiverSegmentId!==null,connectionSelected=state.selectedConnectionId!==null,centreSelected=state.selectedCentreId!==null,featureSelected=riverSelected||connectionSelected||centreSelected;
  document.querySelectorAll("[data-inspector-tab]").forEach(button=>{const active=button.dataset.inspectorTab===tab;button.classList.toggle("active",active);button.setAttribute("aria-selected",String(active));});
  $("cellIntro").hidden=state.selectedIndex!==null||featureSelected||tab!=="summary";
  $("cellDetails").hidden=state.selectedIndex===null||featureSelected||tab!=="summary";
  $("riverDetails").hidden=!riverSelected||tab!=="summary";
  $("connectionDetails").hidden=!connectionSelected||tab!=="summary";
  $("centreDetails").hidden=!centreSelected||tab!=="summary";
  $("causesPanel").hidden=tab!=="causes";
  $("rawPanel").hidden=tab!=="raw";
}

function filterLayers() {
  const query=$("layerSearch").value.trim().toLowerCase(),category=$("layerCategory").value;
  document.querySelectorAll(".layer").forEach(button=>{const definition=button.dataset.resourceId?{category:"ecology"}:button.dataset.layer==="resource"?{category:"soil"}:button.dataset.layer?.startsWith("food_")?{category:"ecology"}:layerDefinitions[button.dataset.layer];const matchesQuery=!query||`${button.textContent} ${button.dataset.searchAliases||""}`.toLowerCase().includes(query),matchesCategory=category==="all"||definition?.category===category;button.classList.toggle("filtered-out",!(matchesQuery&&matchesCategory));});
}

function layerFieldAvailable(button) {
  const field=button.dataset.resourceId?`resource_potential_${button.dataset.resourceId}`:button.dataset.layer==="resource"?`resource_potential_${state.resourceId}`:layerDefinitions[button.dataset.layer]?.field;
  return !field||state.world.cell_columns[field]?.length===state.world.grid_width*state.world.grid_height;
}

function syncLayerAvailability() {
  document.querySelectorAll(".layer").forEach(button=>{
    button.disabled=!layerFieldAvailable(button);
    button.title=button.disabled?"This layer is absent from the loaded world export. Regenerate the world.":"";
  });
  const missing=["ecology_lithothermes_range","ecology_lithothermes_presence","resource_potential_abandoned_tower_aggregate"].some(field=>!state.world.cell_columns[field]);
  $("ecologyDataStatus").hidden=!missing;
  $("ecologyDataStatus").textContent=missing?"Geothermal ecology is absent from this world export. Regenerate the world to inspect its range and resources.":"";
}

function populateResourceSelector() {
  const select=$("resourceSelector"), definitions=state.world.resource_potential?.definitions||{};
  select.replaceChildren();
  const foodSummaries=new Set(["arable","orchard"]);
  const available=Object.values(definitions).filter(item=>!foodSummaries.has(item.id));
  const groups={};available.forEach(item=>(groups[item.family]??=[]).push(item));
  Object.entries(groups).forEach(([family,items])=>{const group=document.createElement("optgroup");group.label=humanize(family);items.forEach(item=>{const option=document.createElement("option");option.value=item.id;option.textContent=item.name;group.appendChild(option);});select.appendChild(group);});
  if(!available.some(item=>item.id===state.resourceId))state.resourceId=available[0]?.id;select.value=state.resourceId;
}

function atlasNodeById(id) { return state.world.model_atlas.nodes.find(node=>node.id===id); }
function escapeHtml(value) { return String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c])); }
function atlasValue(node) {
  if(node.id==="network_development.centres"&&state.selectedCentreId){const centre=developedCentreById(state.selectedCentreId);return centre?`${centre.development_strength.toFixed(3)} strength`:null;}
  if(node.id==="settlement_snapshot.settlements"&&state.selectedCentreId){const settlement=settlementByCandidateId(state.selectedCentreId);return settlement?`${compactNumber(settlement.population_reference_people,0)} reference people`:"Unoccupied candidate";}
  if(node.id==="network_development.links"&&state.selectedConnectionId){const link=developedLinkById(state.selectedConnectionId);return link?`${link.sustained_activity_index.toFixed(3)} activity · ${link.selected?"selected":"not selected"}`:null;}
  if(node.id==="sailing.route"&&sailingSelection.routes){const route=sailingSelection.routes[sailingSelection.variant];return route.status==="found"?`${compactNumber(route.totalDifficulty,1)} km equivalent · ${compactNumber(route.totalKm,1)} km`:route.status;}
  if(state.selectedIndex===null || !node.output_field)return null;
  const c=materializeCell(state.selectedIndex), value=c[node.output_field];
  if(value===undefined || value===null)return null;
  if(node.id.startsWith("soil.")&&!modelLandCell(c))return "No terrestrial mineral soil";
  if(node.id==="soil.texture")return `Sand ${Math.round(c.sand_fraction*100)}% · Silt ${Math.round(c.silt_fraction*100)}% · Clay ${Math.round(c.clay_fraction*100)}%`;
  if(node.output_field==="continentality")return oceanDistanceBand(c);
  if(node.output_field==="lithology_code")return humanize(state.world.lithology_names[value]);
  if(node.output_field==="parent_material_code")return surfaceMaterialLabel(state.world.parent_material_names[value]);
  if(node.output_field==="soil_class_code")return humanize(state.world.soil_class_names[value]);
  if(node.output_field==="soil_drainage_code")return humanize(state.world.drainage_names[value]);
  if(node.output_field==="biome_code")return humanize(state.world.biome_names[value]);
  if(node.output_field==="wind_x")return `${compass(c.wind_x,c.wind_y)} (${c.wind_x.toFixed(2)}, ${c.wind_y.toFixed(2)})`;
  if(node.output_field==="downstream_x")return c.downstream_x>=0?`${c.downstream_x}, ${c.downstream_y}`:"outlet";
  if(node.output_field.endsWith("_id") || node.output_field.endsWith("_index"))return value<0?"none":String(value);
  if(typeof value!=="number")return humanize(String(value));
  if(node.unit==="fraction")return `${Math.round(value*100)}%`;
  if(node.unit==="cells")return Math.round(value).toLocaleString();
  const digits=Math.abs(value)<10?2:Math.abs(value)<100?1:0;
  return `${value.toLocaleString(undefined,{maximumFractionDigits:digits})}${node.unit?` ${node.unit}`:""}`;
}

function renderAtlasFilters() {
  const holder=$("atlasFilters"); holder.replaceChildren();
  [{id:"all",label:"Overview"},...state.world.model_atlas.subsystems].forEach(item=>{
    const button=document.createElement("button"); button.type="button"; button.textContent=item.label;
    button.classList.toggle("active",state.atlasSubsystem===item.id);
    button.addEventListener("click",()=>{state.atlasSubsystem=item.id;state.atlasNode=null;renderAtlas();});
    holder.appendChild(button);
  });
}

function svgElement(name, attrs={}) {
  const element=document.createElementNS("http://www.w3.org/2000/svg",name);
  Object.entries(attrs).forEach(([key,value])=>element.setAttribute(key,value));
  return element;
}

function wrappedLabel(label) {
  const words=label.split(" "), lines=[""];
  words.forEach(word=>{const last=lines.length-1;if((lines[last]+" "+word).trim().length>19&&lines[last])lines.push(word);else lines[last]=(lines[last]+" "+word).trim();});
  return lines.slice(0,2);
}

function renderAtlasOverview(graph) {
  const atlas=state.world.model_atlas,ids=new Set(atlas.subsystems.map(item=>item.id)),relations=atlas.subsystem_relations.filter(([a,b])=>ids.has(a)&&ids.has(b)),rank=Object.fromEntries(atlas.subsystems.map(item=>[item.id,0]));
  for(let pass=0;pass<atlas.subsystems.length;pass++)relations.forEach(([a,b])=>{rank[b]=Math.max(rank[b],rank[a]+1);});
  const maxRank=Math.max(...Object.values(rank)),groups=Array.from({length:maxRank+1},()=>[]);atlas.subsystems.forEach(item=>groups[rank[item.id]].push(item));
  const maxRows=Math.max(...groups.map(group=>group.length)),width=Math.max(880,(maxRank+1)*180+60),height=Math.max(410,maxRows*82+60),positions={};
  groups.forEach((group,column)=>{const spacing=height/(group.length+1);group.forEach((item,row)=>positions[item.id]=[30+column*(width-210)/Math.max(maxRank,1),spacing*(row+1)-26]);});
  const svg=svgElement("svg",{viewBox:`0 0 ${width} ${height}`,role:"img","aria-label":"Dependencies between simulation subsystems"});
  const defs=svgElement("defs"), marker=svgElement("marker",{id:"atlasArrow",viewBox:"0 0 10 10",refX:"8",refY:"5",markerWidth:"6",markerHeight:"6",orient:"auto-start-reverse"});
  marker.appendChild(svgElement("path",{d:"M 0 0 L 10 5 L 0 10 z",fill:"#69736f"}));defs.appendChild(marker);svg.appendChild(defs);
  relations.forEach(([a,b])=>{const [x1,y1]=positions[a],[x2,y2]=positions[b];const path=svgElement("path",{d:`M ${x1+70} ${y1+26} C ${(x1+x2)/2+70} ${y1+26}, ${(x1+x2)/2} ${y2+26}, ${x2} ${y2+26}`,class:"atlas-edge", "marker-end":"url(#atlasArrow)"});svg.appendChild(path);});
  atlas.subsystems.forEach(item=>{const [x,y]=positions[item.id], group=svgElement("g",{class:"atlas-node",role:"button","aria-label":`${item.label}: ${item.summary}`,tabindex:"0"});group.appendChild(svgElement("rect",{x,y,width:140,height:52}));const text=svgElement("text",{x:x+70,y:y+23,"text-anchor":"middle"});text.textContent=item.label;group.appendChild(text);const sub=svgElement("text",{x:x+70,y:y+39,"text-anchor":"middle",class:"node-subsystem"});sub.textContent="OPEN SUBSYSTEM";group.appendChild(sub);const activate=()=>{state.atlasSubsystem=item.id;state.atlasNode=null;renderAtlas();};group.addEventListener("click",activate);group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activate();}});svg.appendChild(group);});
  graph.appendChild(svg);
  const detail=$("atlasDetail");detail.innerHTML=`<div class="atlas-detail-empty">Choose a subsystem to expand its calculations. ${state.selectedIndex===null?"Select a map cell first to add local values to the diagram.":"Nodes with a green tint have a value for the selected map cell."}</div>`;
}

function renderAtlasSubsystem(graph) {
  const atlas=state.world.model_atlas, own=atlas.nodes.filter(n=>n.subsystem===state.atlasSubsystem), ownIds=new Set(own.map(n=>n.id));
  const incoming=atlas.relations.filter(r=>ownIds.has(r.target)&&!ownIds.has(r.source)).map(r=>atlasNodeById(r.source));
  const nodes=[...new Map([...incoming,...own].map(n=>[n.id,n])).values()], ids=new Set(nodes.map(n=>n.id));
  const relations=atlas.relations.filter(r=>ids.has(r.source)&&ids.has(r.target)&&(ownIds.has(r.target)||ownIds.has(r.source)));
  const rank=Object.fromEntries(nodes.map(n=>[n.id,0]));
  for(let pass=0;pass<nodes.length;pass++)relations.forEach(r=>{rank[r.target]=Math.max(rank[r.target],rank[r.source]+1);});
  const maxRank=Math.max(...Object.values(rank)), groups=Array.from({length:maxRank+1},()=>[]);nodes.forEach(n=>groups[rank[n.id]].push(n));
  const maxRows=Math.max(...groups.map(group=>group.length)), width=Math.max(760,(maxRank+1)*185+60), height=Math.max(390,maxRows*66+50), positions={};
  groups.forEach((group,column)=>{const spacing=height/(group.length+1);group.forEach((node,row)=>positions[node.id]=[30+column*(width-210)/Math.max(maxRank,1),spacing*(row+1)-23]);});
  const svg=svgElement("svg",{viewBox:`0 0 ${width} ${height}`,role:"img","aria-label":`${state.atlasSubsystem} model dependencies`});
  const defs=svgElement("defs"), marker=svgElement("marker",{id:"atlasArrowDetail",viewBox:"0 0 10 10",refX:"8",refY:"5",markerWidth:"6",markerHeight:"6",orient:"auto-start-reverse"});marker.appendChild(svgElement("path",{d:"M 0 0 L 10 5 L 0 10 z",fill:"#69736f"}));defs.appendChild(marker);svg.appendChild(defs);
  relations.forEach(r=>{const [x1,y1]=positions[r.source],[x2,y2]=positions[r.target], startX=x1+150,endX=x2;const path=svgElement("path",{d:`M ${startX} ${y1+23} C ${(startX+endX)/2} ${y1+23}, ${(startX+endX)/2} ${y2+23}, ${endX} ${y2+23}`,class:`atlas-edge ${r.role}`,"marker-end":"url(#atlasArrowDetail)"});const title=svgElement("title");title.textContent=r.description;path.appendChild(title);svg.appendChild(path);});
  nodes.forEach(node=>{const [x,y]=positions[node.id], value=atlasValue(node), classes=["atlas-node"];if(value!==null)classes.push("has-value");if(state.atlasNode===node.id)classes.push("selected");const group=svgElement("g",{class:classes.join(" "),role:"button","aria-label":node.label,tabindex:"0"});group.appendChild(svgElement("rect",{x,y,width:150,height:46}));wrappedLabel(node.label).forEach((line,index)=>{const text=svgElement("text",{x:x+75,y:y+19+index*13,"text-anchor":"middle"});text.textContent=line;group.appendChild(text);});const activate=()=>{state.atlasNode=node.id;renderAtlasSubsystemDetail(node);graph.querySelectorAll(".atlas-node").forEach(n=>n.classList.remove("selected"));group.classList.add("selected");};group.addEventListener("click",activate);group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activate();}});svg.appendChild(group);});
  graph.appendChild(svg);
  const selected=state.atlasNode?atlasNodeById(state.atlasNode):own[own.length-1];
  if(selected){state.atlasNode=selected.id;renderAtlasSubsystemDetail(selected);svg.querySelectorAll(".atlas-node").forEach(group=>{if(group.getAttribute("aria-label")===selected.label)group.classList.add("selected");});}
}

function renderAtlasSubsystemDetail(node) {
  const value=atlasValue(node), incoming=state.world.model_atlas.relations.filter(r=>r.target===node.id);
  const relations=incoming.length?`<div><h3>HOW IT GETS HERE</h3><ul class="atlas-limitations">${incoming.map(r=>`<li><strong>${escapeHtml(atlasNodeById(r.source).label)}</strong> — ${escapeHtml(r.description)}</li>`).join("")}</ul></div>`:"";
  $("atlasDetail").innerHTML=`<div class="atlas-detail-head"><h2>${escapeHtml(node.label)}</h2><span class="atlas-current-value">${value===null?(state.selectedIndex===null?"Select a cell for its value":"No direct cell value"):escapeHtml(value)}</span></div><div class="atlas-detail-grid"><div><h3>REAL-WORLD ANALOGUE</h3><p>${escapeHtml(node.real_world_analogue)}</p></div><div><h3>SIMULATION APPROXIMATION</h3><p>${escapeHtml(node.approximation)}</p></div><div><h3>LIMITATIONS</h3><ul class="atlas-limitations">${node.limitations.map(item=>`<li>${escapeHtml(item)}</li>`).join("")}</ul></div>${relations}</div><a class="atlas-source" href="../${escapeHtml(node.source.path)}" target="_blank" rel="noopener">${escapeHtml(node.source.path)}:${node.source.start_line} · ${escapeHtml(node.source.symbol)}()</a>`;
}

function renderAtlas() {
  if(!state.world?.model_atlas)return;
  renderAtlasFilters();const graph=$("atlasGraph");graph.replaceChildren();
  if(state.atlasSubsystem==="all")renderAtlasOverview(graph);else renderAtlasSubsystem(graph);
}

function setWorkspaceView(view) {
  state.view=view;const atlas=view==="atlas",capacity=view==="capacity",settlement=view==="settlement";
  if((capacity||settlement)&&state.selectedRiverSegmentId!==null){clearRiverSelection(true);if(state.selectedIndex!==null)inspectCell(state.selectedIndex);}
  if((capacity||settlement)&&state.selectedConnectionId!==null){clearConnectionSelection(true);if(state.selectedIndex!==null)inspectCell(state.selectedIndex);}
  if(atlas){const node=selectedAtlasNode();if(node){state.atlasSubsystem=node.subsystem;state.atlasNode=node.id;}}
  document.body.classList.toggle("atlas-mode",atlas);document.body.classList.toggle("capacity-mode",capacity);document.body.classList.toggle("settlement-mode",settlement);$("atlasPanel").hidden=!atlas;$("capacityPanel").hidden=!capacity;$("settlementPanel").hidden=!settlement;
  $("showMapView").classList.toggle("active",view==="map");$("showAtlasView").classList.toggle("active",atlas);$("showCapacityView").classList.toggle("active",capacity);$("showSettlementView").classList.toggle("active",settlement);$("resetView").hidden=view!=="map";
  if(atlas)renderAtlas();else if(capacity)renderCapacity();else if(settlement)renderSettlement();else draw();
  requestAnimationFrame(resize);
}

canvas.addEventListener("pointerdown",e=>{if(!state.world)return;hideRiverChooser();hideConnectionChooser();state.dragging=true;state.dragX=state.startX=e.clientX;state.dragY=state.startY=e.clientY;canvas.setPointerCapture(e.pointerId);});
canvas.addEventListener("pointermove",e=>{
  if(!state.world)return;
  const index=screenToCell(e.clientX,e.clientY),cells=state.world.cell_columns,readout=$("hoverReadout");
  const previousRiver=state.hoveredRiver,previousConnectionId=state.hoveredConnectionId,previousFeatureId=state.hoveredGeographicFeatureId;
  const labelHit=!state.dragging&&!state.measurementActive&&!sailingSelection.active?geographicLabelHitAt(e.clientX,e.clientY):null;
  const connectionHit=!labelHit&&!state.dragging&&!state.measurementActive&&!sailingSelection.active?connectionHitsAt(e.clientX,e.clientY)[0]||null:null;
  const riverHit=!labelHit&&!connectionHit&&!state.dragging&&!state.measurementActive&&!sailingSelection.active?riverHitsAt(e.clientX,e.clientY)[0]||null:null;
  state.hoveredIndex=index;state.hoveredRiver=riverHit;state.hoveredConnectionId=connectionHit?.connectionId||null;state.hoveredGeographicFeatureId=labelHit?.id||null;
  const hoverChanged=(previousRiver?.segmentId!==riverHit?.segmentId)||(previousRiver?.reachIndex!==riverHit?.reachIndex)||previousConnectionId!==state.hoveredConnectionId||previousFeatureId!==state.hoveredGeographicFeatureId;
  if(hoverChanged)draw();
  canvas.classList.toggle("river-target",Boolean(riverHit));canvas.classList.toggle("connection-target",Boolean(connectionHit));canvas.classList.toggle("name-target",Boolean(labelHit));
  readout.classList.toggle("river-hover",Boolean(riverHit));readout.classList.toggle("connection-hover",Boolean(connectionHit));
  if(state.measurementActive){const point=screenToWorldPoint(e.clientX,e.clientY);$("cursorCoords").textContent=point?`measure  /  ${point.x.toFixed(0)} km E  /  ${point.y.toFixed(0)} km S`:"measure";}
  else if(labelHit){const name=geographicName(labelHit.id);$("cursorCoords").textContent=`${name.endonym} / ${humanize(name.kind)}`;}
  else if(connectionHit){const edge=connectionById(connectionHit.connectionId);$("cursorCoords").textContent=`potential connection / ${compactNumber(edge.distance_km,0)} km / ${edge.eligible_modes.map(humanize).join(", ")}`;}
  else if(riverHit){const segment=riverSegmentById(riverHit.segmentId);$("cursorCoords").textContent=`river segment ${segment.id} / reach ${riverHit.reachIndex+1} / basin ${segment.watershed_id}`;}
  else $("cursorCoords").textContent=index===null?"—":`cell ${cells.x_index[index]}, ${cells.y_index[index]}  /  ${cells.world_x_km[index].toFixed(0)} km E  /  ${cells.world_y_km[index].toFixed(0)} km S`;
  if(state.measurementActive||index===null||state.dragging)readout.hidden=true;
  else{const rect=canvas.getBoundingClientRect();readout.hidden=false;
    if(sailingSelection.active)readout.innerHTML=`<strong>${sailingRouter.access(index).length?"Coastal departure / destination":"No direct ocean access"}</strong>cell ${cells.x_index[index]}, ${cells.y_index[index]} · ${sailingRouter.access(index).length?"Click to choose":"choose coastal land"}`;
    else if(labelHit){const name=geographicName(labelHit.id),parent=geographicName(geographicFeature(labelHit.id)?.parent_id);readout.innerHTML=`<strong>${escapeHtml(name.endonym)} · ${escapeHtml(humanize(name.kind))}</strong>${parent?`${escapeHtml(parent.endonym)} Ocean<br>`:""}Click to pin this feature`;}
    else if(connectionHit){const edge=connectionById(connectionHit.connectionId);readout.innerHTML=`<strong>Potential connection · ${compactNumber(edge.distance_km,0)} km</strong>${escapeHtml(edge.eligible_modes.map(humanize).join(" · "))}<br>Click to inspect`;}
    else if(riverHit){const segment=riverSegmentById(riverHit.segmentId);readout.innerHTML=`<strong>Major river · segment ${segment.id}</strong>${compactNumber(segment.mean_discharge_m3_s,1)} m³/s mean · reach ${riverHit.reachIndex+1}<br>Click to inspect`;}
    else readout.innerHTML=`<strong>${escapeHtml(activeLayerValue(index))}</strong>cell ${cells.x_index[index]}, ${cells.y_index[index]} · ${state.world.cell_width_km}×${state.world.cell_height_km} km`;
    const x=Math.min(rect.width-190,Math.max(10,e.clientX-rect.left+16)),y=Math.min(rect.height-82,Math.max(10,e.clientY-rect.top+16));readout.style.transform=`translate(${x}px,${y}px)`;
  }
  if(state.measurementActive&&state.measurementStart&&!state.measurementEnd&&!state.dragging){state.measurementPreview=screenToWorldPoint(e.clientX,e.clientY);updateMeasurementPanel();draw();}
  if(state.dragging){const d=devicePixelRatio||1;state.panX+=(e.clientX-state.dragX)*d;state.panY+=(e.clientY-state.dragY)*d;state.dragX=e.clientX;state.dragY=e.clientY;draw();}
});
canvas.addEventListener("pointerleave",()=>{$("hoverReadout").hidden=true;state.hoveredIndex=null;state.hoveredRiver=null;state.hoveredConnectionId=null;state.hoveredGeographicFeatureId=null;state.measurementPreview=null;canvas.classList.remove("river-target","connection-target","name-target");updateMeasurementPanel();draw();});
canvas.addEventListener("pointerup",e=>{const moved=Math.hypot(e.clientX-state.startX,e.clientY-state.startY);state.dragging=false;if(moved>=5)return;if(sailingSelection.active){chooseSailingCoast(screenToCell(e.clientX,e.clientY));return;}if(state.measurementActive){handleMeasurementClick(e.clientX,e.clientY);return;}const labelHit=geographicLabelHitAt(e.clientX,e.clientY);if(labelHit){inspectGeographicFeature(labelHit);return;}const connectionHits=connectionHitsAt(e.clientX,e.clientY);if(connectionHits.length){const d=devicePixelRatio||1,ambiguous=connectionHits.filter(hit=>hit.distance<=connectionHits[0].distance+4*d);if(ambiguous.length>1)showConnectionChooser(ambiguous,e);else inspectConnection(connectionHits[0].connectionId);return;}const riverHits=riverHitsAt(e.clientX,e.clientY);if(riverHits.length){const d=devicePixelRatio||1,ambiguous=riverHits.filter(hit=>hit.distance<=riverHits[0].distance+4*d);if(ambiguous.length>1)showRiverChooser(ambiguous,e);else inspectRiver(riverHits[0]);return;}if(state.selectedRiverSegmentId!==null)clearRiverSelection(false);if(state.selectedConnectionId!==null)clearConnectionSelection(false);state.selectedGeographicFeatureId=null;inspectCell(screenToCell(e.clientX,e.clientY));draw();});
canvas.addEventListener("pointerup",e=>{
  if(sailingSelection.active||state.measurementActive||!state.world?.settlement_snapshot)return;
  if(!$("showOccupiedSettlements").checked&&!$("showCandidateCentres").checked)return;
  if(Math.hypot(e.clientX-state.startX,e.clientY-state.startY)>=5)return;
  if(geographicLabelHitAt(e.clientX,e.clientY))return;
  const rect=canvas.getBoundingClientRect(),d=devicePixelRatio||1,px=(e.clientX-rect.left)*d,py=(e.clientY-rect.top)*d,t=transform(),firstLeft=((t.left%t.drawW)+t.drawW)%t.drawW-t.drawW;
  let nearest=null,best=11*d;
  const visible=$("showOccupiedSettlements").checked?state.world.settlement_snapshot.settlements:[];
  const candidates=$("showCandidateCentres").checked?state.world.population_geography.candidates:[];
  for(const item of [...visible,...candidates]){const centre=candidateById(item.candidate_id||item.id);if(!centre)continue;
    for(let copy=-1;copy<=2;copy++){const [x,y]=wrappedMapPoint(centre.x_km,centre.y_km,t,firstLeft,copy),distance=Math.hypot(px-x,py-y);
      if(distance<best){best=distance;nearest=centre.id;}}}
  if(nearest){e.stopImmediatePropagation();state.dragging=false;inspectSettlementSite(nearest);}
},true);
canvas.addEventListener("pointercancel",()=>{state.dragging=false;});
canvas.addEventListener("wheel",e=>{e.preventDefault();const rect=canvas.getBoundingClientRect(),d=devicePixelRatio||1,px=(e.clientX-rect.left)*d,py=(e.clientY-rect.top)*d,old=transform(),oldZoom=state.zoom,newZoom=Math.max(.55,Math.min(12,oldZoom*Math.exp(-e.deltaY*.001))),ratio=newZoom/oldZoom;if(newZoom===oldZoom)return;state.zoom=newZoom;const next=transform();const wantedLeft=px-(px-old.left)*ratio,wantedTop=py-(py-old.top)*ratio;state.panX+=wantedLeft-next.left;state.panY+=wantedTop-next.top;draw();},{passive:false});
function updateFoodYieldLegend() {
  const legend=$("foodYieldLegend"),category=state.layer.startsWith("food_")?state.layer.slice(5):null;
  legend.hidden=!category;if(!category)return;
  const system=foodSystem(category);$("foodYieldLegendMax").textContent=`${Math.round(system.reference_yield_kg_per_ha_year).toLocaleString()} kg/ha/yr`;
}
function updateResourceLegend(){
  $("resourceLegend").hidden=state.layer!=="resource";
  const geothermal=state.layer==="resource"&&geothermalResources.has(state.resourceId);
  $("geothermalResourceHint").hidden=!geothermal;
  if(geothermal){
    const count=(state.world.ecological_features?.geothermal_candidates||[]).filter(site=>site.status==="selected").length;
    $("geothermalResourceHint").textContent=`Yellow dots mark ${count} possible Lithothermes colony site${count===1?"":"s"}. This resource has no modeled potential away from selected colonies.`;
  }
}
document.querySelectorAll(".layer").forEach(btn=>btn.addEventListener("click",()=>{if(!state.world||!layerFieldAvailable(btn))return;document.querySelector(".layer.active")?.classList.remove("active");btn.classList.add("active");if(btn.dataset.resourceId){state.resourceId=btn.dataset.resourceId;$("resourceSelector").value=state.resourceId;Object.keys(rasters).forEach(key=>delete rasters[key]);statisticsCache.clear();}state.layer=btn.dataset.layer;if(state.layer!=="hydrology"&&state.selectedRiverSegmentId!==null)clearRiverSelection(true);updateRiverInteractionState();updateFoodYieldLegend();updateResourceLegend();updateMapLegend();renderExplainability();draw();if(state.selectedIndex!==null)inspectCell(state.selectedIndex);}));
$("resourceSelector").addEventListener("change",event=>{state.resourceId=event.target.value;Object.keys(rasters).forEach(key=>delete rasters[key]);statisticsCache.clear();syncLayerAvailability();$("resourceLayer").click();});
["showCoastline","showBoundaries","showBoundaryTypes","showGrid","showWinds","showRivers","showLakes","showPlaceNames","showPotentialConnections","showCandidateCentres","showDevelopedLinks","showOccupiedSettlements"].forEach(id=>$(id).addEventListener("change",()=>{if(id==="showRivers"&&!$(id).checked&&state.selectedRiverSegmentId!==null){clearRiverSelection(true);if(state.selectedIndex!==null)inspectCell(state.selectedIndex);}if(id==="showPotentialConnections"&&!$(id).checked&&!$("showDevelopedLinks").checked&&state.selectedConnectionId!==null){clearConnectionSelection(true);if(state.selectedIndex!==null)inspectCell(state.selectedIndex);}if(id==="showPlaceNames"&&!$(id).checked){state.hoveredGeographicFeatureId=null;canvas.classList.remove("name-target");}updateRiverInteractionState();draw();}));
$("featureNames").addEventListener("mouseover",event=>{const button=event.target.closest("[data-feature-id]");if(!button||state.hoveredGeographicFeatureId===button.dataset.featureId)return;state.hoveredGeographicFeatureId=button.dataset.featureId;draw();});
$("featureNames").addEventListener("mouseout",event=>{const button=event.target.closest("[data-feature-id]");if(!button||button.contains(event.relatedTarget)||state.hoveredGeographicFeatureId!==button.dataset.featureId)return;state.hoveredGeographicFeatureId=null;draw();});
$("featureNames").addEventListener("click",event=>{const button=event.target.closest("[data-feature-id]");if(button)inspectGeographicFeature({id:button.dataset.featureId,index:state.selectedIndex});});
$("showOccupiedSettlements").addEventListener("change",()=>{if(!$("showOccupiedSettlements").checked&&state.selectedCentreId!==null){state.selectedCentreId=null;if(state.selectedIndex!==null)inspectCell(state.selectedIndex);draw();}});
$("seaLevel").addEventListener("input",e=>{state.seaLevel=+e.target.value;$("seaOutput").textContent=`${state.seaLevel.toLocaleString()} m`;rebuildRasters();if(state.selectedIndex!==null)inspectCell(state.selectedIndex);else draw();});
$("seamOffset").addEventListener("input",e=>{state.seam=+e.target.value/100;$("seamOutput").textContent=`${e.target.value}%`;draw();});
$("resetView").addEventListener("click",()=>{state.zoom=1;state.panX=state.panY=0;draw();});
$("openRefinement").addEventListener("click",()=>{
  const rect=canvas.getBoundingClientRect();
  const index=state.selectedIndex??(state.world?screenToCell(rect.left+rect.width/2,rect.top+rect.height/2):null);
  const url=new URL("refinement.html",location.href);
  if(index!==null){
    url.searchParams.set("x",index%state.world.grid_width);
    url.searchParams.set("y",Math.floor(index/state.world.grid_width));
  }
  location.href=url.href;
});
$("measureDistance").addEventListener("click",()=>setMeasurementActive(!state.measurementActive));
$("sailingRouteTool").addEventListener("click",()=>setSailingRouteActive(!sailingSelection.active));
$("clearSailingRoute").addEventListener("click",clearSailingRoute);
$("clearMeasurement").addEventListener("click",()=>clearMeasurement(false));
$("showMapView").addEventListener("click",()=>setWorkspaceView("map"));
$("showAtlasView").addEventListener("click",()=>setWorkspaceView("atlas"));
$("showCapacityView").addEventListener("click",()=>setWorkspaceView("capacity"));
$("showSettlementView").addEventListener("click",()=>setWorkspaceView("settlement"));
$("capacityChooseCell").addEventListener("click",()=>setWorkspaceView("map"));
$("capacitySelectCell").addEventListener("click",()=>setWorkspaceView("map"));
$("capacitySpecies").addEventListener("change",event=>{state.capacitySpecies=event.target.value;renderCapacity();});
$("capacityScenario").addEventListener("change",event=>{state.capacityScenario=event.target.value;renderCapacity();});
$("capacityTechnology").addEventListener("change",event=>{state.capacityTechnology=event.target.value;renderCapacity();});
$("settlementChooseCell").addEventListener("click",()=>setWorkspaceView("map"));
$("settlementSelectCell").addEventListener("click",()=>setWorkspaceView("map"));
$("settlementScenario").addEventListener("change",event=>{state.settlementScenario=event.target.value;renderSettlement();});
$("settlementTechnology").addEventListener("change",event=>{state.settlementTechnology=event.target.value;renderSettlement();});
$("settlementEqualMix").addEventListener("click",equalizeSettlementMix);
$("settlementResetMix").addEventListener("click",resetSettlementMix);
document.querySelectorAll("[data-inspector-tab]").forEach(button=>button.addEventListener("click",()=>setInspectorTab(button.dataset.inspectorTab)));
for(const guild of SpeciesInspector.guilds){const option=document.createElement("option");option.value=guild;option.textContent=guild.replaceAll("_"," ");$("speciesGuild").appendChild(option);}
for(const id of ["speciesRealm","speciesGuild","speciesSearch"]){$(id).addEventListener(id==="speciesSearch"?"input":"change",()=>{if(state.selectedIndex!==null){const cell=materializeCell(state.selectedIndex);renderSpeciesInspector(cell,state.world.biome_names[cell.biome_code]);}});}
$("layerSearch").addEventListener("input",filterLayers);
$("layerCategory").addEventListener("change",filterLayers);
$("toggleControls").addEventListener("click",()=>document.body.classList.toggle("controls-open"));
window.addEventListener("keydown",event=>{if(event.key!=="Escape")return;if(state.measurementActive){event.preventDefault();clearMeasurement(true);}else if(state.selectedGeographicFeatureId){event.preventDefault();state.selectedGeographicFeatureId=null;if(state.selectedIndex!==null)inspectCell(state.selectedIndex);draw();}});
window.addEventListener("resize",resize);

fetch("../output/world.json",{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();}).then(world=>{WorldColumns.expand(world);state.world=world;sailingRouter=SailingRouter.create(world);state.seaLevel=world.sea_level_m;$("worldMeta").textContent=`SEED ${world.seed} · ${world.grid_width}×${world.grid_height} CELLS · ${world.cell_width_km} KM RESOLUTION · ${(world.summary.land_fraction*100).toFixed(1)}% LAND`;populateCapacityControls();populateSettlementControls();populateResourceSelector();syncLayerAvailability();renderNetworkSummary();rebuildRasters();updateMapLegend();updateRiverInteractionState();filterLayers();setInspectorTab("summary");$("loading").hidden=true;resize();const params=new URLSearchParams(location.search),match=/^(\d+),(\d+)$/.exec(params.get("cell")||"");if(match){const x=Number(match[1]),y=Number(match[2]);if(x<world.grid_width&&y<world.grid_height){inspectCell(y*world.grid_width+x);const view=params.get("view");if(["atlas","capacity","settlement"].includes(view))setWorkspaceView(view);}}}).catch(error=>{console.error(error);$("loading").hidden=true;$("error").hidden=false;});
fetch("../backend/data/species_catalog.json",{cache:"no-store"}).then(response=>{if(!response.ok)throw Error(response.status);return response.json();}).then(catalog=>{speciesCatalog=catalog;$("speciesCount").textContent=`${catalog.species.length} catalogue species ready · select a cell`;if(state.selectedIndex!==null){const cell=materializeCell(state.selectedIndex);renderSpeciesInspector(cell,state.world.biome_names[cell.biome_code]);}}).catch(error=>{$("speciesCount").textContent=`Species catalogue unavailable: ${error.message}`;});
