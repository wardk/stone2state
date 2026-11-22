"use strict";

const $=id=>document.getElementById(id);
const safe=value=>String(value).replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"})[ch]);
const wrap=(value,size)=>((value%size)+size)%size;
const clamp=(value,low,high)=>Math.max(low,Math.min(high,value));
const facts=items=>items.map(([label,value])=>`<div><dt>${safe(label)}</dt><dd>${safe(value)}</dd></div>`).join("");
const metres=value=>value==null?"—":`${Number(value).toFixed(1)} m`;
const kinds={ocean:"Ocean",lake:"Lake",river:"River",tributary:"Stream",dry_land:"Dry land",no_outlet_tile:"Land without an outlet, not generated"};
const waterColors={ocean:"#245c77",lake:"#317a9d",no_outlet_tile:"#4a5552"};
const flatKinds=["ocean","lake","no_outlet_tile"];
let world=null,worldRaster=null,local=null,localKey=null;
let fineX=0,fineY=0,requestSerial=0,loadTimer=null;
const camera={x:0,y:0,zoom:1};
const localCache=new Map();
const layerLabels={terrain:"Terrain and water",water:"Water and flow",material:"Surface material",
  soil_class:"Soil class",soil_depth:"Soil depth",texture:"Soil texture",
  nutrients:"Mineral nutrients",waterlogging:"Waterlogging",salinity:"Soil salinity",biome:"Natural vegetation",
  productivity:"Plant growth",tree_cover:"Tree cover"};
const flowWidths=[1.5,2.3,3.2,4.6],flowColors=["#62b9cb","#68c9df","#7adbe8","#a4eef1"];
const flowClass=flow=>flow>=500?3:flow>=50?2:flow>=5?1:0;
const biomeColors={open_water:"#245c77",polar_desert:"#c7c9c1",tundra:"#a5ae9d",
  alpine_tundra:"#b4b5a6",cold_desert:"#b5b3a0",temperate_desert:"#c6ae81",
  hot_desert:"#d9b97d",cold_steppe:"#a2ab81",temperate_grassland:"#a6b978",
  tropical_savanna:"#bdad66",boreal_forest:"#547f65",temperate_woodland:"#6f9d67",
  temperate_forest:"#3f8257",tropical_dry_forest:"#56834b",
  tropical_rainforest:"#267346",wetland:"#5f9a8a"};
const materialColors={submerged_bedrock:"#245c77",exposed_bedrock:"#a7a59e",residual_regolith:"#a98f65",
  colluvium:"#b89b78",alluvium:"#c4ad78",floodplain:"#8fae79",lacustrine_sediment:"#839c92",
  volcanic_deposit:"#796b70"};
const soilClassColors={none:"#245c77",subaqueous:"#317a9d",shallow_rocky:"#9d9a8d",
  colluvial:"#b79575",alluvial:"#c5ac74",lacustrine:"#8d9e9a",volcanic:"#7d7075",
  calcareous:"#d4c79e",leached_acidic:"#9d7e68",saline_basin:"#d6d1af",
  deep_residual:"#7f9b68",residual:"#a7906f",floodplain_mosaic:"#78a484"};
const textureColors={Sandy:"#d7bd85",Silty:"#a8b28a",Clayey:"#aa8d83",Mixed:"#b6a982"};
const layer=$("layerSelect");

const elevationStops=[[0,[71,109,96]],[100,[113,139,104]],[250,[167,166,119]],
  [500,[202,185,137]],[1000,[217,194,158]],[2000,[228,215,189]],
  [4000,[243,238,227]]];
