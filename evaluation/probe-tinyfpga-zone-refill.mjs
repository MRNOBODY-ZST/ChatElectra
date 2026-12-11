// Measure an explicit In2.Cu refill on a disposable copy of the timestamp-corrected Board.
import assert from 'node:assert/strict';
import {createHash,randomUUID} from 'node:crypto';
import {mkdtemp,mkdir,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createRequire} from 'node:module';
import {setTimeout as delay} from 'node:timers/promises';
import {gzipSync} from 'node:zlib';
import {connect,initialize,invokeExternal,parseToolReply} from '../extension/scripts/official-mcp.mjs';
import {violations} from '../extension/scripts/routing-benchmark.mjs';

const [source,output] = process.argv.slice(2);
if (!source || !output) throw Error('node evaluation/probe-tinyfpga-zone-refill.mjs <zone-paired directory> <new-receipt.json.gz>');
const manifest=JSON.parse(await readFile(path.join(source,'report.json')));
const sha=b=>createHash('sha256').update(b).digest('hex');
const pkg=await readFile(path.join(source,manifest.archive.file));
assert.equal(sha(pkg),manifest.archive.sha256);
const require=createRequire(new URL('../extension/package.json',import.meta.url));
const archive=await require('jszip').loadAsync(pkg);
const work=await mkdtemp(path.join(tmpdir(),'ce-power-refill-'));
const entry='TinyFPGA-BX/TinyFPGA-BX.eprj3', member='TinyFPGA-BX/pcb/TinyFPGA-BX.epcb2';
const file=path.join(work,entry), pcb=path.join(work,member);
const board=manifest.creation.tree.boards[0];
const expectedPcb=board.pcb;
const client=connect('lceda-pro',90000);
const command=async(name,input)=>parseToolReply(await client.request('tools/call',
  {name:'lceda-pro.call',arguments:{path:name,input}})).data;
