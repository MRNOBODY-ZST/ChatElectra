import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { tmpdir } from 'node:os';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { focus, withFixtureSession } from './routing-benchmark.mjs';
import { populateInterface, readInterface } from './eco-4l-board.mjs';
import { captureSnapshot, compareSnapshots } from '../../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';

const contract = JSON.parse(await readFile(new URL('../../tests/cases/eco-4l/contract.json',import.meta.url),'utf8'));
const sha = obj => createHash('sha256').update(JSON.stringify(obj)).digest('hex');

function verifyBaseline(state) {
  assert.deepEqual(state.activeCopper,[1,2,15,16]);
  assert.deepEqual(state.stack.filter(l=>l.kind==='copper').map(l=>l.layerId),contract.copperStack);
  assert.equal(state.components.length,contract.parts.length);
  for (const spec of contract.parts) {
    const part = state.components.find(c=>c.ref===spec.ref);
    assert.deepEqual([part.x,part.y,part.angle,part.locked],[spec.x,spec.y,spec.angle,spec.locked]);
    assert.deepEqual(part.pins.map(p=>p.net),spec.nets);
  }
  const [plane] = state.fills;
  assert.equal(state.fills.length,1);
  assert.deepEqual([plane.layer,plane.net,plane.locked,plane.outline],
    [15,'GND',true,['R',...contract.reference.rect,0,0]]);
  assert.deepEqual(state.pads.filter(p=>p.net==='GND').map(p=>[p.xy,p.layer,p.plated,p.locked]).sort(),
    contract.reference.anchors.map(xy=>[xy,12,true,true]).sort());
  const pair = contract.protectedPair;
  assert.deepEqual(state.pairs,[{name:pair.name,positiveNet:pair.positive,negativeNet:pair.negative}]);
  for (const [i,net] of [pair.positive,pair.negative].entries()) {
    const copper=state.lines.filter(l=>l.net===net);
    assert.equal(copper.length,1);
    assert.deepEqual([copper[0].xy,copper[0].width,copper[0].layer,copper[0].locked],
      [[pair.x[0],pair.y[i],pair.x[1],pair.y[i]],pair.widthMil,pair.layer,true]);
  }
  for (const net of contract.targetNets) {
    const endpoints=state.components.flatMap(c=>c.pins.filter(p=>p.net===net).map(p=>[p.x,p.y]));
    const copper=state.lines.filter(l=>l.net===net);
    assert.equal(copper.length,1);
    assert.deepEqual([copper[0].xy.slice(0,2),copper[0].xy.slice(2)].sort(),endpoints.sort());
  }
  assert.ok(Object.values(state.ratlines).every(n=>n===0));
}

