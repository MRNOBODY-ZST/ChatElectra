// Measure a real locateObject call on the routed PCB of an independent, copied case A run.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cp, mkdtemp, open, readFile, rm } from 'node:fs/promises';
import { cpus, release, tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as pause } from 'node:timers/promises';
import { withFixtureSession } from '../extension/scripts/routing-benchmark.mjs';

const script = fileURLToPath(import.meta.url);
const root = path.resolve(path.dirname(script), '..');
const seed = 'ChatElectra-A-locate-2026-v1';
const count = 120;
const sha = data => createHash('sha256').update(data).digest('hex');
const rank = id => sha(seed + '\0' + id);

function sample(inventory) {
  assert.ok(inventory.length >= count);
  assert.equal(new Set(inventory.map(item => item.id)).size, inventory.length);
  return inventory.map(item => ({...item, rank: rank(item.id)}))
    .sort((a,b) => a.rank.localeCompare(b.rank) || a.id.localeCompare(b.id)).slice(0, count);
}

function durationStats(rows) {
  const sorted = rows.map(row => row.elapsedMs).sort((a,b) => a-b);
  if (!sorted.length) return {count: 0};
  const quantile = fraction => sorted[Math.ceil(fraction * sorted.length) - 1];
  return {count: sorted.length, minMs: sorted[0], p50Ms: quantile(.50),
    p95Ms: quantile(.95), p99Ms: quantile(.99), maxMs: sorted.at(-1)};
}

function summarize(report) {
  const expected = sample(report.inventory);
  assert.equal(report.samples.length,count);
  let verified = 0;
  for (const [i, row] of report.samples.entries()) {
    assert.equal(row.id,expected[i].id);
    assert.equal(row.type,expected[i].type);
    assert.ok(Number.isFinite(row.elapsedMs) && row.elapsedMs > 0);
    if (row.response) {
      assert.deepEqual(row.response,{boardId: report.boardId, id: row.id, located: true});
      verified++;
    } else assert.ok(typeof row.error === 'string' && row.error.length > 0);
    assert.deepEqual(row.selectionIds, [report.selectedReference.id]);
  }
  return {requested:count, responsesVerified:verified, failures:count-verified, selectionPreserved:count,
    allAttempts:durationStats(report.samples), successfulResponses:durationStats(report.samples.filter(row=>row.response)),
    types:Object.fromEntries([...new Set(report.samples.map(row=>row.type))].sort().map(type=>{
      const rows=report.samples.filter(row=>row.type===type);
      return [type,{attempts:rows.length,successes:rows.filter(row=>row.response).length}];
    }))};
}

async function inspectSession({invoke,bridge},report) {
  const boardId=report.boardId;
  const call=(method,args)=>invoke('return await external.chatElectra.'+method+'(__CLI__.args);',args);
  const info=await call('bridgeInfo',{});
  for (const method of ['inspectBoard','inspectRegion','locateObject','inspectSelection','captureBoard']) assert.ok(info.tools.includes(method));
  const board=await call('inspectBoard',{boardId,limit:100});
  assert.equal(board.boardId,boardId);
  assert.equal(board.counts.components,25);
  assert.equal(board.counts.copperLayers,2);
  report.bridge=bridge;
  report.counts=board.counts;
  const bbox={left:-100,bottom:-100,right:1900,top:1700}; // 1800 x 1600 mil source outline.
  report.enumeration={bbox,unit:'mil',pages:0};
  let cursor;
  const seen=new Set();
  report.inventory=[];
  do {
    const page=await call('inspectRegion',{boardId,bbox,limit:100,...(cursor?{cursor}:{})});
    assert.equal(page.boardId,boardId);
    for (const item of page.items) {
      assert.ok(typeof item.id==='string' && item.id && typeof item.type==='string');
      report.inventory.push({id:item.id,type:item.type});
    }
    report.enumeration.pages++;
    if (!page.hasMore) break;
    cursor=page.nextCursor;
    assert.ok(cursor && !seen.has(cursor));
    seen.add(cursor);
  } while(true);
  report.inventory.sort((a,b)=>a.id.localeCompare(b.id));
  const chosen=sample(report.inventory);
  const anchor=board.components.find(c=>c.designator==='U1');
  assert.ok(anchor);
  report.selectedReference={ref:anchor.designator,id:anchor.id};
  assert.equal(await invoke(`if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.boardId) throw Error('wrong PCB');
    return await eda.pcb_SelectControl.doSelectPrimitives([__CLI__.args.id]);`,{boardId,id:anchor.id}),true);
  async function selection() {
    const selected=await call('inspectSelection',{boardId,limit:100});
    assert.equal(selected.boardId,boardId);
    assert.equal(selected.truncated,false);
    assert.equal(selected.total,selected.items.length);
    return selected.items.map(item=>item.id);
  }
  assert.deepEqual(await selection(),[anchor.id]);
  for (const target of chosen) {
    const args={boardId,id:target.id};
    const row={id:target.id,type:target.type};
    const start=performance.now();
    try {
      row.response=await call('locateObject',args);
    } catch(error) { row.error=String(error.message).slice(0,300); }
    row.elapsedMs=Number((performance.now()-start).toFixed(4));
    row.selectionIds=await selection(); // Separate MCP request, outside the locate timer.
    report.samples.push(row);
  }
  // Record what headless actually rendered at opposite ends of the layout. Byte changes alone
  // do not establish that a particular primitive was visibly centered in an engineer's GUI.
  const components=board.components;
  let farthest=[components[0],components[1]], maxDistance=-1;
  for (const a of components) for (const b of components) {
    const d=Math.hypot(a.x-b.x,a.y-b.y);
    if(d>maxDistance){farthest=[a,b];maxDistance=d;}
  }
  report.renderChecks=[];
  for (const c of farthest) {
    const response=await call('locateObject',{boardId,id:c.id});
    assert.deepEqual(response,{boardId,id:c.id,located:true});
    await pause(300);
    const frame=await call('captureBoard',{boardId});
    assert.equal(frame.boardId,boardId);
    assert.equal(frame.image.mimeType,'image/png');
    const bytes=Buffer.from(frame.image.base64,'base64');
    assert.equal(bytes.length,frame.image.byteLength);
    report.renderChecks.push({id:c.id,ref:c.designator,x:c.x,y:c.y,located:response.located,
      bytes:bytes.length,width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20),pngSha256:sha(bytes)});
  }
  report.summary=summarize(report);
}

