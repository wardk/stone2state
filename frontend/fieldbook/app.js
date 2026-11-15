import {entries,dossierSource,layers} from "./content.js";
import {FieldbookMap} from "./map.js";

const $=id=>document.getElementById(id);
const escape=value=>String(value??"").replace(/[&<>"']/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[char]));
const nice=value=>String(value??"").replaceAll("_"," ").replace(/\b\w/g,char=>char.toUpperCase());
const number=(value,digits=0)=>Number.isFinite(value)?Number(value).toLocaleString(undefined,{maximumFractionDigits:digits}):"—";
const state={world:null,view:"explore",selection:null,tab:"overview",entry:"giant",node:null};
const map=new FieldbookMap($("worldMap"),setSelection);
let placeChoices=[];
const sessionKey="stone2state.fieldbook.state";
function saveSession(){
  if(!state.world)return;
  try{sessionStorage.setItem(sessionKey,JSON.stringify({uiSchema:2,seed:state.world.seed,version:state.world.generator_version,grid:[state.world.grid_width,state.world.grid_height],selection:state.selection,view:state.view,tab:state.tab,entry:state.entry,layer:map.layer,zoom:map.zoom,panX:map.panX,panY:map.panY,overlays:map.overlays}));}catch(_error){/* Browsing still works when storage is unavailable. */}
}
function restoreSession(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(sessionKey)||"null");
    if(!saved||saved.seed!==state.world.seed||saved.version!==state.world.generator_version||saved.grid?.[0]!==state.world.grid_width||saved.grid?.[1]!==state.world.grid_height)return;
    if(layers.some(item=>item.id===saved.layer))map.layer=saved.layer;
    map.zoom=Math.max(1,Math.min(12,Number(saved.zoom)||1));map.panX=Number(saved.panX)||0;map.panY=Number(saved.panY)||0;
    if(saved.uiSchema===2)for(const key of Object.keys(map.overlays))if(typeof saved.overlays?.[key]==="boolean"){map.overlays[key]=saved.overlays[key];$("show"+key[0].toUpperCase()+key.slice(1)).checked=saved.overlays[key];}
    if(entries[saved.entry])state.entry=saved.entry;
    if(saved.selection){
      const valid=saved.selection.type==="cell"?Number.isInteger(saved.selection.index)&&saved.selection.index>=0&&saved.selection.index<state.world.grid_width*state.world.grid_height:(saved.selection.type==="ecology"?state.world.ecological_features.features:saved.selection.type==="geology"?geologicalSites():saved.selection.type==="settlement"?state.world.settlements||[]:state.world.geographic_features.features).some(item=>item.id===saved.selection.id);
      if(valid){state.selection=saved.selection;map.selection=saved.selection;}
    }
    if(["overview","stories","data"].includes(saved.tab))setPanelTab(saved.tab);
    if(["explore","guide","model"].includes(saved.view))setView(saved.view);
  }catch(_error){/* Ignore stale or malformed state. */}
}

