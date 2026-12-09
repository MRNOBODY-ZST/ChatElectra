import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

interface RouteInput { boardId: string; nets: string[]; requestId: string }
interface RouteResult {
  requestId: string;
  sourceBoardId: string;
  nets: string[];
  copyId?: string;
  jobId?: string;
  state: 'preparing' | 'submitted' | 'queued' | 'running' | 'completed' | 'canceled' | 'failed' | 'unknown';
  progress?: number;
  partial?: boolean;
  error?: { code: string; message: string };
  cancellation?: 'requested' | 'unconfirmed' | 'declined';
  verified: false;
}

interface Entry {
  result: RouteResult;
  start?: Promise<void>;
  copy?: IDMT_EditorDocumentItem;
  // Prevent two callers from canceling the same job, even while the first awaits the host.
  cancel?: Promise<void>;
}

function inputFields(input: unknown, keys: string[]): Record<string, unknown> {
  if (!input || typeof input !== 'object' || Array.isArray(input) ||
    Object.keys(input).some(key => !keys.includes(key))) {
    throw new BoardAccessError('INVALID_ROUTE_INPUT', '布线参数必须为指定字段的对象。');
  }
  return input as Record<string, unknown>;
}

function requiredString(value: unknown, field: string): string {
  if (typeof value !== 'string' || !value.trim()) {
    throw new BoardAccessError('INVALID_ROUTE_INPUT', `${field} 必须为非空字符串。`);
  }
  return value;
}

function routeInput(input: unknown): RouteInput {
  const fields = inputFields(input, ['boardId', 'requestId', 'nets']);
  const boardId = requiredString(fields.boardId, 'boardId');
  const requestId = requiredString(fields.requestId, 'requestId');
  if (!Array.isArray(fields.nets) || !fields.nets.length) {
    throw new BoardAccessError('EMPTY_NETS', '请显式指定需要布线的网络，空列表会使常规引擎对整板布线。');
  }
  const nets = fields.nets.map(value => requiredString(value, 'nets[]')).sort();
  if (new Set(nets).size !== nets.length) throw new BoardAccessError('INVALID_ROUTE_INPUT', '网络列表有重复项。');
  return { boardId, nets, requestId };
}

function snapshot(entry: Entry) {
  return { ...entry.result, nets: [...entry.result.nets] };
}

function isTerminal(state: RouteResult['state']) {
  return state === 'completed' || state === 'failed' || state === 'canceled';
}

// 4.1.128 serializes the default overlay visibility explicitly on the source
// canvas and implicitly on some copies. Only these editor display records use
// that equivalence. A disabled overlay or a change to any copper still differs.
const overlayIds = new Set(['0-DRC', '0-PROHIBITEDREGION', '0-BOARDSHAPE', '0-PARTITION']
  .map(name => JSON.stringify(['PRIMITIVE', name, 0])));

function comparablePayload(type: string, id: unknown, payload: string) {
  if (type !== 'PRIMITIVE' || !overlayIds.has(typeof id === 'string' ? id : JSON.stringify(id))) return payload;
  const overlay = JSON.parse(payload);
  if (overlay.display === true) delete overlay.display;
  return JSON.stringify(overlay);
}

