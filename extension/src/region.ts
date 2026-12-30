import { activeBoard, BoardAccessError, boardBounds, verifyFocus } from './board-context';

type Point = { x: number; y: number };
type Segment = { start: Point; end: Point };
type PourLink = { state: 'no-linked-region' | 'lookup-unavailable' }
  | { state: 'identity-mismatch'; id: string; parent?: string; layer: number }
  | { state: 'linked-empty' | 'linked-fills-observed'; id: string; parent: string; layer: number; fillCount: number };
type Detail =
  | ({ kind: 'line'; widthMil: number } & Segment)
  | ({ kind: 'arc'; widthMil: number; angleDegrees: number } & Segment)
  | { kind: 'via'; center: Point; diameterMil: number; holeDiameterMil: number; viaType: number }
  | { kind: 'pad'; center: Point; padNumber: string; rotation: number; shape: unknown; hole: TPCB_PrimitivePadHole | null }
  | { kind: 'region'; name?: string; ruleTypes: number[] }
  | { kind: 'pour'; frameWidthMil: number; method: string | null; priority: number;
      preserveSilos: boolean; link: PourLink }
  | { kind: 'summary' | 'unavailable' };

interface RegionQuery {
  boardId: string;
  bbox: unknown;
  layers?: unknown;
  includePourState?: unknown;
  limit?: number;
  cursor?: string;
}

interface ConnectionQuery {
  boardId: string;
  net: string;
  layer?: number;
  widthMil?: number;
  clearanceMil?: number;
  marginMil?: number;
  limit?: number;
  cursor?: string;
  ratlineCursor?: string;
}

function invalid(message: string): never { throw new BoardAccessError('INVALID_INPUT', message); }

function pageLimit(value: number | undefined) {
  const limit = value === undefined ? 50 : value;
  if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) invalid('limit 须为 1 至 100 的整数。');
  return limit;
}

function requireText(value: unknown, name: string) {
  if (typeof value !== 'string' || !value.trim()) invalid(name + ' 须为非空字符串。');
}

function validateLayers(value: unknown): number[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || !value.length || value.length > 101 ||
      !value.every(layer => Number.isSafeInteger(layer) && layer > 0) ||
      new Set(value).size !== value.length) invalid('layers 需要无重复的正整数图层 ID。');
  return value;
}

function shapeSummary(shape: TPCB_PrimitivePadShape | undefined) {
  // The native polygon source can contain thousands of coordinates in SVG units.
  return shape?.[0] === 'POLYGON' ? [shape[0]] : shape;
}

function padDetail(pad: IPCB_PrimitivePad): Detail {
  return { kind: 'pad', center: { x: pad.getState_X(), y: pad.getState_Y() },
    padNumber: pad.getState_PadNumber(), rotation: pad.getState_Rotation(),
    shape: shapeSummary(pad.getState_Pad()), hole: pad.getState_Hole() };
}

function lineGeometry(line: IPCB_PrimitiveLine | IPCB_PrimitiveArc) {
  return { start: { x: line.getState_StartX(), y: line.getState_StartY() },
    end: { x: line.getState_EndX(), y: line.getState_EndY() }, widthMil: line.getState_LineWidth() };
}

async function linkedCopper(frame: IPCB_PrimitivePour): Promise<PourLink> {
  try {
    const region = await frame.getCopperRegion();
    if (region === undefined || region === null) return { state: 'no-linked-region' };
    const id = region.getState_PrimitiveId(), parent = region.getState_PourPrimitiveId(), layer = region.getState_Layer();
    if (!id || !parent || parent !== frame.getState_PrimitiveId() || layer !== frame.getState_Layer()) {
      return { state: 'identity-mismatch', id, parent, layer };
    }
    const fills = region.getState_PourFills();
    if (Array.isArray(fills)) return { state: fills.length ? 'linked-fills-observed' : 'linked-empty', id, parent, layer, fillCount: fills.length };
  } catch { /* An unavailable SDK read says nothing about the presence of copper. */ }
  return { state: 'lookup-unavailable' };
}

