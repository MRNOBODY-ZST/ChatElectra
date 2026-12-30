import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canonicalJson, canvasRecords, createBoardWriteGate, openVerifiedCopy, sameCanvas, type CanvasRecords } from './board-copy';

interface Pose { x: number; y: number; rotation: number }
interface Move { id: string; from: Pose; to: Pose }
export interface PlacementPreviewParams { boardId: string; moves: Array<{ id: string; x: number; y: number; rotation?: number }> }
export interface PlacementApplyParams { boardId: string; previewId: string; requestId: string }
interface Preview { source: IDMT_EditorDocumentItem; records: CanvasRecords; moves: Move[] }
interface PlacementResult extends PlacementApplyParams {
  copyBoardId?: string;
  moves: Move[];
  confirmedIds: string[];
  state: 'completed' | 'failed' | 'partial';
  verified: boolean;
  error?: { code: string; message: string };
}

function fields(input: unknown, keys: string[]): Record<string, unknown> {
  if (!input || typeof input !== 'object' || Array.isArray(input) || Object.keys(input).some(key => !keys.includes(key))) {
    throw new BoardAccessError('INVALID_PLACEMENT_INPUT', '布局参数包含未知字段或不是对象。');
  }
  return input as Record<string, unknown>;
}
function requiredId(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) throw new BoardAccessError('INVALID_PLACEMENT_INPUT', '标识符须为非空字符串。');
  return value;
}
function finite(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new BoardAccessError('INVALID_PLACEMENT_INPUT', '位置与旋转须为有限数值。');
  return value;
}

function getPose(component: IPCB_PrimitiveComponent | undefined, id: string): Pose {
  if (!component || component.getState_PrimitiveId() !== id) throw new BoardAccessError('UNKNOWN_COMPONENT', '未在 PCB 中读到器件 ' + id);
  if (component.getState_PrimitiveLock() !== false) throw new BoardAccessError('LOCKED_COMPONENT', '器件已锁定或无法确认其锁定状态：' + id);
  return { x: finite(component.getState_X()), y: finite(component.getState_Y()), rotation: finite(component.getState_Rotation()) };
}

function samePose(a: Pose, b: Pose) {
  const turn = Math.abs((a.rotation - b.rotation) % 360);
  return Math.abs(a.x - b.x) <= 1e-6 && Math.abs(a.y - b.y) <= 1e-6 && Math.min(turn, 360 - turn) <= 1e-6;
}

function cloneMoves(moves: Move[]) {
  return moves.map(move => ({ id: move.id, from: { ...move.from }, to: { ...move.to } }));
}

// Native ATTR positions in 4.1 are rounded to 0.001 mil. A hidden label
// can have null coordinates and still rotate with its parent component.
function followsComponent(before: Record<string, unknown>, after: Record<string, unknown>, move: Move) {
  const delta = move.to.rotation - move.from.rotation;
  const degrees = Number(before.angle) + delta;
  if (typeof before.angle !== 'number' || typeof after.angle !== 'number' ||
      Math.abs(after.angle - degrees - 360 * Math.round((after.angle - degrees) / 360)) > 0.001) return false;
  if (before.x === null && before.y === null) return after.x === null && after.y === null;
  if (typeof before.x !== 'number' || typeof before.y !== 'number' || typeof after.x !== 'number' || typeof after.y !== 'number') return false;
  const radians = delta * Math.PI / 180;
  const dx = before.x - move.from.x, dy = before.y - move.from.y;
  const x = move.to.x + dx * Math.cos(radians) - dy * Math.sin(radians);
  const y = move.to.y + dx * Math.sin(radians) + dy * Math.cos(radians);
  return Math.abs(after.x - x) <= 0.002 && Math.abs(after.y - y) <= 0.002;
}

// A moved component and its attached labels may change pose. Unrecognized records and all
// connectivity, rule, footprint, copper and protected geometry must match.
function placementOnly(original: CanvasRecords, modified: CanvasRecords, moves: Move[]): boolean {
  if (original.size !== modified.size) return false;
  const moved = new Map(moves.map(move => [move.id, move]));
  for (const [key, expected] of original) {
    const after = modified.get(key);
    if (expected === after) continue;
    if (after === undefined) return false;
    const header = JSON.parse(key);
    const beforePayload = JSON.parse(expected), afterPayload = JSON.parse(after);
    if (header.type === 'ATTR') {
      const move = moved.get(beforePayload.parentId);
      if (!move || !followsComponent(beforePayload, afterPayload, move)) return false;
    } else if (header.type !== 'COMPONENT' || !moved.has(header.id)) return false;
    for (const field of ['x', 'y', 'angle']) { delete beforePayload[field]; delete afterPayload[field]; }
    if (canonicalJson(beforePayload) !== canonicalJson(afterPayload)) return false;
  }
  return true;
}

