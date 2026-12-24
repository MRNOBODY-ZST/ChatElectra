import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canvasDigest, canvasRecords, openVerifiedBoardCopy, openVerifiedCopy, sameCanvas, verifyBoardCopyPairs, type BoardWriteGate, type CanvasRecords } from './board-copy';
import { readBoardPair, type BoardPair } from './board-pair';
import { checkRouteLayers } from './route-options';

type Point = { x: number; y: number };
type PathArgs = { boardId: string; requestId: string; net: string; layer: TPCB_LayersOfCopper; widthMil: number; points: Point[];
  copyScope: 'pcb-only' | 'board-with-schematic' };
type Segment = { id: string; start: Point; end: Point };
type PathReadback = { net: string; layer: TPCB_LayersOfCopper; widthMil: number; segments: Segment[] };
type BatchResult = {
  sourceBoardId: string; copyId?: string; requestId: string; paths: PathReadback[];
  copyScope: 'pcb-only' | 'board-with-schematic'; sourcePair?: BoardPair; copyPair?: BoardPair; copyBoardName?: string;
  state: 'failed' | 'partial' | 'completed'; geometryVerified: boolean; protectedRecordsVerified: boolean; saved: boolean; verified: false;
  savedDesignSha256?: string; error?: { code: string; message: string };
};
const toleranceMil = 0.0001;

function pathArgs(fields: Record<string, unknown>): PathArgs {
  const { boardId, requestId, net, layer, widthMil, points, copyScope = 'pcb-only' } = fields;
  const invalid = (msg: string): never => { throw new BoardAccessError('INVALID_PATH', msg); };
  if (typeof boardId !== 'string' || !boardId.trim() || typeof requestId !== 'string' ||
      !requestId.trim() || typeof net !== 'string' || !net.trim()) return invalid('需要 boardId、requestId 和精确网络名。');
  if (typeof layer !== 'number' || !Number.isSafeInteger(layer) || layer < 1 ||
      typeof widthMil !== 'number' || !Number.isFinite(widthMil) || widthMil <= 0) return invalid('需要有效图层和有限的正线宽。');
  if (copyScope !== 'pcb-only' && copyScope !== 'board-with-schematic') return invalid('copyScope 只能是 pcb-only 或 board-with-schematic。');
  if (!Array.isArray(points) || points.length < 2 || points.length > 129) return invalid('points 须为 2 至 129 个连续 mil 坐标。');
  const path: Point[] = [];
  for (const point of points) {
    if (!point || typeof point !== 'object' || Object.keys(point).length !== 2 ||
        !Object.hasOwn(point, 'x') || !Object.hasOwn(point, 'y') ||
        !Number.isFinite(point.x) || !Number.isFinite(point.y)) return invalid('每个路径点只含有限数值 x、y。');
    const last = path.at(-1);
    if (last) {
      const distance = Math.hypot(point.x - last.x, point.y - last.y);
      if (!Number.isFinite(distance) || distance <= toleranceMil) return invalid('相邻路径点超出坐标范围或距离小于等于 0.0001 mil。');
    }
    path.push({ x: point.x, y: point.y });
  }
  return { boardId, requestId, net, layer, widthMil, points: path, copyScope };
}

type Copper = { start: Point; end: Point; widthMil: number };
// The editor can split or merge collinear copper at intersections. Project real
// matching copper onto the requested segment and check coverage including gaps.
export function covered({ start, end, widthMil }: Copper, copper: Copper[]): boolean {
  const length = Math.hypot(end.x - start.x, end.y - start.y);
  const dx = (end.x - start.x) / length, dy = (end.y - start.y) / length;
  const distance = (p: Point) => (p.x - start.x) * dy - (p.y - start.y) * dx;
  const offset = (p: Point) => (p.x - start.x) * dx + (p.y - start.y) * dy;
  const intervals: { first: number; last: number }[] = [];
  for (const line of copper) {
    if (Math.abs(line.widthMil - widthMil) > toleranceMil) continue;
    if (!(Math.abs(distance(line.start)) <= toleranceMil && Math.abs(distance(line.end)) <= toleranceMil)) continue;
    const a = offset(line.start), b = offset(line.end);
    const first = Math.min(a, b), last = Math.max(a, b);
    if (last >= -toleranceMil && first <= length + toleranceMil) intervals.push({ first, last });
  }
  intervals.sort((a, b) => a.first - b.first);
  let endpoint = 0;
  for (const interval of intervals) {
    if (interval.first > endpoint + toleranceMil) break;
    endpoint = Math.max(endpoint, interval.last);
    if (endpoint >= length - toleranceMil) return true;
  }
  return false;
}

// Adding copper can split or merge unlocked LINE records on the target net.
// Every other native record, including locked target copper, stays protected.
function targetLine(key: string, value: string, args: PathArgs): Copper | undefined {
  if (JSON.parse(key).type !== 'LINE') return;
  const line = JSON.parse(value);
  if (!line || line.netName !== args.net || line.layerId !== args.layer || line.locked !== false ||
      ![line.startX, line.startY, line.endX, line.endY, line.width].every(Number.isFinite) ||
      line.width <= 0 || (line.startX === line.endX && line.startY === line.endY)) return;
  return { start: { x: line.startX, y: line.startY }, end: { x: line.endX, y: line.endY }, widthMil: line.width };
}

