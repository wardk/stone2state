// Validate comparison interactions using a minimal local DOM/canvas harness.
// This verifies viewer logic; it is not browser layout verification.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const directory=path.resolve(process.argv[2]||'output/network_comparisons');
const html=fs.readFileSync(path.join(directory,'index.html'),'utf8');
const data=JSON.parse(fs.readFileSync(path.join(directory,'data.js'),'utf8').replace(/^window.NETWORK_COMPARISONS=/,'').replace(/;$/,''));
for(const world of data.worlds){
 const reference=world.scenarios[0];
 assert.equal(world.owners.length,world.grid_width*world.grid_height);
 for(const scenario of world.scenarios){
  assert.equal(scenario.gain.length,world.candidates.length);
  assert.equal(scenario.edge_exchange.length,world.links.length);
  assert(scenario.occupation.every(v=>Number.isFinite(v)&&v>=0&&v<=1));
  if(scenario.fixed_clusters){assert.deepEqual(scenario.baseline,reference.baseline);assert.deepEqual(scenario.cluster_of,reference.cluster_of)}
 }
 const control=world.scenarios.find(s=>s.id==='no_exchange');
 assert(control.gain.every(v=>Math.abs(v)<1e-12));assert(control.edge_exchange.every(v=>v===0));
 for(const ensemble of Object.values(world.ensembles)){assert.equal(ensemble.scenario_ids.length,ensemble.count);assert(ensemble.corridor_persistence.every(v=>v>=0&&v<=1))}
}
let operations=0;
const ctx=new Proxy({}, {get(target,name){return name in target?target[name]:(...args)=>{assert(args.every(v=>typeof v!=='number'||Number.isFinite(v)),`finite ${name}`);operations++;}}});
function element(){return {value:'',checked:true,textContent:'',children:[],events:{},append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items},addEventListener(name,fn){this.events[name]=fn},getContext(){return ctx},getBoundingClientRect(){return {left:0,top:0,width:1000,height:625}}}}
const elements=Object.fromEntries(['world','group','scenario','view','routes','description','legend','stats','leftTitle','rightTitle','leftCaption','rightCaption','left','right','detail','gallery','table'].map(id=>[id,element()]));
elements.group.value='parameters';elements.view.value='gain';
const sandbox={window:{NETWORK_COMPARISONS:data},document:{getElementById:id=>{assert(id in elements);return elements[id]},createElement:element,createTextNode:text=>text},console};
vm.createContext(sandbox);const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];assert.equal(scripts.length,1);vm.runInContext(scripts[0][1],sandbox);
assert.equal(elements.gallery.children.length,6);assert.equal(elements.table.children.length,6);
for(const group of ['controls','fixed_seeds','free_seeds','ensemble']){elements.group.value=group;elements.group.events.input();assert(elements.rightTitle.textContent.length>0)}
for(const choice of ['fixed_std','free_routes','free_mean']){elements.scenario.value=choice;elements.scenario.events.input();assert.equal(elements.view.disabled,true)}
elements.group.value='parameters';elements.group.events.input();
for(const view of ['difference','occupation','regions']){elements.view.value=view;elements.view.events.input();assert(elements.legend.textContent.length>20)}
if(data.worlds[0].candidates.length){const c=data.worlds[0].candidates[0];elements.right.events.click({clientX:c.x/data.worlds[0].width_km*1000,clientY:c.y/data.worlds[0].width_km*1000});assert(elements.detail.children.some(p=>p.textContent.includes('Centre 0')))}
if(data.worlds.length>1){elements.world.value='1';elements.world.events.input();assert.equal(elements.world.children.length,data.worlds.length)}
elements.routes.checked=false;elements.routes.events.input();
console.log(`Comparison viewer logic passed: ${data.worlds.length} worlds, ${operations} canvas operations.`);
