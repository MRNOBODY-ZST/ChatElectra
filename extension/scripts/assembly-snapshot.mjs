import { writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { readSourceRevision } from './plan-selected-net.mjs';

export async function assemblySnapshot(invoke, boardId) {
  const bridge=await invoke('return await external.chatElectra.bridgeInfo();',{});
  const board=await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId,limit:1});
  if (board.boardId!==boardId || board.unit!=='mil' || bridge.protocolVersion!==1) throw Error('Unexpected board or units');
  const revision=(await readSourceRevision(invoke,boardId,'')).revision;
  const detail=await invoke(`const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if(doc.uuid!==__CLI__.args.boardId) throw Error('Board changed');
    const components=[],nonPlatedRoundHolesMil=[];
    function readHole(pad) {
      const hole=pad.getState_Hole();
      if(!hole) return;
      const plated=pad.getState_Metallization();
      if(plated===true) return;
      if(plated!==false || hole[0]!=='ROUND' || !(hole[1]>0)) throw Error('Unsupported drilled pad');
      nonPlatedRoundHolesMil.push([pad.getState_X(),pad.getState_Y(),hole[1]]);
    }
    const parts=await eda.pcb_PrimitiveComponent.getAll();
    for(const p of parts) {
      components.push({designator:p.getState_Designator(),layer:p.getState_Layer(),rotation:p.getState_Rotation(),x:p.getState_X(),y:p.getState_Y()});
      for(const pad of await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(p.getState_PrimitiveId())) readHole(pad);
    }
    for(const pad of await eda.pcb_PrimitivePad.getAll()) readHole(pad);
    return {components,nonPlatedRoundHolesMil};`,{boardId});
  if ((await readSourceRevision(invoke,boardId,'')).revision!==revision ||
      detail.components.length!==board.counts.components) throw Error('Assembly readback changed');
  return {schema:'chatelectra.assembly/1',unit:'mil',projectId:board.projectId,boardId,revision,
    copperLayerIds:board.copperLayers.map(layer=>layer.id).sort((a,b)=>a-b),...detail};
}

async function main() {
  const {values}=parseArgs({options:{session:{type:'string'},board:{type:'string'},out:{type:'string'}}});
  if (!values.session || !values.board || !values.out) throw Error('Provide --session ID --board UUID --out NEW.json');
  const client=connect('lceda-pro',45000);
  try {
    await initialize(client,'chatelectra-manufacturing');
    const result=await assemblySnapshot((code,args)=>invokeExternal(client,values.session,45000,code,args),values.board);
    await writeFile(values.out,JSON.stringify(result,null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({boardId:result.boardId,components:result.components.length,out:values.out}));
  } finally { await client.close(); }
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  main().catch(err=>{console.error(err.message);process.exitCode=1;});
}