function onlyTargetLinesDiffer(before: CanvasRecords, after: CanvasRecords, args: PathArgs) {
  const removed: Copper[] = [], added: Copper[] = [];
  for (const [key, value] of before) {
    if (after.get(key) === value) continue;
    const line = targetLine(key, value, args);
    if (!line) return false;
    removed.push(line);
  }
  for (const [key, value] of after) {
    if (before.get(key) === value) continue;
    const line = targetLine(key, value, args);
    if (!line) return false;
    added.push(line);
  }
  // Equal copper sets may have different IDs, segmentation and orientation.
  // Check both inclusions. Usually the small changed set is sufficient. An
  // unchanged overlapping trace can also supply coverage (e.g. deduplication);
  // parse shared target geometry only when one of the inclusions needs it.
  const requested = args.points.slice(1).map((end, i) => ({ start: args.points[i], end, widthMil: args.widthMil }));
  const allowed = [...removed, ...requested];
  const missingBefore = removed.filter(line => !covered(line, added));
  const extraAfter = added.filter(line => !covered(line, allowed));
  if (!missingBefore.length && !extraAfter.length) return true;
  const shared: Copper[] = [];
  for (const [key, value] of before) {
    if (after.get(key) !== value) continue;
    const line = targetLine(key, value, args);
    if (line) shared.push(line);
  }
  const finalCopper = [...added, ...shared], expectedCopper = [...allowed, ...shared];
  return missingBefore.every(line => covered(line, finalCopper)) && extraAfter.every(line => covered(line, expectedCopper));
}

// Partition the final delta by authorized net and reject every change outside
// those partitions. The single-path geometry proof then applies to each net.
function changesMatchPaths(before: CanvasRecords, after: CanvasRecords, paths: PathArgs[]) {
  if (paths.length === 1) return onlyTargetLinesDiffer(before, after, paths[0]);
  const byNet = new Map(paths.map(path => [path.net, {
    path, before: new Map<string, string>(), after: new Map<string, string>()
  }]));
  for (const side of ['before', 'after'] as const) {
    const current = side === 'before' ? before : after;
    const other = side === 'before' ? after : before;
    for (const [key, value] of current) {
      const entry = JSON.parse(key).type === 'LINE' ? byNet.get(JSON.parse(value)?.netName) : undefined;
      if (entry && targetLine(key, value, entry.path)) entry[side].set(key, value);
      else if (other.get(key) !== value) return false;
    }
  }
  return [...byNet.values()].every(entry => onlyTargetLinesDiffer(entry.before, entry.after, entry.path));
}

