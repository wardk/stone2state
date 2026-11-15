// Run with Node from the repository root; exercises the exported world contract.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const world = JSON.parse(fs.readFileSync('output/world.json', 'utf8'));
require("../frontend/world_columns.js").expand(world);
const elements = new Map();
function element() {
  return {getContext: () => ({
    createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}),
    putImageData: () => {},
  })};
}
const context = vm.createContext({assert, world, console, document: {
  getElementById: id => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  },
  createElement: element,
}});
const source = fs.readFileSync('frontend/app.js', 'utf8');
vm.runInContext(source.split('canvas.addEventListener("pointerdown"')[0], context);
vm.runInContext(`
  state.world=world; state.seaLevel=world.sea_level_m;
  const land=world.cell_columns.surface_class_code.findIndex(v=>v===2);
  const ocean=world.cell_columns.surface_class_code.findIndex(v=>v===0);
  assert(land>=0&&ocean>=0);
  let count=0;
  for(const [layer,definition] of Object.entries(layerDefinitions)) {
    if(!definition.diagnostic)continue;
    assert(world.cell_columns[definition.field],layer);
    state.layer=layer;
    state.selectedIndex=land;
    assert(selectedAtlasNode(),layer+' must trace to an atlas node');
    const raster=makeRaster(layer);
    assert.equal(raster.width,world.grid_width);
    assert.equal(raster.height,world.grid_height);
    for(const index of [land,ocean]) {
      assert(diagnosticColor(index,definition).every(Number.isFinite),layer);
    }
    if(definition.soilOnly) {
      assert.equal(activeLayerValue(ocean),'No terrestrial mineral soil');
      const stats=statisticsForField(definition.field);
      const landCount=world.cell_columns.surface_class_code.filter(v=>v===2).length;
      assert.equal(stats.values.length,landCount);
      assert.equal(percentileForCell(definition.field,ocean,stats,0),null);
      state.selectedIndex=ocean;
      assert.equal(atlasValue(selectedAtlasNode()),'No terrestrial mineral soil');
    }
    count++;
  }
  console.log(count+' diagnostic rasters, atlas mappings, and ocean soil sentinels verified');
`,context);
