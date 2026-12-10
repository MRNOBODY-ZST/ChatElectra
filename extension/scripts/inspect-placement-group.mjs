import { readFileSync } from 'node:fs';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';

async function readPlacement({boardId, refs}) {
  const current = async () => (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid;
  if (await current() !== boardId) throw Error('The bound PCB is no longer active');
  const all = await eda.pcb_PrimitiveComponent.getAll();
  const selected = [];
  for (const ref of refs) {
    const matches = all.filter(c => c.getState_Designator() === ref);
    if (matches.length !== 1) throw Error('Missing or ambiguous reference: ' + ref);
    const c = matches[0], id = c.getState_PrimitiveId();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    selected.push({ref,id,x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),locked:c.getState_PrimitiveLock(),
      pins:pins.map(p => ({number:p.getState_PadNumber(),net:p.getState_Net(),x:p.getState_X(),y:p.getState_Y()}))});
  }
  if (await current() !== boardId) throw Error('The active PCB changed during inspection');
  return {boardId,unit:'mil',axes:{positiveX:'right',positiveY:'up'},components:selected};
}

const {session,boardId,refs}=JSON.parse(readFileSync(0,'utf8'));
if (![session,boardId].every(s=>typeof s==='string' && s.trim()) || !Array.isArray(refs) ||
    refs.length<1 || refs.length>32 || !refs.every(r=>typeof r==='string' && r.trim()) ||
    new Set(refs).size!==refs.length) throw Error('Expected session, board UUID and distinct component designators');
const client=connect('lceda-pro',45000);
try {
  await initialize(client,'chatelectra-inspect-placement');
  const invoke=(code,args)=>invokeExternal(client,session,45000,code,args);
  const info=await invoke('return await external.chatElectra.bridgeInfo();',{});
  const board=await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId,limit:1});
  if (info.unit!=='mil' || board.boardId!==boardId) throw Error('Unexpected bridge unit or board identity');
  const result=await invoke('return await ('+readPlacement.toString()+')(__CLI__.args);',{boardId,refs});
  console.log(JSON.stringify(result));
} finally { await client.close(); }
