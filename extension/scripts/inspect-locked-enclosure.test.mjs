import assert from 'node:assert/strict';
import { test } from 'vitest';
import { runInNewContext } from 'node:vm';
import { inspectLockedEnclosure } from './inspect-locked-enclosure.mjs';

const request = {boardId:'assembly-rev2', targetNet:'ENABLE#', guardNet:'SENSE_RETURN'};
const loop = [[-40,-40],[40,-40],[40,40],[-40,40]];
function fixture() {
  const copper = [{id:1,type:'SIGNAL',layerStatus:1},{id:2,type:'SIGNAL',layerStatus:1}];
  const lines = copper.flatMap(({id:layer}) => loop.map((a,i) => ({
    id:layer+'-'+i, layer, net:request.guardNet, width:4, locked:true, a, b:loop[(i+1)%4],
  })));
  const pads = [[0,0],[100,10]].map(([x,y],i) => ({type:'Pad', net:request.targetNet,
    layerId:1, primitiveId:'TP'+i, bbox:{left:x-4,bottom:y-5,right:x+4,top:y+5}}));
  const doc = {uuid:request.boardId, tabId:'pcb-tab', parentProjectUuid:'project', documentType:3};
  const rat = {primitiveId:'rat', net:request.targetNet, startId:'TP0',endId:'TP1',
    start:{x:0,y:0},end:{x:100,y:10}};
  const state = {copper,lines,pads,doc,rat,layerCount:2};
  const eda = {
    dmt_SelectControl:{getCurrentDocumentInfo:async()=>state.doc},
    pcb_Layer:{getAllLayers:async()=>state.copper,getTheNumberOfCopperLayers:async()=>state.layerCount},
    pcb_Primitive:{findPrimitives:async({net})=>({hasMore:!!state.more,items:state.pads.filter(p=>p.net===net)})},
    pcb_Document:{getRatlines:async({net})=>({hasMore:false,items:state.rat.net===net?[state.rat]:[]}),
      getCalculatingRatlineStatus:async()=>state.ratlineState??'active'},
    pcb_PrimitiveLine:{getAll:async(net,_layer,locked)=>state.lines.filter(l=>l.net===net&&l.locked===locked).map(l=>({
      getState_PrimitiveId:()=>l.id,getState_Net:()=>l.net,getState_Layer:()=>l.layer,getState_PrimitiveLock:()=>l.locked,
      getState_LineWidth:()=>l.width,getState_StartX:()=>l.a[0],getState_StartY:()=>l.a[1],
      getState_EndX:()=>l.b[0],getState_EndY:()=>l.b[1],
    }))},
  };
  let reads=0;
  async function invoke(code,args) {
    if (code.includes('external.chatElectra.bridgeInfo')) return {unit:'mil'};
    if (code.includes('external.chatElectra.inspectBoard')) return {
      unit:'mil',boardId:doc.uuid,projectId:doc.parentProjectUuid,copperLayers:state.copper.map(({id})=>({id})),
    };
    if (++reads===2) state.changeBetweenReads?.();
    const result=await runInNewContext('(async()=>{'+code+'})()', {eda,__CLI__:{args}});
    return JSON.parse(JSON.stringify(result));
  }
  return {state, read:()=>inspectLockedEnclosure(invoke,request)};
}

test('bound active read proves the same locked loop and identifies its sole ratline',async()=>{
  const {read}=fixture();
  const proof=await read();
  assert.equal(proof.status,'unreachable',JSON.stringify(proof));
  assert.deepEqual(proof.ratline,{id:'rat',startId:'TP0',endId:'TP1'});
  assert.deepEqual(proof.layers,[1,2]);
  assert.deepEqual(proof.terminals,[{id:'TP0',side:'inside'},{id:'TP1',side:'outside'}]);
  assert.equal(proof.witnesses.flatMap(w=>w.blockerIds).length,8);
  assert.match(proof.geometrySha256,/^[0-9a-f]{64}$/);
});

for (const [label,edit] of [
  ['missing physical layer',s=>{s.layerCount=4;}],
  ['enabled third copper layer without the loop',s=>{s.copper.push({id:15,type:'PLANE',layerStatus:1}); s.layerCount=3;}],
  ['open guard on one layer',s=>s.lines.pop()],
  ['unlock a side',s=>{s.lines[0].locked=false;}],
  ['endpoints do not name the two pads',s=>{s.rat.startId='elsewhere';}],
  ['unknown pad copper extents',s=>{delete s.pads[0].bbox;}],
  ['wide endpoint can straddle wall',s=>{s.pads[0].bbox.right=45;}],
  ['additional geometry not read',s=>{s.more=true;}],
  ['stale ratline calculation',s=>{s.ratlineState='paused';}],
  ['design changed between two readbacks',s=>{s.changeBetweenReads=()=>{s.lines[0].width+=1;};}],
  ['switched to another board',s=>{s.doc={...s.doc,uuid:'elsewhere'};}],
]) test(label+' yields unknown',async()=>{
  const {state,read}=fixture();
  edit(state);
  const result=await read();
  assert.equal(result.status,'unknown',JSON.stringify(result));
  assert.ok(result.reason);
  assert.equal(result.witnesses,undefined);
});
