import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { captureCopper } from './bmp280-export-copper.mjs';
import { normalizedRecordSha256 } from './copper-inventory.mjs';
import { nativeRecords } from './native-records.mjs';

export async function checkpoint(invoke, boardId) {
  const result = await invoke(`
    const first = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (first?.documentType !== 3 || first.uuid !== __CLI__.args.boardId || !first.tabId) throw Error('wrong active PCB');
    const source = await eda.sys_FileManager.getDocumentSource();
    const last = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (last?.uuid !== first.uuid || last.tabId !== first.tabId || last.parentProjectUuid !== first.parentProjectUuid ||
        last.documentType !== 3) throw Error('PCB changed during source read');
    return {boardId:last.uuid,projectId:last.parentProjectUuid,tabId:last.tabId,source};
  `, {boardId});
  if (result.boardId !== boardId || typeof result.source !== 'string') throw Error('missing checkpoint or wrong PCB');
  const records = nativeRecords(result.source, boardId);
  return {records, projectId:result.projectId, tabId:result.tabId,
    identity: {boardId: result.boardId, designSha256: normalizedRecordSha256(records)}};
}

export async function readActiveCopper(invoke, {session, boardId, traceId, traceNet, pourNet, additionalPourNets=[]}) {
  if (!Array.isArray(additionalPourNets)||![session, boardId, traceId, traceNet, pourNet,...additionalPourNets].every(v => typeof v === 'string' && v.trim()===v && v) ||
      new Set([traceNet,pourNet,...additionalPourNets]).size!==additionalPourNets.length+2) {
    throw Error('a session, board, trace ID and two distinct nets are required');
  }
  const bridge = await invoke('return await external.chatElectra.bridgeInfo();');
  if (bridge.protocolVersion !== 1 || bridge.unit !== 'mil') throw Error('unknown bridge protocol or units');
  const board = await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);', {boardId, limit: 1});
  if (board.boardId !== boardId || !board.projectId) throw Error('active board or project could not be identified');
  const before = await checkpoint(invoke, boardId);
  const {inventoryWindow, ...capture} = await captureCopper({native: invoke, id: boardId, lineId: traceId, traceNet, pourNet, additionalPourNets,
    records: before.records, read: {normalizedRecordSha256: before.identity.designSha256}, verifyInventoryWindow: true});
  const after = await checkpoint(invoke, boardId);
  if (after.identity.designSha256 !== before.identity.designSha256) throw Error('design changed during capture');
  return {...capture, unit: 'mil', sessionId: session, projectId: board.projectId, traceNet, pourNet,...(additionalPourNets.length?{additionalPourNets}:{}),
    observedFillInventorySha256: inventoryWindow.start,
    bridge: {version: bridge.version, host: bridge.hostVersion}, captureStart: {...before.identity, fillInventorySha256: inventoryWindow.start},
    captureEnd: {...after.identity, fillInventorySha256: inventoryWindow.end}};
}

async function main() {
  const request = JSON.parse(readFileSync(0, 'utf8'));
  const timeout = 45_000;
  const client = connect('lceda-pro', timeout);
  try {
    await initialize(client, 'chatelectra-pour-clearance');
    const invoke = (code, args) => invokeExternal(client, request.session, timeout, code, args);
    process.stdout.write(JSON.stringify(await readActiveCopper(invoke, request)));
  } finally {
    await client.close();
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.error(error.message); process.exitCode = 1; });
}
