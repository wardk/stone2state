"use strict";
const $=id=>document.getElementById(id);
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
const wrap=(n,size)=>((n%size)+size)%size;
const layers={terrain:"Terrain and water",water:"Water and flow",material:"Surface material",soil_class:"Soil class",soil_depth:"Soil depth",texture:"Soil texture",nutrients:"Mineral nutrients",waterlogging:"Waterlogging",salinity:"Soil salinity",biome:"Natural vegetation",productivity:"Plant growth",tree_cover:"Tree cover"};
const biomeColors={open_water:"#245c77",polar_desert:"#c7c9c1",tundra:"#a5ae9d",alpine_tundra:"#b4b5a6",cold_desert:"#b5b3a0",temperate_desert:"#c6ae81",hot_desert:"#d9b97d",cold_steppe:"#a2ab81",temperate_grassland:"#a6b978",tropical_savanna:"#bdad66",boreal_forest:"#547f65",temperate_woodland:"#6f9d67",temperate_forest:"#3f8257",tropical_dry_forest:"#56834b",tropical_rainforest:"#267346",wetland:"#5f9a8a"};
const materialColors={submerged_bedrock:"#245c77",exposed_bedrock:"#a7a59e",residual_regolith:"#a98f65",colluvium:"#b89b78",alluvium:"#c4ad78",floodplain:"#8fae79",lacustrine_sediment:"#839c92",volcanic_deposit:"#796b70"};
const soilColors={none:"#245c77",subaqueous:"#317a9d",shallow_rocky:"#9d9a8d",colluvial:"#b79575",alluvial:"#c5ac74",lacustrine:"#8d9e9a",volcanic:"#7d7075",calcareous:"#d4c79e",leached_acidic:"#9d7e68",saline_basin:"#d6d1af",deep_residual:"#7f9b68",residual:"#a7906f",floodplain_mosaic:"#78a484"};
const textureColors={Sandy:"#d7bd85",Silty:"#a8b28a",Clayey:"#aa8d83",Mixed:"#b6a982"};
const specs={soil_depth:{max:5,low:[204,190,142],high:[50,116,78],unit:"m"},nutrients:{max:1,low:[204,190,142],high:[50,116,78],unit:"index"},waterlogging:{max:1,low:[193,174,116],high:[48,116,138],unit:"fraction"},salinity:{max:.6,low:[61,113,90],high:[245,240,217],unit:"index"},productivity:{max:2.4,low:[196,178,119],high:[29,119,69],unit:"kg/m²/year"},tree_cover:{max:1,low:[195,183,126],high:[25,96,60],unit:"fraction"}};
const flowWidths=[1.2,1.8,2.6,3.8],flowColors=["#62b9cb","#68c9df","#7adbe8","#a4eef1"];
const flowClass=flow=>flow>=500?3:flow>=50?2:flow>=5?1:0;
let world=null,mosaic=null,serial=0,centreX=395,centreY=149,selectedCell=null,terrainRange=[0,1];
const cache=new Map();
function rgb(hex){return [1,3,5].map(i=>parseInt(hex.slice(i,i+2),16));}
function blend(a,b,t){return a.map((v,i)=>Math.round(v+(b[i]-v)*clamp(t,0,1)));}
function terrainColor(value){const t=clamp((value-terrainRange[0])/(terrainRange[1]-terrainRange[0]),0,1);return t<.5?blend([52,105,71],[174,181,107],t*2):blend([174,181,107],[246,239,218],(t-.5)*2);}
function categoricalColor(data,value){const name=data.names?.[value];const palette=data.layer==="biome"?biomeColors:data.layer==="material"?materialColors:data.layer==="soil_class"?soilColors:textureColors;return rgb(palette[name]||"#8e9c83");}
function landColor(data,index){const value=data.values[index];if(data.layer==="water")return [46,67,54];if(value==null)return [78,88,83];if(data.layer==="terrain")return terrainColor(value);if(["biome","material","soil_class","texture"].includes(data.layer))return categoricalColor(data,value);const spec=specs[data.layer];return blend(spec.low,spec.high,value/spec.max);}
function drawRegionalStreams(ctx,data,side,displayWidth){
  const n=data.width,unit=side/n,scale=side/displayWidth;
  ctx.lineCap="round";ctx.lineJoin="round";
  for(let index=0;index<n*n;index++){
    if(!data.streams[index]||data.water[index]!==0)continue;
    const x=index%n,y=Math.floor(index/n),target=data.downstream[index];
    const grade=flowClass(data.discharge[index]||0),width=flowWidths[grade]*scale;
    const x0=(x+.5)*unit,y0=(y+.5)*unit;
    ctx.beginPath();ctx.moveTo(x0,y0);
    if(target>=0&&target<n*n&&Math.max(Math.abs(target%n-x),Math.abs(Math.floor(target/n)-y))===1){
      ctx.lineTo((target%n+.5)*unit,(Math.floor(target/n)+.5)*unit);
    }else{ctx.lineTo(x0+.01*scale,y0);}
    ctx.strokeStyle="rgba(16,47,54,.88)";ctx.lineWidth=width+1.5*scale;ctx.stroke();
    ctx.strokeStyle=flowColors[grade];ctx.lineWidth=width;ctx.stroke();
  }
}
function flowLegend(){return '<div class="flow-key"><span>Flow (m³/s)</span>'+['0.5–5','5–50','50–500','500+'].map((label,index)=>`<div><i style="height:${flowWidths[index]}px;background:${flowColors[index]}"></i>${label}</div>`).join('')+'</div>';}
function categoricalRegions(data){
  if(data._regions)return data._regions;
  const n=data.width,seen=new Uint8Array(n*n),regions=[];
  for(let start=0;start<n*n;start++){
    if(seen[start]||data.water[start]!==0||data.values[start]==null)continue;
    const value=data.values[start],cells=[],stack=[start];seen[start]=1;
    let sumX=0,sumY=0;
    while(stack.length){
      const index=stack.pop(),x=index%n,y=Math.floor(index/n);cells.push(index);sumX+=x;sumY+=y;
      for(const next of [x>0?index-1:-1,x<n-1?index+1:-1,y>0?index-n:-1,y<n-1?index+n:-1]){
        if(next>=0&&!seen[next]&&data.water[next]===0&&data.values[next]===value){seen[next]=1;stack.push(next);}
      }
    }
    if(cells.length<90)continue;
    const cx=sumX/cells.length,cy=sumY/cells.length;
    let anchor=cells[0],best=Infinity;
    for(const index of cells){
      const x=index%n,y=Math.floor(index/n),distance=(x-cx)**2+(y-cy)**2;
      const inside=x>0&&x<n-1&&y>0&&y<n-1&&
        data.values[index-1]===value&&data.values[index+1]===value&&
        data.values[index-n]===value&&data.values[index+n]===value;
      const score=distance+(inside?0:300);
      if(score<best){best=score;anchor=index;}
    }
    regions.push({value,area:cells.length,x:anchor%n+.5,y:Math.floor(anchor/n)+.5});
  }
  data._regions=regions.sort((a,b)=>b.area-a.area);
  return data._regions;
}
function drawCategoricalLabels(ctx,data,side,displayWidth){
  if(!["biome","material","soil_class","texture"].includes(data.layer))return;
  const scale=side/displayWidth,maxLabels=displayWidth<520?4:8,placed=[];
  ctx.font=`600 ${Math.round(11*scale)}px system-ui,sans-serif`;
  ctx.textAlign="center";ctx.textBaseline="middle";
  for(const region of categoricalRegions(data)){
    if(placed.length>=maxLabels)break;
    const name=data.names?.[region.value];if(!name)continue;
    const label=name.replaceAll("_"," ").replace(/\b\w/g,letter=>letter.toUpperCase());
    const width=ctx.measureText(label).width+16*scale,height=22*scale;
    if(width>side*.38)continue;
    const cx=clamp(region.x*side/data.width,width/2+5*scale,side-width/2-5*scale);
    const cy=clamp(region.y*side/data.width,height/2+5*scale,side-height/2-5*scale);
    const box={left:cx-width/2,right:cx+width/2,top:cy-height/2,bottom:cy+height/2};
    if(placed.some(other=>box.left<other.right+8*scale&&box.right+8*scale>other.left&&
      box.top<other.bottom+8*scale&&box.bottom+8*scale>other.top))continue;
    ctx.fillStyle="rgba(13,30,27,.84)";ctx.fillRect(box.left,box.top,width,height);
    ctx.strokeStyle="rgba(246,230,185,.65)";ctx.lineWidth=scale;
    ctx.strokeRect(box.left+.5*scale,box.top+.5*scale,width-scale,height-scale);
    ctx.fillStyle="#fff2d0";ctx.fillText(label,cx,cy+scale);
    placed.push(box);
  }
}
function drawMosaic(){if(!mosaic)return;const n=mosaic.width,off=document.createElement("canvas");off.width=n;off.height=n;const context=off.getContext("2d"),image=context.createImageData(n,n);const valid=mosaic.values.filter(v=>v!=null);if(mosaic.layer==="terrain"&&valid.length){valid.sort((a,b)=>a-b);terrainRange=[valid[Math.floor(valid.length*.02)],valid[Math.floor(valid.length*.98)]];if(terrainRange[0]===terrainRange[1])terrainRange[1]++;}
  for(let i=0;i<n*n;i++){const kind=mosaic.water[i];const color=kind===1?[35,91,118]:kind===2?[55,124,153]:kind===3?[75,82,80]:landColor(mosaic,i);image.data.set([...color,255],i*4);}context.putImageData(image,0,0);
  const canvas=$("regionalMap"),dpr=window.devicePixelRatio||1,side=Math.max(300,Math.round(canvas.getBoundingClientRect().width*dpr));if(canvas.width!==side||canvas.height!==side){canvas.width=side;canvas.height=side;}const ctx=canvas.getContext("2d");ctx.imageSmoothingEnabled=false;ctx.clearRect(0,0,side,side);ctx.drawImage(off,0,0,side,side);ctx.strokeStyle="rgba(255,251,224,.31)";ctx.lineWidth=Math.max(1,dpr);for(let k=1;k<5;k++){const p=k*side/5;ctx.beginPath();ctx.moveTo(p,0);ctx.lineTo(p,side);ctx.moveTo(0,p);ctx.lineTo(side,p);ctx.stroke();}
  drawRegionalStreams(ctx,mosaic,side,canvas.getBoundingClientRect().width);
  drawCategoricalLabels(ctx,mosaic,side,canvas.getBoundingClientRect().width);
  if(selectedCell){const x=selectedCell.x,y=selectedCell.y;ctx.strokeStyle="#fff1ac";ctx.lineWidth=Math.max(2,2*dpr);ctx.strokeRect(x*side/n,y*side/n,Math.max(4,side/n),Math.max(4,side/n));}
  $("mapTitle").textContent=`${layers[mosaic.layer]} · 125 × 125 km`;$("extent").textContent=`Parent cells ${mosaic.origin_parent[0]}–${wrap(mosaic.origin_parent[0]+4,world.grid_width)} E · ${mosaic.origin_parent[1]}–${mosaic.origin_parent[1]+4} S`;
  $("layerNote").textContent=mosaic.pending.length?`${mosaic.pending.length} parent cells could not be refined and are shown in grey.`:"Select a cell to open its 1 km details. Line width shows discharge, not channel width.";drawLegend();}
