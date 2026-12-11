// Reconnect from a different official MCP process while the native editor keeps the job.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { cp, mkdtemp, open, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { generateInput, verifyDesign } from '../extension/scripts/mcu-2l.mjs';
import { readDesign, targetNets } from '../extension/scripts/mcu-2l-design.mjs';
import { protectedRouteHash, verifyTargetCopper } from '../extension/scripts/mcu-2l-check.mjs';
import { designHash, focus, newlyIntroduced, violations, withFixtureSession } from '../extension/scripts/routing-benchmark.mjs';

if (![3,4].includes(process.argv.length)) throw Error('node evaluation/probe-route-reconnect.mjs <new-report.json> [accepted-mcu-run-directory]');
const file = await open(process.argv[2],'wx');
const directory = await mkdtemp(path.join(tmpdir(),'ce-route-reconnect-'));
const report = {status:'incomplete',revision:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),
  scope:'New official MCP transport process, same editor session and extension activation. All 16 registered MCU signals.',events:[]};
const event = stage => {
  report.events.push({stage,at:new Date().toISOString()});
  console.log(stage);
};
const hash = data => createHash('sha256').update(data).digest('hex');

// Copy a completed case A directory, but start from the saved un-routed
// placement that evaluation accepted. Never select its existing routed PCB.
async function prepareInput() {
  if (!process.argv[3]) {
    event('generate-original-input');
    report.input={mode:'fresh-original'};
    return generateInput(directory);
  }
  event('copy-accepted-layout');
  const folder=path.resolve(process.argv[3]);
  const resultBytes=await readFile(path.join(folder,'output','report.json'));
  const accepted=JSON.parse(resultBytes);
  assert.ok(accepted.fixture==='mcu-2l' && accepted.engineeringDrcPassed && accepted.sourceUnchanged);
  const candidate=accepted.candidates.find(row=>row.copyId===accepted.layoutBoardId);
  assert.ok(candidate && !candidate.conflicts.length && Number.isFinite(candidate.offsetMil));
  assert.notEqual(candidate.copyId,accepted.routedBoardId);
  const inputDir=path.join(folder,'input');
  const {projectPath:oldPath}=JSON.parse(await readFile(path.join(inputDir,'case-input.json'),'utf8'));
  await cp(inputDir,directory,{recursive:true});
  const projectPath=path.join(directory,path.basename(oldPath));
  const profile=JSON.parse(await readFile(projectPath,'utf8')).profile;
  const board=profile.pcbs[candidate.copyId];
  assert.equal(board.uuid,candidate.copyId);
  const pcbBytes=await readFile(path.join(directory,'pcb',board.title+'.epcb2'));
  report.input={mode:'copy-accepted-layout',priorEvaluationSha256:hash(resultBytes),layoutBoardId:board.uuid,
    offsetMil:candidate.offsetMil,nativeFileSha256:hash(pcbBytes)};
  return {projectPath,pcbId:board.uuid};
}

function captureCopper(design) {
  const raw=design.raw.split(/\r?\n/).filter(record=>{
    const split=record.indexOf('||');
    if(split<0) return false;
    const head=JSON.parse(record.slice(0,split));
    if(!['LINE','VIA','ARC','POLYLINE','FILL','POUR'].includes(head.type)) return false;
    const data=JSON.parse(record.slice(split+2,record.endsWith('|')?-1:undefined));
    return targetNets.includes(data.netName);
  }).join('\n');
  const components=design.components.map(({ref,pins})=>({ref,pins:pins.filter(pin=>targetNets.includes(pin.net))}))
    .filter(part=>part.pins.length);
  return {raw,components};
}

