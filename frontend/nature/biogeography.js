/* Deterministic, coarse geographic ranges over the exported physical regions. */
(function (root) {
  "use strict";
  const spread = {LOCAL:1, REGIONAL:2, WIDE:4};
  function hash(value) {
    let h=2166136261;
    for(let i=0;i<value.length;i++){h^=value.charCodeAt(i);h=Math.imul(h,16777619);}
    return (h>>>0)/4294967296;
  }
  function regionId(columns,index,width) {
    const kind=columns.surface_class_code[index];
    if(kind===2){
      const region=columns.region_feature_index[index];
      return region>=0?`region:${region}`:`landmass:${columns.landmass_feature_index[index]}`;
    }
    if(kind===1)return `lake:${columns.lake_id[index]}`;
    const sea=columns.sea_feature_index?.[index];
    if(sea>=0)return `sea:${sea}`;
    // The globally connected ocean needs smaller dispersal units than one basin.
    return `ocean:${Math.floor((index%width)/40)}:${Math.floor(Math.floor(index/width)/40)}`;
  }
  function build(world,catalog,screen) {
    const columns=world.cell_columns,width=world.grid_width,height=world.grid_height;
    const nodeIds=Array(columns.surface_class_code.length),nodes=new Map();
    for(let index=0;index<nodeIds.length;index++){
      const id=regionId(columns,index,width);nodeIds[index]=id;
      let node=nodes.get(id);
      if(!node){node={id,kind:columns.surface_class_code[index],cells:[],neighbors:new Set(),crossings:new Set()};nodes.set(id,node);}
      node.cells.push(index);
    }
    for(let index=0;index<nodeIds.length;index++){
      const x=index%width,y=Math.floor(index/width),id=nodeIds[index];
      for(const neighbor of [y*width+(x+1)%width,y+1<height?index+width:-1]){
        if(neighbor<0||nodeIds[neighbor]===id)continue;
        const other=nodeIds[neighbor];
        if(nodes.get(id).kind===nodes.get(other).kind){nodes.get(id).neighbors.add(other);nodes.get(other).neighbors.add(id);}
      }
    }
    // A one-cell strait can be crossed by explicitly wide-dispersing land species.
    for(let index=0;index<nodeIds.length;index++){
      if(columns.surface_class_code[index]===2)continue;
      const x=index%width,y=Math.floor(index/width),shores=new Set();
      for(const neighbor of [y*width+(x+1)%width,y*width+(x+width-1)%width,
        y>0?index-width:-1,y+1<height?index+width:-1]){
        if(neighbor>=0&&columns.surface_class_code[neighbor]===2)shores.add(nodeIds[neighbor]);
      }
      for(const a of shores)for(const b of shores)if(a!==b){nodes.get(a).crossings.add(b);nodes.get(b).crossings.add(a);}
    }
    const cellCache=new Map();
    const sampleFields=["surface_class_code","annual_temperature_c","seasonal_temperature_amplitude_c",
      "annual_precipitation_mm","seasonal_precipitation_mm","elevation_m","slope_m_per_km",
      "secondary_channel_area_km2","geomorphic_floodplain_fraction","estuary_id",
      "tree_cover_fraction","grass_cover_fraction","shrub_cover_fraction",
      "potential_productivity_kg_m2_year","vegetation_moisture_availability","mineral_nutrient_supply"];
    function cell(index){
      if(!cellCache.has(index))cellCache.set(index,Object.fromEntries(sampleFields.map(key=>[key,columns[key]?.[index]])));
      return cellCache.get(index);
    }
    const samples=new Map();
    for(const node of nodes.values()){
      const count=Math.min(18,node.cells.length),selected=[];
      for(let j=0;j<count;j++)selected.push(cell(node.cells[Math.floor((j+.5)*node.cells.length/count)]));
      samples.set(node.id,selected);
      node.area=node.cells.length;
      delete node.cells;
    }
    const ranges=new Map();
    for(const species of catalog.species){
      const candidates=[];
      for(const node of nodes.values()){
        if(species.Guild_ID==="AQUATIC"?node.kind===2:node.kind!==2)continue;
        let score=0;
        for(const example of samples.get(node.id))score=Math.max(score,screen(species,example)?.score||0);
        if(score>0)candidates.push({id:node.id,weight:score*score*Math.sqrt(node.area)});
      }
      if(!candidates.length){ranges.set(species.Species_ID,{origin:null,regions:new Set()});continue;}
      // Exponential race makes selection stable when unrelated species are added.
      const origin=candidates.reduce((best,item)=>{
        const u=Math.max(hash(`${world.seed}:${species.Species_ID}:${item.id}`),1e-9);
        const key=-Math.log(u)/item.weight;
        return !best||key<best.key?{id:item.id,key}:best;
      },null).id;
      const budget=spread[species.Dispersal_Class]??1;
      const allowed=new Set(candidates.map(item=>item.id)),distance=new Map([[origin,0]]),queue=[[origin,0]];
      while(queue.length){
        queue.sort((a,b)=>a[1]-b[1]);
        const [id,cost]=queue.shift();if(cost!==distance.get(id)||cost>=budget)continue;
        for(const [neighbors,step] of [[nodes.get(id).neighbors,1],[nodes.get(id).crossings,3]]){
          for(const other of neighbors){
            const next=cost+step;
            if(!allowed.has(other)||next>budget||next>=(distance.get(other)??Infinity))continue;
            distance.set(other,next);queue.push([other,next]);
          }
        }
      }
      const reached=new Set(distance.keys());
      ranges.set(species.Species_ID,{origin,regions:reached});
    }
    return {nodeIds,nodes,ranges,spread};
  }
  root.Biogeography={build,regionId,hash,spread};
  if(typeof module!=="undefined")module.exports=root.Biogeography;
})(typeof window!=="undefined"?window:globalThis);
