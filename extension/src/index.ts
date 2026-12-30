import manifest from '../extension.json';
import { listEditorPages, openPcbPreview, switchEditorPage } from './editor-pages';
import { listEditorCommands, runEditorCommand } from './editor-commands';
import { inspectSchematicFilters, setSchematicFilters } from './schematic-filters';
import { inspectPcbFilters, setPcbFilters, setPourVisibility } from './pcb-filters';
import { inspectPcbLayers, setPcbLayers } from './pcb-layers';
import { pcbTuning } from './pcb-tuning';
import { BoardAccessError } from './board-context';
import { createBoardWriteGate } from './board-copy';
import { captureBoard } from './capture';
import { createCopyRefill } from './copy-refill';
import { createEcoRouteWriter } from './eco-route';
import { createHost } from './host';
import { inspectNet } from './net';
import { inspectNetRules } from './net-rules';
import { createPlacement } from './placement';
import { listProjectBoards, openProjectBoard } from './project-navigation';
import { projectCreation } from './project-creation';
import { diagnoseConnection, inspectRegion } from './region';
import { createPathWriter } from './route-path';
import { createRouting } from './routing';
import { createBoardReview } from './review';
import { createOnline, type OnlineMethods } from './online';

type Fields = Record<string, unknown>;
type Parameter = [name: string, type: string, description: string, required?: boolean];

function readFields(input: unknown, keys: string[]): Fields {
  if (input === undefined) return {};
  if (input === null || typeof input !== 'object' || Array.isArray(input) ||
      Object.keys(input).some(key => !keys.includes(key))) {
    throw new BoardAccessError('INVALID_INPUT', '请按该接口的帮助传入一个对象，检查字段名称。');
  }
  return input as Fields;
}

function requiredText(fields: Fields, key: string): string {
  const value = fields[key];
  if (typeof value !== 'string' || !value.trim()) {
    throw new BoardAccessError('INVALID_INPUT', `${key} 须为非空字符串。`);
  }
  return value;
}

function optionalText(fields: Fields, key: string) {
  return fields[key] === undefined ? undefined : requiredText(fields, key);
}

function numberField(fields: Fields, key: string): number | undefined {
  const n = fields[key];
  if (n === undefined) return undefined;
  if (typeof n !== 'number' || !Number.isSafeInteger(n)) {
    throw new BoardAccessError('INVALID_INPUT', `${key} 须为整数。`);
  }
  return n;
}

function milField(fields: Fields, key: string): number | undefined {
  const value = fields[key];
  if (value === undefined) return undefined;
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new BoardAccessError('INVALID_INPUT', key + ' 须为有限 mil 数值。');
  }
  return value;
}

const board: Parameter = ['boardId', 'string', 'inspectBoard 返回的当前 PCB UUID', true];
const paging: Parameter[] = [
  ['offset', 'number', '从 0 开始的偏移'], ['limit', 'number', '每页 1 至 100 条']
];
const job: Parameter[] = [['jobId', 'string', '本次扩展激活期间创建的作业 ID', true]];

