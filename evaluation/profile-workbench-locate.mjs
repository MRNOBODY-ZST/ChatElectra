import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cp, mkdtemp, open, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { focus } from '../extension/scripts/routing-benchmark.mjs';
import { withVisibleProject } from './probe-visible-navigation.mjs';

const root=fileURLToPath(new URL('../',import.meta.url));
const referenceUrl=new URL('../docs/evidence/a-visible-locate-070/receipt.json',import.meta.url);
// Git may check out this text evidence with CRLF on Windows.
const referenceBytes=(await readFile(referenceUrl,'utf8')).replaceAll('\r\n','\n');
const prior=JSON.parse(referenceBytes);
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const hashFile=async filename=>sha(await readFile(filename));

function verify(r) {
  assert.equal(r.a2ReceiptSha256,sha(referenceBytes));
  assert.equal(r.boardId,prior.boardId);
  assert.equal(r.selectedId,prior.selectedId);
  assert.deepEqual(r.counts,prior.counts);
  assert.equal(r.server?.name,'chatelectra-workbench');
  assert.ok(r.server.version && r.host && r.plugin);
  assert.equal(r.samples.length,prior.samples.length);
  for (const [i,s] of r.samples.entries()) {
    assert.equal(s.id,prior.samples[i].id);
    assert.ok(Number.isFinite(s.elapsedMs) && s.elapsedMs>0);
    assert.ok(typeof s.ok==='boolean' && (s.ok || typeof s.error==='string'));
  }
  assert.equal(r.pcbSha256,prior.diskBefore);
  assert.ok(r.ownedWindowClosed && r.diskUnchanged && r.selectionPreserved && r.wrongBoardRejected);
  assert.equal(r.discovered,true);
  assert.ok(r.capture?.bytes>0 && /^[a-f0-9]{64}$/.test(r.capture.sha256));
  for (const name of ['locate_board_object','show_board_object']) {
    const point=r.pointZoom[name];
    if (r.plugin==='0.6.1') assert.deepEqual(point,{rejected:'PLUGIN_FEATURE_UNAVAILABLE',installed:r.plugin,required:'0.7.0'});
    else if (point.rejected) assert.equal(point.rejected,'PLUGIN_FEATURE_UNAVAILABLE');
    else {
      assert.ok(point.located && point.id===r.samples[0].id && point.boardId===r.boardId);
      const b=point.nativeViewportBounds;
      assert.ok([b.left,b.right,b.top,b.bottom].every(Number.isFinite) && b.left<b.right && b.bottom<b.top);
    }
  }
  const stats=r.samples.map(s=>s.ok?s.elapsedMs:Infinity).sort((a,b)=>a-b);
  const q=p=>{
    const v=stats[Math.ceil(stats.length*p)-1];
    return Number.isFinite(v)?v:null;
  };
  return {requests:stats.length,confirmed:r.samples.filter(s=>s.ok).length,
    underOneSecond:stats.filter(v=>v<=1000).length,p50Ms:q(.50),p95Ms:q(.95),p99Ms:q(.99),maxMs:q(1)};
}

