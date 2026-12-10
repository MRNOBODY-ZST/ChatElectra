import { readFileSync } from 'node:fs';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';

// Both reads run in one official MCP invocation in the caller's chosen session.
const { session, boardId } = JSON.parse(readFileSync(0, 'utf8'));
const client = connect('lceda-pro', 30000);
try {
  await initialize(client, 'chatelectra-active-board');
  const result = await invokeExternal(client, session, 30000, `
    const bridge = await external.chatElectra.bridgeInfo();
    if (bridge.namespace !== 'chatElectra' || bridge.protocolVersion !== 1 || bridge.unit !== 'mil' ||
        !bridge.tools?.includes('inspectBoard')) throw Error('Unsupported ChatElectra bridge');
    const board = await external.chatElectra.inspectBoard(__CLI__.args);
    return {boardId:board.boardId, projectId:board.projectId, boardName:board.boardName,
      unit:board.unit, counts:board.counts, copperLayers:board.copperLayers, capturedAt:board.capturedAt,
      bridgeVersion:bridge.version, hostVersion:board.hostVersion, capabilities:bridge.capabilities};
  `, { limit: 1, ...(boardId === undefined ? {} : {boardId}) });
  if (!result.boardId || (boardId !== undefined && result.boardId !== boardId) || !result.projectId ||
      result.unit !== 'mil' || !Number.isSafeInteger(result.counts?.components) || !result.copperLayers?.length) {
    throw Error('Incomplete or unexpected active PCB');
  }
  console.log(JSON.stringify(result));
} finally {
  await client.close();
}
