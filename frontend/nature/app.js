"use strict";
const $=id=>document.getElementById(id);
const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
const wrap=(value,size)=>((value%size)+size)%size;
const pretty=value=>String(value).replaceAll("_"," ");
const flora=species=>species.Species_ID.startsWith("FL_");
const biomeColors={open_water:"#245c77",polar_desert:"#c7c9c1",tundra:"#a5ae9d",alpine_tundra:"#b4b5a6",cold_desert:"#b5b3a0",temperate_desert:"#c6ae81",hot_desert:"#d9b97d",cold_steppe:"#a2ab81",temperate_grassland:"#a6b978",tropical_savanna:"#bdad66",boreal_forest:"#547f65",temperate_woodland:"#6f9d67",temperate_forest:"#3f8257",tropical_dry_forest:"#56834b",tropical_rainforest:"#267346",wetland:"#5f9a8a"};
const state={world:null,catalog:null,geography:null,species:null,view:"range",parentX:0,parentY:2,mosaic:null,selectedWorld:null,selectedLocal:null,localDetail:null,mosaicTicket:0,localTicket:0,rangeStatus:null};
const locator={zoom:1,x:0,y:0,base:null,drag:null};
const cellFields=["surface_class_code","annual_temperature_c","seasonal_temperature_amplitude_c","annual_precipitation_mm","seasonal_precipitation_mm","elevation_m","slope_m_per_km","secondary_channel_area_km2","geomorphic_floodplain_fraction","estuary_id","river_segment_id","tree_cover_fraction","grass_cover_fraction","shrub_cover_fraction","potential_productivity_kg_m2_year","vegetation_moisture_availability","mineral_nutrient_supply","soil_salinity","waterlogging_fraction","biome_code"];
const localCache=new Map();
function cell(index){const columns=state.world.cell_columns;return Object.fromEntries(cellFields.map(key=>[key,columns[key]?.[index]]));}
function speciesById(id){return state.catalog.species.find(item=>item.Species_ID===id);}
function color(value){const hex=value.replace("#","");return [0,2,4].map(i=>parseInt(hex.slice(i,i+2),16));}
function setPixel(data,index,rgb){data.set([...rgb,255],index*4);}
function groupMatch(item,group){return group==="all"||group==="flora"&&flora(item)||group==="fauna"&&!flora(item);}
function setView(view){state.view=view;for(const name of ["range","habitat"]){$(name+"View").hidden=name!==view;$(name+"Tab").setAttribute("aria-selected",String(name===view));}if(view==="habitat"){drawLocator();if(!state.mosaic)loadMosaic();else drawHabitat();}else drawRange();updateUrl();}
function updateUrl(){const url=new URL(location.href);url.searchParams.set("view",state.view);if(state.species)url.searchParams.set("species",state.species.Species_ID);url.searchParams.set("x",state.parentX);url.searchParams.set("y",state.parentY);history.replaceState(null,"",url);}
function renderChoices(){if(!state.catalog)return;const q=$("speciesSearch").value.trim().toLocaleLowerCase(),group=$("speciesGroup").value,items=state.catalog.species.filter(item=>groupMatch(item,group)&&`${item.Name_Common} ${item.Archetype_Role} ${item.Species_ID}`.toLocaleLowerCase().includes(q));const holder=$("speciesChoices");holder.replaceChildren();for(const item of items.slice(0,70)){const button=document.createElement("button");button.type="button";button.classList.toggle("active",item===state.species);button.textContent=item.Name_Common;const small=document.createElement("small");small.textContent=`${item.Species_ID} · ${pretty(item.Guild_ID)}`;button.appendChild(small);button.addEventListener("click",()=>selectSpecies(item));holder.appendChild(button);}$("catalogueCount").textContent=`${items.length} matches${items.length>70?" · showing first 70":""} · ${state.catalog.species.length} authored species` ;}
function selectSpecies(species){state.species=species;state.rangeStatus=null;state.selectedWorld=null;renderChoices();renderAccount();drawRange();updateUrl();}
function addFact(holder,label,value){const row=document.createElement("div"),dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=label;dd.textContent=value;row.append(dt,dd);holder.appendChild(row);}
function renderAccount(){const item=state.species;if(!item)return;$("speciesName").textContent=item.Name_Common;$("speciesRole").textContent=item.Archetype_Role;$("speciesNotes").textContent=item.Lore_Notes||"No account notes.";const facts=$("speciesFacts");facts.replaceChildren();addFact(facts,"Group",flora(item)?"Flora":"Fauna & other life");addFact(facts,"Guild",pretty(item.Guild_ID));addFact(facts,"Climate",`${item.T_avg_Min}–${item.T_avg_Max} °C annual mean · ${item.P_ann_Min}–${item.P_ann_Max} mm rain`);addFact(facts,"Local niche",`${item.Elev_Min}–${item.Elev_Max} m elevation · ${item.Drain_Min}–${item.Drain_Max} moisture`);addFact(facts,"Dispersal",pretty(item.Dispersal_Class));addFact(facts,"Geology",pretty(item.Req_Geo_Tag));addFact(facts,"Food / host",item.Req_Guild==="NONE"?"No specific requirement listed":pretty(item.Req_Guild));const range=state.geography?.ranges.get(item.Species_ID);addFact(facts,"Modeled range",range?`${range.regions.size} geographic regions · origin ${range.origin||"none eligible"}`:"Building…");$("rangeMapTitle").textContent=item.Name_Common;renderRangeCell();}
function rangeCategories(){if(!state.world||!state.species||!state.geography)return null;if(state.rangeStatus)return state.rangeStatus;const w=state.world.grid_width,h=state.world.grid_height,range=state.geography.ranges.get(state.species.Species_ID),result=new Uint8Array(w*h);for(let i=0;i<result.length;i++){const region=state.geography.nodeIds[i],inside=range.regions.has(region),score=SpeciesInspector.screen(state.species,cell(i))?.score||0;result[i]=score>0?(inside?3:2):inside?1:0;}state.rangeStatus=result;return result;}
function drawRange(){if(!state.world)return;const canvas=$("rangeMap"),w=state.world.grid_width,h=state.world.grid_height,ctx=canvas.getContext("2d");canvas.width=w;canvas.height=h;const image=ctx.createImageData(w,h),status=rangeCategories(),columns=state.world.cell_columns;for(let i=0;i<w*h;i++){let rgb=columns.surface_class_code[i]===0?[29,71,91]:columns.surface_class_code[i]===1?[42,86,104]:color(biomeColors[state.world.biome_names[columns.biome_code[i]]]||"#6d8267");if(status){if(status[i]===1)rgb=[92,132,84];else if(status[i]===2)rgb=[184,103,88];else if(status[i]===3)rgb=[241,205,96];else rgb=rgb.map(v=>Math.round(v*.47+18));}setPixel(image.data,i,rgb);}ctx.putImageData(image,0,0);if(state.selectedWorld!==null){ctx.strokeStyle="#fff";ctx.lineWidth=1;ctx.strokeRect(state.selectedWorld%w-.5,Math.floor(state.selectedWorld/w)-.5,2,2);} }
function renderRangeCell(){if(!state.world||!state.species)return;const holder=$("rangeCell");holder.replaceChildren();if(state.selectedWorld===null){holder.textContent="Select a cell on the map.";return;}const index=state.selectedWorld,w=state.world.grid_width,x=index%w,y=Math.floor(index/w),c=cell(index),biome=state.world.biome_names[c.biome_code],region=state.geography?.nodeIds[index],range=state.geography?.ranges.get(state.species.Species_ID),result=SpeciesInspector.screen(state.species,c);const heading=document.createElement("p"),body=document.createElement("p"),notes=document.createElement("p");heading.textContent=`${x} E · ${y} S · ${pretty(biome)}`;heading.className="notes";const within=range?.regions.has(region);body.textContent=within?result?`Climate and broad cover suitable inside modeled range · relative score ${result.score.toFixed(2)}`:"Within modeled region; this cell fails the coarse climate or water screen.":result?`Suitable climate and broad cover, outside modeled range · relative score ${result.score.toFixed(2)}`:"Outside modeled range; this cell fails the coarse screen.";body.className="role";notes.textContent=result?.flags.length?`Unresolved: ${result.flags.join("; ")}`:`Region: ${region||"building"}. Local presence remains unresolved.`;notes.className="fine";holder.append(heading,body,notes);}
function locatorWindow(){
  const w=state.world.grid_width,h=state.world.grid_height,viewW=w/locator.zoom,viewH=h/locator.zoom;
  if(locator.zoom===1){locator.x=w/2;locator.y=h/2;}
  locator.y=clamp(locator.y,viewH/2,h-viewH/2);
  return {w,h,viewW,viewH,left:locator.x-viewW/2,top:locator.y-viewH/2};
}
function locatorBase(){
  if(locator.base)return locator.base;
  const {grid_width:w,grid_height:h,cell_columns:columns}=state.world;
  const base=document.createElement("canvas");base.width=w;base.height=h;
  const context=base.getContext("2d"),image=context.createImageData(w,h);
  for(let i=0;i<w*h;i++)setPixel(image.data,i,columns.surface_class_code[i]===2?[106,143,98]:[38,85,107]);
  context.putImageData(image,0,0);locator.base=base;return base;
}
function drawLocator(){
  if(!state.world)return;
  const canvas=$("locatorMap"),ctx=canvas.getContext("2d"),{w,h,viewW,left,top}=locatorWindow();
  canvas.width=w;canvas.height=h;
  ctx.imageSmoothingEnabled=false;
  const scale=canvas.width/viewW,base=locatorBase();
  for(let copy=Math.floor(left/w)-1;copy<=Math.ceil((left+viewW)/w);copy++)
    ctx.drawImage(base,(copy*w-left)*scale,-top*scale,w*scale,h*scale);
  for(let copy=-1;copy<=1;copy++){
    const x=(state.parentX+copy*w-left)*scale,y=(state.parentY-top)*scale;
    if(x< -5*scale||x>canvas.width+5*scale)continue;
    ctx.strokeStyle="#182821";ctx.lineWidth=4;
    ctx.strokeRect(x-2*scale,y-2*scale,5*scale,5*scale);
    ctx.strokeStyle="#ffe39a";ctx.lineWidth=2;
    ctx.strokeRect(x-2*scale,y-2*scale,5*scale,5*scale);
    ctx.fillStyle="#fff4b6";ctx.fillRect(x,y,Math.max(2,scale),Math.max(2,scale));
  }
  $("locatorZoomLabel").value=`${locator.zoom}×`;
  $("locatorZoomOut").disabled=locator.zoom===1;
  $("locatorZoomIn").disabled=locator.zoom===32;
}
function locatorPoint(event){
  const rect=$("locatorMap").getBoundingClientRect(),{w,h,viewW,viewH,left,top}=locatorWindow();
  const x=wrap(Math.floor(left+(event.clientX-rect.left)/rect.width*viewW),w);
  const y=clamp(Math.floor(top+(event.clientY-rect.top)/rect.height*viewH),0,h-1);
  return {x,y};
}
function zoomLocator(direction){
  if(!state.world)return;
  if(locator.zoom===1&&direction>0){locator.x=state.parentX;locator.y=state.parentY;}
  locator.zoom=clamp(locator.zoom*(direction>0?2:.5),1,32);
  drawLocator();
}
function keepSelectionVisible(){
  if(locator.zoom===1)return;
  const {w,viewW,viewH,left,top}=locatorWindow();
  const dx=wrap(state.parentX-left,w);
  if(dx>=viewW||state.parentY<top||state.parentY>=top+viewH){locator.x=state.parentX;locator.y=state.parentY;}
}
function setCentre(x,y){if(!state.world)return;state.parentX=wrap(Math.trunc(x),state.world.grid_width);state.parentY=clamp(Math.trunc(y),2,state.world.grid_height-3);$("parentX").value=state.parentX;$("parentY").value=state.parentY;state.selectedLocal=null;state.localDetail=null;keepSelectionVisible();drawLocator();updateUrl();loadMosaic();}
async function loadMosaic(){if(!state.world)return;const ticket=++state.mosaicTicket;$("status").textContent="Refining 125 × 125 km landscape…";try{const response=await fetch(`../../api/tile/mosaic?x=${state.parentX}&y=${state.parentY}&layer=landscape`,{cache:"no-store"});const result=await response.json();if(!response.ok)throw Error(result.error||`HTTP ${response.status}`);if(ticket!==state.mosaicTicket)return;state.mosaic=result;drawHabitat();$("status").textContent=result.pending.length?`Habitat map ready · ${result.pending.length} unresolved tiles`:"Habitat map ready";}catch(error){if(ticket!==state.mosaicTicket)return;state.mosaic=null;$("status").textContent=`Habitat map unavailable: ${error.message}`;}}
function landscapeColor(data,index,relief){
  const water=data.water[index];
  if(water===1)return [32,79,100];
  if(water===2)return [53,111,132];
  if(water===3)return [84,84,81];
  const biome=data.names[data.values[index]];
  if(!biome)return [91,98,90];
  const base=color(biomeColors[biome]||"#759269");
  const elevation=data.elevation_m[index],n=data.width,x=index%n,y=Math.floor(index/n);
  const sample=(offset)=>data.elevation_m[offset]??elevation;
  const dx=(sample(y*n+Math.min(n-1,x+1))-sample(y*n+Math.max(0,x-1)))/2;
  const dy=(sample(Math.min(n-1,y+1)*n+x)-sample(Math.max(0,y-1)*n+x))/2;
  const nx=-dx*relief.gain,ny=-dy*relief.gain,length=Math.hypot(nx,ny,1);
  const illumination=clamp((nx*-.55+ny*-.55+.7)/length,.12,1);
  const shade=.67+illumination*.61;
  const canopy=data.tree_cover[index]??0;
  const height=clamp((elevation-relief.low)/(relief.high-relief.low||1),0,1);
  return base.map((channel,i)=>clamp(Math.round((channel*(1-height*.15)+[221,213,187][i]*height*.15)*shade*(1-canopy*.12)),0,255));
}
function drawHabitat(){
  const data=state.mosaic;if(!data)return;
  const n=data.width,canvas=$("habitatMap"),displayWidth=canvas.getBoundingClientRect().width;
  const side=Math.max(500,Math.round(displayWidth*(window.devicePixelRatio||1))),scale=side/n,ctx=canvas.getContext("2d");
  canvas.width=side;canvas.height=side;
  const pixels=document.createElement("canvas");pixels.width=n;pixels.height=n;
  const pixelContext=pixels.getContext("2d"),image=pixelContext.createImageData(n,n);
  const elevations=data.elevation_m.filter(value=>value!==null).sort((a,b)=>a-b);
  const low=elevations[Math.floor(elevations.length*.1)]??0,high=elevations[Math.floor(elevations.length*.9)]??1;
  const relief={low,high,gain:clamp(100/Math.max(1,high-low),.02,.4)};
  for(let i=0;i<n*n;i++)setPixel(image.data,i,landscapeColor(data,i,relief));
  pixelContext.putImageData(image,0,0);
  ctx.imageSmoothingEnabled=false;ctx.drawImage(pixels,0,0,canvas.width,canvas.height);
  StreamLines.draw(ctx,data,side,displayWidth);
  if(state.selectedLocal){ctx.strokeStyle="#fff7ad";ctx.lineWidth=2;ctx.strokeRect(state.selectedLocal.mapX*scale,state.selectedLocal.mapY*scale,scale,scale);}
  $("habitatTitle").textContent="Living landscape · 125 × 125 km";
  const legend=$("habitatLegend");legend.replaceChildren();
  const counts=new Map();for(let i=0;i<n*n;i++)if(data.water[i]===0&&data.values[i]!==null)counts.set(data.values[i],(counts.get(data.values[i])||0)+1);
  for(const [value] of [...counts].sort((a,b)=>b[1]-a[1]).slice(0,6)){
    const span=document.createElement("span"),swatch=document.createElement("i");swatch.className="swatch";swatch.style.background=biomeColors[data.names[value]]||"#759269";
    span.append(swatch,document.createTextNode(pretty(data.names[value])));legend.appendChild(span);
  }
  for(const [index,label] of ["0.5–5","5–50","50–500","500+"].entries()){
    const stream=document.createElement("span"),line=document.createElement("i");
    line.className="stream-key";line.style.height=`${StreamLines.widths[index]}px`;
    line.style.background=StreamLines.colors[index];
    stream.append(line,document.createTextNode(`${label} m³/s`));legend.appendChild(stream);
  }
}
function localPosition(event){const rect=$("habitatMap").getBoundingClientRect();return {mapX:clamp(Math.floor((event.clientX-rect.left)/rect.width*125),0,124),mapY:clamp(Math.floor((event.clientY-rect.top)/rect.height*125),0,124)};}
async function selectLocal(position){if(!state.mosaic)return;const {mapX,mapY}=position,index=mapY*125+mapX,kind=state.mosaic.water[index],fineX=wrap((state.parentX-2)*25+mapX,state.world.grid_width*25),fineY=(state.parentY-2)*25+mapY;state.selectedLocal={mapX,mapY,fineX,fineY};state.localDetail=null;drawHabitat();$("habitatName").textContent=`${fineX} km E · ${fineY} km S`;$("habitatFacts").textContent=kind===3?"This tile could not be refined.":"Loading local habitat…";$("communityList").replaceChildren();if(kind===3)return;const ticket=++state.localTicket,key=`${Math.floor(fineX/5)},${Math.floor(fineY/5)}`;try{let result=localCache.get(key);if(!result){const response=await fetch(`../../api/tile/local?x=${Math.floor(fineX/5)}&y=${Math.floor(fineY/5)}`,{cache:"no-store"});result=await response.json();if(!response.ok)throw Error(result.error||`HTTP ${response.status}`);localCache.set(key,result);if(localCache.size>10)localCache.delete(localCache.keys().next().value);}if(ticket!==state.localTicket)return;state.localDetail=result.children.flat().find(item=>item.x===fineX&&item.y===fineY)||null;renderCommunity();}catch(error){if(ticket!==state.localTicket)return;$("habitatFacts").textContent=`Local detail unavailable: ${error.message}`;}}
function localProxy(local){const parent=cell(local.parent_y*state.world.grid_width+local.parent_x),soil=local.soil,vegetation=local.vegetation;return {...parent,surface_class_code:local.water_kind==="ocean"?0:local.water_kind==="lake"?1:2,elevation_m:local.terrain_elevation_m??parent.elevation_m,secondary_channel_area_km2:local.discharge_m3_s>0?.01:0,soil_salinity:soil?.salinity??parent.soil_salinity,waterlogging_fraction:soil?.waterlogging_fraction??parent.waterlogging_fraction,mineral_nutrient_supply:soil?.mineral_nutrient_supply??parent.mineral_nutrient_supply,vegetation_moisture_availability:vegetation?.moisture_availability??parent.vegetation_moisture_availability,potential_productivity_kg_m2_year:vegetation?.potential_productivity_kg_m2_year??parent.potential_productivity_kg_m2_year,tree_cover_fraction:vegetation?.tree_cover_fraction??parent.tree_cover_fraction,grass_cover_fraction:vegetation?.grass_cover_fraction??parent.grass_cover_fraction,shrub_cover_fraction:vegetation?.shrub_cover_fraction??parent.shrub_cover_fraction};}
function renderCommunity(){const local=state.localDetail;if(!local)return;const holder=$("communityList");holder.replaceChildren();if(!state.geography){$("habitatFacts").textContent="Building geographic ranges…";return;}if(local.tile_status==="pending"||!local.vegetation&&local.water_kind==="dry_land"){$("habitatFacts").textContent="This cell has no refined vegetation record.";$("communityCount").textContent="";return;}const proxy=localProxy(local),parentIndex=local.parent_y*state.world.grid_width+local.parent_x,region=state.geography.nodeIds[parentIndex],biome=local.vegetation?.biome||"open_water";const hierarchy=SpeciesInspector.hierarchy(proxy,biome);$("habitatName").textContent=pretty(hierarchy.subtype);$("habitatFacts").textContent=`${local.x} km E · ${local.y} km S · ${local.water_kind==="dry_land"?`${Math.round(local.terrain_elevation_m)} m elevation · ${local.soil?.soil_class?pretty(local.soil.soil_class)+" soil":"soil unresolved"}`:pretty(local.water_kind)}${hierarchy.habitats.length?` · ${hierarchy.habitats.join(", ")}`:""}`;const group=$("communityGroup").value,guild=$("communityGuild").value,candidates=[];for(const species of state.catalog.species){if(!groupMatch(species,group)||guild!=="all"&&species.Guild_ID!==guild)continue;if(!state.geography.ranges.get(species.Species_ID)?.regions.has(region))continue;const result=SpeciesInspector.screen(species,proxy);if(result)candidates.push(result);}candidates.sort((a,b)=>b.score-a.score||a.name.localeCompare(b.name));$("communityCount").textContent=`${candidates.length} habitat candidates in modeled range · showing ${Math.min(candidates.length,40)}`;for(const item of candidates.slice(0,40)){const detail=document.createElement("details"),summary=document.createElement("summary"),small=document.createElement("small"),note=document.createElement("p");summary.textContent=`${item.name} · ${item.score.toFixed(2)}`;small.textContent=`${pretty(item.guild)} · ${item.id}`;summary.appendChild(small);note.textContent=`${item.role}. ${item.flags.length?`Unresolved: ${item.flags.join("; ")}`:"Local occupancy unresolved."}`;detail.append(summary,note);holder.appendChild(detail);}}
function defaultCentre(){const w=state.world.grid_width,h=state.world.grid_height,columns=state.world.cell_columns;let x=Math.floor(w/2),y=Math.floor(h/2);if(w>397&&h>151&&columns.surface_class_code[149*w+395]===2)return [395,149];if(columns.surface_class_code[y*w+x]!==2){const index=columns.surface_class_code.findIndex(value=>value===2);if(index>=0){x=index%w;y=Math.floor(index/w);}}return [x,clamp(y,2,h-3)];}
async function start(){
  try{
    const params=new URLSearchParams(location.search),preview=params.get("catalog")==="preview";
    const cataloguePath=preview?"../../output/species_catalog.preview.json":"../../backend/data/species_catalog.json";
    $("catalogPreview").hidden=!preview;
    const [worldResponse,catalogResponse]=await Promise.all([
      fetch("../../output/world.json",{cache:"no-store"}),
      fetch(cataloguePath,{cache:"no-store"}),
    ]);
    if(!worldResponse.ok||!catalogResponse.ok)throw Error(`world ${worldResponse.status}, catalogue ${catalogResponse.status}`);state.world=WorldColumns.expand(await worldResponse.json());state.catalog=await catalogResponse.json();const [cx,cy]=defaultCentre(),x=Number(params.get("x")),y=Number(params.get("y"));state.parentX=params.has("x")&&Number.isInteger(x)?wrap(x,state.world.grid_width):cx;state.parentY=params.has("y")&&Number.isInteger(y)?clamp(y,2,state.world.grid_height-3):cy;$("parentX").max=state.world.grid_width-1;$("parentY").max=state.world.grid_height-3;$("parentX").value=state.parentX;$("parentY").value=state.parentY;for(const guild of SpeciesInspector.guilds){const option=document.createElement("option");option.value=guild;option.textContent=pretty(guild);$("communityGuild").appendChild(option);}state.species=speciesById(params.get("species"))||state.catalog.species[0];renderChoices();drawLocator();drawRange();$("status").textContent="Building geographic ranges…";setTimeout(()=>{try{state.geography=Biogeography.build(state.world,state.catalog,SpeciesInspector.screen);renderAccount();drawRange();$("status").textContent=`${state.catalog.species.length} species ready`;if(state.view==="habitat")loadMosaic();}catch(error){$("status").textContent=`Range model unavailable: ${error.message}`;console.error(error);}},0);setView(params.get("view")==="habitat"?"habitat":"range");
  }catch(error){
    $("status").textContent=`Fauna & Flora unavailable: ${error.message}`;
    console.error(error);
  }
}
$("rangeTab").addEventListener("click",()=>setView("range"));
$("habitatTab").addEventListener("click",()=>setView("habitat"));
$("speciesSearch").addEventListener("input",renderChoices);
$("speciesGroup").addEventListener("change",renderChoices);
$("communityGroup").addEventListener("change",renderCommunity);
$("communityGuild").addEventListener("change",renderCommunity);
$("go").addEventListener("click",()=>setCentre(Number($("parentX").value),Number($("parentY").value)));
for(const [id,dx,dy] of [["north",0,-1],["south",0,1],["west",-1,0],["east",1,0]])
  $(id).addEventListener("click",()=>setCentre(state.parentX+dx,state.parentY+dy));
