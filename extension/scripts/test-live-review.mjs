import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createLockedGuardProject, withFixtureSession, focus } from './routing-benchmark.mjs';
import { planSelectedNet, applySelectedNet } from './plan-selected-net.mjs';

const dir=await mkdtemp(path.join(tmpdir(),'ce-review-'));
try {
  const project=await createLockedGuardProject(dir);
  const report=await withFixtureSession(project,'lceda-pro','chatelectra-review',async({session,native,invoke,bridge})=>{
    const boardId=project.pcbId;
    const call=(method,args)=>invoke('return await external.chatElectra.'+method+'(__CLI__.args);',args);
    assert.equal((await call('inspectBoard',{boardId,limit:1})).boardId,boardId);
    const pinned=await call('pinReviewSource',{boardId});
    assert.equal(pinned.sourceBoardId,boardId);
    const task={session,boardId,net:'LED_SIG',layer:1,bounds:{left:100,right:900,bottom:300,top:700},invoke};
    const plan=await planSelectedNet(task);
    assert.equal(plan.status,'planned');
    const receipt=await applySelectedNet({...task,baselineId:plan.baselineId,requestId:'review-'+boardId});
    assert.equal(receipt.saved,true);
    await focus(native,receipt.copyId,true);
    const result=await call('compareReviewBoard',{boardId:receipt.copyId,sourceBoardId:boardId});
    assert.deepEqual(result.counts,{added:3,modified:0,removed:0,lockedChanges:0});
    assert.ok(result.lockedRecords>=1);
    await focus(native,boardId);
    const baseline=await call('compareReviewBoard',{boardId,sourceBoardId:boardId});
    assert.deepEqual(baseline.counts,{added:0,modified:0,removed:0,lockedChanges:0});
    return {bridge,sourceRecords:pinned.records,...result,sourceUnchanged:true};
  });
  console.log(JSON.stringify(report,null,2));
} finally {await rm(dir,{recursive:true,force:true,maxRetries:3});}
