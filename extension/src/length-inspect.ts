import { activeCanvas, type CanvasTarget } from './board-context';
import type { OnlineMethods } from './online';
import { segmentDistance } from './region';

interface Query extends CanvasTarget {
  nets: string[];
  referenceNets?: string[];
}

type Point = { x: number; y: number };
type Edge = { start: Point; end: Point; layer: number; width: number; arc: boolean };
type LayerLength = { layer: number; centerlineMil: number; lineCount: number; arcCount: number };
type PinCache = Map<string, Promise<IPCB_PrimitiveComponentPad[] | undefined>>;
type Topology = 'point-to-point' | 'multi-terminal' | 'branched' | 'disconnected' | 'unknown';

function nonempty(name: unknown): name is string {
  return typeof name === 'string' && !!name.trim();
}

function names(value: unknown): value is string[] {
  return Array.isArray(value) && value.length > 0 && value.every(nonempty) && new Set(value).size === value.length;
}

// SDK wire values: top, bottom, INNER_1 ... INNER_30.
function copperLayer(layer: number) {
  return Number.isSafeInteger(layer) && (layer === 1 || layer === 2 || (layer >= 15 && layer <= 44));
}

async function optional<T>(read: () => Promise<T>) {
  try { return await read(); } catch { return undefined; }
}

// Older hosts may return an object keyed by pair name rather than an array.
function groups<T>(raw: unknown, parse: (row: Record<string, unknown>) => T | undefined, wanted: (value: T) => boolean) {
  const items: T[] = [];
  if (!raw || typeof raw !== 'object') return { state: 'unknown', items };
  let state = 'resolved';
  for (const row of Object.values(raw)) {
    const item = row && typeof row === 'object' ? parse(row) : undefined;
    if (!item) state = 'partial';
    else if (wanted(item)) items.push(item);
  }
  return { state, items };
}

// pcb_PrimitivePad.getAll() alone can omit component pads. Page through the
// entire net, retaining parent IDs so repeated pad numbers stay distinct.
async function inventory(api: EDA, net: string) {
  const items: IPCB_PrimitiveSummary[] = [];
  const seen = new Set<string>();
  const ids = new Set<string>();
  let cursor: string | undefined;
  let total: number | undefined;
  do {
    const page = await api.pcb_Primitive.findPrimitives({ net, limit: 1000, cursor });
    if (!Array.isArray(page.items) || typeof page.hasMore !== 'boolean' ||
        page.items.some(p => p.net !== net || !nonempty(p.primitiveId))) return;
    for (const p of page.items) {
      const id = JSON.stringify([p.componentId, p.primitiveId]);
      if (ids.has(id)) return;
      ids.add(id);
      items.push(p);
    }
    if (page.total !== undefined) {
      if (total !== undefined && page.total !== total) return;
      total = page.total;
    }
    if (!page.hasMore) return !page.nextCursor && (total === undefined || total === items.length) ? items : undefined;
    cursor = page.nextCursor;
    if (!nonempty(cursor) || !page.items.length || seen.has(cursor)) return;
    seen.add(cursor);
  } while (true);
}

async function terminal(api: EDA, item: IPCB_PrimitiveSummary, cache: PinCache) {
  let pad: IPCB_PrimitivePad | undefined;
  if (item.type === 'ComponentPad') {
    const parent = item.componentId;
    if (!parent) return;
    if (!cache.has(parent)) cache.set(parent, api.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(parent));
    const pins = await cache.get(parent);
    pad = pins?.find(p => p.getState_PrimitiveId() === item.primitiveId);
  } else {
    pad = await api.pcb_PrimitivePad.get(item.primitiveId);
  }
  if (!pad || pad.getState_PrimitiveId() !== item.primitiveId || pad.getState_Net() !== item.net) return;
  const x = pad.getState_X(), y = pad.getState_Y(), layer = pad.getState_Layer();
  if (!Number.isFinite(x) || !Number.isFinite(y) || !(layer === 12 || copperLayer(layer))) return;
  return { x, y, layer, id: item.primitiveId, componentId: item.componentId,
    designator: item.designator, padNumber: pad.getState_PadNumber() };
}

type Terminal = NonNullable<Awaited<ReturnType<typeof terminal>>>;
const coord = (p: Point) => p.x + ',' + p.y;