function terrainColor(value,sea){
  const height=Math.max(0,value-sea);
  for(let index=1;index<elevationStops.length;index++){
    const [upper,upperColor]=elevationStops[index];
    if(height>upper)continue;
    const [lower,lowerColor]=elevationStops[index-1],fraction=(height-lower)/(upper-lower);
    return lowerColor.map((component,i)=>Math.round(component+(upperColor[i]-component)*fraction));
  }
  return elevationStops[elevationStops.length-1][1];
}
const formatName=value=>String(value||"—").replaceAll("_"," ").replace(/\b\w/g,letter=>letter.toUpperCase());
function textureKind(soil){
  if(soil.sand_fraction>=.55)return "Sandy";
  if(soil.clay_fraction>=.38)return "Clayey";
  if(soil.silt_fraction>=.52)return "Silty";
  return "Mixed";
}
function ramp(value,max,low,high){
  const t=clamp(Number(value)/max,0,1);
  return `rgb(${low.map((component,i)=>Math.round(component+(high[i]-component)*t)).join(",")})`;
}
function renderLayerNote(){
  const selected=layer.value;
  const notes={
    terrain:"Elevation contours adapt to local relief; major lines are labeled. Stream line width shows discharge, not channel width.",
    water:"Blue is open water; cyan paths and arrowheads show downstream flow. Line width shows discharge, not channel width.",
    material:"Surface materials are named on the map; thin lines show elevation.",
    soil_class:"Soil classes are named on the map; thin lines show elevation.",
    texture:"Dominant texture is named on the map; exact fractions are at right.",
    soil_depth:"Map labels sample soil depth in metres; thin lines show elevation.",
    nutrients:"Map labels sample the mineral nutrient index; thin lines show elevation.",
    waterlogging:"Map labels sample waterlogging as a fraction; thin lines show elevation.",
    salinity:"Map labels sample the soil salinity index from 0 to 1; pale ground is saltier. Thin lines show elevation.",
    biome:"Potential natural vegetation follows local soil, water, elevation, and parent climate.",
    productivity:"Potential yearly plant growth in kg/m²; thin lines show elevation.",
    tree_cover:"Potential tree cover; thin lines show elevation.",
  };
  $("layerNote").textContent=notes[selected]+(
    ["biome","productivity","tree_cover"].includes(selected)?
      local?.validation?.versions?.vegetation==null?" Vegetation unavailable; re-export the world.":"":
    selected!=="terrain"&&selected!=="water"&&local?.validation?.versions?.soil==null?
      " Soil unavailable; re-export the world.":"");
  $("flowLegend").hidden=selected!=="terrain"&&selected!=="water";
}
function rasterizeWorld(){
  const canvas=document.createElement("canvas"),w=world.grid_width,h=world.grid_height;
  canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext("2d"),pixels=ctx.createImageData(w,h);
  for(let i=0;i<w*h;i++){
    const cls=world.surface_class_code[i];
    const rgb=cls===0?[35,94,122]:cls===1?[50,125,153]:terrainColor(world.elevation_m[i],world.sea_level_m);
    pixels.data.set([...rgb,255],i*4);
  }
  for(const node of world.river_nodes||[]){
    const i=node.y*w+node.x;
    if(i>=0&&i<w*h&&world.surface_class_code[i]===2)pixels.data.set([72,181,207,255],i*4);
  }
  ctx.putImageData(pixels,0,0);worldRaster=canvas;
}
function canvasSurface(canvas){
  const rect=canvas.getBoundingClientRect(),dpr=window.devicePixelRatio||1;
  if(!rect.width||!rect.height)return null;
  const w=Math.max(1,Math.round(rect.width*dpr)),h=Math.max(1,Math.round(rect.height*dpr));
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
  const ctx=canvas.getContext("2d");ctx.setTransform(w/rect.width,0,0,h/rect.height,0,0);
  return {ctx,width:rect.width,height:rect.height};
}
function worldWindow(){
  const viewW=world.grid_width/camera.zoom,viewH=world.grid_height/camera.zoom;
  return {viewW,viewH,left:camera.x-viewW/2,top:camera.y-viewH/2};
}
function drawWorld(){
  if(!worldRaster)return;
  const surface=canvasSurface($("worldMap"));if(!surface)return;
  const {ctx,width,height}=surface,{viewW,viewH,left,top}=worldWindow();
  const sx=width/viewW,sy=height/viewH;
  ctx.clearRect(0,0,width,height);
  for(let copy=-2;copy<=2;copy++){
    const dx=(copy*world.grid_width-left)*sx;
    if(dx>width||dx+world.grid_width*sx<0)continue;
    ctx.drawImage(worldRaster,dx,-top*sy,world.grid_width*sx,world.grid_height*sy);
  }
  const cx=Math.floor(fineX/25),cy=Math.floor(fineY/25);
  for(let copy=-2;copy<=2;copy++){
    const rx=(cx+copy*world.grid_width-left)*sx,ry=(cy-top)*sy;
    if(rx+sx<0||rx>width||ry+sy<0||ry>height)continue;
    ctx.strokeStyle="#fff0ae";ctx.lineWidth=2;
    ctx.strokeRect(rx+.5,ry+.5,Math.max(2,sx-1),Math.max(2,sy-1));
    ctx.beginPath();ctx.arc(rx+sx/2,ry+sy/2,Math.max(3,Math.min(8,sx*.23)),0,Math.PI*2);
    ctx.fillStyle="#ffe7a2";ctx.fill();
  }
  $("zoomLabel").textContent=`${camera.zoom.toFixed(camera.zoom<2?1:0)}×`;
}
function detailColor(cell){
  if(flatKinds.includes(cell.water_kind))
    return waterColors[cell.water_kind];
  if(layer.value==="water")return "#344337";
  if(["biome","productivity","tree_cover"].includes(layer.value)){
    const vegetation=cell.vegetation;
    if(!vegetation)return "#535d56";
    if(layer.value==="biome")return biomeColors[vegetation.biome]||"#827d70";
    if(layer.value==="productivity")return ramp(vegetation.potential_productivity_kg_m2_year,2.4,[196,178,119],[29,119,69]);
    return ramp(vegetation.tree_cover_fraction,1,[195,183,126],[25,96,60]);
  }
  if(layer.value!=="terrain"){
    if(!cell.soil)return "#535d56";
    const soil=cell.soil;
    if(layer.value==="material")return materialColors[soil.parent_material]||"#827d70";
    if(layer.value==="soil_class")return soilClassColors[soil.soil_class]||"#827d70";
    if(layer.value==="texture")return textureColors[textureKind(soil)];
    if(layer.value==="soil_depth")return ramp(soil.depth_m,5,[204,190,142],[50,116,78]);
    if(layer.value==="nutrients")return ramp(soil.mineral_nutrient_supply,1,[204,190,142],[50,116,78]);
    if(layer.value==="waterlogging")return ramp(soil.waterlogging_fraction,1,[193,174,116],[48,116,138]);
    if(layer.value==="salinity")return ramp(soil.salinity,1,[94,138,93],[235,220,177]);
  }
  return `rgb(${terrainColor(cell.terrain_elevation_m,world.sea_level_m).join(",")})`;
}
function contourSegments(corners,level){
  const edges=[[0,1],[1,2],[2,3],[3,0]],crossings=[];
  for(let edge=0;edge<4;edge++){
    const [a,b]=edges[edge],first=corners[a],second=corners[b];
    if((first.height<level)===(second.height<level))continue;
    const fraction=(level-first.height)/(second.height-first.height);
    crossings.push({edge,x:first.x+(second.x-first.x)*fraction,
                    y:first.y+(second.y-first.y)*fraction});
  }
  if(crossings.length===2)return [[crossings[0],crossings[1]]];
  if(crossings.length!==4)return [];
  const byEdge=Object.fromEntries(crossings.map(point=>[point.edge,point]));
  const centre=corners.reduce((sum,corner)=>sum+corner.height,0)/4;
  const lowNorthWest=corners[0].height<level;
  const pairs=(centre<level)===lowNorthWest?[[0,1],[2,3]]:[[0,3],[1,2]];
  return pairs.map(([a,b])=>[byEdge[a],byEdge[b]]);
}
function drawContours(ctx,data,cw,ch){
  const allowed=cell=>!flatKinds.includes(cell.water_kind)&&
    Number.isFinite(cell.terrain_elevation_m);
  const eligible=data.children.flat().filter(allowed);
  if(!eligible.length)return [];
  const low=Math.min(...eligible.map(cell=>cell.terrain_elevation_m));
  const high=Math.max(...eligible.map(cell=>cell.terrain_elevation_m));
  const relief=high-low;
  const interval=relief<80?10:relief<200?25:50;
  const indexInterval=relief<80?50:relief<200?100:250;
  const terrain=layer.value==="terrain";
  const labels=[];
  for(let level=Math.ceil(low/interval)*interval;
      level<=high;level+=interval){
    const major=level%indexInterval===0;
    let label=null,best=Infinity;
    ctx.beginPath();
    for(let y=0;y<data.child_height-1;y++)for(let x=0;x<data.child_width-1;x++){
      const cells=[data.children[y][x],data.children[y][x+1],
                   data.children[y+1][x+1],data.children[y+1][x]];
      if(!cells.every(allowed))continue;
      const corners=cells.map((cell,index)=>({
        x:x+.5+(index===1||index===2?1:0),
        y:y+.5+(index>=2?1:0),height:cell.terrain_elevation_m}));
      for(const [a,b] of contourSegments(corners,level)){
        ctx.moveTo(a.x*cw,a.y*ch);ctx.lineTo(b.x*cw,b.y*ch);
        if(major){
          const middle={x:(a.x+b.x)*cw/2,y:(a.y+b.y)*ch/2,level};
          const distance=Math.hypot(middle.x-data.child_width*cw/2,
                                    middle.y-data.child_height*ch/2);
          if(distance<best){best=distance;label=middle;}
        }
      }
    }
    ctx.strokeStyle=terrain?(major?"rgba(249,240,204,.64)":"rgba(249,240,204,.46)"):
      (major?"rgba(25,39,34,.54)":"rgba(25,39,34,.32)");
    ctx.lineWidth=terrain?(major?2.2:1.4):(major?1.25:.8);ctx.stroke();
    if(terrain){
      ctx.strokeStyle=major?"rgba(38,49,39,.76)":"rgba(43,54,43,.56)";
      ctx.lineWidth=major?1.15:.65;ctx.stroke();
    }
    if(label)labels.push(label);
  }
  return labels;
}
function drawContourLabels(ctx,labels,width,height){
  if(width<300||height<300)return;
  const placed=[];
  ctx.font="10px ui-monospace,monospace";ctx.textAlign="center";ctx.textBaseline="middle";
  for(const label of labels){
    if(label.x<30||label.x>width-30||label.y<10||label.y>height-10)continue;
    if(placed.some(other=>Math.hypot(other.x-label.x,other.y-label.y)<52))continue;
    const text=`${label.level} m`,textWidth=ctx.measureText(text).width;
    ctx.fillStyle="rgba(24,37,32,.86)";
    ctx.fillRect(label.x-textWidth/2-3,label.y-7,textWidth+6,14);
    ctx.fillStyle="#f6ecd3";ctx.fillText(text,label.x,label.y+.5);
    placed.push(label);
  }
}
function mapLabel(ctx,text,x,y,width,height,placed){
  ctx.font="600 11px system-ui,sans-serif";
  ctx.textAlign="center";ctx.textBaseline="middle";
  const labelWidth=Math.min(width-12,ctx.measureText(text).width+14);
  const left=clamp(x-labelWidth/2,6,width-labelWidth-6);
  const top=clamp(y-11,6,height-28);
  const box={left,top,right:left+labelWidth,bottom:top+22};
  if(placed.some(other=>box.left<other.right+7&&box.right+7>other.left&&
     box.top<other.bottom+7&&box.bottom+7>other.top))return false;
  ctx.fillStyle="rgba(15,29,25,.84)";
  ctx.fillRect(left,top,labelWidth,22);
  ctx.strokeStyle="rgba(244,227,182,.6)";ctx.lineWidth=.8;
  ctx.strokeRect(left+.5,top+.5,labelWidth-1,21);
  ctx.fillStyle="#fff4d2";
  ctx.fillText(text,left+labelWidth/2,top+11);
  placed.push(box);
  return true;
}
function categoryForCell(cell){
  if(cell.water_kind==="ocean"||cell.water_kind==="lake")return formatName(cell.water_kind);
  if(layer.value==="water")return cell.water_kind==="river"||cell.water_kind==="tributary"?"Stream":"Dry land";
  if(layer.value==="biome")return cell.vegetation?formatName(cell.vegetation.biome):null;
  if(!cell.soil)return null;
  if(layer.value==="material")return formatName(cell.soil.parent_material);
  if(layer.value==="soil_class")return formatName(cell.soil.soil_class);
  if(layer.value==="texture")return textureKind(cell.soil);
  return null;
}
function drawMapLabels(ctx,data,cw,ch,width,height){
  const selected=layer.value,placed=[];
  if(["soil_depth","nutrients","waterlogging","salinity","productivity","tree_cover"].includes(selected)){
    const stride=width<520?7:5;
    for(let y=Math.floor(stride/2);y<data.child_height;y+=stride)
      for(let x=Math.floor(stride/2);x<data.child_width;x+=stride){
        const soil=data.children[y][x].soil,vegetation=data.children[y][x].vegetation;
        if(["productivity","tree_cover"].includes(selected)?!vegetation:!soil)continue;
        const value=selected==="soil_depth"?`${soil.depth_m.toFixed(1)} m`:
          selected==="nutrients"?soil.mineral_nutrient_supply.toFixed(2):
          selected==="waterlogging"?`${Math.round(soil.waterlogging_fraction*100)}%`:
          selected==="salinity"?soil.salinity.toFixed(2):
          selected==="productivity"?vegetation.potential_productivity_kg_m2_year.toFixed(2):
          `${Math.round(vegetation.tree_cover_fraction*100)}%`;
        mapLabel(ctx,value,(x+.5)*cw,(y+.5)*ch,width,height,placed);
      }
  }
  const w=data.child_width,h=data.child_height,visited=new Uint8Array(w*h),components=[];
  for(let start=0;start<w*h;start++){
    if(visited[start])continue;
    visited[start]=1;
    const name=categoryForCell(data.children[Math.floor(start/w)][start%w]);
    if(!name)continue;
    const cells=[start];let sumX=0,sumY=0;
    for(let head=0;head<cells.length;head++){
      const current=cells[head],x=current%w,y=Math.floor(current/w);
      sumX+=x;sumY+=y;
      for(const next of [x>0?current-1:-1,x<w-1?current+1:-1,y>0?current-w:-1,y<h-1?current+w:-1]){
        if(next<0||visited[next])continue;
        const other=categoryForCell(data.children[Math.floor(next/w)][next%w]);
        if(other!==name)continue;
        visited[next]=1;cells.push(next);
      }
    }
    if(cells.length<3)continue;
    const centreX=sumX/cells.length,centreY=sumY/cells.length;
    const position=cells.reduce((best,current)=>{
      const x=current%w,y=Math.floor(current/w);
      const distance=(x-centreX)**2+(y-centreY)**2;
      return distance<best.distance?{x,y,distance}:best;
    },{distance:Infinity});
    components.push({name,size:cells.length,x:position.x,y:position.y});
  }
  components.sort((a,b)=>b.size-a.size);
  const maxLabels=width<520?5:9;
  for(const item of components.slice(0,maxLabels))
    mapLabel(ctx,item.name,(item.x+.5)*cw,(item.y+.5)*ch,width,height,placed);
}
function streamStep(cell,worldWidth){
  if(!cell.downstream_1km)return null;
  const dx=wrap(cell.downstream_1km[0]-cell.x+worldWidth/2,worldWidth)-worldWidth/2;
  const dy=cell.downstream_1km[1]-cell.y;
  return Math.max(Math.abs(dx),Math.abs(dy))===1?{dx,dy}:null;
}
function drawStreamFlow(ctx,data,cw,ch){
  const links=[],points=[],worldWidth=world.grid_width*25;
  for(let y=0;y<data.child_height;y++)for(let x=0;x<data.child_width;x++){
    const cell=data.children[y][x];
    if(cell.water_kind!=="river"&&cell.water_kind!=="tributary")continue;
    const grade=flowClass(cell.discharge_m3_s||0);
    const startX=(x+.5)*cw,startY=(y+.5)*ch;
    points.push({x:startX,y:startY,grade});
    const step=streamStep(cell,worldWidth);
    if(cell.inlet_water_1km){
      const source=cell.inlet_water_1km;
      const dx=wrap(source[0]-cell.x+worldWidth/2,worldWidth)-worldWidth/2;
      const dy=source[1]-cell.y;
      if(Math.abs(dx)+Math.abs(dy)===1){
        links.push({x:startX+dx*cw*.5,y:startY+dy*ch*.5,
          dx:-dx*cw*.5,dy:-dy*ch*.5,grade});
      }
    }
    if(step){
      const targetX=x+step.dx,targetY=y+step.dy;
      const target=targetX>=0&&targetX<data.child_width&&targetY>=0&&targetY<data.child_height
        ?data.children[targetY][targetX]:null;
      const shore=target&&(target.water_kind==="ocean"||target.water_kind==="lake");
      links.push({x:startX,y:startY,dx:step.dx*cw*(shore ? 0.5 : 1),
        dy:step.dy*ch*(shore ? 0.5 : 1),grade});
    }
  }
  ctx.lineCap="round";ctx.lineJoin="round";
  for(const link of links){
    ctx.beginPath();ctx.moveTo(link.x,link.y);
    ctx.lineTo(link.x+link.dx,link.y+link.dy);
    ctx.strokeStyle="rgba(16,47,54,.9)";ctx.lineWidth=flowWidths[link.grade]+1.6;ctx.stroke();
    ctx.strokeStyle=flowColors[link.grade];
    ctx.lineWidth=flowWidths[link.grade];ctx.stroke();
  }
  for(let index=0;index<links.length;index+=3){
    const link=links[index];
    const length=Math.hypot(link.dx,link.dy);
    const ux=link.dx/length,uy=link.dy/length;
    const tipX=link.x+link.dx*.69,tipY=link.y+link.dy*.69;
    const wing=Math.min(Math.min(cw,ch)*.13,3+flowWidths[link.grade]*.35);
    ctx.beginPath();ctx.moveTo(tipX,tipY);
    ctx.lineTo(tipX-ux*wing-uy*wing*.62,tipY-uy*wing+ux*wing*.62);
    ctx.lineTo(tipX-ux*wing+uy*wing*.62,tipY-uy*wing-ux*wing*.62);
    ctx.closePath();ctx.fillStyle=flowColors[link.grade];ctx.fill();
  }
  for(const point of points){
    ctx.beginPath();ctx.arc(point.x,point.y,
      flowWidths[point.grade]/2,0,Math.PI*2);
    ctx.fillStyle=flowColors[point.grade];ctx.fill();
  }
}
function drawDetail(data){
  const surface=canvasSurface($("localMap"));if(!surface)return;
  const {ctx,width,height}=surface;
  ctx.clearRect(0,0,width,height);
  if(!data){ctx.fillStyle="#8fa59a";ctx.font="13px system-ui";ctx.textAlign="center";ctx.fillText("Loading…",width/2,height/2);return;}
  renderLayerNote();
  const cw=width/data.child_width,ch=height/data.child_height;
  for(let y=0;y<data.child_height;y++)for(let x=0;x<data.child_width;x++){
    const cell=data.children[y][x];
    ctx.fillStyle=detailColor(cell);
    ctx.fillRect(x*cw,y*ch,cw+.25,ch+.25);
  }
  const contourLabels=drawContours(ctx,data,cw,ch);
  if(layer.value==="terrain"||layer.value==="water")drawStreamFlow(ctx,data,cw,ch);
  if(layer.value==="terrain")drawContourLabels(ctx,contourLabels,width,height);
  drawMapLabels(ctx,data,cw,ch,width,height);
  const worldWidth=world.grid_width*25;
  const first=data.children[0][0];
  const ix=wrap(fineX-first.x,worldWidth),iy=fineY-first.y;
  if(ix<data.child_width&&iy>=0&&iy<data.child_height){
    ctx.strokeStyle="#fff2b6";ctx.lineWidth=2.5;
    ctx.strokeRect(ix*cw+1,iy*ch+1,Math.max(2,cw-2),Math.max(2,ch-2));
  }
}
function selectedCell(data){
  if(!data)return null;
  const first=data.children[0][0];
  const ix=wrap(fineX-first.x,world.grid_width*25),iy=fineY-first.y;
  return ix<data.child_width&&iy>=0&&iy<data.child_height?data.children[iy][ix]:null;
}
function selectedLayerValue(cell){
  if(!cell)return "";
  const prefix=`${cell.x}, ${cell.y} · `;
  if(cell.water_kind==="ocean"||cell.water_kind==="lake")
    return `${prefix}${formatName(cell.water_kind)}`;
  if(layer.value==="terrain")return `${prefix}${metres(cell.terrain_elevation_m)} ground`;
  if(layer.value==="water")return `${prefix}${cell.water_kind==="dry_land"?"Dry land":
    `${formatName(cell.water_kind)} · ${Number(cell.discharge_m3_s||0).toFixed(3)} m³/s`}`;
  if(["biome","productivity","tree_cover"].includes(layer.value)){
    const vegetation=cell.vegetation;
    if(!vegetation)return `${prefix}Vegetation unavailable`;
    if(layer.value==="biome")return `${prefix}${formatName(vegetation.biome)}`;
    if(layer.value==="productivity")return `${prefix}${vegetation.potential_productivity_kg_m2_year.toFixed(2)} kg/m²/year potential plant growth`;
    return `${prefix}${Math.round(vegetation.tree_cover_fraction*100)}% potential tree cover`;
  }
  if(!cell.soil)return `${prefix}Soil unavailable`;
  const soil=cell.soil;
  if(layer.value==="material")return `${prefix}${formatName(soil.parent_material)}`;
  if(layer.value==="soil_class")return `${prefix}${formatName(soil.soil_class)}`;
  if(layer.value==="texture")return `${prefix}${textureKind(soil)} texture`;
  if(layer.value==="soil_depth")return `${prefix}${metres(soil.depth_m)} soil depth`;
  if(layer.value==="nutrients")return `${prefix}${soil.mineral_nutrient_supply.toFixed(2)} nutrient index`;
  if(layer.value==="salinity")return `${prefix}${soil.salinity.toFixed(2)} salinity index`;
  return `${prefix}${Math.round(soil.waterlogging_fraction*100)}% waterlogging`;
}
function renderFacts(){
  const cx=Math.floor(fineX/25),cy=Math.floor(fineY/25),i=cy*world.grid_width+cx;
  const surface=["Ocean","Lake","Land"][world.surface_class_code[i]]||"Unknown";
  $("worldCellTitle").textContent=`Cell ${cx}, ${cy}`;
  $("worldFacts").innerHTML=facts([
    ["Ground sample",metres(world.elevation_m[i])],["Surface class",surface],
    ["Lake ID",world.lake_id?.[i]>=0?world.lake_id[i]:"—"],
    ["Cell size","25 × 25 km"]]);
  const l=selectedCell(local);
  $("mapValue").textContent=selectedLayerValue(l);
  const flow=(value,digits)=>value==null?"—":`${Number(value).toFixed(digits)} m³/s`;
  const tile=cell=>cell.tile_status==="water"?"Entirely water":cell.tile_status==="generated"?`Tile ${cell.parent_x}, ${cell.parent_y}`:"Not generated";
  $("localCellTitle").textContent=l?`Cell ${l.x}, ${l.y}`:"Loading…";
  const soil=l?.soil;
  const vegetation=l?.vegetation;
  const percent=value=>value==null?"—":`${(value*100).toFixed(0)}%`;
  const soilFacts=soil?[
    ["Surface material",formatName(soil.parent_material)],["Soil class",formatName(soil.soil_class)],
    ["Soil depth",metres(soil.depth_m)],["Texture",`${percent(soil.sand_fraction)} sand · ${percent(soil.silt_fraction)} silt · ${percent(soil.clay_fraction)} clay`],
    ["Coarse fragments",percent(soil.coarse_fragment_fraction)],["pH",Number(soil.ph).toFixed(1)],
    ["Mineral nutrients",`${Number(soil.mineral_nutrient_supply).toFixed(2)} index`],
    ["Permeability",`${Number(soil.permeability_mm_h).toFixed(1)} mm/h`],
    ["Water capacity",`${Number(soil.available_water_capacity_mm).toFixed(0)} mm`],
    ["Waterlogging",percent(soil.waterlogging_fraction)],
    ["Soil salinity",`${Number(soil.salinity).toFixed(2)} index`],
  ]:l?.water_kind==="dry_land"||l?.water_kind==="river"||l?.water_kind==="tributary"?
    [["Mineral soil","Unavailable in this parent export; re-export the world"]]:[];
  const vegetationFacts=vegetation?[
    ["Natural vegetation",formatName(vegetation.biome)],
    ["Potential plant growth",`${vegetation.potential_productivity_kg_m2_year.toFixed(2)} kg/m²/year`],
    ["Tree / shrub / grass cover",`${percent(vegetation.tree_cover_fraction)} / ${percent(vegetation.shrub_cover_fraction)} / ${percent(vegetation.grass_cover_fraction)}`],
    ["Bare ground",percent(vegetation.bare_ground_fraction)],
  ]:[];
  $("localFacts").innerHTML=l?facts([
    ["Ground / bed",metres(l.terrain_elevation_m)],["Shown as",kinds[l.water_kind]||l.water_kind],
    ["Water level",metres(l.water_surface_elevation_m)],["Flow",flow(l.discharge_m3_s,3)],
    ["Flows to",l.downstream_1km?`Cell ${l.downstream_1km[0]}, ${l.downstream_1km[1]}`:"—"],
    ["25 km parent",tile(l)],...soilFacts,...vegetationFacts]):"";
  const v=local?.validation;
  const line=v?`${v.generated_tiles} generated, ${v.water_tiles} water, ${v.pending_tiles} without an outlet · ${v.invariant_failures} invariant failures`:"loading";
  const versions=v?.versions;
  const rounded=local?.parent_values==="rounded_display";
  $("validation").innerHTML=`<strong>1 km view:</strong> ${line}<br><strong>Rules:</strong> ${safe(versions?Object.values(versions).filter(Boolean).join(" · "):"loading")}${rounded?`<br><strong>Parent input:</strong> ${safe(local.parent_source)} holds rounded display values, so seasonal budgets cannot close. Re-export the world to refresh regional_parent.json.`:""}`;
}
function render(){
  if(!world)return;
  const cx=Math.floor(fineX/25),cy=Math.floor(fineY/25);
  $("location").textContent=`${(fineX+.5).toFixed(1)} km E · ${(fineY+.5).toFixed(1)} km S`;
  $("localLabel").textContent=`25 km ${cx}, ${cy}`;
  drawWorld();drawDetail(local);renderFacts();
}
function remember(cache,key,value){
  cache.set(key,value);
  if(cache.size>24)cache.delete(cache.keys().next().value);
  return value;
}
async function fetchCached(cache,key,url){
  if(cache.has(key))return cache.get(key);
  const response=await fetch(url,{cache:"no-store"});
  const data=await response.json();
  if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);
  return remember(cache,key,data);
}
async function loadDetails(serial,fiveKey){
  $("status").textContent="Refining selected location…";
  let result,error;
  try{result=await fetchCached(localCache,fiveKey,`../api/tile/local?x=${Math.floor(fineX/5)}&y=${Math.floor(fineY/5)}`);}
  catch(cause){error=cause;}
  if(serial!==requestSerial)return;
  local=result||null;
  $("status").textContent=error?`Refinement unavailable: ${error.message}`:"1 km detail ready";
  render();
}
function keepFocusVisible(){
  const {viewW,viewH,left,top}=worldWindow();
  camera.y=clamp(camera.y,viewH/2,world.grid_height-viewH/2);
  const cx=Math.floor(fineX/25)+.5,cy=Math.floor(fineY/25)+.5;
  const dx=wrap(cx-left,world.grid_width);
  if(camera.zoom>1&&(dx<viewW*.08||dx>viewW*.92))camera.x=cx;
  if(cy<top+viewH*.08||cy>top+viewH*.92)camera.y=clamp(cy,viewH/2,world.grid_height-viewH/2);
}
function setFocus(x,y){
  if(!world)return;
  fineX=wrap(Math.floor(x),world.grid_width*25);
  fineY=clamp(Math.floor(y),0,world.grid_height*25-1);
  const cx=Math.floor(fineX/25),cy=Math.floor(fineY/25);
  const fx=Math.floor(fineX/5),fy=Math.floor(fineY/5);
  const nextLocal=`${fx},${fy}`;
  if(localKey!==nextLocal){localKey=nextLocal;local=localCache.get(nextLocal)||null;}
  keepFocusVisible();
  const url=new URL(location.href);
  url.searchParams.set("x",cx);url.searchParams.set("y",cy);
  url.searchParams.set("rx",fineX);url.searchParams.set("ry",fineY);
  url.searchParams.delete("source");
  history.replaceState(null,"",url);
  $("regionalLink").href=`regional.html?x=${cx}&y=${cy}&layer=${encodeURIComponent(layer.value)}`;
  render();
  clearTimeout(loadTimer);
  const serial=++requestSerial;
  if(local){$("status").textContent="1 km detail ready";return;}
  loadTimer=setTimeout(()=>loadDetails(serial,nextLocal),90);
}
function worldPoint(event){
  const rect=$("worldMap").getBoundingClientRect(),u=clamp((event.clientX-rect.left)/rect.width,0,1),v=clamp((event.clientY-rect.top)/rect.height,0,1);
  const {viewW,viewH,left,top}=worldWindow();
  return {x:wrap(left+u*viewW,world.grid_width),y:clamp(top+v*viewH,0,world.grid_height-.001),u,v};
}
function zoomAt(factor,event){
  if(!world)return;
  const point=event?worldPoint(event):{x:camera.x,y:camera.y,u:.5,v:.5};
  camera.zoom=clamp(camera.zoom*factor,1,24);
  const viewW=world.grid_width/camera.zoom,viewH=world.grid_height/camera.zoom;
  camera.x=wrap(point.x+(.5-point.u)*viewW,world.grid_width);
  camera.y=clamp(point.y+(.5-point.v)*viewH,viewH/2,world.grid_height-viewH/2);
  drawWorld();
}
const worldCanvas=$("worldMap");
let dragging=null;
worldCanvas.addEventListener("pointerdown",event=>{
  if(!world)return;
  dragging={x:event.clientX,y:event.clientY,cameraX:camera.x,cameraY:camera.y,moved:false};
  worldCanvas.setPointerCapture(event.pointerId);worldCanvas.classList.add("dragging");
});
worldCanvas.addEventListener("pointermove",event=>{
  if(!dragging||!world)return;
  const rect=worldCanvas.getBoundingClientRect();
  const dx=event.clientX-dragging.x,dy=event.clientY-dragging.y;
  if(Math.abs(dx)+Math.abs(dy)>4)dragging.moved=true;
  if(!dragging.moved)return;
  const {viewW,viewH}=worldWindow();
  camera.x=wrap(dragging.cameraX-dx/rect.width*viewW,world.grid_width);
  camera.y=clamp(dragging.cameraY-dy/rect.height*viewH,viewH/2,world.grid_height-viewH/2);
  drawWorld();
});
worldCanvas.addEventListener("pointerup",event=>{
  if(!dragging)return;
  const wasMoved=dragging.moved;dragging=null;worldCanvas.classList.remove("dragging");
  if(!wasMoved){const point=worldPoint(event);setFocus(Math.floor(point.x)*25+12,Math.floor(point.y)*25+12);}
});
worldCanvas.addEventListener("pointercancel",()=>{dragging=null;worldCanvas.classList.remove("dragging");});
worldCanvas.addEventListener("wheel",event=>{event.preventDefault();zoomAt(event.deltaY<0?1.25:.8,event);},{passive:false});
$("zoomIn").addEventListener("click",()=>zoomAt(1.25));
$("zoomOut").addEventListener("click",()=>zoomAt(.8));
function selectDetail(event){
  const data=local;if(!data)return;
  const rect=event.currentTarget.getBoundingClientRect();
  const x=clamp(Math.floor((event.clientX-rect.left)/rect.width*data.child_width),0,data.child_width-1);
  const y=clamp(Math.floor((event.clientY-rect.top)/rect.height*data.child_height),0,data.child_height-1);
  const cell=data.children[y][x];
  setFocus(cell.x,cell.y);
}
$("localMap").addEventListener("click",selectDetail);
$("localMap").addEventListener("wheel",event=>{
  if(!world)return;
  event.preventDefault();
  const step=event.deltaY<0?-1:1;
  setFocus(fineX+(event.shiftKey?step:0),fineY+(event.shiftKey?0:step));
},{passive:false});
layer.addEventListener("change",()=>{
  const url=new URL(location.href);
  url.searchParams.set("layer",layer.value);
  history.replaceState(null,"",url);
  render();
});
$("copyLink").addEventListener("click",async()=>{
  try{await navigator.clipboard.writeText(location.href);$("status").textContent="Location link copied";}
  catch(error){$("status").textContent="Copy unavailable; use the address bar";}
});
const observer=new ResizeObserver(()=>render());
for(const id of ["worldMap","localMap"])observer.observe($(id));
window.addEventListener("resize",render);

