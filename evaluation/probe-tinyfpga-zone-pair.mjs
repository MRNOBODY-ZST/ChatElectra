// Runtime for probe_tinyfpga_zone_pair.py. Own only newly opened, visible projects
// under this trial's unique temporary directory.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {connect,initialize,invokeExternal,parseToolReply} from '../extension/scripts/official-mcp.mjs';
import {createFixtureProject} from '../extension/scripts/fixture-project.mjs';
import {violations} from '../extension/scripts/routing-benchmark.mjs';

const work=path.resolve(process.argv[2]), op=process.argv[3];
assert.ok(['create', 'cold', 'portable'].includes(op));
assert.equal(path.dirname(work),path.resolve(tmpdir()));
assert.ok(path.basename(work).startsWith('ce-tiny-zone-pair-'));
const cfg=JSON.parse(await readFile(path.join(work,'args.json'),'utf8'));
const client=connect('lceda-pro',90000);
const sessions=[];
async function command(name,args) {
  const reply=parseToolReply(await client.request('tools/call',{name:'lceda-pro.call',arguments:{path:name,input:args}}));
  assert.equal(reply.ok,true); assert.equal(reply.path,name);
  return reply.data;
}
async function visible(file,fn) {
  assert.ok(path.resolve(file).startsWith(work+path.sep));
  const before=await command('session.list',{});
  const opened=await command('open',{path:file,headless:false});
  assert.ok(opened.sessionId && before.every(s=>s.sessionId!==opened.sessionId));
  assert.ok(opened.headless===false && path.relative(file,opened.path)==='');
  const id=opened.sessionId;
  async function guard() {
    const s=(await command('session.list',{})).find(s=>s.sessionId===id);
    assert.ok(s?.status==='alive' && s.headless===false && path.relative(file,s.path)==='');
  }
  const invoke=(code,args={})=>invokeExternal(client,id,70000,code,args);
  const group='chatElectraPair'+randomUUID().replaceAll('-','');
  try {
    await guard(); await delay(1800);
    let owned;
    for(let n=0;n<40;n++) {
      owned=await invoke('const p=await eda.dmt_Project.getCurrentProjectInfo();return {project:p?.uuid,pcbs:(await eda.dmt_Pcb.getAllPcbsInfo()??[]).map(x=>x.uuid),sheets:(await eda.dmt_Schematic.getAllSchematicsInfo()??[]).map(x=>x.uuid)};');
      if(owned.project && (owned.pcbs.length || owned.sheets.length)) break;
      await delay(250);
    }
    assert.ok(owned.project && (owned.pcbs.length || owned.sheets.length));
    // The import API needs an extension context. Register each fixed study
    // operation in this window only, scoped to its observed project.
    const registered = new Map();
    async function call(name,body,args={}) {
      if (!registered.has(name)) {
        await invoke(`eda.sys_ExternalApi.register(__CLI__.args.group,'${name}',async q=>{
          if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==q.owner) throw Error('wrong study project');
          ${body}
        });return {registered:true};`,{group});
        registered.set(name, body);
      }
      assert.equal(registered.get(name), body);
      return invoke('return await external.'+group+'.'+name+'(__CLI__.args);',{...args,owner:owned.project});
    }
    sessions.push(id);
    return await fn({invoke,call,owned,id});
  } finally {
    await guard();
    const done=await command('session.close',{session:id,destroy:true});
    assert.equal(done.sessionId,id); assert.equal(done.status,'closed');
    assert.ok(!(await command('session.list',{})).some(s=>s.sessionId===id && s.status==='alive'));
  }
}

const importBody=`const bytes=Uint8Array.from(atob(q.payload),c=>c.charCodeAt(0));
  const p=await eda.sys_FileManager.importProjectByProjectFile(new File([bytes],q.name),'KiCad',
    {importOption:'ImportDocument',associate3DModel:false},q.target);
  if(!p?.uuid) throw Error('import did not create a project');return {project:p.uuid};`;

