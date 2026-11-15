import {layers} from "./content.js";

const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
const mix=(a,b,t)=>a.map((v,i)=>Math.round(v+(b[i]-v)*clamp(t,0,1)));
const biomePalette=[[29,76,91],[226,224,212],[172,185,159],[154,174,143],[166,146,111],[203,170,107],[215,183,106],[164,150,104],[156,169,99],[146,169,96],[94,135,101],[109,148,100],[70,132,94],[100,145,89],[58,121,84],[70,135,120]];

function elevationColor(value,sea){
  if(value<sea)return mix([29,90,103],[14,47,69],clamp((sea-value)/5000,0,1));
  if(value<300)return mix([103,137,91],[148,159,103],value/300);
  if(value<1600)return mix([148,159,103],[172,126,88],(value-300)/1300);
  return mix([172,126,88],[232,220,188],(value-1600)/4000);
}
function colorFor(layer,columns,index,sea){
  const elevation=columns.elevation_m[index],ocean=columns.surface_class_code[index]===0,lake=columns.surface_class_code[index]===1,field=layers.find(item=>item.id===layer)?.field;
  const value=columns[field]?.[index]||0;
  if(layer==="elevation")return lake?[55,112,120]:elevationColor(elevation,sea);
  if(layer==="temperature")return ocean?mix([23,68,87],[62,115,127],(value+10)/40):value<5?mix([81,119,152],[190,204,172],(value+25)/30):mix([190,204,172],[198,107,71],(value-5)/30);
  if(layer==="precipitation")return ocean?[26,72,91]:mix([178,148,94],[58,128,105],Math.log1p(Math.max(0,value))/Math.log(4500));
  if(layer==="biome")return biomePalette[columns.biome_code[index]]||[115,137,104];
  if(layer==="rivers")return ocean?[24,70,87]:mix([105,120,92],[49,148,185],Math.log1p(Math.max(0,value))/Math.log(10000));
  if(layer==="population")return ocean?[24,70,87]:mix([108,110,88],[232,181,81],Math.log1p(Math.max(0,value))/Math.log(50000));
  if(layer==="volcanism")return mix(elevationColor(elevation,sea),[235,111,68],Math.pow(clamp(value,0,1),.7)*.9);
  if(layer==="hydrothermal")return mix(elevationColor(elevation,sea),[72,211,204],Math.pow(clamp(value,0,1),.7)*.9);
  if(["lithothermes_eligible","lithothermes_range","lithothermes","glyptoryctes","tower_aggregate","lithothermes_plates","cocoon_fibre"].includes(layer))return mix(elevationColor(elevation,sea),[189,220,110],Math.pow(clamp(value,0,1),.7)*.9);
  const base=elevationColor(elevation,sea),tone=layer==="raptor"?[211,135,92]:layer==="stranding"||layer==="salvage"?[230,183,104]:layer==="pulp"||layer==="keratin"?[183,204,103]:[215,200,125];
  return mix(base,tone,Math.pow(clamp(value,0,1),.7)*.9);
}

