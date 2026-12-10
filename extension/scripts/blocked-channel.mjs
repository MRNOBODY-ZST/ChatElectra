import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { designHash, focus, nativeFixture, snapshot, violations, withFixtureSession } from './routing-benchmark.mjs';
import { planSelectedNet } from './plan-selected-net.mjs';
import { proveRectangularBarrier } from './enclosure-proof.mjs';

const fixtureText = (await readFile(new URL('../../tests/cases/blocked-channel/board.json',import.meta.url),'utf8')).replace(/\r\n/g,'\n');
const f = JSON.parse(fixtureText);
async function makeProject(directory) {
  const guards = f.corners.map(([x,y],i) => {
    const [endX,endY] = f.corners[(i+1)%f.corners.length];
    return {net:f.guard,locked:true,width:f.guardWidth,start:{x,y},end:{x:endX,y:endY}};
  });
  const records = nativeFixture(f.pads.map(p=>({...p,net:f.target})),guards,f.padLayer);
  const bottom = records.filter(r=>r.type==='LINE').map(r=>({...r,payload:{...r.payload,layerId:2}}));
  return createFixtureProject(directory,[...records,...bottom]);
}

async function evaluate(directory, harness, evidenceMode) {
  const project = await makeProject(directory), { pcbId } = project;
  return withFixtureSession(project, 'lceda-pro', 'chatelectra-blocked-channel', async ({session,native,invoke,bridge,ids}) => {
    const call = (name,args) => invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const original = await snapshot(native,pcbId,f.target);
    const sourceHash = designHash(original.raw);
    const baselineDrc = await violations(invoke,pcbId);
    assert.equal(original.ratlines,1);
    assert.deepEqual(await ids(),[pcbId]);
    // Explore only a disposable copy. Restore by reopening the original persisted
    // PCB, retaining the inspected copy so a human can replay the same failure.
    const copy = await native('return await eda.dmt_Pcb.copyPcb(__CLI__.args.id);',{id:pcbId});
    assert.ok(copy && copy!==pcbId);
    await focus(native,copy);
    const board = await call('inspectBoard',{boardId:copy});
    const layers = board.copperLayers.map(l=>l.id).sort((a,b)=>a-b);
    assert.deepEqual(layers,f.allowedCopperLayers);
    const before = await snapshot(native,copy,f.target);
    assert.equal(designHash(before.raw),sourceHash);
    assert.equal(before.lines.filter(l=>l.net===f.target).length,0);
    const padRecords = before.pads.map(p=>{
      assert.equal(p.shape[0],'ELLIPSE');
      assert.equal(p.shape[1],p.shape[2]);
      return {...p,radius:p.shape[1]/2};
    });
    const certificate = proveRectangularBarrier({pads:padRecords,lines:before.lines,target:f.target,guard:f.guard,layers});
    assert.equal(certificate.status,'unreachable',JSON.stringify(certificate));
    assert.equal(certificate.reason,f.expected.proof);
    const attempt = await planSelectedNet({session,boardId:copy,net:f.target,layer:1,bounds:f.window,
      gridMil:20,maxStates:20000,invoke});
    assert.equal(attempt.status,'blocked',JSON.stringify(attempt));
    let model, modelFailure;
    if (harness) {
      const {runModel}=await import('./blocked-channel-model.mjs');
      const started=performance.now();
      try {
        model=await runModel(directory,{bridge,boardId:copy,net:f.target,layers,
          ...(harness==='claude' ? {session,guard:f.guard,evidenceMode} : {}),
          searched:{layer:1,status:attempt.status,reason:attempt.reason},
          observations:{rectangle:certificate.rectangle,terminals:certificate.terminals,witnesses:certificate.witnesses,
            layerChanges:certificate.transitionModel,...(evidenceMode === 'net-reads' ? {
              padsMil:padRecords.map(({center,radius,layer})=>({center,radius,layer})),
              guardsMil:before.lines.filter(l=>l.net===f.guard).map(({layer,a,b,width,locked})=>({layer,a,b,width,locked}))
            } : {})}},harness);
      } catch (error) {
        modelFailure={harness,...(evidenceMode ? {evidenceMode} : {}),reason:error.message,milliseconds:Math.round(performance.now()-started),
          ...(error.evidence ? {evidence:error.evidence} : {})};
      }
    }
    const after = await snapshot(native,copy,f.target);
    assert.equal(designHash(after.raw),sourceHash);
    assert.equal(after.ratlines,1);
    assert.deepEqual(await violations(invoke,copy),baselineDrc);
    await focus(native,pcbId);
    await focus(native,pcbId,true);
    const restored = await snapshot(native,pcbId,f.target);
    assert.equal(designHash(restored.raw),sourceHash);
    assert.deepEqual(restored.lines,original.lines);
    assert.deepEqual(restored.pads,original.pads);
    assert.equal(restored.ratlines,original.ratlines);
    assert.deepEqual(await violations(invoke,pcbId),baselineDrc);
    assert.deepEqual(await ids(),[pcbId,copy].sort());
    return {ok:!modelFailure,fixture:f.name,fixtureSha256:createHash('sha256').update(fixtureText).digest('hex'),bridge,
      sourceBoardId:pcbId,copyBoardId:copy,net:f.target,layers,sourceDesignHash:sourceHash,restoredDesignHash:designHash(restored.raw),
      ...(evidenceMode ? {evidenceMode} : {}),...(model?{model}:{}),...(modelFailure?{modelFailure}:{}),
      certificate,search:{layer:1,status:attempt.status,reason:attempt.reason,expandedStates:attempt.expandedStates,budget:attempt.maxStates},
      beforeRatlines:original.ratlines,afterRatlines:restored.ratlines,targetNewCopper:0,lockedTracks:restored.lines.length,
      drc:baselineDrc.map(JSON.parse),copyDrcMatches:true,restoredDrcMatches:true,restored:true};
  });
}
async function main() {
  const {values}=parseArgs({options:{report:{type:'string'},export:{type:'string'},model:{type:'boolean'},harness:{type:'string'},'evidence-mode':{type:'string'},help:{type:'boolean',short:'h'}}});
  if (values.help) return console.log('node extension/scripts/blocked-channel.mjs [--report FILE] [--model | --harness codex|claude] [--evidence-mode net-reads|verified-enclosure] or --export NEW_DIRECTORY');
  const harness=values.harness ?? (values.model ? 'codex' : undefined);
  if (harness!==undefined && !['codex','claude'].includes(harness)) throw Error('Choose codex or claude for --harness');
  const evidenceMode = values['evidence-mode'] ?? (harness === 'claude' ? 'net-reads' : undefined);
  if (evidenceMode !== undefined && (harness !== 'claude' || !['net-reads','verified-enclosure'].includes(evidenceMode))) {
    throw Error('Choose net-reads or verified-enclosure with --harness claude');
  }
  assert.ok(!(values.export && (values.report || harness)),'Choose export or evaluation');
  if (values.export) {
    const dir=path.resolve(values.export);
    await mkdir(dir); console.log(JSON.stringify(await makeProject(dir),null,2)); return;
  }
  const dir=await mkdtemp(path.join(tmpdir(),'ce-blocked-channel-'));
  try {
    const report=await evaluate(dir,harness,evidenceMode);
    const result=JSON.stringify(report,null,2);
    if(values.report) await writeFile(values.report,result+'\n',{flag:'wx'});
    console.log(result);
    if (!report.ok) {
      console.error(JSON.stringify({modelFailure:report.modelFailure,restored:report.restored}));
      process.exitCode=1;
    }
  } finally { await rm(dir,{recursive:true,force:true,maxRetries:3}); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
