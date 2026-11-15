// Exercise exported viewer logic with a local DOM/canvas harness.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const directory=path.resolve(process.argv[2]||'output/overseas_mvp');
const html=fs.readFileSync(path.join(directory,'index.html'),'utf8');
const data=JSON.parse(fs.readFileSync(path.join(directory,'experiment.json'),'utf8'));
const ctx=new Proxy({}, {get(target,name){return name in target?target[name]:(...args)=>assert(args.every(v=>typeof v!=='number'||Number.isFinite(v)),'finite canvas '+name)}});
function element(){return {children:[],events:{},value:'',checked:true,textContent:'',append(...args){this.children.push(...args)},replaceChildren(...args){this.children=args},addEventListener(event,fn){this.events[event]=fn},getContext(){return ctx},getBoundingClientRect(){return {left:0,top:0,width:900,height:562.5}},scrollIntoView(){}}}
const elements=Object.fromEntries(['mode','resource','routes','world','limits','legend','stats','before','after','detail','deals'].map(id=>[id,element()]));
elements.mode.value='increment';elements.resource.value='all';
const sandbox={window:{OVERSEAS_EXPERIMENT:data},document:{getElementById:id=>{assert(id in elements);return elements[id]},createElement:element,createTextNode:text=>text},console};
vm.createContext(sandbox);const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];assert.equal(scripts.length,1);vm.runInContext(scripts[0][1],sandbox);
assert.equal(elements.deals.children.length,data.deals.length);
assert.equal(elements.stats.children.length,4);
for(const mode of ['occupation','regional','increment']){elements.mode.value=mode;elements.mode.events.input()}
if(data.deals.length){const first=data.deals[0];elements.resource.value=first.resource;elements.resource.events.input();elements.deals.children[0].events.click();assert(elements.detail.children.some(p=>p.textContent.includes('Centre')))}
elements.routes.checked=false;elements.routes.events.input();
assert(data.deals.every(d=>d.sea_km>=data.config.min_sea_km&&d.sea_km<=data.config.max_sea_km));
assert(data.regional_occupation.every((v,i)=>v<=data.overseas_occupation[i]+1e-12&&data.overseas_occupation[i]<=1));
console.log('Overseas viewer logic passed: '+data.deals.length+' selected opportunities.');