async function measure(run,output) {
  const input=path.join(path.resolve(run),'input');
  const resultBytes=await readFile(path.join(run,'output','report.json'));
  const accepted=JSON.parse(resultBytes);
  assert.ok(accepted.fixture==='mcu-2l' && accepted.sourceUnchanged && accepted.engineeringDrcPassed && accepted.verifiedRefs===25);
  const boardId=accepted.routedBoardId;
  const caseInput=JSON.parse(await readFile(path.join(input,'case-input.json')));
  const projectName=path.basename(caseInput.projectPath);
  const entry=JSON.parse(await readFile(path.join(input,projectName))).profile.pcbs[boardId];
  assert.equal(entry.uuid,boardId);
  const pcb=path.join(input,'pcb',path.basename(entry.title)+'.epcb2');
  const before=sha(await readFile(pcb));
  const out=await open(output,'wx');
  const scratch=await mkdtemp(path.join(tmpdir(),'ce-locate-a-'));
  const report={status:'incomplete',boardId,seed,revision:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),
    scriptSha256:sha(await readFile(script)),startedUtc:new Date().toISOString(),mode:'headless',transport:'one warm official lceda-pro --mcp stdio connection, one invoke per locateObject',
    hostMachine:{platform:process.platform,osRelease:release(),arch:process.arch,cpu:cpus()[0]?.model,node:process.version},
    source:{fixture:'mcu-2l',role:'saved routed copy',runId:path.basename(path.resolve(run)),caseReportSha256:sha(resultBytes),pcbSha256:before},
    percentile:'nearest rank on measured milliseconds sorted ascending; p-th quantile is item ceil(p*n), one-based',samples:[]};
  try {
    await cp(input,scratch,{recursive:true});
    await withFixtureSession({projectPath:path.join(scratch,projectName),pcbId:boardId},'lceda-pro','chatelectra-locate-profile',
      ctx=>inspectSession(ctx,report));
    report.source.unchanged=sha(await readFile(pcb))===before;
    assert.equal(report.source.unchanged,true);
    report.status=report.summary.failures?'completed-with-failures':'passed';
  } catch(error) {
    report.reason=error.message;
    process.exitCode=1;
  } finally {
    await out.writeFile(JSON.stringify(report,null,2)+'\n');
    await out.close();
    assert.equal(path.dirname(scratch),path.resolve(tmpdir()));
    assert.ok(path.basename(scratch).startsWith('ce-locate-a-'));
    await rm(scratch,{recursive:true,force:true,maxRetries:3});
  }
  console.log(JSON.stringify({status:report.status,reason:report.reason,summary:report.summary}));
}

if (process.argv[2]==='--verify' && process.argv.length===4) {
  const report=JSON.parse(await readFile(process.argv[3]));
  assert.equal(report.seed,seed);
  assert.deepEqual(summarize(report),report.summary);
  assert.equal(report.status,report.summary.failures?'completed-with-failures':'passed');
  assert.equal(report.source.unchanged,true);
  console.log(JSON.stringify(report.summary));
} else if (process.argv.length===4) await measure(process.argv[2],process.argv[3]);
else throw Error('node evaluation/profile-locate-object.mjs <accepted-case-A-run> <new-report.json> | --verify <report.json>');
