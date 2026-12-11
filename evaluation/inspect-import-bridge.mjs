import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { runCli } from '../extension/scripts/fixture-project.mjs';
import { activateBridge } from '../extension/scripts/routing-benchmark.mjs';

const { directory, session, boardId } = JSON.parse(await readFile(process.argv[2], 'utf8'));
const client = connect('lceda-pro', 45000);
try {
  await initialize(client, 'chatelectra-holdout-readback');
  const invoke = (code, args = {}) => invokeExternal(client, session, 45000, code, args);
  const native = async (code) => {
    const file = path.join(directory, 'activate.js');
    await writeFile(file, code);
    return runCli('lceda-pro', 'invoke', '--session', session, '--code-file', file, '--timeout', '45000');
  };
  const bridge = await activateBridge(invoke, native);
  const board = await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);', { boardId, limit: 1 });
  if (board.boardId !== boardId || board.unit !== 'mil') throw Error('unexpected board identity or units');
  console.log(JSON.stringify({ ...bridge, boardId, counts: board.counts }));
} finally {
  await client.close();
}
