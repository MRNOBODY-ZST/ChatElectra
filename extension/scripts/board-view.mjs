import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { stat } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { connect, initialize, invokeExternal, parseToolReply } from './official-mcp.mjs';

// Statically named plugin calls. Only the structured arguments originate in the Harness.
const locate = `const {boardId,id,scaleRatio} = __CLI__.args;
    const scaled = scaleRatio !== undefined;
    const reply = await external.chatElectra.locateObject(scaled ? {boardId,id,scaleRatio} : {boardId,id});
    if (reply?.boardId !== boardId || reply?.id !== id || reply?.located !== true)
      throw Error('The plugin did not confirm the requested PCB and object');
    const location = {boardId,id,located:true};
    if (scaled) {
      const b = reply.nativeViewportBounds;
      if (!b || ![b.left,b.right,b.top,b.bottom].every(Number.isFinite) || b.left>=b.right || b.bottom>=b.top)
        throw Error('The plugin did not confirm point zoom on the requested PCB');
      location.nativeViewportBounds = {left:b.left,right:b.right,top:b.top,bottom:b.bottom};
    }`;
const commands = new Map([
  ['create_local_project', 'return await external.chatElectra.createLocalProject(__CLI__.args);'],
  ['create_project_board', 'return await external.chatElectra.createProjectBoard(__CLI__.args);'],
  ['list_project_boards', 'return await external.chatElectra.listProjectBoards(__CLI__.args);'],
  ['open_project_board', 'return await external.chatElectra.openProjectBoard(__CLI__.args);'],
  ['capture_board_view', 'return await external.chatElectra.captureBoard(__CLI__.args);'],
  ['locate_board_object', locate+'\nreturn location;'],
  ['show_board_object', locate+`
    const frame = await external.chatElectra.captureBoard({boardId});
    return {...frame,location};`],
]);

// The installed desktop plugin and the workspace checkout can have different
// versions. Check the registered feature in the same round trip as the action.
const features = new Map([
  ['create_local_project',['createLocalProject','0.8.0']],
  ['create_project_board',['createProjectBoard','0.8.0']],
  ['list_project_boards',['listProjectBoards','0.7.0']],
  ['open_project_board',['openProjectBoard','0.7.0']],
]);

export function decodeBoardImage(result, boardId) {
  const img = result?.image;
  if (result?.boardId !== boardId || !Number.isSafeInteger(img?.byteLength) ||
      img.byteLength < 1 || img.byteLength > 4 * 1024 * 1024 ||
      typeof img.base64 !== 'string' || img.base64.length !== 4 * Math.ceil(img.byteLength / 3)) {
    throw Error('截图返回的板身份、大小或编码异常');
  }
  const bytes = Buffer.from(img.base64, 'base64');
  const png = img.mimeType === 'image/png' && bytes.subarray(0, 8).equals(Buffer.from('89504e470d0a1a0a','hex'));
  const jpeg = img.mimeType === 'image/jpeg' && bytes[0] === 0xff && bytes[1] === 0xd8;
  if (bytes.length !== img.byteLength || (!png && !jpeg)) throw Error('截图内容与宿主报告的格式或长度不符');
  return bytes;
}

export async function boardView(invoke, action, args) {
  const code = commands.get(action);
  if (!code) throw Error('Unknown board view action');
  const scaled = action === 'show_board_object' || (action === 'locate_board_object' && args.scaleRatio !== undefined);
  if (scaled && (!Number.isFinite(args.scaleRatio) || args.scaleRatio<=0))
    throw Error('scaleRatio must be a finite positive host zoom value');
  // The released 0.7.0 bridge introduced openProjectBoard and scaled locateObject together.
  // Detect it before a legacy host can silently accept a point zoom as a region fit.
  const feature = scaled ? ['openProjectBoard','0.7.0'] : features.get(action);
  const check = feature ? `const bridge = await external.chatElectra.bridgeInfo();
    if (!bridge.tools?.includes(${JSON.stringify(feature[0])})) throw Error('[PLUGIN_FEATURE_UNAVAILABLE] 当前窗口的 ChatElectra '+
      bridge.version+' 尚无此操作。请在扩展管理器导入并启用 ${feature[1]} 或更新版，再核对 bridgeInfo。');\n` : '';
  const result = await invoke(check+code, args);
  if (action === 'locate_board_object') return result;
  if (action === 'create_local_project') {
    const expected = path.win32.join(args.folderPath,args.name,args.name+'.eprj3');
    if (!result.projectId || result.name !== args.name || typeof result.projectPath !== 'string' ||
        path.win32.relative(expected,result.projectPath)) throw Error('新工程路径或标识不符');
    return result;
  }
  if (action === 'create_project_board') {
    if (result.projectId !== args.projectId || !result.name || !result.boardId || !result.schematicId ||
        !Array.isArray(result.pageIds) || !result.pageIds.length || !result.pageIds.every(Boolean)) throw Error('新 Board 的文档标识不完整');
    return result;
  }
  if (action === 'list_project_boards' || action === 'open_project_board') {
    if (!result.projectId || (args.projectId && args.projectId !== result.projectId)) throw Error('工程身份不符');
    if (action === 'open_project_board' && (result.boardId !== args.boardId || !result.tabId || result.documentType !== 3))
      throw Error('宿主没有激活指定 PCB');
    if (action === 'list_project_boards' && ![result.boards,result.pcbs,result.schematics].every(Array.isArray))
      throw Error('工程目录不完整');
    return result;
  }
  const bytes = decodeBoardImage(result, args.boardId);
  const { image, ...frame } = result;
  return { ...frame, mimeType:image.mimeType, byteLength:bytes.length, sha256:createHash('sha256').update(bytes).digest('hex'),
    image: {type:'image', mimeType:image.mimeType, data:image.base64} };
}

export async function openLocalProject(client,projectPath) {
  if (!path.isAbsolute(projectPath) || path.extname(projectPath).toLowerCase()!=='.eprj3' ||
      !(await stat(projectPath)).isFile()) throw Error('需要已有本地 EPRJ3 工程入口的绝对路径');
  const call = async (name,input) => {
    const result = parseToolReply(await client.request('tools/call',{name:'lceda-pro.call',arguments:{path:name,input}}));
    if (result.path!==name || result.ok!==true) throw Error('Unexpected official MCP reply');
    return result.data;
  };
  const matches = s => s.headless===false && typeof s.path==='string' && path.relative(projectPath,s.path)==='';
  const find = async () => (await call('session.list',{})).filter(s=>s.status==='alive' && matches(s));
  const live = await find();
  if (live.length>1) throw Error('多个可见窗口已打开此工程，请按现有 session 指定目标。');
  const opened = live[0] ?? await call('open',{path:projectPath,headless:false});
  if (!opened?.sessionId || !matches(opened) || !(await find()).some(s=>s.sessionId===opened.sessionId))
    throw Error('未确认新工程的可见窗口或路径');
  return {session:opened.sessionId,projectPath:opened.path,headless:false};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const {session,...args} = JSON.parse(readFileSync(0,'utf8'));
  const client = connect('lceda-pro',45000);
  try {
    await initialize(client,'chatelectra-board-view');
    const action = process.argv[2];
    const result = action==='open_local_project' ? await openLocalProject(client,args.projectPath) :
      await boardView((code, input) => invokeExternal(client,session,45000,code,input),action,args);
    console.log(JSON.stringify(result));
  } finally {
    await client.close();
  }
}