export function createRouting(api: EDA) {
  // Request and job IDs belong to this extension activation in this editor session.
  const requests = new Map<string, Entry>();
  const jobs = new Map<string, Entry>();
  let active: Entry | undefined;

  // The host exports the current canvas here, but copyPcb uses the *saved*
  // document. Compare native records locally before any routing job, including
  // unrecognized record types. Ignore only the per-export DOCHEAD and tickets.
  async function canvasRecords(): Promise<Map<string, string>> {
    const text = await api.sys_FileManager.getDocumentSource();
    if (!text) throw new BoardAccessError('COPY_UNVERIFIABLE', '无法读取当前 PCB 的原生内容。');
    const records = new Map<string, string>();
    let pcbHeader = false;
    for (const line of text.split(/\r?\n/)) {
      if (!line.trim()) continue;
      const split = line.indexOf('||');
      if (split < 0) throw new BoardAccessError('COPY_UNVERIFIABLE', '当前 PCB 的记录格式不受支持。');
      const header = JSON.parse(line.slice(0, split));
      // The final record in a 4.1.128 canvas export omits the trailing delimiter.
      const payload = line.slice(split + 2, line.endsWith('|') ? -1 : undefined);
      if (header.type === 'DOCHEAD') {
        if (pcbHeader || JSON.parse(payload).docType !== 'PCB') {
          throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 文档头无效。');
        }
        pcbHeader = true;
        continue;
      }
      if (typeof header.type !== 'string' || header.id === undefined) {
        throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 记录缺少可匹配的身份。');
      }
      const { ticket: _ticket, ...identity } = header;
      const key = JSON.stringify(identity, Object.keys(identity).sort());
      if (records.has(key)) throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 记录标识重复。');
      records.set(key, comparablePayload(header.type, header.id, payload));
    }
    if (!pcbHeader || !records.size) throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 快照不完整。');
    return records;
  }

  async function checkNets(names: string[]) {
    const present = new Set(await api.pcb_Net.getAllNetsName());
    const missing = names.filter(name => !present.has(name));
    if (missing.length) throw new BoardAccessError('UNKNOWN_NETS', 'PCB 上未找到网络：' + missing.join('、'));
  }

  async function start(input: RouteInput, entry: Entry) {
    const result = entry.result;
    let submitting = false;
    try {
      const source = await activeBoard(api, input.boardId);
      if (!source.parentProjectUuid) throw new BoardAccessError('NO_PROJECT', '源 PCB 缺少工程标识。');
      await checkNets(input.nets);
      const sourceRecords = await canvasRecords();
      await verifyFocus(api, source);
      const copyId = await api.dmt_Pcb.copyPcb(source.uuid);
      if (!copyId || copyId === source.uuid) throw new BoardAccessError('COPY_FAILED', '未获得独立的 PCB 副本标识。');
      result.copyId = copyId;
      if (!await api.dmt_Project.waitForReady(source.parentProjectUuid)) {
        throw new BoardAccessError('COPY_NOT_READY', 'PCB 副本已创建，工程树尚未就绪。');
      }
      const copyInfo = await api.dmt_Pcb.getPcbInfo(copyId);
      if (copyInfo?.uuid !== copyId || copyInfo.parentProjectUuid !== source.parentProjectUuid) {
        throw new BoardAccessError('COPY_MISMATCH', 'PCB 副本的身份或所属工程不匹配。');
      }
      // Some clients focus the new copy automatically; refuse to steal focus from an unrelated tab.
      const focused = await activeBoard(api);
      if (focused.parentProjectUuid !== source.parentProjectUuid ||
          (focused.uuid !== copyId && (focused.uuid !== source.uuid || focused.tabId !== source.tabId))) {
        throw new BoardAccessError('BOARD_CHANGED', '等待副本就绪时活动 PCB 已改变。');
      }
      const tabId = await api.dmt_EditorControl.openDocument(copyId);
      if (!tabId || !await api.dmt_EditorControl.waitForDocumentReady(tabId)) {
        throw new BoardAccessError('COPY_NOT_READY', '副本标签页尚未就绪。');
      }
      const copy = await activeBoard(api, copyId);
      if (copy.tabId !== tabId || copy.parentProjectUuid !== source.parentProjectUuid) {
        throw new BoardAccessError('COPY_MISMATCH', '当前活动标签页不是本请求创建的 PCB 副本。');
      }
      entry.copy = copy;
      await checkNets(input.nets);
      const copyRecords = await canvasRecords();
      let matches = sourceRecords.size === copyRecords.size;
      for (const [id, value] of sourceRecords) {
        if (copyRecords.get(id) !== value) { matches = false; break; }
      }
      if (!matches) {
        throw new BoardAccessError('COPY_DIFFERS', '副本内容与源画布不一致。请核对并保存源 PCB，再以新 requestId 尝试。');
      }
      await verifyFocus(api, copy);
      submitting = true;
      const job = await api.pcb_Document.startAutoRouting({
        RoutingNets: [...input.nets],
        existingPrimitiveMode: 'keep' as EPCB_AutoRoutingExistingPrimitiveMode,
        optimization: 1, // EPCB_AutoRoutingOptimization.COMPLETION, the conventional engine
      });
      if (!job?.jobId || jobs.has(job.jobId)) throw new BoardAccessError('INVALID_JOB', '宿主未返回独立作业标识。');
      result.jobId = job.jobId;
      jobs.set(job.jobId, entry);
      result.state = 'submitted';
    } catch (error) {
      // An exception AFTER dispatch leaves the outcome unknown. Keep the copy and block
      // another submission. There is no reliable way to cancel an unacknowledged job.
      result.state = submitting ? 'unknown' : 'failed';
      result.error = {
        code: error instanceof BoardAccessError ? error.code : 'ROUTE_HOST_ERROR',
        message: error instanceof Error ? error.message : String(error),
      };
      if (!submitting) active = undefined;
    }
  }

  async function refresh(entry: Entry) {
    const result = entry.result;
    if (!result.jobId || isTerminal(result.state)) return;
    const status = await api.pcb_Document.getAutoJobStatus(result.jobId);
    if (isTerminal(result.state)) return; // A concurrent status read already observed the final state.
    if (!status || status.jobId !== result.jobId) {
      result.state = 'unknown';
      result.error = { code: 'JOB_NOT_FOUND', message: '宿主未返回此作业的状态，保留副本供核对。' };
      return;
    }
    result.state = status.state;
    result.progress = status.progress;
    result.partial = status.partial;
    result.error = status.error;
    if (isTerminal(result.state) && active === entry) active = undefined;
  }

  function knownJob(input: unknown) {
    const fields = inputFields(input, ['jobId']);
    const jobId = requiredString(fields.jobId, 'jobId');
    const entry = jobs.get(jobId);
    if (!entry) throw new BoardAccessError('UNKNOWN_JOB', '该作业没有在当前 ChatElectra 会话中启动。');
    return entry;
  }

  async function routeCopy(params: unknown) {
    const input = routeInput(params);
    const previous = requests.get(input.requestId);
    if (previous) {
      const { sourceBoardId, nets } = previous.result;
      if (sourceBoardId !== input.boardId || nets.length !== input.nets.length || nets.some((n, i) => n !== input.nets[i])) {
        throw new BoardAccessError('REQUEST_CONFLICT', '相同 requestId 已用于其他网络或源板。');
      }
      await previous.start;
      await refresh(previous);
      return snapshot(previous);
    }
    if (active) {
      throw new BoardAccessError('ROUTER_BUSY', `请先核对请求 ${active.result.requestId} 的作业状态。`);
    }
    const entry: Entry = {
      result: { requestId: input.requestId, sourceBoardId: input.boardId, nets: input.nets, state: 'preparing', verified: false },
    };
    requests.set(input.requestId, entry);
    active = entry;
    entry.start = start(input, entry);
    await entry.start;
    return snapshot(entry);
  }

  async function routeStatus(params: unknown) {
    const entry = knownJob(params);
    await refresh(entry);
    return snapshot(entry);
  }

  async function cancel(entry: Entry) {
    await refresh(entry);
    if (isTerminal(entry.result.state) || entry.result.cancellation) return;
    await verifyFocus(api, entry.copy!);
    entry.result.cancellation = 'unconfirmed';
    const accepted = await api.pcb_Document.cancelAutoJob(entry.result.jobId!);
    entry.result.cancellation = accepted ? 'requested' : 'declined';
    await refresh(entry);
  }

  async function cancelRoute(params: unknown) {
    const entry = knownJob(params);
    entry.cancel ??= cancel(entry).finally(() => { entry.cancel = undefined; });
    await entry.cancel;
    return snapshot(entry);
  }

  return { routeCopy, routeStatus, cancelRoute };
}