// Use the type-specific batch getters. The generic primitive ID lookup in
// Pro 4.1 can miss live tracks. Preserve the native page order and cursor.
async function regionPage(api: EDA, bbox: IPCB_BBox, limit: number, cursor?: string, layers?: number[], includePourState = false) {
  const page = await api.pcb_Primitive.findPrimitives({ bbox, limit, cursor, layers });
  if (page.hasMore && (!page.nextCursor || page.nextCursor === cursor)) {
    throw new BoardAccessError('INVALID_PAGE', '宿主未返回可用的下一页图元游标。');
  }
  const ids = (type: string) => page.items.filter(item => item.type === type).map(item => item.primitiveId);
  const details = new Map<string, Detail>();
  async function readPours() {
    const requested = page.items.filter(item => item.type === 'Pour');
    if (!includePourState || !requested.length) return;
    for (const item of requested) details.set(item.primitiveId, { kind: 'unavailable' });
    if (typeof api.pcb_PrimitivePour?.get !== 'function') return;
    // A frame and its generated copper are separate SDK primitives. Never
    // transfer the full-board fill paths for a local diagnosis.
    let frames: IPCB_PrimitivePour[];
    try { frames = await api.pcb_PrimitivePour.get(requested.map(item => item.primitiveId)); }
    catch { return; }
    await Promise.all(frames.map(async frame => {
      const id = frame.getState_PrimitiveId();
      const layer = frame.getState_Layer();
      if (!requested.some(item => item.primitiveId === id && item.layerId === layer && item.net === frame.getState_Net())) return;
      const method = frame.getState_PourFillMethod();
      details.set(id, { kind: 'pour', frameWidthMil: frame.getState_LineWidth(), method: typeof method === 'string' ? method : null,
        priority: frame.getState_PourPriority(), preserveSilos: frame.getState_PreserveSilos(), link: await linkedCopper(frame) });
    }));
  }
  async function batch<T extends IPCB_Primitive>(matching: string[], get: (ids: string[]) => Promise<T[]>,
                                                 summarize: (item: T) => Detail) {
    if (matching.length) {
      for (const id of matching) details.set(id, { kind: 'unavailable' });
      for (const item of await get(matching)) details.set(item.getState_PrimitiveId(), summarize(item));
    }
  }
  // Component pads belong to the footprint and require a lookup by parent.
  const parents = new Map<string, Set<string>>();
  for (const item of page.items) {
    if (item.type !== 'ComponentPad') continue;
    details.set(item.primitiveId, { kind: 'unavailable' });
    if (!item.componentId) continue;
    const group = parents.get(item.componentId) ?? new Set<string>();
    group.add(item.primitiveId);
    parents.set(item.componentId, group);
  }
  await Promise.all([
    readPours(),
    batch(ids('Line'), list => api.pcb_PrimitiveLine.get(list),
      item => ({ kind: 'line', ...lineGeometry(item) })),
    batch(ids('Arc'), list => api.pcb_PrimitiveArc.get(list),
      item => ({ kind: 'arc', ...lineGeometry(item), angleDegrees: item.getState_ArcAngle() })),
    batch(ids('Via'), list => api.pcb_PrimitiveVia.get(list),
      via => ({ kind: 'via', center: { x: via.getState_X(), y: via.getState_Y() },
        diameterMil: via.getState_Diameter(), holeDiameterMil: via.getState_HoleDiameter(), viaType: via.getState_ViaType() })),
    batch(ids('Pad'), list => api.pcb_PrimitivePad.get(list), padDetail),
    batch(ids('Region'), list => api.pcb_PrimitiveRegion.get(list),
      item => ({ kind: 'region', name: item.getState_RegionName(), ruleTypes: item.getState_RuleType() })),
    ...Array.from(parents, async ([parent, wanted]) => {
      const pins = await api.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(parent);
      for (const pin of pins ?? []) {
        const id = pin.getState_PrimitiveId();
        if (wanted.has(id)) details.set(id, padDetail(pin));
      }
    })
  ]);
  return { items: page.items.map(item => ({
    id: item.primitiveId, type: item.type, net: item.net, layer: item.layerId,
    locked: item.locked, bbox: item.bbox, componentId: item.componentId, designator: item.designator,
    detail: details.get(item.primitiveId) ?? { kind: 'summary' } as Detail
  })), hasMore: page.hasMore, nextCursor: page.nextCursor, total: page.total };
}

