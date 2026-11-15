const fs = require('fs'), vm = require('vm'), assert = require('assert');
const world = JSON.parse(fs.readFileSync('output/world.json', 'utf8'));
require("../frontend/world_columns.js").expand(world);
const source = fs.readFileSync('frontend/app.js', 'utf8');
const panel = {innerHTML: ''}, columns = world.cell_columns;
const cell = i => Object.fromEntries(Object.entries(columns).map(([k,v]) => [k,v[i]]));
const context = vm.createContext({state: {world}, $: () => panel, materializeCell: cell,
  compactNumber: (v,n) => Number(v).toFixed(n), escapeHtml: v => String(v)});
vm.runInContext(source.slice(source.indexOf('function modelOcean('), source.indexOf('function modelLand(')),context);
vm.runInContext(source.slice(source.indexOf('function renderSecondaryRiverExplanation('),source.indexOf('function renderExplainability(')),context);
context.node = world.model_atlas.nodes.find(n => n.id === 'hydrology.secondary_rivers');
function render(c) {
  context.cell = c;
  vm.runInContext('renderSecondaryRiverExplanation(cell,node)',context);
  assert(!/undefined|NaN/.test(panel.innerHTML));
  assert(panel.innerHTML.includes('WHY HERE'));
  assert(panel.innerHTML.includes('<details'));
  return panel.innerHTML;
}
function findCell(label, predicate) {
  const index = columns.elevation_m.findIndex((elevation, i) => predicate(i, elevation));
  assert(index >= 0, `Generated world needs ${label}; regenerate output/world.json with the default configuration`);
  return index;
}
const positive = findCell('a secondary-channel cell', i => columns.secondary_channel_area_km2[i] > 0);
const absent = findCell('a land cell without a secondary channel', (i, elevation) =>
  elevation >= world.sea_level_m && columns.lake_id[i] < 0 && columns.secondary_channel_area_km2[i] === 0);
const lake = findCell('a lake cell', i => columns.lake_id[i] >= 0);
const ocean = findCell('an ocean cell', (i, elevation) => elevation < world.sea_level_m);
assert(render(cell(positive)).includes('not a count of rivers or creeks'));
assert(render(cell(absent)).includes('No qualifying smaller-river channel estimated here'));
assert(render(cell(lake)).includes('Lake water is represented separately'));
assert(render(cell(ocean)).includes('Not applicable in ocean'));
const cfg = world.config.hydrology;
assert(render({...cell(positive), secondary_channel_width_m: cfg.secondary_maximum_width_m}).includes('upper limit'));
assert(render({...cell(positive), secondary_channel_width_m: cfg.secondary_minimum_width_m}).includes('lower limit'));
// Exclusion reasons come from hydrology's flags, one bit per failed rule.
const flags = (...names) => names.reduce((bits, name) => bits | (1 << world.secondary_channel_exclusion_names.indexOf(name)), 0);
assert(render({...cell(positive), secondary_channel_area_km2: 0,
  secondary_channel_exclusion_flags: flags('no_downstream_cell', 'low_discharge', 'low_perenniality')}).includes('no valid downstream connection'));
assert(panel.innerHTML.includes('reliability is below'));
assert(render({...cell(positive), secondary_channel_area_km2: 0,
  secondary_channel_exclusion_flags: flags('major_channel_edge')}).includes('belongs to the physical major-river class'));
assert(!render({...cell(positive), secondary_channel_area_km2: 0,
  secondary_channel_exclusion_flags: flags('small_drainage_area')}).includes('belongs to the physical major-river class'));
// Every generated absence must have an explanation; positive and exceptional cells render too.
for(let i=0;i<columns.elevation_m.length;i++) {
  const html=render(cell(i));
  assert(!html.includes('<h3>WHY HERE</h3><p></p>'), `Unexplained absence at ${i}`);
}
console.log('Secondary river explanations render for every generated cell and synthetic boundary states.');