function geologicalSites(){return [...(state.world?.volcanism?.volcanic_systems||[]),...(state.world?.volcanism?.hydrothermal_complexes||[])];}
function featureFor(selection){
  if(!state.world||!selection||selection.type==="cell")return null;
  const list=selection.type==="ecology"?state.world.ecological_features.features:selection.type==="geology"?geologicalSites():selection.type==="settlement"?state.world.settlements||[]:state.world.geographic_features.features;
  return list.find(item=>item.id===selection.id)||null;
}
function cellIndex(selection){
  if(!state.world||!selection)return null;
  if(selection.type==="cell")return selection.index;
  const feature=featureFor(selection);
  if(selection.type==="settlement")return feature?Math.floor(feature.y_km/state.world.cell_height_km)*state.world.grid_width+Math.floor(feature.x_km/state.world.cell_width_km):null;
  return feature?feature.y_index*state.world.grid_width+feature.x_index:null;
}
function geographicName(feature){
  const record=state.world.overworld_names.names[feature.id];
  return record?.familiar||record?.endonym||nice(feature.kind);
}
function ecologyName(feature){
  const labels={giganticus_region:"Giant country",aeroraptor_territory:"Hunter's heights",stranding_site:"Possible stranding ground"};
  const index=feature.y_index*state.world.grid_width+feature.x_index;
  const regionId=relatedGeography(index).find(item=>item.kind==="region");
  const place=regionId?geographicName(regionId):null;
  return place?`${labels[feature.kind]||"Living Sky place"} · ${place}`:`${labels[feature.kind]||"Living Sky place"} · ${feature.x_index+1}, ${feature.y_index+1}`;
}
function geologyName(feature){
  const index=feature.y_index*state.world.grid_width+feature.x_index;
  const region=relatedGeography(index).find(item=>item.kind==="region");
  return `${feature.kind==="volcanic_system"?"Volcanic system":"Hydrothermal complex"}${region?` · ${geographicName(region)}`:` · ${feature.x_index+1}, ${feature.y_index+1}`}`;
}
function settlementName(site){
  const name=state.world.overworld_names.names[site.id];
  return name?.familiar||name?.endonym||`Centre ${site.id}`;
}
function relatedGeography(index){
  if(index===null)return[];const world=state.world,columns=world.cell_columns,catalogue=world.geographic_features;
  return ["region","mountain","landmass","sea","ocean"].flatMap(kind=>{
    const value=columns[`${kind}_feature_index`]?.[index],id=catalogue[`${kind}_ids`]?.[value];
    const feature=id?catalogue.features.find(item=>item.id===id):null;
    return feature?[feature]:[];
  });
}
function titleFor(selection){
  if(!selection)return"Choose a place";
  if(selection.type==="cell"){
    const index=selection.index,related=relatedGeography(index);
    return related[0]?geographicName(related[0]):`Cell ${index%state.world.grid_width+1}, ${Math.floor(index/state.world.grid_width)+1}`;
  }
  const feature=featureFor(selection);
  return feature?(selection.type==="ecology"?ecologyName(feature):selection.type==="geology"?geologyName(feature):selection.type==="settlement"?settlementName(feature):geographicName(feature)):"Choose a place";
}
function relatedEntries(selection){
  if(!selection)return[];
  if(selection.type==="ecology")return Object.entries(entries).filter(([,entry])=>entry.featureKinds.includes(featureFor(selection)?.kind));
  const index=cellIndex(selection);
  if(index===null)return[];
  const world=state.world;
  const related=selection.type==="geography"?world.ecological_features.features.filter(item=>relatedGeography(item.y_index*world.grid_width+item.x_index).some(place=>place.id===selection.id)):world.ecological_features.features.filter(item=>item.cell_indices.includes(index));
  const kinds=new Set(related.map(item=>item.kind));
  return Object.entries(entries).filter(([,entry])=>entry.featureKinds.some(kind=>kinds.has(kind)));
}
function cellFacts(index){
  const world=state.world,c=world.cell_columns;
  const biome=world.biome_names?.[c.biome_code[index]];
  return [
    ["Surface height",`${number(c.elevation_m[index],0)} m`],
    ["Annual temperature",`${number(c.annual_temperature_c[index],1)} °C`],
    ["Annual precipitation",`${number(c.annual_precipitation_mm[index],0)} mm`],
    ["Potential biome",nice(biome||"Unknown")],
    ["Food-supported population",number(c.population_support_conservative_people[index],0)],
  ];
}
function factsHtml(facts){return `<dl class="fact-list">${facts.map(([label,value])=>`<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>`;}
function advancedHref(index,view="map"){const x=index%state.world.grid_width,y=Math.floor(index/state.world.grid_width);return `../?cell=${x},${y}&view=${view}`;}
function renderOverview(){
  const selection=state.selection,index=cellIndex(selection),feature=featureFor(selection),target=$("overviewPanel");
  if(index===null){target.innerHTML=`<p class="empty-note">A place reveals its landscape, Living Sky connections, and modelled evidence here.</p>`;return;}
  const related=relatedGeography(index).filter(item=>!selection||item.id!==selection.id).slice(0,3);
  const c=state.world.cell_columns,biome=nice(state.world.biome_names?.[c.biome_code[index]]||"Unclassified landscape"),water=c.surface_class_code[index]!==2;
  const base=`<div class="info-card"><p class="eyebrow">LANDSCAPE AT THIS LOCATION</p><h2>${escape(water?c.surface_class_code[index]===1?"Lake":"Open sea":biome)}</h2><p>${escape(related.map(geographicName).join(" · ")||`${number(c.elevation_m[index])} m · ${number(c.annual_precipitation_mm[index])} mm annual rain`)}</p></div>`;
  let context="";
  if(selection.type==="ecology"){
    context=`<div class="info-card"><p class="eyebrow">POSSIBLE ECOLOGICAL SETTING</p><h2>${escape(nice(feature.kind))}</h2><p>${escape(feature.explanation||"A modelled opportunity in this landscape.")}</p></div><span class="source-pill modelled">Modelled opportunity</span><span class="source-pill possible">Not a sighting or event</span>`;
  }else if(selection.type==="geology"){
    const candidate=state.world.ecological_features.geothermal_candidates?.find(item=>item.complex_id===feature.id);
    context=`<div class="info-card"><p class="eyebrow">GEOLOGICAL CANDIDATE</p><h2>${escape(nice(feature.kind))}</h2><p>${escape(feature.explanation)}</p>${candidate?`<p>Lithothermes: ${escape(nice(candidate.status))}. ${escape(candidate.explanation)}</p>`:""}</div><span class="source-pill modelled">Modelled candidate</span><span class="source-pill possible">Not a surveyed site</span>`;
  }else if(selection.type==="geography"){
    context=`<div class="info-card"><p class="eyebrow">NAMED GEOGRAPHY</p><h2>${escape(nice(feature.kind))}</h2><p>${feature.area_km2?`${number(feature.area_km2)} km² · `:""}${number(feature.cell_count||1)} world cells</p></div>`;
  }else if(selection.type==="settlement"){
    context=`<div class="info-card"><p class="eyebrow">MODELLED POPULATION CENTRE</p><h2>${escape(nice(feature.size_class))}</h2><p>${number(feature.population_reference_people)} reference people in the settlement snapshot. This is a modelled estimate, not an observed town or an authored history.</p></div><span class="source-pill modelled">Modelled settlement</span>`;
  }
  const analysis=state.world.cell_columns.surface_class_code[index]===2?`<div class="analysis-links"><a href="${advancedHref(index,"capacity")}">Capacity estimate ↗</a><a href="${advancedHref(index,"settlement")}">Settlement ledger ↗</a></div>`:"";
  target.innerHTML=`${context}${base}${factsHtml(cellFacts(index))}<button id="traceFromPlace" class="panel-action" type="button">Trace this place in the model →</button>${analysis}`;
  $("traceFromPlace").addEventListener("click",()=>setView("model"));
}
function renderStories(){
  const linked=relatedEntries(state.selection),target=$("storiesPanel");
  if(!state.selection){target.innerHTML=`<p class="empty-note">Select a place to see stories and creatures connected to it.</p>`;return;}
  if(!linked.length){target.innerHTML=`<p class="empty-note">No authored field-guide entry is linked to this place yet. The absence of a story does not mean the place is empty.</p>`;return;}
  target.innerHTML=`<p class="data-note"><span class="source-pill authored">Authored lore</span><span class="source-pill modelled">Modelled setting</span> Connections use the place's ecological feature or suitability rule.</p>${linked.map(([key,entry])=>`<article class="story-card"><img src="${escape(entry.image)}" alt=""><div><h2>${escape(entry.name)}</h2><p>${escape(entry.summary)}</p><button type="button" data-open-entry="${key}">Read field-guide entry →</button></div></article>`).join("")}`;
  target.querySelectorAll("[data-open-entry]").forEach(button=>button.addEventListener("click",()=>{state.entry=button.dataset.openEntry;renderGuide();setView("guide");}));
}
function renderData(){
  const index=cellIndex(state.selection),target=$("dataPanel");
  if(index===null){target.innerHTML=`<p class="empty-note">Select a place to inspect its map values and source.</p>`;return;}
  const c=state.world.cell_columns,feature=featureFor(state.selection),x=index%state.world.grid_width,y=Math.floor(index/state.world.grid_width);
  const values=[...["elevation_m","annual_temperature_c","annual_precipitation_mm","discharge_m3_s","population_support_conservative_people"].map(key=>[nice(key),number(c[key]?.[index],2)]),...["volcanic_potential","hydrothermal_potential","hydrothermal_heat","hydrothermal_recharge","hydrothermal_circulation","ecology_giganticus_presence","ecology_aeroraptor_presence","ecology_stranding_likelihood","ecology_lithothermes_eligible","ecology_lithothermes_range","ecology_lithothermes_presence","ecology_glyptoryctes_presence","resource_potential_giant_pulp","resource_potential_shed_keratin","resource_potential_carcass_salvage","resource_potential_abandoned_tower_aggregate","resource_potential_shed_lithothermes_plates","resource_potential_spent_cocoon_fibre"].map(key=>[nice(key),number(c[key]?.[index],3)])];
  const candidate=state.world.ecological_features.geothermal_candidates?.find(item=>item.x_index===x&&item.y_index===y);
  target.innerHTML=`<p class="data-note">World seed ${escape(state.world.seed)} · Cell ${x+1}, ${y+1} · ${number(state.world.cell_width_km)} × ${number(state.world.cell_height_km)} km. Values describe the feature anchor cell, not its entire area.</p>${feature?`<p class="data-note">Feature ID: <code>${escape(feature.id)}</code></p>`:""}${candidate?`<p class="data-note">Lithothermes ${escape(nice(candidate.status))} · ${escape(candidate.complex_id)} · ${escape(candidate.explanation)}</p>`:""}${factsHtml(values)}<p class="data-note">Fluor-apatite and microbial feeding are lore assumptions. Ecological values are comparative indices; resources are natural opportunities, not inventories.</p><a class="text-link" href="${advancedHref(index)}">Open full inspector ↗</a>`;
}
function renderPlace(){
  const selection=state.selection,feature=featureFor(selection),index=cellIndex(selection);
  $("placeTitle").textContent=titleFor(selection);
  $("placeKind").textContent=!selection?"YOUR WORLD":selection.type==="cell"?"WORLD CELL":selection.type==="settlement"?"MODELLED CENTRE":nice(feature?.kind);
  $("placeLead").textContent=!selection?"Select a location on the map or choose one from the place list.":["ecology","geology"].includes(selection.type)?(feature?.explanation||"A possible place in this landscape."):selection.type==="geography"?`A named ${nice(feature?.kind).toLowerCase()} in this generated world.`:selection.type==="settlement"?`${number(feature.population_reference_people)} reference people · ${nice(feature.tier)}.`:index!==null?"A closer look at this part of the world.":"";
  renderOverview();renderStories();renderData();
  if(innerWidth<=760&&selection){$("placePanel").classList.remove("collapsed");$("closePanel").textContent="−";$("closePanel").setAttribute("aria-label","Collapse place panel");}
  renderModelContext();
}
function setSelection(selection){state.selection=selection;map.setSelection(selection);renderPlace();}
function setPanelTab(tab){state.tab=tab;document.querySelectorAll("[data-panel-tab]").forEach(button=>{const active=button.dataset.panelTab===tab;button.classList.toggle("active",active);button.setAttribute("aria-selected",String(active));});for(const name of ["overview","stories","data"])$(name+"Panel").hidden=name!==tab;}
function setView(view){state.view=view;for(const name of ["explore","guide","model"]){$(name+"View").hidden=name!==view;const button=document.querySelector(`[data-view="${name}"]`);button.classList.toggle("active",name===view);button.setAttribute("aria-current",name===view?"page":"false");}if(view==="explore")requestAnimationFrame(()=>map.resize());if(view==="model")renderModel();}
function renderLayerOptions(){
  const query=$("layerSearch").value.trim().toLowerCase(),list=layers.filter(item=>`${item.label} ${item.group}`.toLowerCase().includes(query));
  const groups=[...new Set(list.map(item=>item.group))];$("layerOptions").innerHTML=groups.map(group=>`<h3>${escape(group)}</h3>${list.filter(item=>item.group===group).map(item=>`<button type="button" data-layer="${item.id}" class="${map.layer===item.id?"active":""}">${escape(item.label)}</button>`).join("")}`).join("")||`<p class="empty-note">No matching layer.</p>`;
  $("layerOptions").querySelectorAll("[data-layer]").forEach(button=>button.addEventListener("click",()=>{map.setLayer(button.dataset.layer);$("layerCaption").textContent=layers.find(item=>item.id===map.layer).label.toUpperCase();$("layerScale").textContent=layers.find(item=>item.id===map.layer).scale;renderLayerOptions();closeMenus();renderModelContext();}));
}
function renderAtlasKey(){
  const key=$("atlasKey"),items=key.querySelectorAll("span");
  items[0].hidden=!map.overlays.rivers;items[1].hidden=!map.overlays.settlements;
  key.hidden=!map.overlays.rivers&&!map.overlays.settlements;
}
function closeMenus(){for(const [button,menu] of [["layersButton","layersMenu"],["overlaysButton","overlaysMenu"]]){$(menu).hidden=true;$(button).setAttribute("aria-expanded","false");}}
function toggleMenu(button,menu){const open=$(menu).hidden;closeMenus();$(menu).hidden=!open;$(button).setAttribute("aria-expanded",String(open));if(open&&menu==="layersMenu")$("layerSearch").focus();}
function populatePlaces(){
  const world=state.world,geo=world.geographic_features.features.filter(feature=>world.overworld_names.names[feature.id]),eco=world.ecological_features.features;
  placeChoices=[...geo.map(feature=>({selection:{type:"geography",id:feature.id},label:geographicName(feature),kind:nice(feature.kind),detail:`Cell ${feature.x_index+1}, ${feature.y_index+1}`,rank:feature.area_km2||0})),...eco.map(feature=>({selection:{type:"ecology",id:feature.id},label:ecologyName(feature),kind:nice(feature.kind),detail:`Cell ${feature.x_index+1}, ${feature.y_index+1} · ${number(feature.area_km2||0)} km²`,rank:feature.strength*100000})),...geologicalSites().map(feature=>({selection:{type:"geology",id:feature.id},label:geologyName(feature),kind:nice(feature.kind),detail:`Cell ${feature.x_index+1}, ${feature.y_index+1} · ${feature.setting.replaceAll("_"," ")}`,rank:feature.strength*100000})),...(world.settlements||[]).map(site=>({selection:{type:"settlement",id:site.id},label:settlementName(site),kind:"Modelled centre",detail:`${number(site.population_reference_people)} reference people · Cell ${Math.floor(site.x_km/world.cell_width_km)+1}, ${Math.floor(site.y_km/world.cell_height_km)+1}`,rank:site.population_reference_people}))];
  renderPlaceResults();
}
function renderPlaceResults(){
  const query=$("placeSearch").value.trim().toLocaleLowerCase(),matches=placeChoices.filter(item=>`${item.label} ${item.kind}`.toLocaleLowerCase().includes(query));
  matches.sort((a,b)=>query?a.label.localeCompare(b.label)||b.rank-a.rank:b.rank-a.rank);
  const shown=query?matches.slice(0,12):[
    ...matches.filter(item=>item.selection.type==="geography"&&["Region","Continent","Mountain Range"].includes(item.kind)).slice(0,3),
    ...matches.filter(item=>item.selection.type==="settlement").slice(0,2),
    ...matches.filter(item=>item.selection.type==="ecology").slice(0,3),
  ];
  $("placeResults").innerHTML=shown.length?shown.map(item=>`<button type="button" data-place-type="${item.selection.type}" data-place-id="${escape(item.selection.id)}">${escape(item.label)}<small>${escape(item.kind)} · ${escape(item.detail)}</small></button>`).join(""):`<p class="empty-note">No matching place.</p>`;
  $("placeResults").querySelectorAll("[data-place-id]").forEach(button=>button.addEventListener("click",()=>{const selection={type:button.dataset.placeType,id:button.dataset.placeId};setSelection(selection);map.focus(selection);$("placeSearch").value="";renderPlaceResults();}));
}
function guidePlaces(entry){return state.world?.ecological_features.features.filter(feature=>entry.featureKinds.includes(feature.kind)).sort((a,b)=>b.strength-a.strength).slice(0,8)||[];}
function renderGuide(){
  $("guideCards").innerHTML=Object.entries(entries).map(([key,entry])=>`<button type="button" data-entry="${key}" class="${key===state.entry?"active":""}"><img src="${escape(entry.image)}" alt=""><span>${escape(entry.shortName)}</span></button>`).join("");
  $("guideCards").querySelectorAll("[data-entry]").forEach(button=>button.addEventListener("click",()=>{state.entry=button.dataset.entry;renderGuide();}));
  const entry=entries[state.entry],places=guidePlaces(entry);
  $("guideEntry").innerHTML=`<figure><button id="openPlate" type="button" aria-label="Enlarge ${escape(entry.name)} illustration"><img src="${escape(entry.image)}" alt="${escape(entry.imageAlt)}"></button><figcaption>${escape(entry.plate)} · Click to enlarge</figcaption></figure><div class="guide-copy"><p class="eyebrow">${escape(entry.shortName)}</p><h2>${escape(entry.name)}</h2><span class="source-pill authored">Authored lore</span><p>${escape(entry.summary)}</p><dl>${entry.facts.map(([label,value])=>`<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl><h3>Connected lives</h3><dl>${entry.relationships.map(([label,value])=>`<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl><h3>Places in this world</h3>${places.length?places.map(feature=>`<button class="guide-place" type="button" data-place="${escape(feature.id)}">${escape(ecologyName(feature))} →</button>`).join(""):`<p class="empty-note">No qualifying region in this generated world.</p>`}<p class="guide-caveat"><span class="source-pill possible">Possible</span> ${escape(entry.possibility)}</p><p class="guide-caveat">${escape(entry.note)}</p><a class="text-link" href="${escape(dossierSource)}" target="_blank" rel="noopener">Read the source dossier ↗</a></div>`;
  $("openPlate").addEventListener("click",()=>{$("dialogImage").src=entry.image;$("dialogImage").alt=entry.imageAlt;$("dialogCaption").textContent=entry.plate;$("imageDialog").showModal();});
  $("guideEntry").querySelectorAll("[data-place]").forEach(button=>button.addEventListener("click",()=>{const selection={type:"ecology",id:button.dataset.place};setSelection(selection);setView("explore");map.focus(selection);}));
}
function renderModelContext(){
  $("modelContext").textContent=state.selection?`Tracing ${titleFor(state.selection)} · ${layers.find(item=>item.id===map.layer)?.label||"Elevation"}`:"Select a place or map cell to trace its evidence.";
}
function selectedModelNode(){
  const nodes=state.world?.model_atlas.nodes||[];
  if(state.node)return nodes.find(node=>node.id===state.node);
  const field=layers.find(item=>item.id===map.layer)?.field;
  return nodes.find(node=>node.output_field===field)||nodes.find(node=>node.output_field==="elevation_m")||nodes[0];
}
function renderModel(){
  if(!state.world)return;renderModelContext();const nodes=state.world.model_atlas.nodes,query=$("modelNodeSearch").value.trim().toLowerCase();
  const visible=nodes.filter(node=>`${node.label} ${node.subsystem}`.toLowerCase().includes(query)).slice(0,100),selected=selectedModelNode();
  $("modelNodeList").innerHTML=visible.map(node=>`<button type="button" data-node="${escape(node.id)}" class="${node.id===selected?.id?"active":""}">${escape(node.label)}<small>${escape(nice(node.subsystem))}</small></button>`).join("")||`<p class="empty-note">No matching model result.</p>`;
  $("modelNodeList").querySelectorAll("[data-node]").forEach(button=>button.addEventListener("click",()=>{state.node=button.dataset.node;renderModel();}));
  if(!selected){$("modelDetail").innerHTML=`<p class="empty-note">No model atlas in this export.</p>`;return;}
  const index=cellIndex(state.selection),value=index!==null&&selected.output_field&&state.world.cell_columns[selected.output_field]?number(state.world.cell_columns[selected.output_field][index],2):null;
  const incoming=state.world.model_atlas.relations.filter(relation=>relation.target===selected.id).slice(0,15),byId=new Map(nodes.map(node=>[node.id,node]));
  $("modelDetail").innerHTML=`<p class="eyebrow">${escape(nice(selected.subsystem))}</p><h2>${escape(selected.label)}</h2>${value!==null?`<span class="model-value">${escape(value)}</span>`:""}<h3>Real-world analogue</h3><p>${escape(selected.real_world_analogue||"No analogue recorded.")}</p><h3>Model approximation</h3><p>${escape(selected.approximation||"No approximation recorded.")}</p><h3>Direct causes</h3>${incoming.length?`<ul>${incoming.map(relation=>`<li><strong>${escape(byId.get(relation.source)?.label||relation.source)}</strong> — ${escape(relation.description)}</li>`).join("")}</ul>`:`<p>No direct upstream relation recorded.</p>`}<h3>Limitations</h3><ul>${(selected.limitations||[]).map(item=>`<li>${escape(item)}</li>`).join("")}</ul>${selected.source?.path?`<a href="../../${escape(selected.source.path)}" target="_blank" rel="noopener">${escape(selected.source.path)}:${escape(selected.source.start_line)} ↗</a>`:""}`;
}
async function load(){
  $("mapLoading").hidden=false;$("mapError").hidden=true;
  try{
    const response=await fetch("../../output/fieldbook.json",{cache:"no-store"});if(!response.ok)throw Error(`HTTP ${response.status}`);
    const world=await response.json();if(world.schema_version!=="1.0.0")throw Error("Unsupported Fieldbook export");
    state.world=world;map.setWorld(world);$("worldIdentity").textContent=`SEED ${world.seed} · ${world.grid_width} × ${world.grid_height} CELLS`;
    populatePlaces();restoreSession();renderGuide();renderPlace();renderLayerOptions();renderAtlasKey();map.draw();$("layerCaption").textContent=layers.find(item=>item.id===map.layer).label.toUpperCase();$("layerScale").textContent=layers.find(item=>item.id===map.layer).scale;$("mapLoading").hidden=true;
  }catch(error){console.error(error);$("mapLoading").hidden=true;$("mapError").hidden=false;$("mapErrorDetail").textContent=`Generate the world to create output/fieldbook.json, then retry. (${error.message})`;}
}

document.querySelectorAll("[data-view]").forEach(button=>button.addEventListener("click",()=>setView(button.dataset.view)));
document.querySelectorAll("[data-panel-tab]").forEach(button=>button.addEventListener("click",()=>setPanelTab(button.dataset.panelTab)));
$("placeSearch").addEventListener("input",renderPlaceResults);
$("layersButton").addEventListener("click",()=>toggleMenu("layersButton","layersMenu"));
$("overlaysButton").addEventListener("click",()=>toggleMenu("overlaysButton","overlaysMenu"));
$("layerSearch").addEventListener("input",renderLayerOptions);
for(const [id,key] of [["showNames","names"],["showRivers","rivers"],["showSettlements","settlements"],["showEcology","ecology"],["showGeology","geology"],["showCoast","coast"],["showGrid","grid"]])$(id).addEventListener("change",event=>{map.overlays[key]=event.target.checked;map.draw();renderAtlasKey();});
$("resetMap").addEventListener("click",()=>map.reset());
$("retryLoad").addEventListener("click",load);
$("closePanel").addEventListener("click",()=>{const collapsed=$("placePanel").classList.toggle("collapsed");$("placePanel").classList.remove("expanded");$("closePanel").textContent=collapsed?"+":"−";$("closePanel").setAttribute("aria-label",collapsed?"Open place panel":"Collapse place panel");$("expandPanel").textContent="↑";$("expandPanel").setAttribute("aria-label","Expand place panel");});
$("expandPanel").addEventListener("click",()=>{const expanded=$("placePanel").classList.toggle("expanded");$("expandPanel").textContent=expanded?"↓":"↑";$("expandPanel").setAttribute("aria-label",expanded?"Reduce place panel":"Expand place panel");});
$("modelNodeSearch").addEventListener("input",renderModel);
$("closeImage").addEventListener("click",()=>$("imageDialog").close());
$("imageDialog").addEventListener("click",event=>{if(event.target===$("imageDialog"))$("imageDialog").close();});
document.addEventListener("keydown",event=>{if(event.key==="Escape")closeMenus();});
window.addEventListener("pagehide",saveSession);
if(innerWidth<=760){$("placePanel").classList.add("collapsed");$("closePanel").textContent="+";$("closePanel").setAttribute("aria-label","Open place panel");}
load();