export function registerBridge(api: EDA, review = createBoardReview(api), methods?: OnlineMethods,
                               gate = createBoardWriteGate()) {
  const host = createHost(api);
  const creation = projectCreation(api,gate);
  const refill = createCopyRefill(api, gate);
  const { routePathCopy, routePathsCopy } = createPathWriter(api, gate);
  const eco = createEcoRouteWriter(api, gate);
  const placement = createPlacement(api, gate);
  const routing = createRouting(api, gate);
  const names: string[] = [];
  function register(name: string, description: string, params: Parameter[], exampleArgs: string,
                    call: (fields: Fields) => unknown) {
    const keys = params.map(([key]) => key);
    const example = `return await external.chatElectra.${name}(${exampleArgs});`;
    const invoke = async (input?: unknown) => {
      try {
        const fields = readFields(input, keys);
        for (const [key, type, , required] of params) {
          if (type === 'string' && (required || fields[key] !== undefined)) requiredText(fields, key);
        }
        return await call(fields);
      } catch (error) {
        // Some CLI/MCP versions serialize only Error.message across sandbox boundaries.
        if (error instanceof BoardAccessError) throw new Error(`[${error.code}] ${error.message}`);
        throw error;
      }
    };
    if (api.sys_ExternalApi) api.sys_ExternalApi.register('chatElectra', name, invoke, {
      title: name, description,
      params: params.map(([key, type, desc, required = false]) => ({ name: key, type, description: desc, required })),
      returns: { type: 'object', description: 'JSON 工程结果。写操作检查 state、返回的副本标识和回读字段。' },
      example
    });
    methods?.set(name, {invoke, description, params});
    names.push(name);
  }
  try {
    register('bridgeInfo', '查询版本、坐标单位与可用工具；无需打开工程。', [], '', () => ({
      name: 'ChatElectra', version: manifest.version, protocolVersion: 1, namespace: 'chatElectra',
      hostVersion: api.sys_Environment.getEditorCurrentVersion(), unit: 'mil', tools: [...names],
      capabilities: { regionPourState: true, schematicBoardCopy: true, pairedCopyBottomRefill: true }
    }));
    const project: Parameter = ['projectId', 'string', '当前工程 UUID', true];
    const page: Parameter = ['documentId', 'string', '当前原理图页或 PCB 的 UUID，预览页使用源 PCB UUID', true];
    function interaction(action: string, fn: (input: Fields) => Promise<unknown>) {
      return async (fields: Fields) => {
        const release = gate.acquire(action);
        try { return await fn(fields); } finally { release(); }
      };
    }
    register('listEditorPages', '列出当前工程的原理图页、PCB 和已开预览页，回读标签、分屏与当前活动文档。',
      [['projectId','string','校验当前工程 UUID']], '{}', fields => listEditorPages(api, optionalText(fields, 'projectId')));
    register('switchEditorPage', '打开图页或 PCB，或切换现有标签。documentId、tabId、direction 只选一个。',
      [project, ['documentId','string','目标 PCB 或原理图页 UUID'], ['tabId','string','已打开的标签 ID'],
        ['direction','string','按分屏标签顺序循环切换 next 或 previous']], '__CLI__.args',
      interaction('切换标签', fields => switchEditorPage(api, fields)));
    register('openPcbPreview', '打开当前板的二维或三维预览，核对实际标签和类型。',
      [project, board, ['mode','string','2d 或 3d',true]], '__CLI__.args',
      interaction('打开 PCB 预览', fields => openPcbPreview(api, fields)));
    register('listEditorCommands', '按当前活动页枚举菜单与工具栏，支持中文名、英文名、命令 ID 搜索。runnable 仅表示可派发。',
      [project, page, ['query','string','可选关键词，最多 128 字符'], ...paging], '__CLI__.args',
      fields => listEditorCommands(api, fields));
    register('runEditorCommand', '派发活动页列出的可用命令。可能打开弹窗、启动工具或直接编辑当前文档。先核授权和选区。dispatched 不证明完成。',
      [project, page, ['command','string','listEditorCommands 返回的精确 command',true],
        ['confirm','string','requiresConfirmation 为 true 时，确认作用范围后重复 command 值']], '__CLI__.args',
      interaction('前端命令', fields => runEditorCommand(api, fields)));
    register('inspectSchematicFilters', '读取当前窗口原理图共享的选择过滤项和面板同步状态。',
      [project, page], '__CLI__.args', fields => inspectSchematicFilters(api, fields));
    register('setSchematicFilters', '设置当前窗口所有原理图页共享的选择过滤，可能清空选区，回读面板与实际状态。',
      [project, page, ['filters','object[]','1–17 项 {key,selectable:boolean}',true]], '__CLI__.args',
      interaction('原理图过滤', fields => setSchematicFilters(api, fields)));
    register('inspectPcbFilters', '回读 PCB 过滤面板可用的 key、可见性 visible、可选择性 selectable。',
      [board], '__CLI__.args', fields => inspectPcbFilters(api, fields));
    register('setPcbFilters', '批量设置 PCB 对象过滤，可能清空选区。回读 verified、changes 与完整过滤状态。',
      [board, ['filters','object[]','1–35 项 {key,visible?:boolean,selectable?:boolean}，先查 inspectPcbFilters',true]],
      '__CLI__.args', interaction('PCB 过滤', fields => setPcbFilters(api, fields)));
    register('setPourVisibility', '显示或隐藏当前板的铺铜边框与填充，保留可选状态，不重铺。',
      [board, ['visible','boolean','true 显示，false 隐藏',true]], '__CLI__.args',
      interaction('铺铜显示', fields => setPourVisibility(api, fields)));
    register('inspectPcbLayers', '回读已启用且可切换的图层、当前活动层、可见与锁定状态。',
      [board], '__CLI__.args', fields => inspectPcbLayers(api, fields));
    register('setPcbLayers', '切换活动层或指定图层显隐。宿主可能同步图层展示信息。回读活动层和变化。',
      [board, ['activeLayerId','number','要激活的已启用图层 ID'], ['layers','object[]','逐层 {id,visible:boolean}']],
      '__CLI__.args', interaction('图层显示', fields => setPcbLayers(api, fields)));
    register('pcbTuning', '读取整网线长、差分对和等长组，或启动原生交互工具。仍需在画布选线，未自动完成调长。cancel 退出当前绘制。',
      [board, ['action','string','inspect、single、differential、routeDifferential 或 cancel',true],
        ['nets','string[]','仅 inspect，附加查询的精确网名'],
        ['settings','object','仅 single/differential。{corner:line45|line90|arc90,singleSide:boolean,gapMil,minAmplitudeMil,additionalLengthMil? 或 targetLengthMil?}']],
      '__CLI__.args', interaction('PCB 等长与差分', fields => pcbTuning(api, fields)));
    register('createLocalProject', '在本机目录新建带一组空白 Board、原理图、图页与 PCB 的 EPRJ3 工程。返回工程路径；在独立窗口打开可观察编辑。',
      [['folderPath','string','已有的 Windows 本地父目录',true],['name','string','新工程的文件夹名',true],
       ['requestId','string','本次插件激活期间重试使用同一标识',true]], '__CLI__.args',
      fields => creation.createLocalProject(requiredText(fields,'folderPath'),requiredText(fields,'name'),requiredText(fields,'requestId')));
    register('createProjectBoard', '在指定的现有工程内创建一块新的配对 Board，回读其 PCB、原理图和图页 UUID。',
      [['projectId','string','当前工程 UUID',true],['requestId','string','本次插件激活期间重试使用同一标识',true]], '__CLI__.args',
      fields => creation.createProjectBoard(requiredText(fields,'projectId'),requiredText(fields,'requestId')));
    register('listProjectBoards', '从当前工程首页或画布列出 Board、PCB、原理图和图页；boardId 是 PCB UUID。',
      [['projectId', 'string', '可选，绑定先前取得的工程 UUID']], '{}',
      fields => listProjectBoards(api, optionalText(fields, 'projectId')));
    register('openProjectBoard', '在当前工程打开并激活指定 PCB，核验实际活动标签、工程与 PCB UUID。',
      [['projectId', 'string', 'listProjectBoards 返回的工程 UUID', true],
       ['boardId', 'string', 'listProjectBoards 返回的 PCB UUID', true]], '__CLI__.args',
      interaction('打开 PCB', fields => openProjectBoard(api, requiredText(fields, 'projectId'), requiredText(fields, 'boardId'))));
    register('inspectBoard', '读取当前活动 PCB 概况、铜层、一页器件与网络。后续分页传 boardId。',
      [['boardId', 'string', '续页时绑定先前读取的 PCB UUID'], ...paging], '{limit: 20}', fields =>
        host.inspectBoard({ expectedBoardId: optionalText(fields, 'boardId'), offset: numberField(fields, 'offset'), limit: numberField(fields, 'limit') }));
    register('pinReviewSource', '将当前板的原生记录留在本扩展内用于工程对比，返回源板和记录数。', [board],
      '__CLI__.args', fields => review.pin(requiredText(fields,'boardId')));
    register('compareReviewBoard', '在同一工程中与已记录的原图对比，统计新增、移除、修改和原锁定记录变化。', [board,
      ['sourceBoardId','string','记录原图时的 PCB UUID',true]], '__CLI__.args',
      fields => review.compare(requiredText(fields,'boardId'),requiredText(fields,'sourceBoardId')));
    register('inspectSelection', '读取目标板上人工选中的图元。', [board, ...paging], '__CLI__.args', fields =>
      host.inspectSelection(requiredText(fields, 'boardId'), { offset: numberField(fields, 'offset'), limit: numberField(fields, 'limit') }));
    register('inspectNet', '按网络读取图元和飞线，两种游标独立。飞线数不能证明连通或 DRC 通过。',
      [board, ['net', 'string', '宿主的精确网络名', true], paging[1],
        ['cursor', 'string', 'geometry.nextCursor'], ['ratlineCursor', 'string', 'ratlines.nextCursor']],
      '__CLI__.args', fields => inspectNet(api, {
        boardId: requiredText(fields, 'boardId'), net: requiredText(fields, 'net'),
        limit: numberField(fields, 'limit'), cursor: optionalText(fields, 'cursor'), ratlineCursor: optionalText(fields, 'ratlineCursor')
      }));
    register('inspectRegion', '读取区域内一页原生图元与几何。用返回的游标和相同查询翻页。',
      [board, ['bbox', 'object', 'mil 坐标 {left,bottom,right,top}', true], ['layers', 'number[]', '图层 ID'],
        paging[1], ['cursor', 'string', '上一页的 nextCursor'], ['includePourState', 'boolean', '读取覆铜边框及关联填充状态']],
      '__CLI__.args', fields => inspectRegion(api, {
        boardId: requiredText(fields, 'boardId'), bbox: fields.bbox, layers: fields.layers, includePourState: fields.includePourState,
        limit: numberField(fields, 'limit'), cursor: optionalText(fields, 'cursor')
      }));
    register('inspectNetRules', '读取目标网络及网络类的规则引用、布线宽度、过孔尺寸、标称间距表及差分对。',
      [board, ['net', 'string', '精确网络名', true]], '__CLI__.args', fields =>
        inspectNetRules(api, requiredText(fields, 'boardId'), requiredText(fields, 'net')));
    register('diagnoseConnection', '检查一根飞线的直连候选及当前页可测异网铜的间距；返回证据、未建模对象与游标。',
      [board, ['net', 'string', '精确网络名', true], ['layer', 'number', '待检查的铜层 ID'],
        ['widthMil', 'number', '候选线宽'], ['clearanceMil', 'number', '待检间距'],
        ['marginMil', 'number', '额外检查范围'], paging[1], ['cursor', 'string', '同一根飞线的 probe.nextCursor'],
        ['ratlineCursor', 'string', '换下一根飞线时使用 nextRatlineCursor，并清空 cursor']],
      '__CLI__.args', fields => diagnoseConnection(api, {
        boardId: requiredText(fields, 'boardId'), net: requiredText(fields, 'net'), layer: numberField(fields, 'layer'),
        widthMil: milField(fields, 'widthMil'), clearanceMil: milField(fields, 'clearanceMil'), marginMil: milField(fields, 'marginMil'),
        limit: numberField(fields, 'limit'), cursor: optionalText(fields, 'cursor'), ratlineCursor: optionalText(fields, 'ratlineCursor')
      }));
    register('locateObject', '将目标 PCB 视口定位到图元，保留现有选区。',
      [board, ['id', 'string', '图元 ID', true], ['scaleRatio', 'number', '可选，传给宿主的有限正缩放比例；返回原生视口边界']],
      '__CLI__.args', fields => host.locateObject(requiredText(fields, 'id'), requiredText(fields, 'boardId'), fields.scaleRatio));
    register('captureBoard', '截取指定 PCB 的当前渲染视口。传 region 会缩放视口，返回原始图像的 MIME、字节数与 Base64。',
      [board, ['region', 'object', '可选 mil 范围 {left,bottom,right,top}，坐标按 PCB 工程坐标系']],
      '__CLI__.args', fields => captureBoard(api, requiredText(fields, 'boardId'), fields.region));
    register('runDrc', '运行宿主完整 DRC。明细按 truncated 和 offset 翻页，分组按 groupsTruncated 和 nextGroupOffset 独立翻页。续页用同一标签和 checkedAt。incomplete 表示检查不完整。',
      [board, ...paging, ['expectedCheckedAt', 'number', '上次报告的 checkedAt，任一列表翻页时必填'],
        ['groupOffset', 'number', '最近一次检查的分组偏移，首屏为 0，每页最多 100 组']], '__CLI__.args', fields =>
        host.runDrc(requiredText(fields, 'boardId'), { offset: numberField(fields, 'offset'), limit: numberField(fields, 'limit'),
          groupOffset: numberField(fields, 'groupOffset'), expectedCheckedAt: numberField(fields, 'expectedCheckedAt') }));
    register('previewPlacement', '预览未锁定器件的绝对位姿。按实际焊盘和避让区计算候选，核 projectId、boardId、unit、axes 及 moves 的原位和目标，再用 previewId。预览不检查碰撞或 DRC。',
      [board, ['moves', 'object[]', '1 至 100 个 {id,x,y,rotation?}，绝对 mil 坐标与角度', true]],
      '__CLI__.args', placement.previewPlacement);
    register('applyPlacementCopy', '将仍匹配源板的布局预览应用到独立 PCB 副本，核验位姿与保护记录并保存副本。',
      [board, ['previewId', 'string', 'previewPlacement 返回的预览 ID', true], ['requestId', 'string', '重试时复用的幂等键', true]],
      '__CLI__.args', placement.applyPlacementCopy);
    register('previewEcoRoute', '预览 1–8 个普通双端网的旧直线置换。核对精确删除清单、焊盘中心和层，并绑定工程基线。',
      [board,['paths','object[]','各项为 {net,layer,widthMil,points:[{x,y}],removeIds:[旧直线的 ID,...]}',true]],
      '__CLI__.args', eco.previewEcoRoute);
    register('applyEcoRouteCopy', '按已核对的预览，在独立副本上替换明示铜线。逐段回验并保存。',
      [board,['previewId','string','previewEcoRoute 返回的预览标识',true],['requestId','string','同一意图重试时复用',true]],
      '__CLI__.args', eco.applyEcoRouteCopy);
    register('routeCopy', '在工程内新增 PCB 副本，提交指定网的原生布线作业。先用工作台 capture_native_route_baseline 记录源板。同一次插件激活期间重试沿用 requestId。',
      [board, ['nets', 'string[]', '非空、无重复的目标网络', true], ['requestId', 'string', '由调用者生成并保留的幂等键', true],
        ['layers', 'number[]', '可用且未锁定的信号层 ID'], ['cornerDegrees', 'number', '45 或 90'],
        ['priority', 'string', 'completion（默认）或 speed，均使用常规引擎']],
      '__CLI__.args', routing.routeCopy);
    register('routeStatus', '读取本会话作业。completed 仅表示作业结束，partial 为真时禁止保存。完整作业在活动副本调用工作台 review_native_route_copy 核对写入范围。', job, '__CLI__.args', routing.routeStatus);
    register('saveRouteCopy', '底层保存接口，要求本会话的作业已完成、没有部分结果且副本仍为活动页。请用工作台 save_reviewed_native_route_copy 复核写入范围后保存。saved 仅表示宿主确认保存。',
      job, '__CLI__.args', routing.saveRouteCopy);
    register('routePathCopy', '仅写已复核的单网单层折线到独立 PCB 副本。需要避障求路先用工作台 preview_routes，离线试走不能作为写入基线。核对 state、saved、copyId、geometryVerified 和 protectedRecordsVerified。completed 表示保存后画布与核验结果一致，仍需另查飞线和 DRC。',
      [board, ['requestId', 'string', '重试时复用的请求 ID', true], ['net', 'string', '目标网络', true],
        ['layer', 'number', '已启用且未锁定的信号层 ID', true], ['widthMil', 'number', '线宽（mil）', true],
        ['points', 'object[]', '2 至 129 个有序 mil 坐标 {x,y}', true],
        ['copyScope', 'string', 'pcb-only（默认）或 board-with-schematic；后者复制并核验完整 Board', false]], '__CLI__.args', routePathCopy);
    register('routePathsCopy', '将两或三条不同网络的路径写到同一 PCB 副本。核对 state、saved、copyId 和各项 paths。completed 表示保存后画布与核验结果一致，仍需另查飞线和 DRC。',
      [board, ['requestId', 'string', '重试时复用的请求 ID', true],
        ['paths', 'object[]', '每项为 {net,layer,widthMil,points}，网络名称唯一', true]], '__CLI__.args', routePathsCopy);
    const refillParams: Parameter[] = [board, ['routeReceipt', 'object', '本机工作台查出的已保存配对单网布线回执', true]];
    register('previewRouteCopyRefill', '核验工作台布线来源，枚举该副本的全部底层铺铜母区并绑定预览。', refillParams,
      '__CLI__.args', refill.previewRouteCopyRefill);
    register('applyRouteCopyRefill', '在预览已确认的布线副本重铺明示的全部底层母区，核查原生记录并保存。',
      [...refillParams, ['frameIds','string[]','本次允许重铺的底层母区 ID',true], ['baselineId','string','重铺预览摘要',true],
        ['requestId','string','本次重铺独立的幂等键',true]], '__CLI__.args', refill.applyRouteCopyRefill);
    register('cancelRoute', '请求取消本会话已知作业，保留 PCB 副本。', job, '__CLI__.args', routing.cancelRoute);
  } catch (error) {
    methods?.clear();
    for (const name of names) api.sys_ExternalApi?.unregister('chatElectra', name);
    throw error;
  }
  return names;
}

