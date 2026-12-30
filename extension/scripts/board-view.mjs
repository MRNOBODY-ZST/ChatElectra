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

const editorMethods = new Map([
  ['list_editor_pages', 'listEditorPages'],
  ['switch_editor_page', 'switchEditorPage'],
  ['open_pcb_preview', 'openPcbPreview'],
  ['inspect_schematic_filters', 'inspectSchematicFilters'],
  ['set_schematic_filters', 'setSchematicFilters'],
  ['inspect_pcb_filters', 'inspectPcbFilters'],
  ['set_pcb_filters', 'setPcbFilters'],
  ['set_pour_visibility', 'setPourVisibility'],
  ['inspect_pcb_layers', 'inspectPcbLayers'],
  ['set_pcb_layers', 'setPcbLayers'],
  ['pcb_tuning', 'pcbTuning'],
  ['list_editor_commands', 'listEditorCommands'],
  ['run_editor_command', 'runEditorCommand'],
]);
for (const [action, method] of editorMethods) {
  commands.set(action, `return await external.chatElectra.${method}(__CLI__.args);`);
  features.set(action, [method,'0.10.0']);
}

function editorResult(action, args, result) {
  const {projectId, documentId, boardId, active, filters} = result ?? {};
  if ((args.projectId && projectId !== args.projectId) || (args.boardId && boardId !== args.boardId))
    throw Error('工程或 PCB 回读不匹配');
  if (action !== 'switch_editor_page' && args.documentId && documentId !== args.documentId)
    throw Error('编辑文档回读不匹配');
  switch (action) {
    case 'list_editor_pages':
      if (!projectId || !Array.isArray(result.pages) || !Array.isArray(result.tabs) ||
          (active !== null && !result.tabs.some(t => t.tabId === active?.tabId && t.documentId === active.documentId)))
        throw Error('编辑器页签目录不完整');
      break;
    case 'switch_editor_page':
      if (!active?.tabId || !active.documentId || ![1,3,12,15].includes(active.documentType) ||
          (args.tabId && args.tabId !== active.tabId) ||
          (args.documentId && (args.documentId !== active.documentId || ![1,3].includes(active.documentType))))
        throw Error('切换后未确认目标标签');
      break;
    case 'open_pcb_preview':
      if (!active?.tabId || !result.sourceTabId || active.documentId !== args.boardId || result.mode !== args.mode ||
          active.documentType !== (args.mode === '2d' ? 12 : 15)) throw Error('PCB 预览身份或类型不匹配');
      break;
    case 'inspect_schematic_filters':
    case 'inspect_pcb_filters':
      if (!Array.isArray(filters) || !filters.length) throw Error('缺少过滤状态');
      break;
    case 'inspect_pcb_layers':
    case 'set_pcb_layers':
      if (result.verified !== true || !Number.isSafeInteger(result.activeLayerId) || !Array.isArray(result.layers) ||
          !result.layers.some(l => l.id === result.activeLayerId) ||
          (args.activeLayerId !== undefined && args.activeLayerId !== result.activeLayerId) ||
          (args.layers && !args.layers.every(t => result.layers.some(l => l.id === t.id && l.visible === t.visible))))
        throw Error('活动层或图层可见状态未确认，请重新读取');
      break;
    case 'set_schematic_filters':
    case 'set_pcb_filters':
    case 'set_pour_visibility': {
      const expected = action === 'set_pour_visibility' ? [{key:'POUR', visible:args.visible}] : args.filters;
      if (result.verified !== true || !Array.isArray(filters) ||
          !expected.every(item => filters.some(f => Object.entries(item).every(([key,value]) => f[key] === value))))
        throw Error('过滤项未达到请求的状态，请重新读取');
      break;
    }
    case 'pcb_tuning':
      if (result.action !== args.action || (args.action === 'inspect'
        ? ![result.netLengths, result.differentialPairs, result.equalLengthGroups].every(Array.isArray)
        : typeof result.dispatched !== 'boolean' || typeof result.requiresInteraction !== 'boolean' || !result.state))
        throw Error('调长或差分布线回读不完整');
      break;
    case 'list_editor_commands':
      if (!Array.isArray(result.commands)) throw Error('缺少编辑器命令列表');
      break;
    case 'run_editor_command':
      if (result.command !== args.command || !result.tabId || result.state !== 'dispatched' || result.verified !== false)
        throw Error('未确认编辑器命令已发送，请先检查画布');
      break;
  }
  return result;
}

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
  if (action === 'run_editor_command' && (Object.keys(args).some(k => !['projectId','documentId','command','confirm'].includes(k)) ||
      ![args.projectId,args.documentId,args.command].every(v => typeof v === 'string' && v.trim()) ||
      (args.confirm !== undefined && args.confirm !== args.command))) throw Error('Invalid editor command arguments');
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
  if (editorMethods.has(action)) return editorResult(action, args, result);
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
  if (editorMethods.has(process.argv[2]) && (typeof session !== 'string' || !session.trim())) throw Error('需要 session');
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
