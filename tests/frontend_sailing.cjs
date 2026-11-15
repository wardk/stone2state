const assert=require("node:assert/strict");
const fs=require("node:fs");
const {create}=require("../frontend/sailing.js");

function fixture(width,height,ocean,windX=1){
  const count=width*height,surface_class_code=Array(count).fill(2);
  for(const [x,y] of ocean)surface_class_code[y*width+x]=0;
  return {grid_width:width,grid_height:height,cell_width_km:10,cell_height_km:10,
    config:{sailing:{wind_influence:0.3}},cell_columns:{surface_class_code,
      wind_x:Array(count).fill(windX),wind_y:Array(count).fill(0),resource_potential_sheltered_harbour:Array(count).fill(0.5)}};
}

const world=fixture(7,3,[[1,1],[2,1],[3,1],[4,1],[5,1]]),router=create(world);
assert.equal(router.access(7).length,1);
const east=router.route(7,13,true),west=router.route(13,7,true),neutral=router.route(7,13,false);
assert.equal(east.status,"found");
assert.equal(east.openWaterKm,40);
assert.equal(neutral.totalDifficulty,neutral.totalKm);
assert.ok(east.totalDifficulty<neutral.totalDifficulty);
assert.ok(west.totalDifficulty>neutral.totalDifficulty);
assert.equal(router.route(0,13).status,"invalid_endpoint");

// A route may cross the cylindrical seam, and a diagonal cannot cut a land corner.
const seam=create(fixture(5,3,[[0,1],[4,1]]));
assert.equal(seam.route(6,8).status,"found");
const blocked=create(fixture(5,4,[[1,1],[2,2]]));
assert.equal(blocked.route(5,13).status,"disconnected");

const generated=JSON.parse(fs.readFileSync("output/world.json","utf8"));
require("../frontend/world_columns.js").expand(generated);
const generatedRouter=create(generated);
const coasts=generated.population_geography.candidates.filter(c=>c.coastal_access);
assert.ok(coasts.length>1);
const a=coasts[0],b=coasts.find(c=>c.x_index!==a.x_index||c.y_index!==a.y_index);
const result=generatedRouter.route(a.y_index*generated.grid_width+a.x_index,b.y_index*generated.grid_width+b.x_index,true);
assert.ok(["found","disconnected"].includes(result.status));
if(result.status==="found")assert.ok(result.path.every(index=>generated.cell_columns.surface_class_code[index]===0));
console.log(`Sailing frontend routing passed: ${coasts.length} coastal candidates; sample ${result.status}.`);
