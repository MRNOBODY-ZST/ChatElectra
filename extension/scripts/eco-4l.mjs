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

async function evaluate(project, sourceOnly) {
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
      await focus(native,project.pcbId);
      assert.deepEqual(await onBoard(readInterface,project.pcbId),original);
      report.variants.push({input:alternate,copyBoardId:receipt.copyBoardId,coordinates:copied.components.map(c=>[c.ref,c.x,c.y,c.angle]),
        ratlinesAfterPlacement:copied.ratlines,drcAfterPlacement:comparison,fixedCopperAndPlaneMatch:true,sourceUnchanged:true});
    }
    assert.equal((await ids()).length,originals.length+contract.alternates.length);
    report.durationMs=Math.round(performance.now()-started);
    return report;
  });
}

const {values}=parseArgs({options:{export:{type:'string'},report:{type:'string'},help:{type:'boolean',short:'h'}}});
if(values.help) {
  console.log('node extension/scripts/eco-4l.mjs [--report new-run.json]\n--export NEW_DIR  生成可打开的四层源板。');
} else {
  if(values.export && values.report)throw Error('--export 与 --report 分别运行。');
  const dir=values.export?path.resolve(values.export):await mkdtemp(path.join(tmpdir(),'ChatElectra-4L-'));
  if(values.export)await mkdir(dir);
  try {
    const project=await createFixtureProject(dir);
    const report=await evaluate(project,Boolean(values.export));
    if (values.export)console.log(JSON.stringify(project,null,2));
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
