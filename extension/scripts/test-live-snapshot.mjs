import assert from 'node:assert/strict';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { tmpdir } from 'node:os';
import { createLockedGuardProject, withFixtureSession, focus } from './routing-benchmark.mjs';
import { planSelectedNet, applySelectedNet } from './plan-selected-net.mjs';
import { captureRegionSnapshot } from './board-snapshot.mjs';

const output = process.argv[2];
if (!output) throw Error('Provide a new directory for before.json and after.json');
await mkdir(output);
const tmp = await mkdtemp(path.join(tmpdir(),'chatelectra-eir-'));
try {
  const fixture=await createLockedGuardProject(tmp);
  await withFixtureSession(fixture,'lceda-pro','chatelectra-region-regression',async ({native,session,invoke})=>{
    const boardId=fixture.pcbId, bounds={left:100,right:900,bottom:300,top:700};
    const task={boardId,bounds,session,invoke,net:'LED_SIG',layer:1};
    const before=await captureRegionSnapshot(task);
    const preview=await planSelectedNet(task);
    assert.equal(preview.status,'planned');
    const receipt=await applySelectedNet({...task,baselineId:preview.baselineId,requestId:'snapshot-'+boardId});
    assert.equal(receipt.saved,true);
    await focus(native,receipt.copyId,true);
    const after=await captureRegionSnapshot({...task,boardId:receipt.copyId});
    assert.equal(after.projectId,before.projectId);
    const old=new Map(before.objects.map(item=>[item.id,item]));
    const added=after.objects.filter(item=>!old.has(item.id));
    assert.equal(added.length,3);
    assert.ok(added.every(item=>item.net==='LED_SIG' && item.type==='Line'));
    for (const item of before.objects) assert.deepEqual(after.objects.find(x=>x.id===item.id),item);
    for(const [name,snap] of [['before',before],['after',after]]) {
      await writeFile(path.join(output,name+'.json'),JSON.stringify(snap)+'\n',{flag:'wx'});
    }
    console.log(JSON.stringify({before:before.objects.length,after:after.objects.length,added:added.map(x=>x.id)}));
  });
} finally {await rm(tmp,{recursive:true,force:true,maxRetries:3});}