export async function inspectRegion(api: EDA, query: RegionQuery) {
  requireText(query.boardId, 'boardId');
  if (query.cursor !== undefined) requireText(query.cursor, 'cursor');
  const bbox = boardBounds(query.bbox, 'bbox');
  const layers = validateLayers(query.layers);
  if (query.includePourState !== undefined && typeof query.includePourState !== 'boolean') invalid('includePourState 须为布尔值。');
  const limit = pageLimit(query.limit);
  const doc = await activeBoard(api, query.boardId);
  const page = await regionPage(api, bbox, limit, query.cursor, layers, query.includePourState === true);
  await verifyFocus(api, doc);
  return { boardId: doc.uuid, unit: 'mil', bbox, layers, ...page };
}

function pointDistance(point: Point, a: Point, b: Point) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const squaredLength = dx * dx + dy * dy;
  const t = squaredLength ? Math.min(1, Math.max(0, ((point.x - a.x) * dx + (point.y - a.y) * dy) / squaredLength)) : 0;
  return Math.hypot(point.x - (a.x + t * dx), point.y - (a.y + t * dy));
}

function side(a: Point, b: Point, c: Point) {
  return Math.sign((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x));
}

export function segmentDistance(a: Segment, b: Segment) {
  if (side(a.start, a.end, b.start) * side(a.start, a.end, b.end) < 0 &&
      side(b.start, b.end, a.start) * side(b.start, b.end, a.end) < 0) return 0;
  return Math.min(pointDistance(a.start, b.start, b.end), pointDistance(a.end, b.start, b.end),
    pointDistance(b.start, a.start, a.end), pointDistance(b.end, a.start, a.end));
}

function finitePoint(point: Point | undefined) { return !!point && Number.isFinite(point.x) && Number.isFinite(point.y); }

function measuredClearance(path: Segment, width: number, detail: Detail): number | undefined {
  if (detail.kind === 'line' && finitePoint(detail.start) && finitePoint(detail.end) &&
      Number.isFinite(detail.widthMil) && detail.widthMil > 0) {
    return segmentDistance(path, detail) - (width + detail.widthMil) / 2;
  }
  if (detail.kind === 'via' && detail.viaType === 0 && finitePoint(detail.center) &&
      Number.isFinite(detail.diameterMil) && detail.diameterMil > 0) {
    return pointDistance(detail.center, path.start, path.end) - (width + detail.diameterMil) / 2;
  }
  return undefined;
}

type RegionItem = Awaited<ReturnType<typeof regionPage>>['items'][number];

function evaluateCandidate(path: IPCB_Ratline, items: RegionItem[],
                           query: { layer: number; widthMil: number; clearanceMil: number; net: string }) {
  const { layer, widthMil, clearanceMil } = query;
  const conflicts: { id: string; type: string; net: string; locked: boolean; edgeClearanceMil: number; shortfallMil: number }[] = [];
  const unmodeled: { id: string; type: string }[] = [];
  let checked = 0;
  for (const item of items) {
    // Same-net copper is electrically joinable. Rules and board outlines
    // still need review, even if they carry an empty or coincidental net.
    const ruleOrOutline = item.type === 'Region' || item.layer === 11;
    if (!ruleOrOutline && item.net === query.net) continue;
    if (item.type !== 'Via' && !ruleOrOutline && item.layer !== layer && item.layer !== 12) continue;
    if (item.type === 'Component' || item.type === 'Attribute' || item.type === 'Dimension') continue;
    const clearance = ruleOrOutline || (item.type !== 'Via' && item.layer !== layer)
      ? undefined : measuredClearance(path, widthMil, item.detail);
    if (clearance === undefined || !Number.isFinite(clearance) || typeof item.net !== 'string') {
      unmodeled.push({ id: item.id, type: item.type });
      continue;
    }
    checked++;
    if (clearance < clearanceMil) {
      conflicts.push({ id: item.id, type: item.type, net: item.net, locked: item.locked,
        edgeClearanceMil: clearance, shortfallMil: clearanceMil - clearance });
    }
  }
  return { verdict: conflicts.length ? 'clearance-conflict' : 'no-conflict-in-checked-primitives',
    layer, widthMil, clearanceMil, ruleSource: 'caller', checked, conflicts, unmodeled };
}

