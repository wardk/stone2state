"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const elements = new Map();
const drawnTexts = [];
let lineSegments = 0;
const context2d = new Proxy({
  createImageData: (width, height) => ({data: new Uint8ClampedArray(width * height * 4)}),
  measureText: text => ({width: text.length * 6}),
  fillText: text => drawnTexts.push(String(text)),
  lineTo: () => { lineSegments++; },
}, {get(target, key) { return target[key] ?? (() => {}); }});
function element(id) {
  if (!elements.has(id)) elements.set(id, {
    id, value: id === "layerSelect" ? "terrain" : "", textContent: "", innerHTML: "",
    width: 0, height: 0, events: {}, classList: {add() {}, remove() {}},
    addEventListener(name, callback) { this.events[name] = callback; },
    getBoundingClientRect() { return {left: 0, top: 0, width: 800, height: 500}; },
    getContext() { return context2d; },
  });
  return elements.get(id);
}
const document = {getElementById: element, createElement: () => element(`canvas${elements.size}`)};
const soil = {parent_material: "alluvium", soil_class: "alluvial", depth_m: 2.4,
  sand_fraction: .3, silt_fraction: .48, clay_fraction: .22, coarse_fragment_fraction: .08,
  ph: 6.4, mineral_nutrient_supply: .7, permeability_mm_h: 20,
  available_water_capacity_mm: 210, waterlogging_fraction: .2, salinity: .35};
const vegetation = {biome: "temperate_forest", potential_productivity_kg_m2_year: 1.4,
  tree_cover_fraction: .65, shrub_cover_fraction: .2, grass_cover_fraction: .1,
  bare_ground_fraction: .05, moisture_availability: .7};
const local = {child_width: 15, child_height: 15, children: Array.from({length: 15}, (_, y) =>
  Array.from({length: 15}, (_, x) => ({x, y, parent_x: 0, parent_y: 0,
    tile_status: "generated", water_kind: "dry_land", terrain_elevation_m: 10 + x * 2,
    water_surface_elevation_m: null, planned_river_channel: false, discharge_m3_s: 0,
    soil, vegetation}))),
  validation: {generated_tiles: 1, water_tiles: 0, pending_tiles: 0, invariant_failures: 0,
    versions: {soil: "tile-soil-1", vegetation: "tile-vegetation-1", views: "tile-views-3"}}, parent_values: "unrounded"};
local.children[5][5].water_kind = "tributary";
local.children[5][5].discharge_m3_s = .8;
local.children[5][5].downstream_1km = [6, 5];
local.children[5][6].water_kind = "tributary";
local.children[5][6].discharge_m3_s = 1.2;
local.children[5][6].downstream_1km = [7, 5];
const overview = {grid_width: 2, grid_height: 2, sea_level_m: 0,
  surface_class_code: [2, 2, 2, 2], elevation_m: [100, 100, 100, 100],
  lake_id: [-1, -1, -1, -1], river_nodes: []};
const calls = [];
const location = {href: "http://localhost/frontend/refinement.html?rx=5&ry=5", search: "?rx=5&ry=5"};
const sandbox = {document, location, URL, URLSearchParams, console,
  window: {devicePixelRatio: 1, addEventListener() {}},
  history: {replaceState(_a, _b, url) { location.href = String(url); location.search = url.search; }},
  navigator: {clipboard: {writeText: async () => {}}},
  ResizeObserver: class {observe() {}},
  setTimeout(callback) { queueMicrotask(callback); return 1; }, clearTimeout() {},
  fetch: async url => { calls.push(url); return {ok: true, json: async () =>
    url.includes("/api/refinement/overview") ? overview : local}; },
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../frontend/refinement.js"), "utf8"), sandbox);

(async () => {
  for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
  assert(calls.some(url => url.includes("/api/tile/local?")), "loads the 1 km view");
  assert(!calls.some(url => url.includes("/api/tile/region?")), "does not load the 5 km map");
  assert.match(element("localFacts").innerHTML, /Alluvial/);
  assert(lineSegments > 0, "shows contours in low-relief terrain");
  const beforeWater = lineSegments;
  element("layerSelect").value = "water";
  element("layerSelect").events.change();
  assert(lineSegments > beforeWater, "connects stream cells in the water view");
  assert.match(element("localFacts").innerHTML, /Flows to/);
  const seamStep = sandbox.streamStep({x: 49, y: 4, downstream_1km: [0, 4]}, 50);
  assert.equal(seamStep.dx, 1);
  assert.equal(seamStep.dy, 0);
  element("layerSelect").value = "soil_class";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("Alluvial"), "labels the soil class on the map");
  assert.match(element("mapValue").textContent, /Alluvial/);
  element("layerSelect").value = "soil_depth";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("2.4 m"), "labels soil depth on the map");
  assert.match(element("mapValue").textContent, /2\.4 m soil depth/);
  element("layerSelect").value = "salinity";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("0.35"), "labels local salinity on the map");
  assert.match(element("mapValue").textContent, /0\.35 salinity index/);
  assert.match(element("localFacts").innerHTML, /Soil salinity/);
  element("layerSelect").value = "nutrients";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("0.70"), "labels local nutrients on the map");
  assert.match(element("mapValue").textContent, /0\.70 nutrient index/);
  element("layerSelect").value = "waterlogging";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("20%"), "labels local waterlogging on the map");
  assert.match(element("mapValue").textContent, /20% waterlogging/);
  element("layerSelect").value = "biome";
  element("layerSelect").events.change();
  assert(drawnTexts.includes("Temperate Forest"), "labels natural vegetation on the map");
  assert.match(element("mapValue").textContent, /Temperate Forest/);
  element("layerSelect").value = "tree_cover";
  element("layerSelect").events.change();
  assert.match(element("mapValue").textContent, /65% potential tree cover/);
  element("layerSelect").value = "soil_depth";
  element("layerSelect").events.change();
  assert.match(location.href, /layer=soil_depth/);
  assert.equal(element("status").textContent, "1 km detail ready");
  const html = fs.readFileSync(path.join(__dirname, "../frontend/refinement.html"), "utf8");
  assert.match(html, /class="workspace"/);
  assert(!html.includes("localLegend"), "does not reserve space for a color legend");
})().catch(error => { console.error(error); process.exitCode = 1; });
