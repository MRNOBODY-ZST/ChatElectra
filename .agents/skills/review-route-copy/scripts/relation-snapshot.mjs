import { open, readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from '../../../../extension/scripts/official-mcp.mjs';
import { readProjectLinks } from '../../../../extension/scripts/project-schematic-links.mjs';

const text = value => typeof value === 'string' && value.trim() === value && value.length > 0;

async function main(args) {
  if (!args || args.command === '--help' || args.command === '-h') {
    console.log('relation-snapshot.mjs capture --session ID --board UUID --out new.json');
    return;
  }
  if (args.command !== 'capture') throw Error('请选择 capture。');
  if (![args.session,args.board,args.out].every(text)) throw Error('缺少 session / board / out 参数。');
  const client = connect('lceda-pro', 120000);
  try {
    await initialize(client, 'chatelectra-review-route-relations');
    const invoke = (code, input) => invokeExternal(client, args.session, 120000, code, input);
    const board = await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',
      {boardId:args.board, limit:1});
    if (board.boardId !== args.board || !text(board.projectId)) throw Error('无法绑定 PCB 工程。');
    const before = await readProjectLinks(invoke, args.board, board.projectId);
    const after = await readProjectLinks(invoke, args.board, board.projectId);
    if (JSON.stringify(before) !== JSON.stringify(after)) throw Error('板关系在读取期间发生变化。');
    const report = {format:'chatelectra-project-links-v1', session:args.session, boardId:args.board,
      projectId:board.projectId, before, after};
    const file = await open(args.out, 'wx');
    try { await file.writeFile(JSON.stringify(report,null,2)+'\n'); } finally { await file.close(); }
    console.log(JSON.stringify({file:args.out, boardId:args.board, projectId:board.projectId}));
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const [command,...rest] = process.argv.slice(2);
  const {values} = parseArgs({args:rest, options:{session:{type:'string'},board:{type:'string'},out:{type:'string'}}});
  main({command,...values}).catch(error => { console.error(error.message); process.exitCode=1; });
}