// An endpoint graph is a conservative test for a single center-to-center
// path, not an electrical connectivity solver. Never join by XY across
// layers without a through via. Do not count a disconnected cycle as length.
function topology(edges: Edge[], vias: IPCB_PrimitiveVia[], pads: Terminal[], issues: Set<string>): Topology {
  const switches = new Map<string, Set<number>>();
  for (const via of vias) {
    const x = via.getState_X(), y = via.getState_Y();
    const key = coord({ x, y });
    if (via.getState_ViaType() !== 0 || !Number.isFinite(x) || !Number.isFinite(y) || switches.has(key)) {
      issues.add('unsupported-via');
    }
    switches.set(key, new Set());
  }
  const graph = new Map<string, string[]>();
  function node(p: Point, layer: number) {
    const key = coord(p), via = switches.get(key);
    via?.add(layer);
    return via ? key : key + '@' + layer;
  }
  for (const e of edges) {
    const a = node(e.start, e.layer), b = node(e.end, e.layer);
    if (!graph.has(a)) graph.set(a, []);
    if (!graph.has(b)) graph.set(b, []);
    graph.get(a)!.push(b);
    graph.get(b)!.push(a);
  }
  // Via-in-pad: the SMD pad itself supplies the second connected layer.
  // A through hole pad already spans the stack; a coincident via is ambiguous.
  for (const pad of pads) {
    const via = switches.get(coord(pad));
    if (!via) continue;
    if (pad.layer === 12 || via.has(pad.layer)) issues.add('ambiguous-pad-via');
    via.add(pad.layer);
  }
  if ([...switches.values()].some(layers => layers.size !== 2)) issues.add('via-layer-count');
  const ends = [...graph].filter(([, adj]) => adj.length === 1).map(([key]) => key);
  if ([...graph.values()].some(adj => adj.length > 2)) {
    issues.add('branch-at-endpoint');
    return 'branched';
  }
  if (ends.length !== 2) {
    issues.add('not-one-open-chain');
    return 'unknown';
  }
  const visited = new Set<string>();
  const todo = [ends[0]];
  while (todo.length) {
    const key = todo.pop()!;
    if (visited.has(key)) continue;
    visited.add(key);
    todo.push(...graph.get(key)!);
  }
  if (visited.size !== graph.size) issues.add('separate-copper');
  const touches = (p: Terminal, key: string) => p.layer === 12
    ? key.startsWith(coord(p) + '@') : key === (switches.has(coord(p)) ? coord(p) : coord(p) + '@' + p.layer);
  if (!pads.some((p, i) => touches(p, ends[0]) && touches(pads[1 - i], ends[1]))) issues.add('pad-center-mismatch');
  // Catch same-layer crossings, unsplit taps and folds back onto a straight.
  const straight = edges.filter(e => !e.arc);
  for (let i = 0; i < straight.length; i++) {
    const a = straight[i];
    for (let j = 0; j < i; j++) {
      const b = straight[j];
      if (a.layer !== b.layer) continue;
      const gap = (a.width + b.width) / 2;
      if (Math.max(a.start.x, a.end.x) + gap < Math.min(b.start.x, b.end.x) ||
          Math.max(b.start.x, b.end.x) + gap < Math.min(a.start.x, a.end.x) ||
          Math.max(a.start.y, a.end.y) + gap < Math.min(b.start.y, b.end.y) ||
          Math.max(b.start.y, b.end.y) + gap < Math.min(a.start.y, a.end.y)) continue;
      const shared = [a.start, a.end].find(p => coord(p) === coord(b.start) || coord(p) === coord(b.end));
      if (shared) {
        const other = coord(b.start) === coord(shared) ? b.end : b.start;
        const tail = shared === a.start ? a.end : a.start;
        if (segmentDistance(a, { start: other, end: other }) > 0 &&
            segmentDistance(b, { start: tail, end: tail }) > 0) continue;
      } else if (segmentDistance(a, b) > gap) continue;
      issues.add('straight-self-contact');
      return 'unknown';
    }
  }
  return issues.size ? 'unknown' : 'point-to-point';
}

