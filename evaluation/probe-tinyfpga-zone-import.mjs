// Compare the physical zones emitted by the LCEDA KiCad importer. Each output
// is a new, local project. No board belonging to another window is opened.
import assert from 'node:assert/strict';
import {createHash,randomUUID} from 'node:crypto';
import {access, mkdtemp, mkdir, readFile, readdir, rm, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {gzipSync} from 'node:zlib';
import {connect, initialize, invokeExternal, parseToolReply} from '../extension/scripts/official-mcp.mjs';
import {createFixtureProject} from '../extension/scripts/fixture-project.mjs';

const require = createRequire(new URL('../extension/package.json',import.meta.url));
const sha = data => createHash('sha256').update(data).digest('hex');
const sourceHash = 'd306995aa8af2915ec273a1a34d3da432d4a729a11690b1ca40c8fad5f323e97';
const sourceDir = new URL('./rule-regression/tinyfpga-electrical/kicad10-rescue/',import.meta.url);
const [out, option] = process.argv.slice(2);
if (!out || (option && option!=='--cold')) throw Error('node evaluation/probe-tinyfpga-zone-import.mjs <new-report.json> [--cold]');
const rawOut=out+'.copper.json.gz', coldOut=out+'.cold.json';
for(const dest of [out,rawOut,...(option?[coldOut]:[])]) {
  try { await access(dest); throw Error('Choose a new report filename'); } catch(e) { if (e.code !== 'ENOENT') throw e; }
}
const z = await require('jszip').loadAsync(await readFile(new URL('project-input.zip',sourceDir)));
const original = await z.file('TinyFPGA-BX.kicad_pcb').async('nodebuffer');
assert.equal(sha(original),sourceHash);
const input = original.toString('utf8');
const zones = [...input.matchAll(/^  \(zone \(net \d+\) \(net_name ([^ )]+)\)[\s\S]*?^  \)\r?$/gm)];
assert.deepEqual(zones.map(z=>z[1]),['GND','+3V3','+1V2']);
const series = order => { let i=0; return input.replace(/^  \(zone \(net \d+\) \(net_name ([^ )]+)\)[\s\S]*?^  \)\r?$/gm,()=>zones[order[i++]][0]); };
assert.equal(series([0,1,2]),input);
let index=0;
const stamped = input.replace(/(^  \(zone [^\r\n]+\(tstamp )0\)/gm,(_s,prefix)=>prefix+(++index)+')');
assert.equal(index,3);
const variants=[['original',input],['distinct-timestamps',stamped],['power-first',series([1,2,0])]];

const temporary = await mkdtemp(path.join(tmpdir(),'ce-zone-import-'));
assert.equal(path.dirname(temporary),path.resolve(tmpdir()));
const client=connect('lceda-pro',90000);
let openWindows=0;
async function command(name,args) {
  const r=parseToolReply(await client.request('tools/call',{name:'lceda-pro.call',arguments:{path:name,input:args}}));
  assert.equal(r.ok,true);
  assert.equal(r.path,name);
  return r.data;
}

async function visible(project, action) {
  assert.ok(path.resolve(project).startsWith(temporary+path.sep));
  const before=await command('session.list',{});
  const opened=await command('open',{path:project,headless:false});
  openWindows++;
  assert.ok(opened.sessionId && !before.some(s=>s.sessionId===opened.sessionId));
  assert.ok(opened.headless===false && path.relative(project,opened.path)==='');
  async function check() {
    const row=(await command('session.list',{})).find(v=>v.sessionId===opened.sessionId);
    assert.ok(row?.headless===false && row.status==='alive' && path.relative(project,row.path)==='');
  }
  try {
    await check();
    await delay(1800);
    const invoke=(code,args={})=>invokeExternal(client,opened.sessionId,70000,code,args);
    return await action(invoke,opened.sessionId);
  } finally {
    await check();
    const end=await command('session.close',{session:opened.sessionId,destroy:true});
    assert.equal(end.sessionId,opened.sessionId);
    assert.equal(end.status,'closed');
    assert.ok(!(await command('session.list',{})).some(s=>s.sessionId===opened.sessionId && s.status==='alive'));
    openWindows--;
  }
}

async function pcbDocument(dir) {
  const entries=await readdir(dir,{recursive:true});
  const pcbs=entries.filter(f=>f.endsWith('.epcb2')), projects=entries.filter(f=>f.endsWith('.eprj3'));
  assert.equal(pcbs.length,1);
  assert.equal(projects.length,1);
  const bytes=await readFile(path.join(dir,pcbs[0]));
  const raw=bytes.toString('utf8');
  const pours=[], filled=[], records=[], ids=[];
  let inPcb=false;
  for (const line of raw.split(/\r?\n/).filter(Boolean)) {
    const i=line.indexOf('||');
    assert.ok(i>0);
    const h=JSON.parse(line.slice(0,i)), d=JSON.parse(line.slice(i+2,line.endsWith('|')?-1:undefined));
    if (h.type==='DOCHEAD') {
      inPcb=d.docType==='PCB';
      if(inPcb) ids.push(d.uuid);
    }
    if (inPcb && ['POUR','POURED'].includes(h.type)) records.push(line);
    if (inPcb && h.type==='POUR') pours.push({id:h.id,net:d.netName,layer:d.layerId,paths:d.path?.length});
    if (inPcb && h.type==='POURED') filled.push({id:h.id,count:d.pourFill?.length});
  }
  assert.equal(ids.length,1);
  assert.ok(pours.every(p=>p.paths>0) && filled.every(f=>f.count>0));
  assert.deepEqual(filled.map(f=>JSON.parse(f.id)).sort(),pours.map(p=>['POURED',p.id]).sort());
  return {project:path.join(dir,projects[0]),records,disk:{pcbId:ids[0],pcbBytes:bytes.length,
    pcbSha256:sha(bytes),pours,filled}};
}

async function coldRead(project) {
  return visible(project,async invoke=>{
    const data=await invoke(`let ps;
      for (let i=0;i<40&&!ps?.length;i++) {ps=await eda.dmt_Pcb.getAllPcbsInfo();if(!ps?.length)await new Promise(r=>setTimeout(r,250));}
      if(ps?.length!==1)throw Error('expected one imported PCB');
      const tab=await eda.dmt_EditorControl.openDocument(ps[0].uuid);
      if(!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab,18000)) throw Error('PCB not ready');
      const x=external.chatElectra,bridge=await x.bridgeInfo(), b=await x.inspectBoard({boardId:ps[0].uuid,limit:1});
      const pours=await eda.pcb_PrimitivePour.getAll();
      const rats=await eda.pcb_Document.getRatlines({limit:100});
      const state=await eda.pcb_Document.getCalculatingRatlineStatus();
      if(rats.hasMore||state!=='active')throw Error('incomplete ratline set');
      return {host:bridge.hostVersion,plugin:bridge.version,boardId:b.boardId,counts:b.counts,
          pours:pours.map(p=>({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer()})),
          rats:rats.items.map(r=>({net:r.net,startId:r.startId,endId:r.endId}))};`);
    return data;
  });
}

try {
  await initialize(client,'chatelectra-visible-zone-import');
  const seedDir=path.join(temporary,'seed');
  await mkdir(seedDir);
  const seed=await createFixtureProject(seedDir);
  const results=[], rawRecords={}, projects=[];
  const origin=await visible(seed.projectPath,async (invoke,session)=>{
    // Register this fixture-only import adapter inside the owned extension
    // host. Production board operations use the installed ChatElectra group.
    const group='chatElectraZoneStudy'+randomUUID().replaceAll('-','');
    let seedInfo;
    for (let i=0;i<40;i++) {
      seedInfo=await invoke('return {pcbs:(await eda.dmt_Pcb.getAllPcbsInfo()??[]).map(p=>p.uuid),host:eda.sys_Environment.getEditorCurrentVersion()};');
      if(seedInfo.pcbs.length) break;
      await delay(250);
    }
    assert.deepEqual(seedInfo.pcbs,[seed.pcbId]);
    await invoke(`eda.sys_ExternalApi.register(__CLI__.args.group,'importZoneBoard',async q=>{
      const bytes=Uint8Array.from(atob(q.file),c=>c.charCodeAt(0));
      const project=await eda.sys_FileManager.importProjectByProjectFile(new File([bytes],'TinyFPGA-BX.kicad_pcb'),'KiCad',
        {importOption:'ImportDocument',associate3DModel:false},{operation:'Offline Client Local Path',folderPath:q.folder});
      return {projectId:project?.uuid};
    });return {registered:true};`,{group});
    for (const [label,data] of variants) {
      const folder=path.join(temporary,label);
      await mkdir(folder);
      const sdk=await invoke('return await external.'+group+'.importZoneBoard(__CLI__.args);',
        {file:Buffer.from(data).toString('base64'),folder});
      assert.ok(sdk.projectId);
      const {project,records,disk}=await pcbDocument(folder);
      projects.push(project);
      rawRecords[label]=records;
      results.push({label,sha256:sha(data),sdk,disk});
      console.log(label,disk.pours,disk.filled);
    }
    return {session,mode:'visible',...seedInfo};
  });
  const archive=gzipSync(JSON.stringify(rawRecords));
  await writeFile(rawOut,archive,{flag:'wx'});
  const script=await readFile(fileURLToPath(import.meta.url),'utf8');
  await writeFile(out,JSON.stringify({sourceHash,scriptSha256Lf:sha(script.replaceAll('\r\n','\n')),origin,
    copperRecords:{file:path.basename(rawOut),sha256:sha(archive)},results},null,2)+'\n',{flag:'wx'});
  if (option) {
    const observations=[];
    for (const [i,project] of projects.entries()) {
      const row=results[i];
      try {
        const cold=await coldRead(project);
        assert.equal(cold.boardId,row.disk.pcbId);
        assert.deepEqual(cold.pours.map(p=>[p.id,p.layer,p.net]).sort(),row.disk.pours.map(p=>[p.id,p.layer,p.net]).sort());
        observations.push({label:row.label,status:'observed',cold});
      } catch(error) {
        observations.push({label:row.label,status:'unverified',reason:error.message});
      }
    }
    await writeFile(coldOut,JSON.stringify({reportSha256:sha(await readFile(out)),observations},null,2)+'\n',{flag:'wx'});
    if (observations.some(v=>v.status!=='observed')) process.exitCode=1;
  }
} finally {
  await client.close();
  if (openWindows===0 && path.dirname(path.resolve(temporary))===path.resolve(tmpdir())) {
    await rm(temporary,{recursive:true,force:true,maxRetries:4});
  }
}
