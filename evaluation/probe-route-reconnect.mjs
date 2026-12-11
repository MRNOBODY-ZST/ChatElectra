// Reconnect from a different official MCP process while the native editor keeps the job.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { mkdtemp, open, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { generateInput } from '../extension/scripts/mcu-2l.mjs';
import { readDesign, targetNets } from '../extension/scripts/mcu-2l-design.mjs';
import { protectedRouteHash, verifyTargetCopper } from '../extension/scripts/mcu-2l-check.mjs';
import { designHash, focus, newlyIntroduced, violations, withFixtureSession } from '../extension/scripts/routing-benchmark.mjs';

if (process.argv.length!==3) throw Error('node evaluation/probe-route-reconnect.mjs <new-report.json>');
const file = await open(process.argv[2],'wx');
const directory = await mkdtemp(path.join(tmpdir(),'ce-route-reconnect-'));
const report = {status:'incomplete',revision:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),
  scope:'New official MCP transport process, same editor session and extension activation. Original MCU placement, all 16 registered signals.'};
try {
  const input=await generateInput(directory);
  await withFixtureSession(input,'lceda-pro','chatelectra-reconnect-setup',async({session,native,invoke,bridge,ids})=>{
    report.bridge=bridge;
    const read=id=>native('return await ('+readDesign.toString()+')(__CLI__.args.boardId);',{boardId:id});
    const drcBefore=await violations(invoke,input.pcbId);
    // Detailed DRC updates the source canvas. Bind the experiment to the saved,
    // reopened state which the native copy operation will actually clone.
    assert.equal(await native('return await eda.pcb_Document.save();'),true);
    await focus(native,input.pcbId,true);
    const before=await read(input.pcbId);
    const args={boardId:input.pcbId,nets:targetNets,layers:[1,2],requestId:randomUUID()};
    const call=(client,name,params)=>invokeExternal(client,session,45000,'return await external.chatElectra.'+name+'(__CLI__.args);',params);
    const first=connect('lceda-pro',45000);
    try {
      await initialize(first,'chatelectra-first-route-client');
      report.submitted=await call(first,'routeCopy',args);
      assert.ok(report.submitted.jobId && report.submitted.copyId,JSON.stringify(report.submitted));
      report.beforeDisconnect=await call(first,'routeStatus',{jobId:report.submitted.jobId});
    } finally { await first.close(); }
    report.firstTransportClosed=true;
    const {jobId,copyId}=report.submitted;
    const second=connect('lceda-pro',45000);
    try {
      await initialize(second,'chatelectra-second-route-client');
      report.rediscovered=await call(second,'routeCopy',args);
      for(const key of ['requestId','jobId','sourceBoardId','copyId']) {
        assert.equal(report.rediscovered[key],report.submitted[key]);
      }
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
      report.saved=await call(second,'saveRouteCopy',{jobId});
      assert.equal(report.saved.saved,true);
    } finally {await second.close();}
    await focus(native,copyId,true);
    const after=await read(copyId);
    const drcAfter=await violations(invoke,copyId);
    report.drc={source:drcBefore.map(JSON.parse),copy:drcAfter.map(JSON.parse),introduced:newlyIntroduced(drcBefore,drcAfter).map(JSON.parse)};
    report.ratlines={source:before.ratlines,copy:after.ratlines};
    report.protectedRecordsVerified=protectedRouteHash(before.raw)===protectedRouteHash(after.raw);
    report.copper=verifyTargetCopper(after);
    await focus(native,input.pcbId);
    await focus(native,input.pcbId,true);
    report.sourceUnchanged=designHash((await read(input.pcbId)).raw)===designHash(before.raw);
    report.projectBoards=await ids();
    assert.deepEqual(report.projectBoards,[copyId,input.pcbId].sort());
    assert.ok(report.protectedRecordsVerified && report.sourceUnchanged);
    assert.equal(report.ratlines.copy.length,0);
    assert.ok(['running','queued'].includes(report.beforeDisconnect.state),'No in-flight state observed before disconnect');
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