try {
  const input=await prepareInput();
  event('open-isolated-session');
  await withFixtureSession(input,'lceda-pro','chatelectra-reconnect-setup',async({session,native,invoke,bridge,ids})=>{
    report.bridge=bridge; report.session=session; report.boardsBefore=await ids();
    event('capture-baseline');
    const read=id=>native('return await ('+readDesign.toString()+')(__CLI__.args.boardId);',{boardId:id});
    const drcBefore=await violations(invoke,input.pcbId);
    // Detailed DRC updates the source canvas. Bind the experiment to the saved,
    // reopened state which the native copy operation will actually clone.
    assert.equal(await native('return await eda.pcb_Document.save();'),true);
    await focus(native,input.pcbId,true);
    const before=await read(input.pcbId);
    verifyDesign(before,report.input.mode==='copy-accepted-layout',report.input.offsetMil??0);
    assert.deepEqual([...before.ratlines].sort(),[...targetNets].sort());
    const args={boardId:input.pcbId,nets:targetNets,layers:[1,2],requestId:randomUUID()};
    const call=(client,name,params)=>invokeExternal(client,session,45000,'return await external.chatElectra.'+name+'(__CLI__.args);',params);
    const first=connect('lceda-pro',45000);
    try {
      await initialize(first,'chatelectra-first-route-client');
      event('submit-on-first-client');
      report.submitted=await call(first,'routeCopy',args);
      assert.ok(report.submitted.jobId && report.submitted.copyId,JSON.stringify(report.submitted));
      report.beforeDisconnect=await call(first,'routeStatus',{jobId:report.submitted.jobId});
      event('status-before-first-client-exit');
    } finally { await first.close(); }
    report.firstTransportClosed=true;
    event('first-client-exited');
    const {jobId,copyId}=report.submitted;
    const second=connect('lceda-pro',45000);
    try {
      await initialize(second,'chatelectra-second-route-client');
      event('second-client-initialized');
      report.rediscovered=await call(second,'routeCopy',args);
      for(const key of ['requestId','jobId','sourceBoardId','copyId']) {
        assert.equal(report.rediscovered[key],report.submitted[key]);
      }
      assert.ok(['running','queued'].includes(report.rediscovered.state),'Second client did not observe an in-flight job');
      let state=report.rediscovered;
      const deadline=Date.now()+120000;
      const active=s=>['submitted','running','queued'].includes(s.state);
      while(active(state) && Date.now()<deadline) {
        await pause(300);
        state=await call(second,'routeStatus',{jobId});
      }
      if(active(state)) {
        report.cancel=await call(second,'cancelRoute',{jobId});
        throw Error('Route budget exhausted');
      }
      assert.equal(state.state,'completed',JSON.stringify(state));
      report.terminal=state;
      report.saved=await call(second,'saveRouteCopy',{jobId});
      assert.equal(report.saved.saved,true);
    } finally {await second.close();}
    event('reopen-saved-copy');
    await focus(native,copyId,true);
    const after=await read(copyId);
    const drcAfter=await violations(invoke,copyId);
    report.drc={source:drcBefore.map(JSON.parse),copy:drcAfter.map(JSON.parse),introduced:newlyIntroduced(drcBefore,drcAfter).map(JSON.parse)};
    report.ratlines={source:before.ratlines,copy:after.ratlines};
    report.protectedHashes={source:protectedRouteHash(before.raw),copy:protectedRouteHash(after.raw)};
    report.protectedRecordsVerified=report.protectedHashes.source===report.protectedHashes.copy;
    report.copperEvidence=captureCopper(after);
    report.copper=verifyTargetCopper(after);
    assert.deepEqual(verifyTargetCopper(report.copperEvidence),report.copper);
    await focus(native,input.pcbId);
    await focus(native,input.pcbId,true);
    report.sourceHashes={before:designHash(before.raw),after:designHash((await read(input.pcbId)).raw)};
    report.sourceUnchanged=report.sourceHashes.after===report.sourceHashes.before;
    report.projectBoards=await ids();
    assert.ok(!report.boardsBefore.includes(copyId));
    assert.deepEqual(report.projectBoards,[copyId,...report.boardsBefore].sort());
    assert.ok(report.protectedRecordsVerified && report.sourceUnchanged);
    assert.equal(report.ratlines.copy.length,0);
    assert.equal(report.drc.copy.length,0,'post-route board has remaining DRC violations');
    assert.equal(report.drc.introduced.length,0);
    assert.ok(['running','queued'].includes(report.beforeDisconnect.state),'No in-flight state observed before disconnect');
    event('verified');
  });
  report.status='verified-transport-reconnection';
} catch(error) {
  report.reason=error.message;
  process.exitCode=1;
} finally {
  await file.writeFile(JSON.stringify(report,null,2)+'\n');
  await file.close();
  await rm(directory,{recursive:true,force:true,maxRetries:3});
}
console.log(JSON.stringify({status:report.status,reason:report.reason,initial:report.beforeDisconnect?.state,
  resumed:report.rediscovered?.state,save:report.saved?.saved,drc:report.drc?.copy.length,addedDrc:report.drc?.introduced.length}));
