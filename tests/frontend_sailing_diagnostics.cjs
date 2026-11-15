// Exercise the saved sailing diagnostic without a browser or server.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const directory=path.resolve(process.argv[2]||'output/sailing_diagnostics');
const html=fs.readFileSync(path.join(directory,'index.html'),'utf8');
const data=JSON.parse(fs.readFileSync(path.join(directory,'routes.json'),'utf8'));
const canvas={width:1000,height:625};
const ctx=new Proxy({canvas},{get(target,name){return name in target?target[name]:(...args)=>assert(args.every(v=>typeof v!=='number'||Number.isFinite(v)),`finite canvas ${name}`)}});
function element(){return {children:[],events:{},value:'',textContent:'',append(...args){this.children.push(...args)},replaceChildren(...args){this.children=args},addEventListener(event,fn){this.events[event]=fn},getContext(){return ctx}}}
const elements=Object.fromEntries(['pair','direction','world','map','routes','summary','moves'].map(id=>[id,element()]));
elements.direction.value='outward';
const sandbox={window:{SAILING_DIAGNOSTICS:data},document:{getElementById:id=>{assert(id in elements);return elements[id]},createElement:element},console};
vm.createContext(sandbox);
const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scripts.length,1);
vm.runInContext(scripts[0][1],sandbox);
assert.equal(elements.pair.children.length,data.pairs.length);
if(data.pairs.length){
  for(let i=0;i<data.pairs.length;i++){
    elements.pair.value=String(i);elements.pair.events.change();
    assert.equal(elements.routes.children.length,4);
    elements.direction.value='return';elements.direction.events.change();
    assert.equal(elements.moves.children.length,data.pairs[i].routes.return.moves.length);
    elements.direction.value='outward';elements.direction.events.change();
    const routes=data.pairs[i].routes;
    for(const name of ['outward','return','outward_neutral','return_neutral']){
      const route=routes[name];assert.equal(route.status,'found');
      assert(route.open_water_distance_km>=0&&route.open_water_difficulty_km_equivalent>=0);
      assert(route.path.every(([x,y])=>x>=0&&x<data.grid_width&&y>=0&&y<data.grid_height));
    }
  }
}
console.log(`Sailing diagnostic viewer passed: ${data.pairs.length} route comparisons.`);
