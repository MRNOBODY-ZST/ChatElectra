import { readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';

const configPath = path.resolve(process.argv[2]);
const relative = path.relative(tmpdir(), path.dirname(configPath));
if (path.isAbsolute(relative) || relative.includes(path.sep) || !relative.startsWith('ce-holdout-native-')) {
  throw Error('Expected a private holdout project directory');
}
const {session, boardId, net, layer, gap, requestId} = JSON.parse(await readFile(configPath, 'utf8'));
if (net !== 'ENCODER_A' || layer !== 1 || gap.net !== net || gap.layer !== layer ||
    !requestId.startsWith('qwiic-refill-')) throw Error('Unexpected experimental target');
const client = connect('lceda-pro', 45_000);
const call = (name, args) => invokeExternal(client, session, 45_000,
  `return await external.chatElectra.${name}(__CLI__.args);`, args);
try {
  await initialize(client, 'chatelectra-qwiic-prospective-refill');
  const bridge = await call('bridgeInfo', {});
  const board = await call('inspectBoard', {boardId,limit:1});
  if (bridge.unit !== 'mil' || bridge.version !== '0.6.1' || board.boardId !== boardId) throw Error('Unexpected board/bridge');
  const rules = await call('inspectNetRules', {boardId, net});
  const points = [gap.rat.start, gap.rat.end], widthMil = gap.widthMil;
  const x = points.map(p=>p.x), y = points.map(p=>p.y);
  const bbox = {left:Math.min(...x)-20, right:Math.max(...x)+20, bottom:Math.min(...y)-20, top:Math.max(...y)+20};
  const region = await call('inspectRegion', {boardId,bbox,layers:[1],includePourState:true,limit:100});
  const diagnosis = await call('diagnoseConnection', {boardId,net,layer,widthMil,marginMil:20,clearanceMil:10,limit:100});
  if (region.hasMore || diagnosis.probe?.hasMore) throw Error('Incomplete obstacle inventory');
  // The poured gap is already occupied. This speculative Board copy can be graded only after a refill and reopen.
  const receipt = await call('routePathCopy', {boardId,net,layer,widthMil,points,requestId,copyScope:'board-with-schematic'});
  console.log(JSON.stringify({rules,region,diagnosis,receipt}));
} finally {
  await client.close();
}
