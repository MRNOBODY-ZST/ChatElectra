import { readInterface } from './eco-4l-board.mjs';
import assert from 'node:assert/strict';
import { focus } from './routing-benchmark.mjs';
import { captureSnapshot, compareSnapshots } from '../../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';

export function verifyMove(before, after, move, contract) {
  const moved = new Set(contract.allowedComponents);
  const fixedPads = s=>s.pads.filter(p=>!contract.targetNets.includes(p.net));
  for (const key of ['activeCopper','stack','pairs','fills','lines']) assert.deepEqual(after[key],before[key],key);
  assert.deepEqual(fixedPads(after),fixedPads(before));
  assert.equal(after.components.length,before.components.length);
  for (const part of before.components) {
    const result = after.components.find(c=>c.id===part.id);
    if (!moved.has(part.ref)) {assert.deepEqual(result,part);continue;}
    const near=(actual,expected)=>assert.ok(Math.abs(actual-expected)<0.001);
    assert.deepEqual([result.ref,result.angle,result.locked],[part.ref,part.angle,part.locked]);
    near(result.x,part.x+move.dx);near(result.y,part.y+move.dy);
    assert.equal(result.pins.length,part.pins.length);
    for(const [i,p] of part.pins.entries()) {
      const q=result.pins[i];assert.deepEqual([p.number,p.net],[q.number,q.net]);
      near(q.x,p.x+move.dx);near(q.y,p.y+move.dy);
    }
  }
}

export function copperGraph(net, state) {
  const terminals=state.components.flatMap(c=>c.pins.filter(p=>p.net===net).map(p=>[p.x,p.y]));
  const copper=state.lines.filter(l=>l.net===net), graph=new Map();
  const key=p=>p.map(n=>Math.round(n*1000)).join(',');
  for (const l of copper) {
    if (l.layer!==1) return {net,status:'unsupported-layer'};
    const [a,b]=[key(l.xy.slice(0,2)),key(l.xy.slice(2))];
    if (!graph.has(a))graph.set(a,new Set()); if (!graph.has(b))graph.set(b,new Set());
    graph.get(a).add(b);graph.get(b).add(a);
  }
  if (terminals.length!==2 || !terminals.every(p=>graph.has(key(p)))) return {net,status:'terminal-uncovered',segments:copper.length};
  const stack=[key(terminals[0])],seen=new Set();
  while (stack.length) {const p=stack.pop();if(seen.has(p))continue;seen.add(p);stack.push(...graph.get(p));}
  const leaves=[...graph.keys()].filter(k=>graph.get(k).size===1);
  const simple=seen.size===graph.size && graph.size===copper.length+1 && leaves.length===2 && terminals.every(p=>leaves.includes(key(p)));
  return {net,status:simple?'single-chain':'unproven-chain',segments:copper.length};
}

// Both rows have two terminals and move by the same translation. Stagger both
// parallel diagonals at the same X beyond J1's footprint, before the resistors.
// The independent host DRC checks actual polygon pads, width and clearance.
function ecoPaths(placed, contract) {
  const fixed=placed.components.find(c=>c.ref===contract.fixedConnector);
  const bendX=Math.max(...fixed.pins.map(p=>p.x))+80;
  return contract.targetNets.map(net=>{
    const ends=placed.components.flatMap(c=>c.pins.filter(p=>p.net===net).map(({x,y})=>({x,y}))).sort((a,b)=>a.x-b.x);
    assert.equal(ends.length,2);
    const [a,b]=ends,dy=Math.abs(b.y-a.y);
    let points=[a,b];
    if(dy>0.0001) {
      assert.ok(bendX>a.x && bendX+dy<b.x,'fixture has no room for the 45-degree pair');
      points=[a,{x:bendX,y:a.y},{x:bendX+dy,y:b.y},b];
    }
    const old=placed.lines.filter(l=>l.net===net);
    assert.equal(old.length,1); assert.equal(old[0].locked,false);
    return {net,layer:old[0].layer,widthMil:old[0].width,removeIds:old.map(l=>l.id),points};
  });
}

export async function verifyReplacement(context,placementId,placed,baseline,partState,contract) {
  const {call,native,session,onBoard}=context;
  // Save DRC bookkeeping before capturing a baseline that the native copy loader can reproduce.
  await focus(native,placementId);assert.equal(await native('return await eda.pcb_Document.save();'),true);
  await focus(native,placementId,true);
  const paths=ecoPaths(placed,contract);
  const preview=await call('previewEcoRoute',{boardId:placementId,paths});
  const request={boardId:placementId,previewId:preview.previewId,requestId:'ECO-'+placementId};
  const receipt=await call('applyEcoRouteCopy',request);
  assert.equal(receipt.state,'completed',JSON.stringify(receipt));assert.equal(receipt.saved,true);
  await focus(native,receipt.copyId,true);
  const final=await onBoard(readInterface,receipt.copyId);
  const graphs=contract.targetNets.map(net=>copperGraph(net,final));
  assert.ok(graphs.every(g=>g.status==='single-chain'));
  assert.ok(Object.values(final.ratlines).every(n=>n===0));
  const fixed=s=>s.lines.filter(l=>!contract.targetNets.includes(l.net));
  assert.deepEqual(fixed(final),fixed(partState));
  for(const key of ['components','pads','fills','pairs','stack','activeCopper'])assert.deepEqual(final[key],placed[key]);
  const drc=await captureSnapshot(call,session,receipt.copyId);
  assert.equal(drc.failedItems,0);assert.equal(drc.violations.length,drc.totalCount);
  const comparison=compareSnapshots(baseline,drc);
  assert.equal(comparison.status,'no-new-drc',JSON.stringify(comparison));
  assert.deepEqual(await call('applyEcoRouteCopy',request),receipt);
  await focus(native,placementId);assert.deepEqual(await onBoard(readInterface,placementId),placed);
  return {copyId:receipt.copyId,placementSourceId:placementId,requestId:request.requestId,geometryVerified:receipt.geometryVerified,
    protectedRecordsVerified:receipt.protectedRecordsVerified,removedLineIds:receipt.removedIds,paths,
    copperGraphs:graphs,ratlines:final.ratlines,remainingDrc:drc.violations,drcDelta:comparison,boardDrcState:drc.state};
}