async function measure(api: EDA, net: string, cache: PinCache, disabled: boolean) {
  if ((await api.pcb_Net.getNet(net))?.net !== net) throw Error('当前 PCB 未找到网络 ' + net);
  const [lines, arcs, vias, all, rats] = await Promise.all([
    api.pcb_PrimitiveLine.getAll(net), api.pcb_PrimitiveArc.getAll(net), api.pcb_PrimitiveVia.getAll(net),
    optional(() => inventory(api, net)), optional(() => api.pcb_Document.getRatlines({ net, limit: 1 })),
  ]);
  if (![lines, arcs, vias].every(Array.isArray)) throw Error(net + ' 的导线、圆弧或过孔未读全');
  const layers = new Map<number, LayerLength>();
  const issues = new Set<string>();
  const edges: Edge[] = [];
  const ids = new Set<string>();
  for (const item of [...lines, ...arcs, ...vias]) {
    const id = item.getState_PrimitiveId();
    if (!nonempty(id) || ids.has(id) || item.getState_Net() !== net) throw Error(net + ' 图元重复或归属不符');
    ids.add(id);
  }
  function add(trace: IPCB_PrimitiveLine | IPCB_PrimitiveArc, arc: boolean) {
    const start = { x: trace.getState_StartX(), y: trace.getState_StartY() };
    const end = { x: trace.getState_EndX(), y: trace.getState_EndY() };
    const width = trace.getState_LineWidth(), layer = trace.getState_Layer();
    const chord = Math.hypot(end.x - start.x, end.y - start.y);
    if (![start.x, start.y, end.x, end.y, width, chord].every(Number.isFinite) || !chord || width <= 0 || !copperLayer(layer)) {
      throw Error(net + ' 导线几何或铜层无效');
    }
    let length = chord;
    if (arc) {
      const degrees = (trace as IPCB_PrimitiveArc).getState_ArcAngle();
      if (!Number.isFinite(degrees) || !degrees || Math.abs(degrees) >= 360) throw Error(net + ' 圆弧角度无效');
      const half = Math.abs(degrees) * Math.PI / 360;
      length = chord * (half / Math.sin(half));
    }
    const row = layers.get(layer) ?? { layer, centerlineMil: 0, lineCount: 0, arcCount: 0 };
    row.centerlineMil += length;
    if (arc) row.arcCount++; else row.lineCount++;
    layers.set(layer, row);
    edges.push({ start, end, layer, width, arc });
  }
  lines.forEach(line => add(line, false));
  arcs.forEach(arc => add(arc, true));
  const byLayer = [...layers.values()].sort((a, b) => a.layer - b.layer);
  const centerlineMil = byLayer.reduce((sum, r) => sum + r.centerlineMil, 0);
  if (!Number.isFinite(centerlineMil)) throw Error(net + ' 长度无效');

  const padItems = all?.filter(p => p.type === 'Pad' || p.type === 'ComponentPad');
  const padCount = padItems?.length ?? null;
  if (disabled) issues.add('ratline-calculation-inactive');
  if (!all) issues.add('inventory-unavailable');
  for (const p of all ?? []) {
    if (p.type === 'Pad' || p.type === 'ComponentPad') continue;
    if (!['Line', 'Arc', 'Via'].includes(p.type)) issues.add('unmodeled-' + p.type);
    else if (!ids.delete(p.primitiveId)) issues.add('inventory-mismatch');
  }
  if (ids.size) issues.add('inventory-mismatch');
  if (padCount !== 2) issues.add('requires-two-physical-pads');
  const pads: Terminal[] = [];
  if (padCount === 2) {
    for (const item of padItems!) {
      const pin = await optional(() => terminal(api, item, cache));
      if (pin) pads.push(pin);
    }
    if (pads.length !== 2) issues.add('pad-geometry-unavailable');
  }
  const open = Array.isArray(rats?.items) && rats.items.some(r => r.net === net);
  if (open) issues.add('ratline');
  else if (!rats || !Array.isArray(rats.items) || rats.items.length || rats.hasMore !== false || rats.nextCursor || rats.total) {
    issues.add('ratlines-unknown');
  }
  let kind: Topology = 'unknown';
  if (padCount !== null && padCount > 2) kind = 'multi-terminal';
  else if (open || !edges.length && padCount === 2 && !issues.size) kind = 'disconnected';
  else if (pads.length === 2) kind = topology(edges, vias, pads, issues);
  return { net, centerlineMil, byLayer, viaCount: vias.length, padCount, pads, topology: kind,
    comparable: kind === 'point-to-point', issues: [...issues] };
}