export class FieldbookMap {
  constructor(canvas,onSelect){
    this.canvas=canvas;this.ctx=canvas.getContext("2d");this.onSelect=onSelect;
    this.world=null;this.layer="elevation";this.zoom=1;this.panX=0;this.panY=0;
    this.overlays={names:true,rivers:true,settlements:true,ecology:false,geology:false,coast:true,grid:false};this.selection=null;
    this.rasters=new Map();this.markerHits=[];this.pointer=null;this.coastEdges=[];this.namedFeatures=[];this.ecologyMarkers=[];this.ecologyLookups=new Map();
    new ResizeObserver(()=>this.resize()).observe(canvas);
    canvas.addEventListener("pointerdown",event=>this.pointerDown(event));
    canvas.addEventListener("pointermove",event=>this.pointerMove(event));
    canvas.addEventListener("pointerup",event=>this.pointerUp(event));
    canvas.addEventListener("pointercancel",()=>{this.pointer=null;});
    canvas.addEventListener("wheel",event=>this.wheel(event),{passive:false});
  }
  setWorld(world){
    this.world=world;this.rasters.clear();this.coastEdges=[];this.ecologyLookups.clear();
    const w=world.grid_width,h=world.grid_height,c=world.cell_columns,ocean=i=>c.surface_class_code[i]!==2;
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const index=y*w+x;if(ocean(index))continue;
      const right=ocean(y*w+(x+1)%w),below=y+1<h&&ocean((y+1)*w+x);
      if(right||below)this.coastEdges.push([x,y,right,below]);
    }
    const names=world.overworld_names.names;
    const named=world.geographic_features.features.filter(feature=>names[feature.id]);
    this.namedFeatures=[
      ...named.filter(feature=>(feature.area_km2||0)>2000).sort((a,b)=>(b.area_km2||0)-(a.area_km2||0)).slice(0,25),
      ...named.filter(feature=>feature.kind==="river"&&(feature.length_km||0)>300).sort((a,b)=>(b.length_km||0)-(a.length_km||0)).slice(0,12),
    ];
    this.ecologyMarkers=world.ecological_features.features.filter(feature=>feature.kind==="stranding_site"||feature.strength>=.35).sort((a,b)=>b.strength-a.strength).slice(0,70);
    for(const kind of ["giganticus_region","aeroraptor_territory","stranding_site"]){
      const lookup=new Int32Array(w*h).fill(-1);
      world.ecological_features.features.forEach((feature,featureIndex)=>{if(feature.kind===kind)for(const cell of feature.cell_indices)lookup[cell]=featureIndex;});
      this.ecologyLookups.set(kind,lookup);
    }
    this.resize();
  }
  setLayer(layer){this.layer=layer;this.draw();}
  setSelection(selection){this.selection=selection;this.draw();}
  focus(selection){
    if(!this.world||!selection)return;
    const feature=selection.type==="cell"?null:(selection.type==="ecology"?this.world.ecological_features.features:selection.type==="geology"?[...(this.world.volcanism?.volcanic_systems||[]),...(this.world.volcanism?.hydrothermal_complexes||[])]:selection.type==="settlement"?this.world.settlements:this.world.geographic_features.features).find(item=>item.id===selection.id);
    const index=selection.type==="cell"?selection.index:feature?selection.type==="settlement"?Math.floor(feature.y_km/this.world.cell_height_km)*this.world.grid_width+Math.floor(feature.x_km/this.world.cell_width_km):feature.y_index*this.world.grid_width+feature.x_index:null;
    if(index===null)return;
    const x=index%this.world.grid_width+.5,y=Math.floor(index/this.world.grid_width)+.5,t=this.transform();
    this.panX+=this.canvas.width*.5-(t.left+x/this.world.grid_width*t.width);
    this.panY+=this.canvas.height*(window.innerWidth<=760?.27:.5)-(t.top+y/this.world.grid_height*t.height);
    this.draw();
  }
  reset(){this.zoom=1;this.panX=0;this.panY=0;this.draw();}
  resize(){const rect=this.canvas.getBoundingClientRect(),dpr=devicePixelRatio||1;this.canvas.width=Math.max(1,Math.round(rect.width*dpr));this.canvas.height=Math.max(1,Math.round(rect.height*dpr));this.draw();}
  transform(){
    const canvas=this.canvas,world=this.world,aspect=world.width_km/world.height_km;
    if(window.innerWidth<=760){
      const baseW=Math.max(canvas.width,canvas.height*aspect),baseH=baseW/aspect;
      const width=baseW*this.zoom,height=baseH*this.zoom;
      return {width,height,left:(canvas.width-width)/2+this.panX,top:(canvas.height-height)/2+this.panY};
    }
    const baseW=Math.min(canvas.width,canvas.height*aspect),baseH=baseW/aspect;
    const width=baseW*this.zoom,height=baseH*this.zoom;
    return {width,height,left:(canvas.width-width)/2+this.panX,top:(canvas.height-height)/2+this.panY};
  }
  raster(){
    if(this.rasters.has(this.layer))return this.rasters.get(this.layer);
    const world=this.world,w=world.grid_width,h=world.grid_height,off=document.createElement("canvas");off.width=w;off.height=h;
    const ctx=off.getContext("2d"),pixels=ctx.createImageData(w,h),cols=world.cell_columns;
    for(let index=0;index<w*h;index++){
      const color=colorFor(this.layer,cols,index,world.sea_level_m),p=index*4;
      pixels.data[p]=color[0];pixels.data[p+1]=color[1];pixels.data[p+2]=color[2];pixels.data[p+3]=255;
    }
    ctx.putImageData(pixels,0,0);this.rasters.set(this.layer,off);return off;
  }
  point(x,y,transform,copy=0){return [transform.left+(x/this.world.grid_width+copy)*transform.width,transform.top+y/this.world.grid_height*transform.height];}
  draw(){
    const ctx=this.ctx,canvas=this.canvas;ctx.fillStyle="#102b2b";ctx.fillRect(0,0,canvas.width,canvas.height);
    if(!this.world)return;
    const world=this.world,t=this.transform(),raster=this.raster();ctx.imageSmoothingEnabled=t.width/world.grid_width<4;
    const first=Math.floor(-t.left/t.width)-1,last=Math.ceil((canvas.width-t.left)/t.width)+1;
    for(let copy=first;copy<=last;copy++)ctx.drawImage(raster,t.left+copy*t.width,t.top,t.width,t.height);
    if(this.overlays.coast)this.drawCoast(t,first,last);
    if(this.overlays.grid&&t.width/world.grid_width>=7)this.drawGrid(t,first,last);
    this.markerHits=[];
    if(this.overlays.rivers)this.drawRivers(t,first,last);
    if(this.overlays.settlements)this.drawSettlements(t,first,last);
    if(this.overlays.ecology)this.drawEcology(t,first,last);
    if(this.overlays.geology||this.layer==="volcanism"||this.layer==="hydrothermal")this.drawGeology(t,first,last);
    if(["lithothermes_eligible","lithothermes_range","lithothermes","glyptoryctes","tower_aggregate","lithothermes_plates","cocoon_fibre"].includes(this.layer))this.drawGeothermalCandidates(t,first,last);
    if(this.overlays.names)this.drawNames(t,first,last);
    this.drawSelection(t,first,last);
  }
  drawCoast(t,first,last){
    const {grid_width:w,grid_height:h}=this.world;
    const sx=t.width/w,sy=t.height/h;if(sx<1.5)return;
    this.ctx.strokeStyle="#e0dfbaad";this.ctx.lineWidth=Math.max(1,devicePixelRatio||1);
    this.ctx.beginPath();
    for(const [x,y,right,below] of this.coastEdges){
      for(let copy=first;copy<=last;copy++){
        const px=t.left+(x/w+copy)*t.width,py=t.top+y*sy;
        if(right){this.ctx.moveTo(px+sx,py);this.ctx.lineTo(px+sx,py+sy);}
        if(below){this.ctx.moveTo(px,py+sy);this.ctx.lineTo(px+sx,py+sy);}
      }
    }
    this.ctx.stroke();
  }
  drawGrid(t,first,last){
    const w=this.world.grid_width,h=this.world.grid_height,ctx=this.ctx;ctx.strokeStyle="#f5efda30";ctx.lineWidth=1;ctx.beginPath();
    for(let copy=first;copy<=last;copy++){
      for(let x=0;x<=w;x++){const px=t.left+(x/w+copy)*t.width;ctx.moveTo(px,t.top);ctx.lineTo(px,t.top+t.height);}
      for(let y=0;y<=h;y++){const py=t.top+y/h*t.height;ctx.moveTo(t.left+copy*t.width,py);ctx.lineTo(t.left+(copy+1)*t.width,py);}
    }ctx.stroke();
  }
  drawRivers(t,first,last){
    const ctx=this.ctx,w=this.world.grid_width,h=this.world.grid_height,dpr=devicePixelRatio||1;
    ctx.save();ctx.lineCap="round";ctx.lineJoin="round";
    for(const segment of this.world.river_segments||[]){
      const points=segment.cells;if(points.length<2)continue;
      const width=(1+Math.min(2.4,Math.log10(1+segment.max_discharge_m3_s)*.55))*dpr;
      for(let copy=first;copy<=last;copy++){
        ctx.beginPath();let [lastX,lastY]=points[0];
        let px=t.left+(lastX+.5)/w*t.width+copy*t.width,py=t.top+(lastY+.5)/h*t.height;
        ctx.moveTo(px,py);
        for(let i=1;i<points.length;i++){
          const [x,y]=points[i];let delta=x-lastX;if(delta>w/2)delta-=w;else if(delta<-w/2)delta+=w;
          px+=delta/w*t.width;py=t.top+(y+.5)/h*t.height;ctx.lineTo(px,py);lastX=x;lastY=y;
        }
        ctx.strokeStyle="#143a4cdd";ctx.lineWidth=width+2*dpr;ctx.stroke();
        ctx.strokeStyle="#73d5e5";ctx.lineWidth=width;ctx.stroke();
      }
    }
    ctx.restore();
  }
  drawSettlements(t,first,last){
    const ctx=this.ctx,dpr=devicePixelRatio||1,world=this.world,showSmall=this.zoom>=1.7;
    for(const site of world.settlements||[]){
      const regional=site.tier==="regional urban centre";
      if(!regional&&!showSmall&&site.population_reference_people<8000)continue;
      const radius=(regional?4.2:2.5)*dpr;
      for(let copy=first;copy<=last;copy++){
        const x=t.left+(site.x_km/world.width_km+copy)*t.width,y=t.top+site.y_km/world.height_km*t.height;
        if(x<-12*dpr||x>this.canvas.width+12*dpr||y<-12*dpr||y>this.canvas.height+12*dpr)continue;
        ctx.beginPath();ctx.arc(x,y,radius+1.5*dpr,0,Math.PI*2);ctx.fillStyle="#183a37";ctx.fill();
        ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=regional?"#ffd998":"#e9ac74";ctx.fill();
        this.markerHits.push({x,y,selection:{type:"settlement",id:site.id}});
      }
    }
  }
  drawEcology(t,first,last){
    const ctx=this.ctx,dpr=devicePixelRatio||1;
    for(const feature of this.ecologyMarkers)for(let copy=first;copy<=last;copy++){
      const [x,y]=this.point(feature.x_index+.5,feature.y_index+.5,t,copy);
      if(x<0||x>this.canvas.width||y<0||y>this.canvas.height)continue;
      ctx.beginPath();ctx.arc(x,y,feature.kind==="stranding_site"?4*dpr:3*dpr,0,Math.PI*2);
      ctx.fillStyle=feature.kind==="aeroraptor_territory"?"#b75f40":"#f6df9d";ctx.fill();ctx.strokeStyle="#123c36";ctx.lineWidth=1.5*dpr;ctx.stroke();
      this.markerHits.push({x,y,selection:{type:"ecology",id:feature.id}});
    }
  }
  drawGeology(t,first,last){
    const ctx=this.ctx,dpr=devicePixelRatio||1,source=this.world.volcanism||{};
    const sites=this.layer==="volcanism"?source.volcanic_systems||[]:this.layer==="hydrothermal"?source.hydrothermal_complexes||[]:[...(source.volcanic_systems||[]),...(source.hydrothermal_complexes||[])];
    for(const site of sites)for(let copy=first;copy<=last;copy++){
      const [x,y]=this.point(site.x_index+.5,site.y_index+.5,t,copy);
      if(x<0||x>this.canvas.width||y<0||y>this.canvas.height)continue;
      const volcanic=site.kind==="volcanic_system";
      ctx.beginPath();ctx.arc(x,y,(volcanic?3.5:3)*dpr,0,Math.PI*2);
      ctx.fillStyle=volcanic?"#ffa273":"#8ce7dc";ctx.fill();ctx.strokeStyle="#123c36";ctx.lineWidth=1.5*dpr;ctx.stroke();
      this.markerHits.push({x,y,selection:{type:"geology",id:site.id}});
    }
  }
  drawGeothermalCandidates(t,first,last){
    const ctx=this.ctx,dpr=devicePixelRatio||1,features=this.world.ecological_features.features;
    for(const site of this.world.ecological_features.geothermal_candidates||[]){
      if(site.status==="ineligible")continue;
      const colony=site.status==="selected"?features.find(feature=>feature.kind==="lithothermes_colony"&&feature.source_id===site.complex_id):null;
      for(let copy=first;copy<=last;copy++){
        const [x,y]=this.point(site.x_index+.5,site.y_index+.5,t,copy);
        if(x<0||x>this.canvas.width||y<0||y>this.canvas.height)continue;
        ctx.beginPath();ctx.arc(x,y,3.5*dpr,0,Math.PI*2);
        ctx.fillStyle=site.status==="selected"?"#e8ee82":site.status==="unselected"?"#8dcfa3":"#84908a";
        ctx.fill();ctx.strokeStyle="#123c36";ctx.lineWidth=1.5*dpr;ctx.stroke();
        this.markerHits.push({x,y,selection:colony?{type:"ecology",id:colony.id}:{type:"geology",id:site.complex_id}});
      }
    }
  }
  drawNames(t,first,last){
    const world=this.world,ctx=this.ctx,dpr=devicePixelRatio||1,names=world.overworld_names.names;
    ctx.font=`${Math.round(11*dpr)}px Georgia,serif`;ctx.textAlign="center";ctx.textBaseline="middle";
    const occupied=[];
    for(const feature of this.namedFeatures)for(let copy=first;copy<=last;copy++){
      const [x,y]=this.point(feature.x_index+.5,feature.y_index+.5,t,copy),label=names[feature.id].familiar||names[feature.id].endonym;
      if(x<0||x>this.canvas.width||y<0||y>this.canvas.height)continue;
      const width=ctx.measureText(label).width+12*dpr;
      if(occupied.some(([ox,oy,ow])=>Math.abs(x-ox)<(width+ow)/2+9*dpr&&Math.abs(y-oy)<19*dpr))continue;
      occupied.push([x,y,width]);
      ctx.lineWidth=3*dpr;ctx.strokeStyle="#17372bd9";ctx.strokeText(label,x,y);ctx.fillStyle="#fff5d9";ctx.fillText(label,x,y);
      this.markerHits.push({x,y,selection:{type:"geography",id:feature.id}});
    }
  }
  drawSelection(t,first,last){
    if(!this.selection)return;const world=this.world,ctx=this.ctx,dpr=devicePixelRatio||1;
    let x,y,feature=null;
    if(this.selection.type==="cell"){x=this.selection.index%world.grid_width;y=Math.floor(this.selection.index/world.grid_width);}
    else if(this.selection.type==="settlement"){
      const site=world.settlements?.find(item=>item.id===this.selection.id);if(!site)return;x=site.x_km/world.cell_width_km-.5;y=site.y_km/world.cell_height_km-.5;
    }else{feature=(this.selection.type==="ecology"?world.ecological_features.features:this.selection.type==="geology"?[...(world.volcanism?.volcanic_systems||[]),...(world.volcanism?.hydrothermal_complexes||[])]:world.geographic_features.features).find(item=>item.id===this.selection.id);if(!feature)return;x=feature.x_index;y=feature.y_index;}
    if(feature?.cell_indices?.length>1){
      const cells=new Set(feature.cell_indices),w=world.grid_width,h=world.grid_height,sx=t.width/w,sy=t.height/h;
      ctx.fillStyle="#fff1ab22";ctx.strokeStyle="#fff1abde";ctx.lineWidth=Math.max(1,dpr);
      ctx.beginPath();
      for(const index of cells){
        const cx=index%w,cy=Math.floor(index/w);
        for(let copy=first;copy<=last;copy++){
          const px=t.left+(cx/w+copy)*t.width,py=t.top+cy*sy;
          if(px+sx<0||px>this.canvas.width||py+sy<0||py>this.canvas.height)continue;
          ctx.fillRect(px,py,sx,sy);
          if(!cells.has(cy*w+(cx+w-1)%w)){ctx.moveTo(px,py);ctx.lineTo(px,py+sy);}
          if(!cells.has(cy*w+(cx+1)%w)){ctx.moveTo(px+sx,py);ctx.lineTo(px+sx,py+sy);}
          if(cy===0||!cells.has(index-w)){ctx.moveTo(px,py);ctx.lineTo(px+sx,py);}
          if(cy===h-1||!cells.has(index+w)){ctx.moveTo(px,py+sy);ctx.lineTo(px+sx,py+sy);}
        }
      }
      ctx.stroke();
    }
    for(let copy=first;copy<=last;copy++){
      const [px,py]=this.point(x+.5,y+.5,t,copy);if(px<0||px>this.canvas.width||py<0||py>this.canvas.height)continue;
      ctx.beginPath();ctx.arc(px,py,9*dpr,0,Math.PI*2);ctx.fillStyle="#173b35";ctx.fill();ctx.lineWidth=2*dpr;ctx.strokeStyle="#fff3be";ctx.stroke();
      ctx.beginPath();ctx.arc(px,py,2*dpr,0,Math.PI*2);ctx.fillStyle="#fff3be";ctx.fill();
    }
  }
  eventPoint(event){const rect=this.canvas.getBoundingClientRect(),dpr=devicePixelRatio||1;return [(event.clientX-rect.left)*dpr,(event.clientY-rect.top)*dpr];}
  pointerDown(event){this.canvas.setPointerCapture(event.pointerId);const [x,y]=this.eventPoint(event);this.pointer={x,y,lastX:x,lastY:y,moved:false};}
  pointerMove(event){if(!this.pointer)return;const [x,y]=this.eventPoint(event),dx=x-this.pointer.lastX,dy=y-this.pointer.lastY;if(Math.hypot(x-this.pointer.x,y-this.pointer.y)>5)this.pointer.moved=true;if(this.pointer.moved){this.panX+=dx;this.panY+=dy;this.draw();}this.pointer.lastX=x;this.pointer.lastY=y;}
  pointerUp(event){if(!this.pointer)return;const moved=this.pointer.moved;this.pointer=null;if(moved||!this.world)return;
    const [x,y]=this.eventPoint(event),dpr=devicePixelRatio||1;
    const nearby=this.markerHits.filter(hit=>Math.hypot(hit.x-x,hit.y-y)<12*dpr).sort((a,b)=>Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y))[0];
    if(nearby){this.onSelect(nearby.selection);return;}
    const t=this.transform(),fx=((x-t.left)/t.width%1+1)%1,fy=(y-t.top)/t.height;
    if(fy<0||fy>=1)return;const cx=clamp(Math.floor(fx*this.world.grid_width),0,this.world.grid_width-1),cy=clamp(Math.floor(fy*this.world.grid_height),0,this.world.grid_height-1);
    const index=cy*this.world.grid_width+cx,features=this.world.ecological_features.features;
    const type=this.layer==="raptor"?"aeroraptor_territory":this.layer==="stranding"||this.layer==="salvage"?"stranding_site":"giganticus_region";
    if(["giant","raptor","stranding","pulp","keratin","salvage"].includes(this.layer)){
      const featureIndex=this.ecologyLookups.get(type)?.[index]??-1,feature=features[featureIndex];if(feature){this.onSelect({type:"ecology",id:feature.id});return;}
    }
    this.onSelect({type:"cell",index});
  }
  wheel(event){if(!this.world)return;event.preventDefault();const [x,y]=this.eventPoint(event),before=this.transform(),fx=(x-before.left)/before.width,fy=(y-before.top)/before.height;
    const next=clamp(this.zoom*(event.deltaY<0?1.15:1/1.15),1,12);if(next===this.zoom)return;this.zoom=next;
    const after=this.transform();this.panX+=(x-(after.left+fx*after.width));this.panY+=(y-(after.top+fy*after.height));this.draw();
  }
}
