/* Flow-weighted cartographic stream symbols over the 1 km receiver graph. */
(function(root){
  "use strict";
  const widths=[1.2,1.8,2.6,3.8]; // display pixels, never channel width
  const colors=["#62b9cb","#68c9df","#7adbe8","#a4eef1"];
  function flowClass(flow){return flow>=500?3:flow>=50?2:flow>=5?1:0;}
  function draw(ctx,data,side,displayWidth){
    const n=data.width,count=n*n,incoming=new Uint8Array(count),unit=side/n;
    function next(index){
      const target=data.downstream[index];
      if(target<0||target>=count)return -1;
      const x=index%n,y=Math.floor(index/n),tx=target%n,ty=Math.floor(target/n);
      return Math.max(Math.abs(tx-x),Math.abs(ty-y))===1?target:-1;
    }
    for(let index=0;index<count;index++){
      if(!data.streams[index]||data.water[index]!==0)continue;
      const target=next(index);
      if(target>=0&&data.streams[target]&&data.water[target]===0)incoming[target]++;
    }
    ctx.lineCap="round";ctx.lineJoin="round";
    let paths=0;
    for(let start=0;start<count;start++){
      if(!data.streams[start]||data.water[start]!==0||incoming[start]===1)continue;
      const points=[start];let current=start,flow=0;
      for(let steps=0;steps<count;steps++){
        flow=Math.max(flow,data.discharge[current]||0);
        const target=next(current);
        if(target<0)break;
        // The last link reaches the shoreline, not the centre of the water cell.
        if(data.water[target]===1||data.water[target]===2){
          points.push({shoreFrom:current,shoreTo:target});
          break;
        }
        points.push(target);
        if(!data.streams[target]||data.water[target]!==0||incoming[target]!==1)break;
        current=target;
      }
      if(points.length<2)continue;
      const position=index=>{
        if(typeof index==="object"){
          const from=position(index.shoreFrom),to=position(index.shoreTo);
          return {x:(from.x+to.x)/2,y:(from.y+to.y)/2};
        }
        return {x:(index%n+.5)*unit,y:(Math.floor(index/n)+.5)*unit};
      };
      const first=position(points[0]);ctx.beginPath();ctx.moveTo(first.x,first.y);
      for(let i=1;i<points.length-1;i++){
        const control=position(points[i]),after=position(points[i+1]);
        ctx.quadraticCurveTo(control.x,control.y,(control.x+after.x)/2,(control.y+after.y)/2);
      }
      const last=position(points.at(-1));ctx.lineTo(last.x,last.y);
      const grade=flowClass(flow),ratio=side/displayWidth,core=widths[grade]*ratio;
      ctx.strokeStyle="rgba(16,47,54,.72)";ctx.lineWidth=core+1.0*ratio;ctx.stroke();
      ctx.strokeStyle=colors[grade];ctx.lineWidth=core;ctx.stroke();paths++;
    }
    if(data.inlet_water){
      for(let index=0;index<count;index++){
        const source=data.inlet_water[index];
        if(source<0||source>=count||!data.streams[index]||data.water[index]!==0)continue;
        const x=index%n,y=Math.floor(index/n),sx=source%n,sy=Math.floor(source/n);
        if(Math.abs(sx-x)+Math.abs(sy-y)!==1||data.water[source]===0)continue;
        ctx.beginPath();
        ctx.moveTo((x+sx+1)*unit/2,(y+sy+1)*unit/2);
        ctx.lineTo((x+.5)*unit,(y+.5)*unit);
        const grade=flowClass(data.discharge[index]||0),ratio=side/displayWidth;
        ctx.strokeStyle="rgba(16,47,54,.72)";
        ctx.lineWidth=(widths[grade]+1.0)*ratio;ctx.stroke();
        ctx.strokeStyle=colors[grade];ctx.lineWidth=widths[grade]*ratio;ctx.stroke();
      }
    }
    return paths;
  }
  root.StreamLines={draw,widths,colors,flowClass};
  if(typeof module!=="undefined")module.exports=root.StreamLines;
})(typeof window!=="undefined"?window:globalThis);
