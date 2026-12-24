import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canvasRecords, createBoardWriteGate, openVerifiedCopy } from './board-copy';
import { parseRouteOptions, checkRouteLayers, conventionalRouteSettings, type RouteOptions } from './route-options';

interface RouteInput { boardId: string; nets: string[]; requestId: string; options: RouteOptions }
interface RouteResult {
  requestId: string;
  sourceBoardId: string;
  nets: string[];
  options: RouteOptions;
  copyId?: string;
  jobId?: string;
  state: 'preparing' | 'submitted' | 'queued' | 'running' | 'completed' | 'canceled' | 'failed' | 'unknown';
  progress?: number;
  partial?: boolean;
  error?: { code: string; message: string };
  startupRuleWarnings?: ('invalid-via-size' | 'invalid-track-width')[];
  cancellation?: 'requested' | 'unconfirmed' | 'declined';
  saved: boolean;
  verified: false;
}

interface Entry {
  result: RouteResult;
  release: () => void;
  start?: Promise<void>;
  copy?: IDMT_EditorDocumentItem;
  // Prevent two callers from canceling the same job, even while the first awaits the host.
  cancel?: Promise<void>;
  save?: Promise<void>;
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
  const fields = inputFields(input, ['boardId', 'requestId', 'nets', 'layers', 'cornerDegrees', 'priority']);
  const boardId = requiredString(fields.boardId, 'boardId');
  const requestId = requiredString(fields.requestId, 'requestId');
  if (!Array.isArray(fields.nets) || !fields.nets.length) {
    throw new BoardAccessError('EMPTY_NETS', '请显式指定需要布线的网络，空列表会使常规引擎对整板布线。');
  }
  const nets = fields.nets.map(value => requiredString(value, 'nets[]')).sort();
  if (new Set(nets).size !== nets.length) throw new BoardAccessError('INVALID_ROUTE_INPUT', '网络列表有重复项。');
  return { boardId, nets, requestId, options: parseRouteOptions(fields) };
}

function snapshot(entry: Entry) {
  const options = entry.result.options;
  return { ...entry.result, nets: [...entry.result.nets], options: { ...options, layers: options.layers?.slice() } };
}

function isTerminal(state: RouteResult['state']) {
  return state === 'completed' || state === 'failed' || state === 'canceled';
}

export function createRouting(api: EDA, gate = createBoardWriteGate()) {
  // Request and job IDs belong to this extension activation in this editor session.
  const requests = new Map<string, Entry>();
  const jobs = new Map<string, Entry>();
  let active: Entry | undefined;

  async function checkNets(names: string[]) {
    const present = new Set(await api.pcb_Net.getAllNetsName());
    const missing = names.filter(name => !present.has(name));
    if (missing.length) throw new BoardAccessError('UNKNOWN_NETS', 'PCB 上未找到网络：' + missing.join('、'));
  }

  async function start(input: RouteInput, entry: Entry) {
    const result = entry.result;
    let submitting = false;
    let submittedAt = 0;
    try {
      const source = await activeBoard(api, input.boardId);
      if (!source.parentProjectUuid) throw new BoardAccessError('NO_PROJECT', '源 PCB 缺少工程标识。');
      await Promise.all([checkNets(input.nets), checkRouteLayers(api, input.options.layers)]);
      const sourceRecords = await canvasRecords(api);
      const copy = await openVerifiedCopy(api, source, sourceRecords, id => { result.copyId = id; });
      entry.copy = copy;
      await Promise.all([checkNets(input.nets), checkRouteLayers(api, input.options.layers)]);
      await verifyFocus(api, copy);
      submitting = true;
      submittedAt = Date.now();
      const job = await api.pcb_Document.startAutoRouting({
        RoutingNets: [...input.nets],
        ...conventionalRouteSettings(input.options),
      });
      if (!job?.jobId || jobs.has(job.jobId)) throw new BoardAccessError('INVALID_JOB', '宿主未返回独立作业标识。');
      result.jobId = job.jobId;
      jobs.set(job.jobId, entry);
      result.state = 'submitted';
    } catch (error) {
      // The SDK explicitly throws these typed validation errors before a job
      // starts. A missing handle or a transport failure may hide a running job.
      const code = error && typeof error === 'object' && 'code' in error ? error.code : undefined;
      const rejected = submitting && (code === 'DOCUMENT_NOT_ACTIVE' || code === 'INVALID_PARAM');
      result.state = submitting && !rejected ? 'unknown' : 'failed';
      result.error = {
        code: rejected ? code : error instanceof BoardAccessError ? error.code : 'ROUTE_HOST_ERROR',
        message: error && typeof error === 'object' && 'message' in error ? String(error.message) : String(error),
      };
      if (result.state === 'unknown' && entry.copy) {
        // Host 4.1 can return an untyped rejection while its editor log
        // identifies invalid import rules. Preserve the uncertain job state.
        try {
          await verifyFocus(api, entry.copy);
          const logs = await api.sys_Log.sort('error' as ESYS_LogType);
          await verifyFocus(api, entry.copy);
          const recent = logs.filter(line => line.timestamp >= submittedAt && line.timestamp <= Date.now());
          const warnings: NonNullable<RouteResult['startupRuleWarnings']> = [];
          if (recent.some(line => /Found incorrect via size/i.test(line.message))) warnings.push('invalid-via-size');
          if (recent.some(line => /Found incorrect track width/i.test(line.message))) warnings.push('invalid-track-width');
          if (warnings.length) result.startupRuleWarnings = warnings;
        } catch { /* A missing log service cannot establish the submission outcome. */ }
      }
      if (result.state === 'failed') { active = undefined; entry.release(); }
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
    if (isTerminal(result.state) && active === entry) { active = undefined; entry.release(); }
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
      const { sourceBoardId, nets, options } = previous.result;
      if (sourceBoardId !== input.boardId || JSON.stringify(nets) !== JSON.stringify(input.nets) ||
          JSON.stringify(options) !== JSON.stringify(input.options)) {
        throw new BoardAccessError('REQUEST_CONFLICT', '相同 requestId 已用于其他网络、源板或布线设置。');
      }
      await previous.start;
      await refresh(previous);
      return snapshot(previous);
    }
    if (active) {
      throw new BoardAccessError('ROUTER_BUSY', `请先核对请求 ${active.result.requestId} 的作业状态。`);
    }
    const entry: Entry = {
      release: gate.acquire('routeCopy ' + input.requestId),
      result: { requestId: input.requestId, sourceBoardId: input.boardId, nets: input.nets, options: input.options, state: 'preparing', saved: false, verified: false },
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

  async function save(entry: Entry) {
    await refresh(entry);
    if (entry.result.state !== 'completed' || entry.result.partial || !entry.copy) {
      throw new BoardAccessError('ROUTE_NOT_COMPLETED', '保存副本需要 state 为 completed 且 partial 不为真。');
    }
    const release = gate.acquire('saveRouteCopy ' + entry.result.jobId);
    try {
      await verifyFocus(api, entry.copy);
      if (!await api.pcb_Document.save()) throw new BoardAccessError('COPY_SAVE_FAILED', '宿主未确认保存布线副本。');
      await verifyFocus(api, entry.copy);
      entry.result.saved = true;
    } finally {
      release();
    }
  }

  async function saveRouteCopy(params: unknown) {
    const entry = knownJob(params);
    if (!entry.result.saved) {
      entry.save ??= save(entry).finally(() => { entry.save = undefined; });
      await entry.save;
    }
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

  return { routeCopy, routeStatus, saveRouteCopy, cancelRoute };
}