export async function diagnoseConnection(api: EDA, query: ConnectionQuery) {
  requireText(query.boardId, 'boardId');
  requireText(query.net, 'net');
  if (query.ratlineCursor !== undefined) requireText(query.ratlineCursor, 'ratlineCursor');
  if (query.cursor !== undefined) requireText(query.cursor, 'cursor');
  const { layer, widthMil, clearanceMil, marginMil } = query;
  if (layer !== undefined && !(Number.isInteger(layer) && (layer === 1 || layer === 2 || (layer >= 15 && layer <= 44)))) {
    invalid('layer 须为铜层 ID。');
  }
  if (widthMil !== undefined && (!Number.isFinite(widthMil) || widthMil <= 0)) invalid('widthMil 须为正的有限 mil 值。');
  if (clearanceMil !== undefined && (!Number.isFinite(clearanceMil) || clearanceMil < 0)) invalid('clearanceMil 须为非负的有限 mil 值。');
  if (marginMil !== undefined && (!Number.isFinite(marginMil) || marginMil <= 0)) invalid('marginMil 须为正的有限 mil 值。');
  const limit = pageLimit(query.limit);
  const doc = await activeBoard(api, query.boardId);
  const [net, calculation, rats, layers] = await Promise.all([
    api.pcb_Net.getNet(query.net), api.pcb_Document.getCalculatingRatlineStatus(),
    api.pcb_Document.getRatlines({ net: query.net, limit: 1, cursor: query.ratlineCursor }),
    layer === undefined ? undefined : api.pcb_Layer.getAllLayers()
  ]);
  await verifyFocus(api, doc);
  if (!net || net.net !== query.net) throw new BoardAccessError('UNKNOWN_NET', '当前板上没有该网络。');
  if (layers && !layers.some(entry => entry.id === layer && entry.layerStatus !== 0 &&
    (entry.type === 'SIGNAL' || entry.type === 'PLANE'))) invalid('所选铜层在当前 PCB 未启用。');
  if (rats.hasMore && (!rats.nextCursor || rats.nextCursor === query.ratlineCursor)) {
    throw new BoardAccessError('INVALID_PAGE', '宿主未返回可用的下一根飞线游标。');
  }
  const ratline = rats.items[0];
  const base = { boardId: doc.uuid, unit: 'mil', net: query.net, ratlineCalculation: calculation ?? null,
    ratline: ratline ?? null, nextRatlineCursor: rats.nextCursor, ratlineTotal: rats.total };
  if (calculation !== 'active') return { ...base, status: 'calculation-unavailable', probe: null };
  if (!ratline) return { ...base, status: 'no-ratline', probe: null };
  if (ratline.net !== query.net || !finitePoint(ratline.start) || !finitePoint(ratline.end)) {
    throw new BoardAccessError('INVALID_RATLINE', '宿主飞线的网络或端点坐标无效。');
  }
  const margin = Math.max(marginMil ?? 25, (widthMil ?? 0) / 2 + (clearanceMil ?? 0));
  const bbox = boardBounds({ left: Math.min(ratline.start.x, ratline.end.x) - margin,
    right: Math.max(ratline.start.x, ratline.end.x) + margin,
    bottom: Math.min(ratline.start.y, ratline.end.y) - margin, top: Math.max(ratline.start.y, ratline.end.y) + margin }, 'bbox');
  const probe = { kind: 'single-layer-straight-segment', bbox, marginMil: margin, verified: false };
  if (layer === undefined || widthMil === undefined || clearanceMil === undefined) {
    const missing = (['layer', 'widthMil', 'clearanceMil'] as const).filter(key => query[key] === undefined);
    return { ...base, status: 'analyzed', probe: { ...probe, verdict: 'parameters-needed', missing } };
  }
  const page = await regionPage(api, bbox, limit, query.cursor);
  await verifyFocus(api, doc);
  return { ...base, status: 'analyzed', probe: { ...probe,
    ...evaluateCandidate(ratline, page.items, { layer, widthMil, clearanceMil, net: query.net }),
    hasMore: page.hasMore, nextCursor: page.nextCursor, pageCount: page.items.length, total: page.total } };
}
