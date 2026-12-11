import {readFileSync} from 'node:fs';
import {connect, initialize, invokeExternal} from './official-mcp.mjs';

const {session, apply, fields} = JSON.parse(readFileSync(0,'utf8'));
const client = connect('lceda-pro',120000);
try {
  await initialize(client,'chatelectra-refill');
  const info = await invokeExternal(client,session,30000,'return await external.chatElectra.bridgeInfo();',{});
  if (!info.capabilities?.pairedCopyBottomRefill) throw Error('当前会话需要启用带配对副本重铺功能的 ChatElectra 插件。');
  const result = await invokeExternal(client,session,120000,apply
    ? 'return await external.chatElectra.applyRouteCopyRefill(__CLI__.args);'
    : 'return await external.chatElectra.previewRouteCopyRefill(__CLI__.args);', fields);
  if (result.boardId !== fields.boardId || result.sourceBoardId !== fields.routeReceipt.sourceBoardId ||
      result.routeRequestId !== fields.routeReceipt.requestId || (apply && result.requestId !== fields.requestId)) {
    throw Error('宿主返回了其他副本或请求的回执。');
  }
  console.log(JSON.stringify(result));
} finally {
  await client.close();
}