export function createPathWriter(api: EDA, gate: BoardWriteGate) {
  const requests = new Map<string, { signature: string; result: Promise<BatchResult> }>();

  async function write(paths: PathArgs[]): Promise<BatchResult> {
    const { boardId, requestId } = paths[0];
    const result: BatchResult = { sourceBoardId: boardId, requestId, copyScope: paths[0].copyScope,
      paths: paths.map(({ net, layer, widthMil }) => ({ net, layer, widthMil, segments: [] })),
      state: 'failed', geometryVerified: false, protectedRecordsVerified: false, saved: false, verified: false };
    let dispatched = false;
    try {
      const source = await activeBoard(api, boardId);
      const layers = [...new Set(paths.map(path => path.layer))];
      for (const { net } of paths) {
        if ((await api.pcb_Net.getNet(net))?.net !== net) throw new BoardAccessError('UNKNOWN_NET', '当前板上没有该网络：' + net);
      }
      await checkRouteLayers(api, layers);
      const original = await canvasRecords(api, source.uuid);
      let copy: IDMT_EditorDocumentItem;
      if (paths[0].copyScope === 'board-with-schematic') {
        if (!source.parentProjectUuid || !await api.dmt_Project.waitForReady(source.parentProjectUuid)) {
          throw new BoardAccessError('BOARD_PAIR_UNAVAILABLE', '源 PCB 的工程身份或工程树尚未就绪。');
        }
        const sourcePair = await readBoardPair(api, source.parentProjectUuid, boardId);
        result.sourcePair = sourcePair;
        copy = await openVerifiedBoardCopy(api, source, original, sourcePair,
          name => { result.copyBoardName = name; }, id => { result.copyId = id; }, pair => { result.copyPair = pair; });
      } else {
        copy = await openVerifiedCopy(api, source, original, id => { result.copyId = id; });
      }
      await checkRouteLayers(api, layers);
      for (const [index, { net, layer, widthMil, points }] of paths.entries()) {
        for (let i = 1; i < points.length; i++) {
          const start = points[i - 1], end = points[i];
          await verifyFocus(api, copy);
          dispatched = true;
          const line = await api.pcb_PrimitiveLine.create(net, layer, start.x, start.y, end.x, end.y, widthMil, false);
          const id = line?.getState_PrimitiveId();
          if (!id) throw new BoardAccessError('SEGMENT_UNCONFIRMED', '宿主未确认该线段，检查副本后再处理。');
          result.paths[index].segments.push({ id, start, end });
        }
      }
      for (const { net, layer, widthMil, segments } of result.paths) {
        await verifyFocus(api, copy);
        const copper = (await api.pcb_PrimitiveLine.getAll(net, layer))
          .filter(line => line.getState_Net() === net && line.getState_Layer() === layer &&
            Math.abs(line.getState_LineWidth() - widthMil) <= toleranceMil)
          .map(line => ({ start: { x: line.getState_StartX(), y: line.getState_StartY() },
            end: { x: line.getState_EndX(), y: line.getState_EndY() }, widthMil: line.getState_LineWidth() }));
        if (!segments.every(s => covered({ ...s, widthMil }, copper))) {
          throw new BoardAccessError('PATH_READBACK_MISMATCH', '实际铜线未覆盖指定路径、图层和线宽：' + net);
        }
      }
      await verifyFocus(api, copy);
      result.geometryVerified = true;
      const after = await canvasRecords(api, copy.uuid);
      await verifyFocus(api, copy);
      if (!changesMatchPaths(original, after, paths)) {
        throw new BoardAccessError('PROTECTED_RECORD_CHANGED', '回读发现受保护记录变化、原有铜线缺失或出现指定路径以外的铜线。副本保留供核查。');
      }
      if (result.sourcePair && result.copyPair) {
        await verifyBoardCopyPairs(api, result.sourcePair, result.copyPair);
        await verifyFocus(api, copy);
        if (!sameCanvas(after, await canvasRecords(api, copy.uuid))) {
          result.geometryVerified = false;
          throw new BoardAccessError('PROTECTED_RECORD_CHANGED', '核对原理图配对期间副本发生变化，未保存。');
        }
        await verifyFocus(api, copy);
      }
      result.protectedRecordsVerified = true;
      if (await api.pcb_Document.save() !== true) throw new BoardAccessError('COPY_SAVE_FAILED', '铜线回读已通过，但副本保存未获确认。');
      result.saved = true;
      await verifyFocus(api, copy);
      const savedRecords = await canvasRecords(api, copy.uuid);
      await verifyFocus(api, copy);
      if (!sameCanvas(after, savedRecords)) {
        throw new BoardAccessError('SAVE_READBACK_CHANGED', '保存后活动副本的原生记录与已核验的布线结果不同。请检查副本。');
      }
      if (result.copyPair) result.savedDesignSha256 = canvasDigest(savedRecords);
      result.state = 'completed';
    } catch (error) {
      // A confirmed save survives a failed readback. The earlier checks no longer describe the saved copy.
      if (result.saved) result.geometryVerified = result.protectedRecordsVerified = false;
      result.state = dispatched || result.copyBoardName ? 'partial' : 'failed';
      result.error = { code: error instanceof BoardAccessError ? error.code : 'PATH_HOST_ERROR',
        message: error instanceof Error ? error.message : String(error) };
    }
    return result;
  }

  function submit(method: string, paths: PathArgs[]) {
    const { requestId } = paths[0];
    const signature = JSON.stringify([method, paths]);
    const existing = requests.get(requestId);
    if (existing) {
      if (existing.signature !== signature) throw new BoardAccessError('REQUEST_CONFLICT', '同一 requestId 已用于不同的路径。');
      return existing.result;
    }
    const release = gate.acquire(method + ' ' + requestId);
    const result = write(paths).finally(release);
    requests.set(requestId, { signature, result });
    return result;
  }

  return {
    routePathCopy(fields: Record<string, unknown>) {
      // Keep the v0.2 receipt shape for existing single-net callers.
      return submit('routePathCopy', [pathArgs(fields)]).then(({ paths, ...result }) => ({ ...result, ...paths[0] }));
    },
    routePathsCopy(fields: Record<string, unknown>) {
      if (fields.copyScope !== undefined) {
        throw new BoardAccessError('INVALID_PATH', 'routePathsCopy 暂不支持 board-with-schematic，请使用 routePathCopy。');
      }
      if (!Array.isArray(fields.paths) || fields.paths.length < 2 || fields.paths.length > 3) {
        throw new BoardAccessError('INVALID_PATH', '批量布线需要 2 至 3 个不同网络的路径。');
      }
      const paths = fields.paths.map(path => {
        if (!path || typeof path !== 'object' || Array.isArray(path) ||
            Object.keys(path).some(key => !['net','layer','widthMil','points'].includes(key))) {
          throw new BoardAccessError('INVALID_PATH', '每项路径只接受 net、layer、widthMil 和 points。');
        }
        return pathArgs({ ...path, boardId: fields.boardId, requestId: fields.requestId, copyScope: fields.copyScope });
      });
      if (new Set(paths.map(p => p.net)).size !== paths.length) throw new BoardAccessError('INVALID_PATH', '网络名称重复。');
      return submit('routePathsCopy', paths);
    },
  };
}
