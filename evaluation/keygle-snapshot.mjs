// Read the package-converted native project only through its own bound hidden
// session. This entry does not accept a reference segment or call the router.
import {readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {normalizedRecordSha256} from './copper-inventory.mjs';
import {nativeRecords} from './native-records.mjs';
import {runCli} from '../extension/scripts/fixture-project.mjs';
import {activateBridge,focus,violations} from '../extension/scripts/routing-benchmark.mjs';
import {connect,initialize,invokeExternal} from '../extension/scripts/official-mcp.mjs';

const cfg=JSON.parse(await readFile(process.argv[2],'utf8'));
const root=path.relative(tmpdir(),cfg.work);
if(path.isAbsolute(root)||root.includes(path.sep)||!root.startsWith('ce-keygle-')) throw Error('unexpected native fixture');
const client=connect('lceda-pro',45000);
const native=async(code,args={})=>{
  const file=path.join(cfg.work,'keygle-read.js');
  await writeFile(file,code);
  return runCli('lceda-pro','invoke','--session',cfg.session,'--code-file',file,'--args',JSON.stringify(args),'--timeout','45000');
};
const invoke=(code,args={})=>invokeExternal(client,cfg.session,45000,code,args);
const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
const canonical=v=>JSON.stringify(v,(_,x)=>x && typeof x==='object'&&!Array.isArray(x)
  ? Object.fromEntries(Object.keys(x).sort().map(k=>[k,x[k]])):x);
const sha=v=>createHash('sha256').update(canonical(v)).digest('hex');
try {
  await initialize(client,'chatelectra-native-keygle-preflight');
  let pcbs=[];
  for(let i=0;i<40&&!pcbs.length;i++){
    pcbs=await native('return (await eda.dmt_Pcb.getAllPcbsInfo()) || [];');
    if(!pcbs.length)await new Promise(r=>setTimeout(r,250));
  }
  const selected=cfg.wantedBoardId?pcbs.find(p=>p.uuid===cfg.wantedBoardId):pcbs.length===1?pcbs[0]:null;
  if(!selected)throw Error('cannot identify intended converted PCB; got '+pcbs.length);
  const id=selected.uuid;
  await focus(native,id);
  const bridge=await activateBridge(invoke,native);
  const board=await call('inspectBoard',{boardId:id,limit:100});
  const live=await native(`
    const guard=async()=>{if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==__CLI__.args.id)throw Error('wrong preflight PCB');};
    await guard();
    const [names,layers,comp,lines,vias,standalone,rules,assignments,pairs,equal,padGroups,diff,sch]=await Promise.all([
      eda.pcb_Net.getAllNetsName(),eda.pcb_Layer.getAllLayers(),eda.pcb_PrimitiveComponent.getAll(),
      eda.pcb_PrimitiveLine.getAll(),eda.pcb_PrimitiveVia.getAll(),eda.pcb_PrimitivePad.getAll(),
      eda.pcb_Drc.getCurrentRuleConfiguration(),eda.pcb_Drc.getNetRules(),eda.pcb_Drc.getNetByNetRules(),
      eda.pcb_Drc.getAllEqualLengthNetGroups(),eda.pcb_Drc.getAllPadPairGroups(),eda.pcb_Drc.getAllDifferentialPairs(),
      eda.dmt_Schematic.getAllSchematicsInfo()]);
    const pad=(p,ref)=>({id:p.getState_PrimitiveId(),ref,number:p.getState_PadNumber(),net:p.getState_Net(),
      x:p.getState_X(),y:p.getState_Y(),layer:p.getState_Layer()});
    const pins=[];
    for(const c of comp)for(const p of (await c.getAllPins()))pins.push(pad(p,c.getState_Designator()));
    const status=await eda.pcb_Document.getCalculatingRatlineStatus();
    if(status!=='active')throw Error('ratline calculation unavailable');
    const rats=[],seen=new Set();let cursor,total;
    for(;;){
      const p=await eda.pcb_Document.getRatlines({limit:100,cursor});
      if(total!==undefined && p.total!==total)throw Error('ratline page total changed');
      total=p.total;rats.push(...p.items);
      if(p.hasMore===false)break;
      if(!p.nextCursor||seen.has(p.nextCursor)||seen.size>100)throw Error('invalid ratline cursor');
      seen.add(p.nextCursor);cursor=p.nextCursor;
    }
    if((total!==undefined&&rats.length!==total)||new Set(rats.map(r=>r.primitiveId)).size!==rats.length)throw Error('incomplete ratline inventory');
    await guard();
    return {names,layers:layers.map(l=>({id:l.id, name:l.name,type:l.type,layerStatus:l.layerStatus})),rats,ruleData:{rules,assignments,pairs,equal,padGroups,diff},
      schematicIds:sch.map(s=>s.uuid),designators:comp.map(c=>c.getState_Designator()).sort(),pins,
      standalone:standalone.map(p=>pad(p,null)),ratlineCalculation:status,
      lines:lines.map(l=>({id:l.getState_PrimitiveId(),net:l.getState_Net(),layer:l.getState_Layer(),a:[l.getState_StartX(),l.getState_StartY()],
        b:[l.getState_EndX(),l.getState_EndY()],width:l.getState_LineWidth(),locked:l.getState_PrimitiveLock()})),
      vias:vias.map(v=>({id:v.getState_PrimitiveId(),net:v.getState_Net(),x:v.getState_X(),y:v.getState_Y()}))};`,{id});
  const raw=await native('return await eda.sys_FileManager.getDocumentSource();');
  const records=nativeRecords(raw,id);
  const projectLinks=await native(`
    const info=await eda.dmt_Pcb.getPcbInfo(__CLI__.args.id);
    if(info?.uuid!==__CLI__.args.id || !await eda.dmt_Project.waitForReady(info.parentProjectUuid))throw Error('project binding unavailable');
    const boards=await eda.dmt_Board.getAllBoardsInfo();
    const sch=await eda.dmt_Schematic.getAllSchematicsInfo();
    return {pcb:info.uuid,project:info.parentProjectUuid,parentBoardName:info.parentBoardName??null,
      boards:boards.map(b=>({name:b.name,project:b.parentProjectUuid,pcb:b.pcb?.uuid??null,schematic:b.schematic?.uuid??null})),
      schematics:sch.map(s=>({uuid:s.uuid,project:s.parentProjectUuid,parentBoardName:s.parentBoardName??null,
        pages:s.page.map(p=>({uuid:p.uuid,parentSchematicUuid:p.parentSchematicUuid}))}))};`,{id});
  const byType={},recordHashes={};
  for(const [k,data] of records){
    const type=JSON.parse(k).type;
    byType[type]=(byType[type]??0)+1;recordHashes[k]=sha(data);
  }
  const netRules={};
  for(const net of cfg.nets) netRules[net]=await call('inspectNetRules',{boardId:id,net});
  const drc=(await violations(invoke,id)).map(JSON.parse);
  const ruleHash=sha(live.ruleData);
  console.log(JSON.stringify({bridge,boardId:id,boardTitle:selected.name??selected.title,board,
    normalizedRecordCount:records.size,normalizedRecordSha256:normalizedRecordSha256(records),projectLinks,byType,recordHashes,ruleHash,netRules,drc,...live}));
} finally {await client.close();}