async function workbench(session,boardId,task) {
  const child=spawn('python',['-X','utf8','companion/workbench_mcp.py'],{cwd:root,windowsHide:true,
    stdio:['pipe','pipe','inherit'],signal:AbortSignal.timeout(240000)});
  const lines=createInterface({input:child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
  const exit=new Promise((resolve,reject)=>{child.once('error',reject);child.once('close',resolve);});
  exit.catch(()=>{});
  let id=0;
  const send=msg=>child.stdin.write(JSON.stringify({jsonrpc:'2.0',...msg})+'\n');
  const request=async (method,params)=>{
    send({id:++id,method,params});
    const {value,done}=await lines.next();
    assert.ok(!done,'unexpected workbench EOF');
    const reply=JSON.parse(value);
    assert.equal(reply.id,id);
    assert.ok(reply.result && !reply.error);
    return reply.result;
  };
  try {
    const init=await request('initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'a2-workbench-locate',version:'1'}});
    send({method:'notifications/initialized'});
    const {tools}=await request('tools/list',{});
    const schema=tools.find(t=>t.name==='locate_board_object')?.inputSchema;
    assert.deepEqual(schema?.required,['session','boardId','id']);
    assert.equal(schema.properties.scaleRatio.exclusiveMinimum,0);
    const call=(name,args)=>request('tools/call',{name,arguments:{session,boardId,...args}});
    await task(call,init.serverInfo);
  } finally {child.stdin.end(); assert.equal(await exit,0);}
}

function textOnly(reply) {
  assert.ok(!reply.isError,reply.content[0]?.text);
  assert.deepEqual(reply.content.map(p=>p.type),['text']);
  return JSON.parse(reply.content[0].text);
}

function imageReply(reply) {
  assert.ok(!reply.isError,reply.content[0]?.text);
  assert.deepEqual(reply.content.map(p=>p.type),['text','image']);
  const meta=JSON.parse(reply.content[0].text), data=Buffer.from(reply.content[1].data,'base64');
  assert.equal(meta.byteLength,data.length);
  assert.equal(meta.sha256,sha(data));
  return {meta,summary:{sha256:meta.sha256,bytes:data.length,mimeType:reply.content[1].mimeType}};
}

async function measure(run,out) {
  const input=path.join(run,'input');
  const reportRaw=await readFile(path.join(run,'output','report.json'));
  assert.equal(sha(reportRaw),prior.caseReportSha256);
  const boardId=JSON.parse(reportRaw).routedBoardId;
  const eprj=path.basename(JSON.parse(await readFile(path.join(input,'case-input.json'))).projectPath);
  const entry=JSON.parse(await readFile(path.join(input,eprj))).profile.pcbs[boardId];
  assert.equal(entry.uuid,boardId);
  const pcb=path.join('pcb',path.basename(entry.title)+'.epcb2');
  const pcbSha256=await hashFile(path.join(input,pcb));
  assert.equal(pcbSha256,prior.diskBefore);
  const receipt=await open(out,'wx');
  const temp=await mkdtemp(path.join(tmpdir(),'ce-workbench-locate-'));
  const lifecycle={disposable:true};
  const r={schema:'chatelectra.workbench-locate/1',at:new Date().toISOString(),a2ReceiptSha256:sha(referenceBytes),
    boardId,selectedId:prior.selectedId,pcbSha256,samples:[]};
  try {
    await cp(input,temp,{recursive:true});
    const {owned}=await withVisibleProject(path.join(temp,eprj),'chatelectra-workbench-locate',lifecycle,async(invoke,native,session)=>{
      let ready=false;
      for(let i=0;i<50&&!ready;i++) {
        ready=await native('return (await eda.dmt_Pcb.getAllPcbsInfo())?.some(p=>p.uuid===__CLI__.args.boardId) ?? false;',{boardId});
        if(!ready) await delay(300);
      }
      assert.ok(ready);
      await focus(native,boardId);
      const info=await invoke('return await external.chatElectra.bridgeInfo();');
      await workbench(session,boardId,async(call,server)=>{
        const board=textOnly(await call('inspect_active_board',{}));
        assert.equal(board.boardId,boardId);
        assert.deepEqual(board.counts,prior.counts);
        assert.equal(board.bridgeVersion,info.version);
        Object.assign(r,{server,plugin:info.version,host:board.hostVersion,counts:board.counts,discovered:true});
        const first=prior.samples[0].id;
        assert.equal(await native('if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==__CLI__.args.boardId) throw Error("stale board"); return await eda.pcb_SelectControl.doSelectPrimitives([__CLI__.args.id]);',{boardId,id:r.selectedId}),true);
        for (const {id} of prior.samples) {
          const before=performance.now();
          const reply=await call('locate_board_object',{id});
          const elapsedMs=Number((performance.now()-before).toFixed(4));
          const row={id,elapsedMs,ok:false};
          try {
            assert.deepEqual(textOnly(reply),{id,boardId,located:true});
            row.ok=true;
          } catch(error) {row.error=error.message.slice(0,240);}
          r.samples.push(row);
          if(r.samples.length%40===0) console.log('Named workbench calls: '+r.samples.length);
        }
        const stale=await call('locate_board_object',{boardId:'wrong-fixture-board',id:first});
        r.wrongBoardRejected=stale.isError===true && stale.content.some(p=>p.text.includes('BOARD_CHANGED'));
        r.pointZoom={};
        const point={id:first,scaleRatio:40};
        for (const name of ['locate_board_object','show_board_object']) {
          const reply=await call(name,point);
          if (!info.tools.includes('openProjectBoard')) {
            assert.ok(reply.isError && reply.content[0].text.includes('PLUGIN_FEATURE_UNAVAILABLE') &&
              reply.content[0].text.includes(info.version) && reply.content[0].text.includes('0.7.0'));
            r.pointZoom[name]={rejected:'PLUGIN_FEATURE_UNAVAILABLE',installed:info.version,required:'0.7.0'};
          } else {
            const location=name==='locate_board_object'?textOnly(reply):imageReply(reply).meta.location;
            assert.ok(location.id===first && location.boardId===boardId && location.nativeViewportBounds);
            r.pointZoom[name]=location;
          }
        }
        const frame=imageReply(await call('capture_board_view',{}));
        assert.equal(frame.meta.boardId,boardId);
        r.capture=frame.summary;
        const selected=await invoke('return await external.chatElectra.inspectSelection(__CLI__.args);',{boardId});
        r.selectionPreserved=selected.total===1 && selected.items[0].id===r.selectedId;
      });
    });
    r.sessionId=owned;
    r.ownedWindowClosed=true;
    r.diskUnchanged=await hashFile(path.join(input,pcb))===pcbSha256 && await hashFile(path.join(temp,pcb))===pcbSha256;
    r.summary=verify(r);
    console.log(JSON.stringify(r.summary));
  } finally {
    await receipt.writeFile(JSON.stringify(r,null,2)+'\n');
    await receipt.close();
    assert.equal(path.dirname(temp),path.resolve(tmpdir()));
    assert.ok(path.basename(temp).startsWith('ce-workbench-locate-'));
    if(lifecycle.disposable) await rm(temp,{recursive:true,force:true,maxRetries:4});
  }
}

if(process.argv.length!==4) throw Error('node evaluation/profile-workbench-locate.mjs <original-accepted-A2-run> <new-receipt.json> | --verify <receipt.json>');
if(process.argv[2]==='--verify') {
  const r=JSON.parse(await readFile(process.argv[3]));
  assert.deepEqual(r.summary,verify(r));
  console.log(JSON.stringify(r.summary));
} else await measure(process.argv[2],process.argv[3]);
