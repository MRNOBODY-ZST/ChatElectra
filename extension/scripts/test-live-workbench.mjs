import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createLockedGuardProject, withFixtureSession, focus, snapshot, violations, newlyIntroduced } from './routing-benchmark.mjs';

const dir=await mkdtemp(path.join(tmpdir(),'ce-tools-live-'));
try {
  const project=await createLockedGuardProject(dir);
  const report=await withFixtureSession(project,'lceda-pro','chatelectra-tools-client',async({session,native,invoke,ids})=>{
    const server=spawn('python',[fileURLToPath(new URL('../../companion/workbench_mcp.py',import.meta.url))],{stdio:['pipe','pipe','inherit'],windowsHide:true});
    const output=createInterface({input:server.stdout})[Symbol.asyncIterator]();
    let sequence=0;
    async function request(method,params) {
      const id=++sequence;server.stdin.write(JSON.stringify({jsonrpc:'2.0',id,method,params})+'\n');
      const line=await output.next();
      if(line.done) throw Error('workbench closed');
      const message=JSON.parse(line.value);
      assert.equal(message.id,id);assert.ok(!message.error);return message.result;
    }
    async function tool(name,args) {
      const r=await request('tools/call',{name,arguments:args});
      assert.ok(!r.isError,JSON.stringify(r));return JSON.parse(r.content[0].text);
    }
    try {
      await request('initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'lifecycle-test',version:'1'}});
      server.stdin.write(JSON.stringify({jsonrpc:'2.0',method:'notifications/initialized'})+'\n');
      const list=await request('tools/list',{});
      assert.deepEqual(list.tools.map(t=>t.name),['preview_routes','apply_route_copy','inspect_route_net']);
      const args={session,boardId:project.pcbId,layer:1,nets:['LED_SIG'],bounds:{left:100,bottom:300,right:900,top:700}};
      const baselineDrc=await violations(invoke,project.pcbId);
      const preview=await tool('preview_routes',args);
      assert.equal(preview.status,'planned');
      const receipt=await tool('apply_route_copy',{...args,baselineId:preview.baselineId,requestId:'workbench-'+project.pcbId});
      assert.equal(receipt.saved,true);
      await focus(native,receipt.copyId,true);
      const target=await tool('inspect_route_net',{session,boardId:receipt.copyId,net:'LED_SIG'});
      assert.equal(target.traces.lines,3);assert.equal(target.ratlines.items.length,0);
      const finalDrc=await violations(invoke,receipt.copyId);
      assert.deepEqual(newlyIntroduced(baselineDrc,finalDrc),[]);
      await focus(native,project.pcbId);
      assert.equal((await snapshot(native,project.pcbId,'LED_SIG')).ratlines,1);
      assert.deepEqual(await ids(),[project.pcbId,receipt.copyId].sort());
      return {tools:list.tools.map(t=>t.name),boardId:project.pcbId,copyId:receipt.copyId,saved:receipt.saved,
        remainingRatlines:target.ratlines.items.length,segments:target.traces.lines,drc:[baselineDrc.length,finalDrc.length]};
    } finally {const stopped=once(server,'exit');server.stdin.end();await stopped;}
  });
  console.log(JSON.stringify(report,null,2));
} finally {await rm(dir,{recursive:true,force:true,maxRetries:3});}