function pair(tree) {
  assert.equal(tree.schematics.length,1); assert.equal(tree.pcbs.length,1);
  const [sch]=tree.schematics,[pcb]=tree.pcbs;
  assert.equal(sch.pages.length,1); assert.equal(sch.pages[0].parent,sch.uuid);
  assert.equal(pcb.project,tree.project); assert.equal(sch.project,tree.project);
  return {project:tree.project,schematic:sch.uuid,page:sch.pages[0].uuid,pcb:pcb.uuid};
}
async function create() {
  const dir=path.join(work,'seed'),folder=path.join(work,'converted');
  await mkdir(dir); await mkdir(folder);
  const seed=await createFixtureProject(dir);
  const result=await visible(seed.projectPath,async ({call,owned})=>{
    assert.deepEqual(owned.pcbs,[seed.pcbId]);
    return call('importSheet',importBody,{name:'TinyFPGA-BX.kicad_sch',
      payload:(await readFile(path.join(work,'sheet'))).toString('base64'),target:{operation:'Offline Client Local Path',folderPath:folder}});
  });
  const files=(await readdir(folder,{recursive:true})).filter(f=>f.endsWith('.eprj3'));
  assert.equal(files.length,1); const project=path.join(folder,files[0]);
  const initial=await visible(project,async ({call,owned})=>{
    assert.equal(owned.project,result.project); assert.equal(owned.pcbs.length,0); assert.equal(owned.sheets.length,1);
    const tree=await call('initial',cfg.inventory);
    assert.equal(tree.pcbs.length,0);
    const added=await call('importPcb',importBody,{name:'TinyFPGA-BX.kicad_pcb',
      payload:(await readFile(path.join(work,'pcb'))).toString('base64'),target:{operation:'Existing Project',existingProjectUuid:tree.project}});
    assert.equal(added.project,tree.project);
    for(let i=0;i<40;i++) {
      const post=await call('postimport',cfg.inventory);
      if(post.pcbs.length===1) return post;
      await delay(250);
    }
    throw Error('existing-project PCB import did not become visible');
  });
  const attached=await visible(project,async ({call,owned})=>{
    assert.equal(owned.project,initial.project);
    const detached=await call('detached',cfg.inventory),q=pair(detached);
    assert.deepEqual(detached.schematics,initial.schematics);
    assert.ok(!detached.boards.some(b=>b.pcb===q.pcb));
    const board=await call('attach','return {name:await eda.dmt_Board.createBoard(q.schematic,q.pcb)};',q);
    const tree=await call('after',cfg.inventory);
    assert.ok(board.name);
    assert.deepEqual(tree.boards,[{name:board.name,schematic:q.schematic,pcb:q.pcb}]);
    for(const [name,target,api] of [['Sheet',q.page,'sch'],['Pcb',q.pcb,'pcb']]) {
      await call('save'+name,`const tab=await eda.dmt_EditorControl.openDocument(q.target);
        if(!tab||!await eda.dmt_EditorControl.waitForDocumentReady(tab,18000))throw Error('ready');
        const guard=async()=>{const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();
          if(a?.uuid!==q.target||a.tabId!==tab||a.parentProjectUuid!==q.owner)throw Error('save target changed');};
        await guard();if(!await eda.${api}_Document.save())throw Error('save failed');await guard();return {saved:true};`,{target});
    }
    return {detached,tree};
  });
  return {project:path.relative(work,project),initial,...attached,sessions};
}

async function readStage(file) {
  return visible(file,async ({id,invoke,call,owned})=>{
    const tree=await call('tree',cfg.inventory),q=pair(tree);
    assert.equal(owned.project,q.project); assert.equal(tree.boards.length,1);
    assert.equal(tree.boards[0].pcb,q.pcb); assert.equal(tree.boards[0].schematic,q.schematic);
    const sch=await call('schematic',cfg.focusPage+`
      const netlist=await eda.sch_Netlist.getNetlist('JLCEDA'),drc=await eda.sch_Drc.check(true,false,true);
      await guard();return {data:{netlist},drc};`,q);
    const pcb=await call('pcb',`const data=await (async()=>{${cfg.pcb}})();
      const drc=await eda.pcb_Drc.check(true,false,true), netlist=await eda.pcb_Net.getNetlist('JLCEDA');
      const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();
      if(a?.uuid!==q.pcb||a.parentProjectUuid!==q.project)throw Error('pcb changed');return {data,netlist,drc};`,q);
    const bridge=await invoke('return await external.chatElectra.bridgeInfo();');
    const board=await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId:q.pcb,limit:1});
    assert.equal(board.boardId,q.pcb); assert.equal(board.projectId,q.project);
    const native=await call('copper',`const guard=async()=>{const a=await eda.dmt_SelectControl.getCurrentDocumentInfo();
      if(a?.uuid!==q.pcb||a.parentProjectUuid!==q.project)throw Error('copper target changed');};
      await guard();const frames=await eda.pcb_PrimitivePour.getAll(),all=await eda.pcb_PrimitivePoured.getAll(),pours=[];
      for(const p of frames){const f=await p.getCopperRegion();pours.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),
        linked:f?{id:f.getState_PrimitiveId(),parent:f.getState_PourPrimitiveId(),layer:f.getState_Layer(),count:f.getState_PourFills().length}:null});}
      const ratlineCalculation=await eda.pcb_Document.getCalculatingRatlineStatus(),r=await eda.pcb_Document.getRatlines({limit:100});
      if(ratlineCalculation!=='active'||r.hasMore||!Array.isArray(r.items))throw Error('incomplete ratline read');
      const targets=[];for(const c of await eda.pcb_PrimitiveComponent.getAll()){
        if(c.getState_Designator()!=='U1')continue;
        for(const p of await c.getAllPins())if(['C6','C8','H8'].includes(p.getState_PadNumber()))
          targets.push({ref:'U1',pin:p.getState_PadNumber(),id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),x:p.getState_X(),y:p.getState_Y()});}
      await guard();return {pours,globalFills:all.map(f=>({id:f.getState_PrimitiveId(),parent:f.getState_PourPrimitiveId(),layer:f.getState_Layer(),
        count:f.getState_PourFills().length})),rats:r.items,ratlineCalculation,targets};`,q);
    const drc=(await violations(invoke,q.pcb)).map(JSON.parse);
    return {session:id,mode:'visible',tree,binding:q,electrical:{sch,pcb},native:{...native,boardId:q.pcb,
      projectId:q.project,counts:board.counts,copperLayers:board.copperLayers,host:bridge.hostVersion,plugin:bridge.version,drc}};
  });
}
try {
  await initialize(client,'chatelectra-visible-tinyfpga-zone-pair');
  const data=op==='create'?await create():await readStage(path.join(work,cfg.project));
  await writeFile(path.join(work,op+'.json'),JSON.stringify(data),{flag:'wx'});
} finally {await client.close();}
