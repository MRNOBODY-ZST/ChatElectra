// Time the first engineering result when a fresh workbench attaches to an already open MCU board.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtemp, open, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { generateInput } from '../extension/scripts/mcu-2l.mjs';
import { withFixtureSession } from '../extension/scripts/routing-benchmark.mjs';

const root = fileURLToPath(new URL('../',import.meta.url));
function measure(args) {
  const messages = [
    {id:1,method:'initialize',params:{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'board-profile',version:'1'}}},
    {method:'notifications/initialized'}, {id:2,method:'tools/list'},
    {id:3,method:'tools/call',params:{name:'inspect_active_board',arguments:args}},
  ].map(message=>JSON.stringify({jsonrpc:'2.0',...message})).join('\n')+'\n';
  const start = performance.now();
  const out = spawnSync('python',['-X','utf8','companion/workbench_mcp.py'],{
    cwd:root,input:messages,encoding:'utf8',timeout:45000,windowsHide:true,
  });
  const elapsedMs = Math.round((performance.now()-start)*10)/10;
  if (out.error || out.status !== 0) throw Error(out.error?.message || out.stderr);
  const [init,list,call] = out.stdout.trim().split(/\r?\n/).map(line=>JSON.parse(line));
  assert.deepEqual([init.id,list.id,call.id],[1,2,3]);
  assert.ok(list.result.tools.find(tool=>tool.name==='inspect_active_board')?.annotations.readOnlyHint);
  return {elapsedMs,server:init.result.serverInfo,call:call.result};
}

if (process.argv.length!==3) throw Error('node evaluation/profile-active-board.mjs <new-report.json>');
const output = await open(process.argv[2],'wx');
const directory = await mkdtemp(path.join(tmpdir(),'ce-active-board-'));
const report = {status:'incomplete', revision:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),
  scope:'One generated 25-component MCU board in an already open editor session. Each sample spans a fresh Python workbench launch, MCP initialize and tool discovery, native reads, JSON return and process exit. Excludes editor startup and model time.',
  samples:[]};
try {
  const input = await generateInput(directory);
  await withFixtureSession(input,'lceda-pro','chatelectra-summary-profile',async ({session,bridge})=>{
    report.bridge=bridge;
    for (let i=0;i<5;i++) {
      const measured=measure(i===0 ? {session} : {session,boardId:input.pcbId});
      assert.ok(!measured.call.isError,JSON.stringify(measured.call));
      const board=JSON.parse(measured.call.content[0].text);
      assert.equal(board.boardId,input.pcbId);
      assert.equal(board.counts.components,input.components);
      assert.equal(board.counts.nets,input.netCount);
      assert.equal(board.copperLayers.length,2);
      if (report.summary) assert.equal(board.projectId,report.summary.projectId);
      report.summary ??= board;
      report.server=measured.server;
      report.samples.push({boundBoard:i>0,elapsedMs:measured.elapsedMs,capturedAt:board.capturedAt});
    }
    const stale=measure({session,boardId:'chatelectra-wrong-board'});
    assert.ok(stale.call.isError && stale.call.content.some(item=>item.text.includes('BOARD_CHANGED')),JSON.stringify(stale.call));
    report.wrongBoardRejected=true;
  });
  report.status='passed';
} catch (error) {
  report.error=error.message;
  process.exitCode=1;
} finally {
  await output.writeFile(JSON.stringify(report,null,2)+'\n');
  await output.close();
  await rm(directory,{recursive:true,force:true,maxRetries:3});
}
console.log(JSON.stringify(report));