function verifyMove(before, after, move) {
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

function copperGraph(net, state) {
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

async function tryNative(context, placementId, placed, sourceDrc) {
  const {call,native,session,onBoard}=context;
  // The DRC baseline can change editor bookkeeping; copy from its persisted version.
  assert.equal(await native('return await eda.pcb_Document.save();'),true);
  await focus(native,placementId,true);
  let job=await call('routeCopy',{boardId:placementId,nets:contract.targetNets,layers:[1],requestId:'reroute-'+placementId});
  const deadline=Date.now()+60000;
  while (['submitted','queued','running'].includes(job.state) && Date.now()<deadline) {
    await new Promise(resolve=>setTimeout(resolve,250));
    job=await call('routeStatus',{jobId:job.jobId});
  }
  if(job.state!=='completed') {
    if(job.jobId && ['submitted','queued','running'].includes(job.state))await call('cancelRoute',{jobId:job.jobId});
    return {state:job.state,error:job.error,copyId:job.copyId,accepted:false};
  }
  const saved=await call('saveRouteCopy',{jobId:job.jobId}); assert.equal(saved.saved,true);
  await focus(native,job.copyId,true);
  const result=await onBoard(readInterface,job.copyId);
  const drc=await captureSnapshot(call,session,job.copyId);
  const details=compareSnapshots(sourceDrc,drc);
  const outside=s=>s.lines.filter(l=>!contract.targetNets.includes(l.net));
  const protectedUnchanged=['activeCopper','stack','components','pairs','pads','fills'].every(k=>sha(placed[k])===sha(result[k])) &&
    sha(outside(placed))===sha(outside(result));
  const graphs=contract.targetNets.map(net=>copperGraph(net,result));
  return {state:job.state,copyId:job.copyId,saved:saved.saved,protectedUnchanged,ratlines:result.ratlines,
    simpleCopperGraphs:graphs,wholeBoardDrc:details,accepted:protectedUnchanged && drc.state==='passed' &&
      Object.values(result.ratlines).every(n=>n===0) && graphs.every(g=>g.status==='single-chain')};
}

// Both rows have two terminals and move by the same translation. Stagger both
// parallel diagonals at the same X beyond J1's footprint, before the resistors.
// The independent host DRC checks actual polygon pads, width and clearance.
function ecoPaths(placed) {
  const fixed=placed.components.find(c=>c.ref==='J1');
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

async function verifyReplacement(context,placementId,placed,baseline,partState) {
  const {call,native,session,onBoard}=context;
  // Save DRC bookkeeping before capturing a baseline that the native copy loader can reproduce.
  await focus(native,placementId);assert.equal(await native('return await eda.pcb_Document.save();'),true);
  await focus(native,placementId,true);
  const paths=ecoPaths(placed);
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

async function evaluate(project, sourceOnly, runNative, runReplacement) {
  return withFixtureSession(project,'lceda-pro','chatelectra-eco-4l',async ({session,native,invoke,bridge,ids})=>{
    const started=performance.now();
    const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const onBoard=(fn,boardId)=>native('return await ('+fn.toString()+')(__CLI__.args.boardId,__CLI__.args.contract);',{boardId,contract});
    const library=await onBoard(populateInterface,project.pcbId);
    // This SDK version updates its physical stackup on persisted document load.
    await focus(native,project.pcbId,true);
    const original=await onBoard(readInterface,project.pcbId);
    verifyBaseline(original);
    const baseline=await captureSnapshot(call,session,project.pcbId);
    assert.equal(baseline.failedItems,0);
    // checkDetailed also changes persisted editor bookkeeping. Make the saved
    // source match the canvas which the placement bridge will compare to its copy.
    assert.equal(await native('return await eda.pcb_Document.save();'),true);
    await focus(native,project.pcbId,true);
    assert.deepEqual(await onBoard(readInterface,project.pcbId),original);
    const report={fixture:contract.name,fixtureRevision:contract.revision,bridge,sourceBoardId:project.pcbId,
      library,sourceNativeDigest:sha(original),copperStack:contract.copperStack,stackup:original.stack,
      groundPlane:original.fills[0],registeredPair:original.pairs[0],sourceRatlines:original.ratlines,
      sourceDrc:{state:baseline.state,total:baseline.totalCount,violations:baseline.violations},
      variants:[]};
    if(sourceOnly) return report;
    const originals=await ids();
    for(const alternate of contract.alternates) {
      await focus(native,project.pcbId);
      const moves=contract.parts.filter(p=>contract.allowedComponents.includes(p.ref)).map(p=>({
        id:library[p.ref].id,x:p.x+alternate.dx,y:p.y+alternate.dy,rotation:p.angle}));
      const preview=await call('previewPlacement',{boardId:project.pcbId,moves});
      const request={boardId:project.pcbId,previewId:preview.previewId,requestId:project.pcbId+'-'+alternate.name};
      const receipt=await call('applyPlacementCopy',request);
      assert.equal(receipt.state,'completed',JSON.stringify(receipt));
      assert.equal(receipt.verified,true);
      await focus(native,receipt.copyBoardId,true);
      const copied=await onBoard(readInterface,receipt.copyBoardId);
      verifyMove(original,copied,alternate);
      const drc=await captureSnapshot(call,session,receipt.copyBoardId);
      const comparison=compareSnapshots(baseline,drc);
      assert.notEqual(comparison.status,'inconclusive');
      assert.ok(contract.targetNets.some(net=>copied.ratlines[net]>0),'expected open branches after moving routed parts');
      assert.deepEqual(await call('applyPlacementCopy',request),receipt);
      const nativeOutcome=runNative ? await tryNative({call,native,session,onBoard},receipt.copyBoardId,copied,baseline) : undefined;
      const replacement=runReplacement ? await verifyReplacement({call,native,session,onBoard},receipt.copyBoardId,copied,baseline,original) : undefined;
      await focus(native,project.pcbId);
      assert.deepEqual(await onBoard(readInterface,project.pcbId),original);
      report.variants.push({input:alternate,copyBoardId:receipt.copyBoardId,coordinates:copied.components.map(c=>[c.ref,c.x,c.y,c.angle]),
        ratlinesAfterPlacement:copied.ratlines,drcAfterPlacement:comparison,fixedCopperAndPlaneMatch:true,sourceUnchanged:true,nativeOutcome,replacement});
    }
    assert.equal((await ids()).length,originals.length+contract.alternates.length+
      report.variants.filter(v=>v.nativeOutcome?.copyId).length+report.variants.filter(v=>v.replacement?.copyId).length);
    report.durationMs=Math.round(performance.now()-started);
    return report;
  });
}

const {values}=parseArgs({options:{export:{type:'string'},report:{type:'string'},native:{type:'boolean'},replace:{type:'boolean'},help:{type:'boolean',short:'h'}}});
if(values.help) {
  console.log('node extension/scripts/eco-4l.mjs [--native] [--replace] [--report new-run.json]\n--export NEW_DIR  生成可打开的源板。配合 --replace 时也保留两组修订及报告。');
} else {
  if(values.export && (values.report||values.native))throw Error('--export 可单独使用或配合 --replace。');
  const dir=values.export?path.resolve(values.export):await mkdtemp(path.join(tmpdir(),'ChatElectra-4L-'));
  if(values.export)await mkdir(dir);
  try {
    const project=await createFixtureProject(dir);
    const report=await evaluate(project,Boolean(values.export)&&!values.replace,values.native,values.replace);
    if (values.export) {
      if(values.replace)await writeFile(path.join(dir,'eco-report.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
      console.log(JSON.stringify({...project,finishedBoards:report.variants.map(v=>({name:v.input.name,boardId:v.replacement.copyId}))},null,2));
    }
    else {
      const output=JSON.stringify(report,null,2)+'\n';
      if(values.report)await writeFile(values.report,output,{flag:'wx'});
      console.log(output);
    }
  } finally {
    if(!values.export)await rm(dir,{recursive:true,force:true,maxRetries:3});
    else await rm(path.join(dir,'invoke.js'),{force:true});
  }
}
