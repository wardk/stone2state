"use strict";

// On-demand browser counterpart to backend/sailing.py. No all-pairs route data is stored.
(function(root) {
  const steps=[[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[1,-1],[-1,1],[1,1]];
  class Heap {
    constructor(){this.items=[];}
    push(item){const a=this.items;let i=a.length;a.push(item);while(i){const p=(i-1)>>1;if(a[p][0]<=item[0])break;a[i]=a[p];i=p;}a[i]=item;}
    pop(){const a=this.items,first=a[0],last=a.pop();if(a.length){let i=0;while(i*2+1<a.length){let c=i*2+1;if(c+1<a.length&&a[c+1][0]<a[c][0])c++;if(a[c][0]>=last[0])break;a[i]=a[c];i=c;}a[i]=last;}return first;}
    get length(){return this.items.length;}
  }
  function create(world){
    const width=world.grid_width,height=world.grid_height,n=width*height,cells=world.cell_columns;
    const surface=cells.surface_class_code,windX=cells.wind_x,windY=cells.wind_y;
    const cellWidth=world.cell_width_km,cellHeight=world.cell_height_km;
    const influence=world.config?.sailing?.wind_influence??0.3;
    const neighbor=(index,dx,dy)=>{const y=Math.floor(index/width)+dy;if(y<0||y>=height)return -1;return y*width+((index%width+dx+width)%width);};
    const isOcean=index=>index>=0&&surface[index]===0;
    function access(coast){
      if(coast===null||coast<0||coast>=n||surface[coast]!==2)return [];
      return steps.slice(0,4).map(([dx,dy])=>[neighbor(coast,dx,dy),Math.hypot(dx*cellWidth,dy*cellHeight)]).filter(([index])=>isOcean(index));
    }
    function route(origin,destination,windAware=true){
      const starts=access(origin),ends=access(destination);
      if(!starts.length||!ends.length)return {status:"invalid_endpoint",origin,destination,windAware};
      const costs=new Float64Array(n).fill(Infinity),lengths=new Float64Array(n).fill(Infinity);
      const parents=new Int32Array(n).fill(-1),sources=new Int32Array(n).fill(-1),settled=new Uint8Array(n),queue=new Heap();
      for(const [index,km] of starts){costs[index]=km;lengths[index]=0;sources[index]=index;queue.push([km,index]);}
      const goalAccess=new Map(ends),remaining=new Set(ends.map(([index])=>index));
      while(queue.length&&remaining.size){
        const [cost,index]=queue.pop();if(settled[index]||cost>costs[index]+1e-9)continue;
        settled[index]=1;remaining.delete(index);
        for(const [dx,dy] of steps){
          const next=neighbor(index,dx,dy);
          if(!isOcean(next)||settled[next])continue;
          if(dx&&dy&&(!isOcean(neighbor(index,dx,0))||!isOcean(neighbor(index,0,dy))))continue;
          const km=Math.hypot(dx*cellWidth,dy*cellHeight);
          let alignment=0;
          if(windAware){
            const wx=(windX[index]+windX[next])/2,wy=(windY[index]+windY[next])/2,magnitude=Math.hypot(wx,wy);
            if(magnitude>1e-9)alignment=Math.max(-1,Math.min(1,(dx*cellWidth*wx+dy*cellHeight*wy)/(km*magnitude)));
          }
          const nextCost=cost+km*(1-influence*alignment),nextLength=lengths[index]+km;
          if(nextCost<costs[next]-1e-9||(Math.abs(nextCost-costs[next])<=1e-9&&nextLength<lengths[next])){
            costs[next]=nextCost;lengths[next]=nextLength;parents[next]=index;sources[next]=sources[index];queue.push([nextCost,next]);
          }
        }
      }
      let goal=-1,best=Infinity;
      for(const [index,km] of ends){const score=costs[index]+km;if(settled[index]&&score<best){goal=index;best=score;}}
      if(goal<0)return {status:"disconnected",origin,destination,windAware};
      const path=[];for(let index=goal;index>=0;index=parents[index])path.push(index);path.reverse();
      const departureAccessKm=new Map(starts).get(sources[goal]),arrivalAccessKm=goalAccess.get(goal);
      return {status:"found",origin,destination,windAware,path,departureOcean:sources[goal],arrivalOcean:goal,
        departureAccessKm,arrivalAccessKm,openWaterKm:lengths[goal],openWaterDifficulty:costs[goal]-departureAccessKm,
        totalKm:lengths[goal]+departureAccessKm+arrivalAccessKm,totalDifficulty:best,
        departureHarbour:cells.resource_potential_sheltered_harbour[origin],arrivalHarbour:cells.resource_potential_sheltered_harbour[destination]};
    }
    return {access,route};
  }
  root.SailingRouter={create};
  if(typeof module!=="undefined")module.exports={create};
})(typeof window!=="undefined"?window:globalThis);