export async function inspectLengthGroup(api: EDA, input: Query) {
  if (!input || !nonempty(input.projectId) || !nonempty(input.documentId) || !names(input.nets)) {
    throw Error('需要工程、PCB UUID 及非空且不重复的网络名数组 nets');
  }
  if (input.referenceNets !== undefined && (!names(input.referenceNets) || input.referenceNets.length > 2 ||
      !input.referenceNets.every(n => input.nets.includes(n)))) throw Error('referenceNets 需要 nets 中 1 或 2 个不同网名');
  const referenceNets = input.referenceNets ?? [];
  const doc = await activeCanvas(api, input);
  if (doc.documentType !== 3) throw Error('检查线长需要当前 PCB');
  const [pairs, equal, calculation] = await Promise.all([
    optional(() => api.pcb_Drc.getAllDifferentialPairs()), optional(() => api.pcb_Drc.getAllEqualLengthNetGroups()),
    optional(() => api.pcb_Document.getCanvasUpdateCalculationStatus?.() ?? api.pcb_Document.getCalculatingRatlineStatus()),
  ]);
  const cache: PinCache = new Map();
  const rows = [];
  for (const net of input.nets) rows.push(await measure(api, net, cache, calculation === 'inactive'));
  const current = await activeCanvas(api, input);
  if (current.documentType !== 3 || current.tabId !== doc.tabId) throw Error('检查期间 PCB 标签已切换，请重新绑定');
  const byNet = new Map(rows.map(r => [r.net, r]));
  const length = (net: string) => {
    const row = byNet.get(net);
    return row?.comparable ? row.centerlineMil : null;
  };
  const skew = (p: string, n: string) => {
    const a = length(p), b = length(n);
    return a !== null && b !== null ? a - b : null;
  };
  const differentialPairs = groups(pairs, ({ name, positiveNet, negativeNet }) =>
    nonempty(name) && nonempty(positiveNet) && nonempty(negativeNet) && positiveNet !== negativeNet
      ? { name, positiveNet, negativeNet, pairSkewMil: skew(positiveNet, negativeNet) } : undefined,
    pair => byNet.has(pair.positiveNet) || byNet.has(pair.negativeNet));
  const equalLengthGroups = groups(equal, ({ name, nets }) =>
    nonempty(name) && names(nets) ? { name, nets } : undefined, g => g.nets.some(n => byNet.has(n)));
  const refs = referenceNets.map(length);
  const referenceMeanMil = refs.length && refs.every((r): r is number => r !== null)
    ? refs.reduce((sum, r) => sum + r / refs.length, 0) : null;
  // Moving only the shared reference cannot shrink the range between the
  // longest and shortest member. Even a subset gives a valid lower bound.
  const members = rows.filter(r => !referenceNets.includes(r.net));
  const ordered = members.filter(r => r.comparable).sort((a,b) => a.centerlineMil - b.centerlineMil);
  const low = ordered[0], high = ordered.at(-1);
  const referenceOnlyBound = referenceMeanMil !== null && low && high && low !== high ? {
    shortestNet: low.net, longestNet: high.net, included: ordered.length,
    excluded: members.filter(r => !r.comparable).map(r => r.net),
    bestPossibleWorstErrorMil: (high.centerlineMil - low.centerlineMil) / 2,
    note: '不改变被比较各线时，只挪动公共基准所能达到的最坏绝对偏差下界。仅按可比的平面中心线估算。',
  } : null;
  return { projectId: input.projectId, documentId: input.documentId, tabId: doc.tabId, unit: 'mil',
    basis: '按网合计直线及圆弧中心线，含盘内段，不含孔深。仅比较端点图可确认的双端单路径。几何估计，不能证明时延、实铜连通或 DRC。',
    referenceNets, referenceMeanMil, pairSkewMil: refs.length === 2 ? skew(referenceNets[0], referenceNets[1]) : null,
    differentialPairs, equalLengthGroups, referenceOnlyBound, ratlineCalculation: calculation ?? 'unknown',
    nets: rows.map(row => ({ ...row, deviationMil: row.comparable && referenceMeanMil !== null
      ? row.centerlineMil - referenceMeanMil : null })) };
}

export function installLengthInspection(api: EDA, methods: OnlineMethods): void {
  methods.set('inspectLengthGroup', {
    description: '只读检查 PCB 分层中心线长度和换层孔，列出差分与等长组。多端、分支或路径不明时不报匹配偏差。单位 mil，仅几何。',
    params: [['projectId', 'string', '当前工程 UUID', true], ['documentId', 'string', '当前 PCB UUID', true],
      ['nets', 'string[]', '非空、无重复的目标网络名', true],
      ['referenceNets', 'string[]', '目标中的一网或两网。偏差为各网减基准均长，对内差为首网减次网']],
    invoke: input => inspectLengthGroup(api, input as Query),
  });
}