function drawLegend(){if(!mosaic)return;const layer=mosaic.layer,holder=$("legend");if(layer==="water"){holder.innerHTML='<div class="legend-items"><div class="legend-item"><i style="background:#245c77"></i>Ocean</div><div class="legend-item"><i style="background:#377c99"></i>Lake</div></div>'+flowLegend();return;}if(["biome","material","soil_class","texture"].includes(layer)){const counts=new Map();for(let i=0;i<mosaic.values.length;i++)if(mosaic.water[i]===0&&mosaic.values[i]!=null)counts.set(mosaic.values[i],(counts.get(mosaic.values[i])||0)+1);const top=[...counts].sort((a,b)=>b[1]-a[1]).slice(0,8);holder.innerHTML=`<div class="legend-items">${top.map(([value])=>{const name=mosaic.names[value]||"Unknown";const color=categoricalColor(mosaic,value);return `<div class="legend-item"><i style="background:rgb(${color.join(",")})"></i>${name.replaceAll("_"," ")}</div>`;}).join("")}</div>`+flowLegend();return;}const low=layer==="terrain"?terrainColor(terrainRange[0]):specs[layer].low,high=layer==="terrain"?terrainColor(terrainRange[1]):specs[layer].high;const start=layer==="terrain"?Math.round(terrainRange[0]):0,end=layer==="terrain"?Math.round(terrainRange[1]):specs[layer].max;holder.innerHTML=`<div class="legend-bar" style="background:linear-gradient(90deg,rgb(${low.join(",")}),rgb(${high.join(",")}))"></div><div class="legend-labels"><span>${start}</span><span>${layer==="terrain"?"metres":specs[layer].unit}</span><span>${end}</span></div>`+flowLegend();}
function drawWorld(){if(!world)return;const canvas=$("worldMap"),w=world.grid_width,h=world.grid_height;canvas.width=w;canvas.height=h;const ctx=canvas.getContext("2d"),image=ctx.createImageData(w,h);for(let i=0;i<w*h;i++){const kind=world.surface_class_code[i],color=kind===0?[35,91,118]:kind===1?[55,124,153]:blend([85,123,82],[210,196,153],clamp((world.elevation_m[i]-world.sea_level_m)/2500,0,1));image.data.set([...color,255],i*4);}ctx.putImageData(image,0,0);ctx.strokeStyle="#fff0ae";ctx.lineWidth=2;ctx.strokeRect(centreX-2.5,centreY-2.5,5,5);ctx.fillStyle="#fff0ae";ctx.fillRect(centreX,centreY,1,1);}
function updateLinks(){const url=new URL(location.href);url.searchParams.set("x",centreX);url.searchParams.set("y",centreY);url.searchParams.set("layer",$("layerSelect").value);history.replaceState(null,"",url);const rx=selectedCell?(wrap(centreX-2+Math.floor(selectedCell.x/25),world.grid_width)*25+selectedCell.x%25):centreX*25+12,ry=selectedCell?((centreY-2+Math.floor(selectedCell.y/25))*25+selectedCell.y%25):centreY*25+12;$("localLink").href=`refinement.html?rx=${rx}&ry=${ry}&layer=${encodeURIComponent($("layerSelect").value)}`;}
async function loadMosaic(){if(!world)return;const layer=$("layerSelect").value,key=`${centreX},${centreY},${layer}`,ticket=++serial;$("status").textContent=`Refining 125 × 125 km · ${layers[layer]}…`;mosaic=null;$("hoverValue").textContent="";try{let data=cache.get(key);if(!data){const response=await fetch(`../api/tile/mosaic?x=${centreX}&y=${centreY}&layer=${encodeURIComponent(layer)}`,{cache:"no-store"});data=await response.json();if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);cache.set(key,data);if(cache.size>12)cache.delete(cache.keys().next().value);}if(ticket!==serial)return;mosaic=data;selectedCell=null;drawMosaic();$("status").textContent=data.pending.length?`Ready · ${data.pending.length} unresolved tiles`:"125 km view ready";}catch(error){if(ticket!==serial)return;$("status").textContent=`Regional view unavailable: ${error.message}`;}updateLinks();drawWorld();}
function setCentre(x,y){if(!world)return;centreX=wrap(Math.trunc(x),world.grid_width);centreY=clamp(Math.trunc(y),2,world.grid_height-3);$("parentX").value=centreX;$("parentY").value=centreY;loadMosaic();}
function cellFromEvent(event){const rect=$("regionalMap").getBoundingClientRect();return {x:clamp(Math.floor((event.clientX-rect.left)/rect.width*125),0,124),y:clamp(Math.floor((event.clientY-rect.top)/rect.height*125),0,124)};}
$("regionalMap").addEventListener("pointermove",event=>{if(!mosaic)return;const cell=cellFromEvent(event),index=cell.y*125+cell.x,value=mosaic.values[index],kind=mosaic.water[index],east=wrap((centreX-2)*25+cell.x,world.grid_width*25),south=(centreY-2)*25+cell.y;let label=kind===1?"Ocean":kind===2?"Lake":kind===3?"Unavailable":value==null?"No value":["biome","material","soil_class","texture"].includes(mosaic.layer)?(mosaic.names[value]||"Unknown").replaceAll("_"," "):`${Number(value).toFixed(mosaic.layer==="terrain"?1:3)} ${mosaic.layer==="terrain"?"m":specs[mosaic.layer]?.unit||"m³/s"}`;if(mosaic.streams[index]&&mosaic.discharge[index]>0){const amount=Number(mosaic.discharge[index]).toFixed(mosaic.discharge[index]<10?2:1);label=mosaic.layer==="water"?`Stream · ${amount} m³/s`:`${label} · flow ${amount} m³/s`;}$("hoverValue").textContent=`${east} km E · ${south} km S · ${label}`;});
$("regionalMap").addEventListener("pointerleave",()=>{$("hoverValue").textContent="";});
$("regionalMap").addEventListener("click",event=>{if(!mosaic)return;selectedCell=cellFromEvent(event);drawMosaic();updateLinks();$("localLink").click();});
$("worldMap").addEventListener("click",event=>{if(!world)return;const rect=event.currentTarget.getBoundingClientRect();setCentre(Math.floor((event.clientX-rect.left)/rect.width*world.grid_width),Math.floor((event.clientY-rect.top)/rect.height*world.grid_height));});
$("go").addEventListener("click",()=>setCentre(Number($("parentX").value),Number($("parentY").value)));
for(const [id,dx,dy] of [["north",0,-1],["south",0,1],["west",-1,0],["east",1,0]])$(id).addEventListener("click",()=>setCentre(centreX+dx,centreY+dy));
$("layerSelect").addEventListener("change",loadMosaic);
$("copyLink").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(location.href);$("status").textContent="View link copied";}catch{$("status").textContent="Copy unavailable; use the address bar";}});
new ResizeObserver(()=>drawMosaic()).observe($("regionalMap"));
fetch("../api/refinement/overview",{cache:"no-store"}).then(async response=>{const data=await response.json();if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);return data;}).then(data=>{world=data;const query=new URLSearchParams(location.search),x=Number(query.get("x")),y=Number(query.get("y")),layer=query.get("layer");if(Object.hasOwn(layers,layer))$("layerSelect").value=layer;let defaultX=Math.floor(data.grid_width/2),defaultY=Math.floor(data.grid_height/2);if(data.grid_width>397&&data.grid_height>151&&data.surface_class_code[149*data.grid_width+395]===2){defaultX=395;defaultY=149;}else if(data.surface_class_code[defaultY*data.grid_width+defaultX]!==2){const land=data.surface_class_code.findIndex(code=>code===2);if(land>=0){defaultX=land%data.grid_width;defaultY=Math.floor(land/data.grid_width);}}setCentre(Number.isInteger(x)&&query.has("x")?x:defaultX,Number.isInteger(y)&&query.has("y")?y:defaultY);$("parentX").max=data.grid_width-1;$("parentY").max=data.grid_height-3;}).catch(error=>{$("status").textContent=`Overview unavailable: ${error.message}`;});
