import { writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { readSourceRevision } from './plan-selected-net.mjs';

export async function captureRegionSnapshot({ invoke, boardId, bounds }) {
  if (!boardId || !bounds || !['left','right','bottom','top'].every(k => Number.isFinite(bounds[k])) ||
      bounds.left >= bounds.right || bounds.bottom >= bounds.top) throw Error('需要源板 UUID 与有效 mil 矩形。');
  const call = (name,args) => invoke('return await external.chatElectra.'+name+'(__CLI__.args);', args);
  const bridge = await call('bridgeInfo',{});
  if (bridge.protocolVersion !== 1 || bridge.unit !== 'mil') throw Error('不支持当前宿主单位或桥接协议。');
  const board = await call('inspectBoard',{boardId,limit:1});
  if (board.boardId !== boardId || !board.projectId) throw Error('无法确定工程或板身份。');
  // The digest covers the entire board and all rule groups even without a named target.
  const {revision} = await readSourceRevision(invoke,boardId,'');
  const objects=[], ids=new Set(), cursors=new Set();
  let cursor, pages=0;
  do {
    const page = await call('inspectRegion',{boardId,bbox:bounds,limit:100,cursor});
    if (page.boardId !== boardId || page.unit !== 'mil' || !Array.isArray(page.items)) throw Error('区域身份或返回单位不匹配。');
    for (const item of page.items) {
      if (typeof item.id !== 'string' || !item.id || ids.has(item.id)) throw Error('宿主返回遗漏身份或重复 ID。');
      ids.add(item.id); objects.push(item);
    }
    pages++;
    if (page.hasMore === false) break;
    if (page.hasMore !== true || !page.nextCursor || cursors.has(page.nextCursor)) throw Error('区域续页无效。');
    if (pages >= 1000) throw Error('区域超过十万对象；请缩小窗口。');
    cursor=page.nextCursor; cursors.add(cursor);
  } while (true);
  if ((await readSourceRevision(invoke,boardId,'')).revision !== revision) throw Error('STALE_BASELINE 采集中工程发生变化。');
  return {schema:'chatelectra.region/1',unit:'mil',coordinateFrame:'native-board',projectId:board.projectId,
    boardId,revision,bounds,hostVersion:bridge.hostVersion,bridgeVersion:bridge.version,layers:board.copperLayers,
    pages,objects:objects.sort((a,b)=>a.id.localeCompare(b.id))};
}
async function main() {
  const {values:v}=parseArgs({options:{session:{type:'string'},board:{type:'string'},bounds:{type:'string'},out:{type:'string'},help:{type:'boolean'}}});
  if (v.help) {console.log('node extension/scripts/board-snapshot.mjs --session ID --board UUID --bounds left,bottom,right,top --out NEW.json');return;}
  const coordinates=v.bounds?.split(',');
  if (!v.out || !v.session || coordinates?.length!==4 || coordinates.some(c=>!c.trim())) throw Error('缺少 session、四个窗口坐标或输出路径。');
  const [left,bottom,right,top]=coordinates.map(Number);
  const client=connect('lceda-pro',45000);
  try {
    await initialize(client,'chatelectra-region-snapshot');
    const snapshot=await captureRegionSnapshot({boardId:v.board,bounds:{left,bottom,right,top},
      invoke:(code,args)=>invokeExternal(client,v.session,45000,code,args)});
    await writeFile(v.out,JSON.stringify(snapshot)+'\n',{flag:'wx'});
    console.log(JSON.stringify({out:v.out,boardId:snapshot.boardId,revision:snapshot.revision,objects:snapshot.objects.length}));
  } finally {await client.close();}
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  main().catch(error=>{console.error(error.message);process.exitCode=1;});
}