fetch("../api/refinement/overview",{cache:"no-store"}).then(async response=>{
  const data=await response.json();if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);return data;
}).then(data=>{
  world=data;rasterizeWorld();
  const query=new URLSearchParams(location.search);
  const selectedLayer=query.get("layer");
  if(Object.hasOwn(layerLabels,selectedLayer))layer.value=selectedLayer;
  const rx=Number(query.get("rx")),ry=Number(query.get("ry"));
  const x=Number(query.get("x")),y=Number(query.get("y"));
  let initialX,initialY;
  if(query.has("rx")&&query.has("ry")&&Number.isInteger(rx)&&Number.isInteger(ry)){
    initialX=rx;initialY=ry;
  }else if(query.has("x")&&query.has("y")&&Number.isInteger(x)&&Number.isInteger(y)){
    initialX=x*25+12;initialY=y*25+12;
  }else{
    const middleX=data.grid_width/2,middleY=data.grid_height/2;
    const node=(data.river_nodes||[]).reduce((best,item)=>{
      const distance=(item.x-middleX)**2+(item.y-middleY)**2;
      return distance<best.distance?{node:item,distance}:best;
    },{node:null,distance:Infinity}).node;
    initialX=(node?.x??middleX)*25+12;initialY=(node?.y??middleY)*25+12;
  }
  camera.x=data.grid_width/2;camera.y=data.grid_height/2;
  setFocus(initialX,initialY);
}).catch(error=>{$("status").textContent=`Overview unavailable: ${error.message}. Run the world launcher.`;});
