import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { proveLockedBarrier } from './enclosure-proof.mjs';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';

// Runs in the official LCEDA session. Only the two bound nets leave the editor.
export async function readEnclosureGeometry({boardId, targetNet, guardNet}) {
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (doc?.documentType !== 3 || doc.uuid !== boardId || !doc.tabId) throw Error('wrong-active-pcb');
  const [stack, layerCount, target, rats, ratlineState, guard] = await Promise.all([
    eda.pcb_Layer.getAllLayers(),
    eda.pcb_Layer.getTheNumberOfCopperLayers(),
    eda.pcb_Primitive.findPrimitives({net:targetNet, limit:3}),
    eda.pcb_Document.getRatlines({net:targetNet, limit:2}),
    eda.pcb_Document.getCalculatingRatlineStatus(),
    eda.pcb_PrimitiveLine.getAll(guardNet, undefined, true),
  ]);
  const layers = stack.filter(l => l.layerStatus !== 0 && (l.type === 'SIGNAL' || l.type === 'PLANE'))
    .map(l => l.id).sort((a,b) => a-b);
  if (!Number.isSafeInteger(layerCount) || layerCount < 2 || layers.length !== layerCount ||
      new Set(layers).size !== layerCount || !layers.includes(1) || !layers.includes(2) ||
      !layers.every(id => Number.isSafeInteger(id) && id > 0)) throw Error('incomplete-physical-copper-stack');
  if (target.hasMore !== false || target.items.length !== 2 ||
      !target.items.every(p => p.type === 'Pad' && p.net === targetNet && layers.includes(p.layerId))) {
    throw Error('requires-two-pads-without-other-target-geometry');
  }
  if (ratlineState !== 'active' || rats.hasMore !== false || rats.items.length !== 1 ||
      rats.items[0].net !== targetNet) throw Error('requires-one-active-target-ratline');
  const rat = rats.items[0];
  if (![rat.primitiveId,rat.startId,rat.endId].every(v => typeof v === 'string' && v) ||
      rat.startId === rat.endId) throw Error('invalid-ratline-identity');
  const pads = [rat.startId,rat.endId].map((id,i) => {
    const pad = target.items.find(p => p.primitiveId === id);
    const end = i ? rat.end : rat.start;
    if (!pad || !end || !pad.bbox) throw Error('ratline-does-not-identify-both-target-pads');
    const {x,y} = end;
    const {left,bottom,right,top} = pad.bbox;
    if (![x,y,left,right,bottom,top].every(v => Number.isFinite(v) && Math.abs(v) <= 1e8) ||
        !(left < right && bottom < top && x >= left && x <= right && y >= bottom && y <= top)) {
      throw Error('missing-pad-extent-or-anchor-outside-pad-bounds');
    }
    // The entire SDK bounding box fits in this disk, for any rotated pad shape.
    // Outward integer rounding and the L1 bound prevent underestimating its extent.
    const dx = Math.max(Math.ceil(right)-Math.floor(x), Math.ceil(x)-Math.floor(left));
    const dy = Math.max(Math.ceil(top)-Math.floor(y), Math.ceil(y)-Math.floor(bottom));
    return {id, net:targetNet, layer:pad.layerId, center:[x,y], radius:dx+dy, bbox:{left,bottom,right,top}};
  });
  if (guard.length > 4096) throw Error('locked-line-observation-budget-exhausted');
  const lines = guard.map(l => ({
    id:l.getState_PrimitiveId(), net:l.getState_Net(), layer:l.getState_Layer(), locked:l.getState_PrimitiveLock(),
    width:l.getState_LineWidth(), a:[l.getState_StartX(),l.getState_StartY()], b:[l.getState_EndX(),l.getState_EndY()],
  })).filter(l => layers.includes(l.layer)).sort((a,b) => a.id.localeCompare(b.id));
  if (!lines.every(l => l.net === guardNet && l.locked === true)) throw Error('unexpected-guard-query-result');
  const after = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (after?.uuid !== boardId || after.documentType !== 3 || after.tabId !== doc.tabId ||
      after.parentProjectUuid !== doc.parentProjectUuid) throw Error('active-pcb-changed-during-read');
  return {boardId, tabId:doc.tabId, projectId:doc.parentProjectUuid, target:targetNet, guard:guardNet, layers,
    ratline:{id:rat.primitiveId,startId:rat.startId,endId:rat.endId}, pads, lines};
}

export async function inspectLockedEnclosure(invoke, {boardId, targetNet, guardNet}) {
  const context = {boardId, targetNet, guardNet, unit:'mil'};
  try {
    if (![boardId,targetNet,guardNet].every(s => typeof s === 'string' && s.trim() && s.trim() === s) ||
        targetNet === guardNet) throw Error('requires-board-and-two-distinct-nets');
    const info = await invoke('return await external.chatElectra.bridgeInfo();', {});
    const board = await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);', {boardId,limit:1});
    if (info.unit !== 'mil' || board.unit !== 'mil' || board.boardId !== boardId || !board.projectId) {
      throw Error('unbound-board-or-units');
    }
    const read = () => invoke('return await ('+readEnclosureGeometry.toString()+')(__CLI__.args);',
      {boardId,targetNet,guardNet});
    const before = await read();
    const after = await read();
    if (before.boardId !== boardId || before.target !== targetNet || before.guard !== guardNet ||
        (before.projectId && board.projectId !== before.projectId) ||
        JSON.stringify(board.copperLayers.map(l=>l.id).sort((a,b)=>a-b)) !== JSON.stringify(before.layers)) {
      throw Error('board-layer-or-net-identity-mismatch');
    }
    const raw = JSON.stringify(before);
    if (JSON.stringify(after) !== raw) throw Error('enclosure-geometry-changed-during-reads');
    const geometrySha256 = createHash('sha256').update(raw).digest('hex');
    const proof = proveLockedBarrier(before);
    return {...context, ...proof, geometrySha256, layers:before.layers, ratline:before.ratline,
      padBounds:before.pads.map(({id,layer,bbox})=>({id,layer,bbox})), observedGuardLineCount:before.lines.length};
  } catch (error) {
    return {...context, status:'unknown', reason:error.message};
  }
}

async function main() {
  const args = JSON.parse(readFileSync(0,'utf8'));
  if (typeof args.session !== 'string' || !args.session.trim()) throw Error('missing-session');
  const client = connect('lceda-pro', 45_000);
  try {
    await initialize(client,'chatelectra-locked-enclosure');
    const result = await inspectLockedEnclosure((code,p) => invokeExternal(client,args.session,45_000,code,p),args);
    console.log(JSON.stringify(result));
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.log(JSON.stringify({status:'unknown',reason:error.message})); process.exitCode=1; });
}