export function createPlacement(api: EDA, gate = createBoardWriteGate()) {
  // Bound memory retained for native canvas snapshots. Applying an evicted
  // preview requires another read-only preview; request receipts stay usable.
  const previews = new Map<string, Preview>();
  const requests = new Map<string, { boardId: string; previewId: string; result: Promise<PlacementResult> }>();
  const activation = Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
  let sequence = 0;

  async function previewPlacement(input: unknown) {
    const params = fields(input, ['boardId', 'moves']);
    const boardId = requiredId(params.boardId);
    if (!Array.isArray(params.moves) || !params.moves.length || params.moves.length > 100) {
      throw new BoardAccessError('INVALID_PLACEMENT_INPUT', '单个预览须包含 1 至 100 项器件移动。');
    }
    const targets = params.moves.map(item => {
      const move = fields(item, ['id', 'x', 'y', 'rotation']);
      return { id: requiredId(move.id), x: finite(move.x), y: finite(move.y),
        rotation: move.rotation === undefined ? undefined : finite(move.rotation) };
    });
    const ids = targets.map(target => target.id);
    if (new Set(ids).size !== ids.length) throw new BoardAccessError('INVALID_PLACEMENT_INPUT', '同一预览中不可重复指定器件。');
    const source = await activeBoard(api, boardId);
    if (!source.parentProjectUuid) throw new BoardAccessError('NO_PROJECT', '源 PCB 缺少工程标识。');
    const [components, records] = await Promise.all([api.pcb_PrimitiveComponent.get(ids), canvasRecords(api)]);
    await verifyFocus(api, source);
    const byId = new Map(components.map(c => [c.getState_PrimitiveId(), c]));
    const moves = targets.map(({ id, x, y, rotation }) => {
      const from = getPose(byId.get(id), id);
      return { id, from, to: { x, y, rotation: rotation ?? from.rotation } };
    });
    if (previews.size >= 4) previews.delete(previews.keys().next().value!);
    const previewId = 'placement-' + activation + '-' + ++sequence;
    previews.set(previewId, { source, records, moves });
    return { projectId: source.parentProjectUuid, boardId, previewId, unit: 'mil',
      axes: { positiveX: 'right', positiveY: 'up' }, moves: cloneMoves(moves) };
  }

  async function apply(preview: Preview, params: PlacementApplyParams): Promise<PlacementResult> {
    const { source, records, moves } = preview;
    const result: PlacementResult = { ...params, moves: cloneMoves(moves), confirmedIds: [], state: 'failed', verified: false };
    let dispatched = false;
    try {
      await verifyFocus(api, source);
      const current = await canvasRecords(api);
      await verifyFocus(api, source);
      if (!sameCanvas(records, current)) throw new BoardAccessError('STALE_PREVIEW', '源 PCB 在预览后已改变，请重新预览。');
      const copy = await openVerifiedCopy(api, source, records, id => { result.copyBoardId = id; });
      for (const move of moves) {
        const observed = getPose(await api.pcb_PrimitiveComponent.get(move.id), move.id);
        if (!samePose(observed, move.from)) throw new BoardAccessError('STALE_PREVIEW', '器件起始姿态与预览不符：' + move.id);
        await verifyFocus(api, copy);
        dispatched = true;
        await api.pcb_PrimitiveComponent.modify(move.id, move.to);
        const actual = getPose(await api.pcb_PrimitiveComponent.get(move.id), move.id);
        await verifyFocus(api, copy);
        if (!samePose(actual, move.to)) throw new BoardAccessError('PLACEMENT_MISMATCH', '器件姿态与目标不符：' + move.id);
        result.confirmedIds.push(move.id);
      }
      const [after, finalComponents] = await Promise.all([
        canvasRecords(api), api.pcb_PrimitiveComponent.get(moves.map(move => move.id)),
      ]);
      await verifyFocus(api, copy);
      if (!placementOnly(records, after, moves)) throw new BoardAccessError('PROTECTED_RECORD_CHANGED', '副本存在未预期的原生记录变更。');
      const finalById = new Map(finalComponents.map(component => [component.getState_PrimitiveId(), component]));
      for (const move of moves) {
        if (!samePose(getPose(finalById.get(move.id), move.id), move.to)) {
          throw new BoardAccessError('PLACEMENT_MISMATCH', '保存前的器件姿态与目标不符：' + move.id);
        }
      }
      if (!await api.pcb_Document.save()) throw new BoardAccessError('SAVE_FAILED', '宿主未确认保存 PCB 副本。');
      await verifyFocus(api, copy);
      result.state = 'completed';
      result.verified = true;
    } catch (error) {
      result.state = dispatched ? 'partial' : 'failed';
      result.error = { code: error instanceof BoardAccessError ? error.code : 'PLACEMENT_HOST_ERROR',
        message: error instanceof Error ? error.message : String(error) };
    }
    return result;
  }

  async function applyPlacementCopy(input: unknown) {
    const args = fields(input, ['boardId', 'previewId', 'requestId']);
    const boardId = requiredId(args.boardId), previewId = requiredId(args.previewId), requestId = requiredId(args.requestId);
    let receipt = requests.get(requestId);
    if (receipt) {
      if (receipt.boardId !== boardId || receipt.previewId !== previewId) throw new BoardAccessError('REQUEST_CONFLICT', '此 requestId 已用于其他布局请求。');
    } else {
      const plan = previews.get(previewId);
      if (!plan || plan.source.uuid !== boardId) throw new BoardAccessError('UNKNOWN_PREVIEW', '当前会话在该源板上没有此布局预览，请重新预览。');
      const release = gate.acquire('applyPlacementCopy ' + requestId);
      receipt = { boardId, previewId, result: apply(plan, { boardId, previewId, requestId }).finally(release) };
      requests.set(requestId, receipt);
    }
    const result = await receipt.result;
    return { ...result, moves: cloneMoves(result.moves), confirmedIds: [...result.confirmedIds], error: result.error && { ...result.error } };
  }

  return { previewPlacement, applyPlacementCopy };
}
