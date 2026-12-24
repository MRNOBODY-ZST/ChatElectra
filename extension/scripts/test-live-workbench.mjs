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
    let server,output;
    function start() {
      server=spawn('python',[fileURLToPath(new URL('../../companion/workbench_mcp.py',import.meta.url))],{
        stdio:['pipe','pipe','inherit'],windowsHide:true,env:{...process.env,CHATELECTRA_RECEIPT_DB:path.join(dir,'receipts.sqlite3')}
      });
      output=createInterface({input:server.stdout})[Symbol.asyncIterator]();
    }
    async function stop() {
      const stopped=once(server,'exit');
      server.stdin.end();
      await stopped;
    }
    start();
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
      const names=new Set(list.tools.map(tool=>tool.name));
      assert.equal(names.size,list.tools.length,'Duplicate workbench tool name');
      for(const name of ['apply_route_copy','inspect_active_board','inspect_locked_enclosure','inspect_placement_group',
        'inspect_route_net','preview_gap_pour_clearance','preview_routes','review_pour_clearance','route_copy_receipt']) {
        assert.ok(names.has(name),'Missing workbench tool '+name);
      }
      const summary=await tool('inspect_active_board',{session});
      assert.equal(summary.boardId,project.pcbId);
      const placementTool = list.tools.find(tool => tool.name === 'inspect_placement_group');
      assert.equal(placementTool.annotations.readOnlyHint, true);
      assert.deepEqual([...placementTool.inputSchema.required].sort(), ['boardId', 'refs', 'session']);
      const args={session,boardId:project.pcbId,layer:1,nets:['LED_SIG'],bounds:{left:100,bottom:300,right:900,top:700}};
      const baselineDrc=await violations(invoke,project.pcbId);
      const preview=await tool('preview_routes',args);
      assert.equal(preview.status,'planned');
      const write={...args,baselineId:preview.baselineId,requestId:'workbench-'+project.pcbId};
      const receipt=await tool('apply_route_copy',write);
      assert.equal(receipt.saved,true);
      await stop();
      start();
      await request('initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'restarted-client',version:'1'}});
      server.stdin.write(JSON.stringify({jsonrpc:'2.0',method:'notifications/initialized'})+'\n');
      const replay=await tool('route_copy_receipt',{boardId:write.boardId,requestId:write.requestId});
      assert.deepEqual(replay,receipt);
      assert.deepEqual(await tool('apply_route_copy',write),receipt);
      await focus(native,receipt.copyId,true);
      const target=await tool('inspect_route_net',{session,boardId:receipt.copyId,net:'LED_SIG'});
      assert.equal(target.traces.lines,3);assert.equal(target.ratlines.items.length,0);
      const finalDrc=await violations(invoke,receipt.copyId);
      assert.deepEqual(newlyIntroduced(baselineDrc,finalDrc),[]);
      await focus(native,project.pcbId);
      assert.equal((await snapshot(native,project.pcbId,'LED_SIG')).ratlines,1);
      assert.deepEqual(await ids(),[project.pcbId,receipt.copyId].sort());
      return {tools:list.tools.map(t=>t.name),boardId:project.pcbId,copyId:receipt.copyId,saved:receipt.saved,
        receiptSurvivedServiceRestart:true,additionalCopiesOnRetry:0,
        remainingRatlines:target.ratlines.items.length,segments:target.traces.lines,drc:[baselineDrc.length,finalDrc.length]};
    } finally {await stop();}
  });
  console.log(JSON.stringify(report,null,2));
} finally {await rm(dir,{recursive:true,force:true,maxRetries:3});}