let active;
async function stage(mutate) {
  const prior=await command('session.list',{});
  const opened=await command('open',{path:file,headless:false});
  assert.ok(opened.sessionId && prior.every(s=>s.sessionId!==opened.sessionId));
  assert.ok(opened.headless===false && path.relative(file,opened.path)==='');
  active=opened.sessionId;
  const invoke=(code,args={})=>invokeExternal(client,opened.sessionId,65000,code,args);
  const group='chatElectraRefill'+randomUUID().replaceAll('-','');
  async function check() {
    const s=(await command('session.list',{})).find(s=>s.sessionId===opened.sessionId);
    assert.ok(s?.status==='alive' && s.headless===false && path.relative(file,s.path)==='');
  }
  try {
    await check();
    await delay(1800);
    let tree;
    for(let i=0;i<50;i++) {
      tree=await invoke(`const p=await eda.dmt_Project.getCurrentProjectInfo(),bs=await eda.dmt_Board.getAllBoardsInfo();
        return {project:p?.uuid,boards:bs?.map(b=>({name:b.name,pcb:b.pcb?.uuid,schematic:b.schematic?.uuid,owner:b.parentProjectUuid}))};`);
      if(tree.project && tree.boards?.length) break;
      await delay(250);
    }
    assert.deepEqual(tree.boards,[{...board,owner:tree.project}]);
    const args={project:tree.project,pcb:expectedPcb,group};
    const focus=await invoke(`const q=__CLI__.args,tab=await eda.dmt_EditorControl.openDocument(q.pcb);
      if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab,18000) || !await eda.dmt_EditorControl.activateDocument(tab))throw Error('focus');
      const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();return {uuid:a.uuid,project:a.parentProjectUuid};`,args);
    assert.deepEqual(focus,{uuid:expectedPcb,project:tree.project});
    const bridge=await invoke('return await external.chatElectra.bridgeInfo();');
    const inspect=await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId:expectedPcb,limit:1});
    assert.equal(inspect.boardId,expectedPcb);
    assert.equal(inspect.projectId,tree.project);
    async function snap() {
      const obs=await invoke(`const q=__CLI__.args,guard=async()=>{const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();
        if(a?.uuid!==q.pcb || a.parentProjectUuid!==q.project)throw Error('observation board changed');};
        await guard();const calc=await eda.pcb_Document.getCalculatingRatlineStatus(),r=await eda.pcb_Document.getRatlines({limit:100});
        if(calc!=='active'||r.hasMore!==false||!Array.isArray(r.items))throw Error('incomplete rats');
        const pours=[];
        for(const p of await eda.pcb_PrimitivePour.getAll()){
          const f=await p.getCopperRegion();
          pours.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),
            linked:f?{id:f.getState_PrimitiveId(),parent:f.getState_PourPrimitiveId(),count:f.getState_PourFills().length}:null});}
        await guard();return {ratlineCalculation:calc,rats:r.items,pours};`,args);
      return {...obs,drc:(await violations(invoke,expectedPcb)).map(JSON.parse)};
    }
    const before=await snap();
    const result={session:opened.sessionId,mode:'visible',project:tree.project,board:expectedPcb,host:bridge.hostVersion,plugin:bridge.version,counts:inspect.counts,before};
    if(mutate) {
      await invoke(`eda.sys_ExternalApi.register(__CLI__.args.group,'refill',async q=>{
        const guard=async()=>{const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();
          if(a?.uuid!==q.pcb || a.parentProjectUuid!==q.project)throw Error('refill target changed');};
        await guard();const rows=await eda.pcb_PrimitivePour.rebuildCopperRegionsByLayer(16);
        await guard();const saved=await eda.pcb_Document.save();await guard();
        return {saved,regions:rows.map(r=>({id:r.getState_PrimitiveId(),parent:r.getState_PourPrimitiveId(),layer:r.getState_Layer(),count:r.getState_PourFills().length}))};
      });return {registered:true};`,args);
      result.rebuilt=await invoke('return await external.'+group+'.refill(__CLI__.args);',args);
      assert.equal(result.rebuilt.saved,true);
      result.after=await snap();
    }
    return result;
  } finally {
    await check();
    const closed=await command('session.close',{session:opened.sessionId,destroy:true});
    assert.equal(closed.status,'closed');assert.equal(closed.sessionId,opened.sessionId);active=null;
  }
}
async function savedCopper() {
  const bytes=await readFile(pcb), lines=[];
  let pcbDoc=false,heads=0;
  for(const row of bytes.toString().split(/\r?\n/).filter(Boolean)) {
    const i=row.indexOf('||'),h=JSON.parse(row.slice(0,i));
    if(h.type==='DOCHEAD'){
      const d=JSON.parse(row.slice(i+2,-1));pcbDoc=d.docType==='PCB';
      if(pcbDoc){heads++;assert.equal(d.uuid,expectedPcb);}
    }
    if(pcbDoc && ['POUR','POURED'].includes(h.type)) lines.push(row);
  }
  assert.equal(heads,1);return {pcbSha256:sha(bytes),lines};
}
try {
  for(const [n,hash] of Object.entries(manifest.archive.files)) {
    const dest=path.resolve(work,n);
    assert.ok(dest.startsWith(work+path.sep));
    const bytes=await archive.file(n).async('nodebuffer');
    assert.equal(sha(bytes),hash); await mkdir(path.dirname(dest),{recursive:true});
    await writeFile(dest,bytes,{flag:'wx'});
  }
  const initial=await savedCopper();
  await initialize(client,'chatelectra-visible-zone-refill');
  const hot=await stage(true);
  const saved=await savedCopper();
  const cold=await stage(false);
  const closed=await savedCopper();
  assert.notEqual(hot.session,cold.session);
  assert.equal(hot.project,cold.project);
  await writeFile(output,gzipSync(JSON.stringify({archive:manifest.archive.sha256,member,initial,saved,closed,hot,cold})),{flag:'wx'});
  for (const [tag,s] of [['before',hot.before],['saved',hot.after],['cold',cold.before]]) {
    console.log(tag,'rats',s.rats.map(r=>r.net),'DRC',s.drc.length,'pours',s.pours);
  }
} finally {
  await client.close();
  if(!active && path.dirname(path.resolve(work))===path.resolve(tmpdir())) await rm(work,{recursive:true,force:true,maxRetries:4});
}
