import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createLockedGuardProject, withFixtureSession, focus, snapshot, violations, designHash, newlyIntroduced, edgeClearance, verifyChain } from './routing-benchmark.mjs';

const file=process.argv[2];
if (!file) throw Error('Provide a new report filename');
const dir=await mkdtemp(path.join(tmpdir(),'ce-model-write-'));
try {
  const project=await createLockedGuardProject(dir);
  const report=await withFixtureSession(project,'lceda-pro','chatelectra-model-write',async({session,native,invoke,bridge,ids})=>{
    const net='LED_SIG',boardId=project.pcbId,bounds={left:100,bottom:300,right:900,top:700};
    const before=await snapshot(native,boardId,net), drc=await violations(invoke,boardId);
    const binding=path.join(dir,'binding.json');
    await writeFile(binding,JSON.stringify({session,boardId,layer:1,nets:[net],bounds,traceFile:path.join(dir,'tool-events.jsonl')}));
    const started=performance.now();
    const {stdout}=await promisify(execFile)('python',[fileURLToPath(new URL('../../companion/model_write_eval.py',import.meta.url)),binding],
      {cwd:dir,windowsHide:true,timeout:180000,maxBuffer:1<<20});
    const model=JSON.parse(stdout),copy=model.answer.copyId;
    if (model.outcome==='interactive-approval-required') {
      assert.deepEqual(await ids(),[boardId]);
      const after=await snapshot(native,boardId,net);
      assert.equal(designHash(after.raw),designHash(before.raw));
      assert.equal(after.ratlines,before.ratlines);
      assert.deepEqual(await violations(invoke,boardId),drc);
      return {ok:true,outcome:model.outcome,fixture:'locked-guard',bridge,model,boardId,
        createdCopies:0,sourceUnchanged:true,drcUnchanged:true,elapsedMs:Math.round(performance.now()-started)};
    }
    assert.deepEqual(await ids(),[boardId,copy].sort());
    await focus(native,copy,true);
    const saved=await snapshot(native,copy,net), afterDrc=await violations(invoke,copy);
    const copper=saved.lines.filter(l=>l.net===net);
    const protectedLines=saved.lines.filter(l=>l.net!==net);
    assert.equal(before.ratlines,1); assert.equal(saved.ratlines,0);
    assert.deepEqual(before.pads,saved.pads); assert.deepEqual(protectedLines,before.lines);
    assert.equal(designHash(before.raw,[net],1),designHash(saved.raw,[net],1));
    const length=copper.reduce((sum,l)=>sum+Math.hypot(l.a[0]-l.b[0],l.a[1]-l.b[1]),0);
    verifyChain(copper,10,length,bounds,before.pads.map(p=>({x:p.center[0],y:p.center[1]})),1);
    const minimumGap=Math.min(...copper.flatMap(l=>protectedLines.map(p=>edgeClearance(l,p))));
    assert.ok(minimumGap>=6);
    assert.deepEqual(newlyIntroduced(drc,afterDrc),[]);
    await focus(native,boardId); assert.equal(designHash((await snapshot(native,boardId,net)).raw),designHash(before.raw));
    return {ok:true,bridge,fixture:'locked-guard',model,boardId,copy,segments:copper.length,lengthMil:length,
      minGuardGapMil:minimumGap,ratlines:[before.ratlines,saved.ratlines],drc:[drc.length,afterDrc.length],
      introducedViolations:[],protectedRecordsVerified:true,sourceUnchanged:true,modelAndReadbackMs:Math.round(performance.now()-started)};
  });
  await writeFile(file,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify(report,null,2));
} finally {await rm(dir,{recursive:true,force:true,maxRetries:5}).catch(error=>console.error('Temporary fixture cleanup:',error.message));}
