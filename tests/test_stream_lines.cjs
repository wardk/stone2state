const assert=require("node:assert/strict");
const StreamLines=require("../frontend/stream_lines.js");

const width=4,size=width*width;
const streams=Array(size).fill(0),water=Array(size).fill(0);
const downstream=Array(size).fill(-1),discharge=Array(size).fill(0);
for(const index of [4,5,10,11])streams[index]=1;
downstream[4]=5;downstream[5]=10;downstream[10]=11;
discharge[4]=1;discharge[5]=3;discharge[10]=8;discharge[11]=9;
const strokes=[],ctx={beginPath(){},moveTo(){},quadraticCurveTo(){},lineTo(){},stroke(){strokes.push({width:this.lineWidth,color:this.strokeStyle});}};
const paths=StreamLines.draw(ctx,{width,streams,water,downstream,discharge},400,400);
assert.equal(paths,1,"one connected stream should be one path");
assert.equal(strokes.length,2,"one connected path gets one casing and one colour stroke");
assert.equal(strokes[1].width,StreamLines.widths[1]);
assert(Math.abs(strokes[0].width-strokes[1].width-1)<1e-9);
discharge[10]=800;discharge[11]=900;
strokes.length=0;
StreamLines.draw(ctx,{width,streams,water,downstream,discharge},400,400);
assert.equal(strokes[1].width,StreamLines.widths[3],"higher flow has a wider line");
assert.equal(strokes.length,2,"wide rivers still use one continuous path");
console.log("Stream line rendering passes");

// A river entering an ocean cell should finish at their shared boundary.
const mouthStreams=Array(size).fill(0),mouthWater=Array(size).fill(0);
const mouthDownstream=Array(size).fill(-1),mouthDischarge=Array(size).fill(0);
mouthStreams[5]=1;mouthWater[6]=1;mouthDownstream[5]=6;mouthDischarge[5]=3;
const endpoints=[];
const mouthCtx={beginPath(){},moveTo(){},quadraticCurveTo(){},lineTo(x,y){endpoints.push([x,y]);},stroke(){}};
assert.equal(StreamLines.draw(mouthCtx,{width,streams:mouthStreams,water:mouthWater,
  downstream:mouthDownstream,discharge:mouthDischarge},400,400),1);
assert.deepEqual(endpoints,[[200,150]],"river mouth ends at the land-water boundary");

// A diagonal outlet reaches the shared corner without crossing the lake cell.
mouthWater[6]=0;mouthWater[10]=2;mouthDownstream[5]=10;endpoints.length=0;
assert.equal(StreamLines.draw(mouthCtx,{width,streams:mouthStreams,water:mouthWater,
  downstream:mouthDownstream,discharge:mouthDischarge},400,400),1);
assert.deepEqual(endpoints,[[200,200]],"diagonal river mouth ends at the shared corner");

const inlet=Array(size).fill(-1),inletMoves=[],inletEnds=[];
inlet[5]=4;mouthWater[10]=0;mouthWater[4]=2;mouthDownstream[5]=-1;
const inletCtx={beginPath(){},moveTo(x,y){inletMoves.push([x,y]);},
  quadraticCurveTo(){},lineTo(x,y){inletEnds.push([x,y]);},stroke(){}};
StreamLines.draw(inletCtx,{width,streams:mouthStreams,water:mouthWater,
  downstream:mouthDownstream,discharge:mouthDischarge,inlet_water:inlet},400,400);
assert.deepEqual(inletMoves,[[100,150]],"lake outlet starts at the water-land edge");
assert.deepEqual(inletEnds,[[150,150]],"lake outlet enters the first river cell");
