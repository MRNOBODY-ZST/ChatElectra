import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { readFileSync } from 'node:fs';
const input=JSON.parse(readFileSync(0,'utf8'));
const {session,boardId,net,cursor,ratlineCursor}=input;
if (![session,boardId,net].every(s=>typeof s==='string' && s.trim())) throw Error('Expected session, board and net');
const client=connect('lceda-pro',45000);
try {
  await initialize(client,'chatelectra-workbench-inspect');
  const result=await invokeExternal(client,session,45000,'return await external.chatElectra.inspectNet(__CLI__.args);',
    {boardId,net,limit:100,cursor,ratlineCursor});
  if (result.boardId!==boardId || result.net!==net) throw Error('Unexpected board or net');
  console.log(JSON.stringify(result));
} finally {await client.close();}