$("locatorZoomIn").addEventListener("click",()=>zoomLocator(1));
$("locatorZoomOut").addEventListener("click",()=>zoomLocator(-1));
$("rangeMap").addEventListener("click",event=>{
  if(!state.world)return;
  const rect=event.currentTarget.getBoundingClientRect();
  const x=clamp(Math.floor((event.clientX-rect.left)/rect.width*state.world.grid_width),0,state.world.grid_width-1);
  const y=clamp(Math.floor((event.clientY-rect.top)/rect.height*state.world.grid_height),0,state.world.grid_height-1);
  state.selectedWorld=y*state.world.grid_width+x;drawRange();renderRangeCell();
});
const locatorMap=$("locatorMap");
locatorMap.addEventListener("pointerdown",event=>{
  if(!state.world)return;
  locator.drag={x:event.clientX,y:event.clientY,cameraX:locator.x,cameraY:locator.y,moved:false};
  locatorMap.setPointerCapture(event.pointerId);
});
locatorMap.addEventListener("pointermove",event=>{
  const drag=locator.drag;if(!drag||!state.world)return;
  const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
  if(Math.abs(dx)+Math.abs(dy)>4)drag.moved=true;
  if(!drag.moved||locator.zoom===1)return;
  const rect=locatorMap.getBoundingClientRect(),{w,h,viewW,viewH}=locatorWindow();
  locator.x=wrap(drag.cameraX-dx/rect.width*viewW,w);
  locator.y=clamp(drag.cameraY-dy/rect.height*viewH,viewH/2,h-viewH/2);
  locatorMap.classList.add("dragging");drawLocator();
});
locatorMap.addEventListener("pointerup",event=>{
  const drag=locator.drag;if(!drag)return;
  locator.drag=null;locatorMap.classList.remove("dragging");
  if(!drag.moved&&state.world){const {x,y}=locatorPoint(event);setCentre(x,y);}
});
locatorMap.addEventListener("pointercancel",()=>{locator.drag=null;locatorMap.classList.remove("dragging");});
$("habitatMap").addEventListener("click",event=>selectLocal(localPosition(event)));
$("habitatMap").addEventListener("pointermove",event=>{
  if(!state.mosaic)return;
  const {mapX,mapY}=localPosition(event),index=mapY*125+mapX,value=state.mosaic.values[index];
  const water=state.mosaic.water[index],biome=state.mosaic.names[value],elevation=state.mosaic.elevation_m[index];
  const label=water===1?"ocean":water===2?"lake":water===3?"unavailable":biome?`${pretty(biome)} · ${Math.round(elevation)} m elevation`:"no vegetation value";
  $("habitatHover").textContent=`${wrap((state.parentX-2)*25+mapX,state.world.grid_width*25)} km E · ${(state.parentY-2)*25+mapY} km S · ${label}`;
});
window.addEventListener("resize",()=>{if(state.view==="range")drawRange();else drawHabitat();});
start();