let installed: string[] | undefined;
const methods: OnlineMethods = new Map();
let online: ReturnType<typeof createOnline>;
let reviewMenu: ReturnType<typeof createBoardReview> | undefined;
export function activate() {
  reviewMenu ??= createBoardReview(eda);
  installed ??= registerBridge(eda, reviewMenu, methods);
  online ??= createOnline(eda, methods);
}
function pair(write: boolean) {
  activate();
  eda.sys_Dialog.showInputDialog('粘贴 online_pair 返回的本机配对码',
    write ? '允许读工程、切换图页、查看过滤状态和写入副本，可能同步到云端。' : '允许读取工程、切换图页、查看过滤状态、定位、截图和预览。',
    write ? '连接 MCP · 允许副本写入' : '连接 MCP · 只读', 'password', '', {}, value => {
      if (!value) return;
      try { online.connect(value, write); }
      catch (error) { eda.sys_Dialog.showInformationMessage(String(error) + '。请检查配对码和外部交互权限。'); }
    });
}
export function pairReadOnly() { pair(false); }
export function pairCopies() { pair(true); }
export function disconnectOnline() { online?.close(); }
export function deactivate() { disconnectOnline(); }
export function pinReviewSource() { activate(); return reviewMenu!.pinMenu(); }
export function compareReviewBoard() { activate(); return reviewMenu!.compareMenu(); }

export function showStatus() {
  activate();
  eda.sys_Dialog.showInformationMessage(
    `ChatElectra ${manifest.version} · ${installed!.length} 个工程接口\n本机 WebSocket：${online.status()}\n可用 online_sessions 核对连接。\n官方 MCP：external.chatElectra\n读板前请激活 PCB 标签，或先列出工程目录。`,
    'ChatElectra 桥接状态'
  );
}
