import { sha256 } from 'js-sha256';
import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canvasDigest, canvasRecords, canonicalJson, sameCanvas, verifyBoardCopyPairs, type BoardWriteGate, type CanvasRecords } from './board-copy';
import type { BoardPair } from './board-pair';
import { compareRecords } from './review';
import { checkRouteLayers } from './route-options';
import { covered } from './route-path';

type Fields = Record<string, unknown>;
type Point = { x: number; y: number };
type Segment = { id: string; start: Point; end: Point };
type Route = { sourceBoardId: string; copyId: string; requestId: string; sourcePair: BoardPair; copyPair: BoardPair;
  layer: 2; net: string; widthMil: number; segments: Segment[]; savedDesignSha256?: string };
type Frame = { id: string; net: string; layer: number };
type Region = { id: string; parent?: string; layer: number; fills: number };
function requireValue(condition: unknown, code: string, detail: string): asserts condition {
  if (!condition) throw new BoardAccessError(code, detail);
}
const named = (text: unknown): text is string => typeof text === 'string' && text.trim().length > 0;
const point = (p: Point | undefined) => p && Number.isFinite(p.x) && Number.isFinite(p.y);

// The workbench supplies this receipt from its durable local ledger. The host independently
// verifies both Board pairs and the route copper against the currently focused PCB.
function routeFor(fields: Fields): Route {
  const r = fields.routeReceipt as Route & { state: string; copyScope: string; saved: boolean;
    geometryVerified: boolean; protectedRecordsVerified: boolean } | undefined;
  requireValue(r && r.state === 'completed' && r.saved === true && r.geometryVerified === true &&
    r.protectedRecordsVerified === true && r.copyScope === 'board-with-schematic' && r.layer === 2 &&
    named(r.net) && Number.isFinite(r.widthMil) && r.widthMil > 0 && named(r.requestId) &&
    named(r.sourceBoardId) && r.copyId === fields.boardId && r.sourceBoardId !== r.copyId &&
    r.sourcePair?.pcbId === r.sourceBoardId && r.copyPair?.pcbId === r.copyId &&
    named(r.sourcePair.projectId) && r.copyPair.projectId === r.sourcePair.projectId &&
    r.sourcePair.boardName !== r.copyPair.boardName && r.sourcePair.schematicId !== r.copyPair.schematicId &&
    Array.isArray(r.sourcePair.pageIds) && r.sourcePair.pageIds.length &&
    Array.isArray(r.copyPair.pageIds) && r.sourcePair.pageIds.length === r.copyPair.pageIds.length &&
    r.copyPair.pageIds.every(id => !r.sourcePair.pageIds.includes(id)) &&
    Array.isArray(r.segments) && r.segments.length && r.segments.length <= 128 &&
    r.segments.every(s => s && named(s.id) && point(s.start) && point(s.end) &&
      Math.hypot(s.end.x-s.start.x, s.end.y-s.start.y) > 0.0001),
  'INVALID_ROUTE_RECEIPT', '需要已保存且独立配对的底层单网工作台布线回执。');
  return r;
}

function verifyRouteCopper(records: CanvasRecords, route: Route) {
  // Older receipts did not include a design digest. In either case also inspect actual native
  // copper. An ID reused for another net/layer or with changed endpoints cannot authorize refill.
  const requested = new Map(route.segments.map(s => [s.id, s]));
  const copper: { start: Point; end: Point; widthMil: number }[] = [];
  for (const [key, value] of records) {
    const { type, id } = JSON.parse(key);
    if (type !== 'LINE') continue;
    const line = JSON.parse(value);
    if (line.netName !== route.net || line.layerId !== 2 ||
        ![line.startX,line.startY,line.endX,line.endY,line.width].every(Number.isFinite)) continue;
    copper.push({ start:{x:line.startX,y:line.startY},end:{x:line.endX,y:line.endY},widthMil:line.width });
    if (!requested.has(id)) continue;
    const near = (p: Point, x: number, y: number) => Math.abs(p.x - x) <= 0.0001 && Math.abs(p.y - y) <= 0.0001;
    const s = requested.get(id)!;
    if (Math.abs(line.width - route.widthMil) <= 0.0001 &&
        ((near(s.start, line.startX, line.startY) && near(s.end, line.endX, line.endY)) ||
         (near(s.end, line.startX, line.startY) && near(s.start, line.endX, line.endY)))) requested.delete(id);
  }
  // A natively split or merged route may have new IDs. Only a full matching saved design
  // digest plus independent geometric coverage can attest that case.
  requireValue(!requested.size || (route.savedDesignSha256 &&
    [...requested.values()].every(s => covered({ ...s,widthMil:route.widthMil },copper))),
  'ROUTE_COPPER_CHANGED', '副本上的实际直铜与已保存布线路径不符。');
}

async function bottomFrames(api: EDA) {
  const all = await api.pcb_PrimitivePour.getAll();
  const frames = all.filter(p => p.getState_Layer() === 2).map(p =>
    ({ id: p.getState_PrimitiveId(), net: p.getState_Net(), layer: p.getState_Layer() }));
  requireValue(frames.length && frames.every(f => named(f.id) && named(f.net)) &&
    new Set(frames.map(f => f.id)).size === frames.length,
  'UNKNOWN_POUR_SCOPE', '无法唯一枚举底层铺铜母区及其所属网络。');
  return frames.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

async function inspect(api: EDA, route: Route) {
  const doc = await activeBoard(api, route.copyId);
  requireValue(doc.parentProjectUuid === route.copyPair.projectId, 'PROJECT_CHANGED', '当前工程与布线回执不符。');
  await verifyBoardCopyPairs(api, route.sourcePair, route.copyPair);
  await checkRouteLayers(api, [2]);
  const before = await bottomFrames(api);
  const records = await canvasRecords(api, route.copyId);
  await verifyFocus(api, doc);
  const nativeFrames = new Map<string,string>();
  for (const [key, value] of records) {
    const {type,id} = JSON.parse(key);
    if (type !== 'POUR') continue;
    const data = JSON.parse(value);
    requireValue(Number.isSafeInteger(data?.layerId), 'UNKNOWN_POUR_SCOPE', '原生铺铜母区缺少可辨识的层。');
    if (data.layerId === 2) nativeFrames.set(id,data.netName);
  }
  requireValue(nativeFrames.size === before.length && before.every(f => nativeFrames.get(f.id) === f.net),
    'UNKNOWN_POUR_SCOPE', '原生记录与宿主枚举的底层铺铜母区或网络不一致。');
  verifyRouteCopper(records, route);
  const designSha256 = canvasDigest(records);
  requireValue(!route.savedDesignSha256 || route.savedDesignSha256 === designSha256, 'ROUTE_DESIGN_CHANGED',
    '副本已偏离布线回执绑定的完整原生记录，请检查工程改动。');
  const baselineId = sha256(canonicalJson({ route, before, tab: doc.tabId, designSha256 }));
  return { doc, records, before, baselineId, designSha256 };
}

function compareDerived(before: CanvasRecords, after: CanvasRecords, frameIds: string[]) {
  const allowed = new Set(frameIds.map(id => JSON.stringify(['POURED',id])));
  return compareRecords(before,after).changed.map(({type,id,change,wasLocked,locked}) =>
    ({type,id,change,authorized:type==='POURED' && allowed.has(id) && !wasLocked && !locked}));
}

export function createCopyRefill(api: EDA, gate: BoardWriteGate) {
  async function apply(route: Route, fields: Fields, frameIds: string[]) {
    const result = {
      operation: 'refill-route-copy', sourceBoardId: route.sourceBoardId, boardId: route.copyId, copyId: route.copyId,
      projectId: route.copyPair.projectId, requestId: fields.requestId as string, routeRequestId: route.requestId,
      baselineId: fields.baselineId as string, frameIds, layer: 2, state: 'failed', saved: false as boolean | null,
      before: [] as Frame[], after: [] as Frame[], rebuilt: [] as Region[],
      recordChanges: [] as ReturnType<typeof compareDerived>, protectedRecordsVerified: false,
      pendingChecks: ['cold-reopen', 'ratlines', 'DRC', 'fresh-Gerber'],
      error: undefined as { code: string; message: string } | undefined
    };
    let started = false;
    try {
      const plan = await inspect(api, route);
      result.before = plan.before;
      requireValue(fields.baselineId === plan.baselineId, 'STALE_REFILL', '重铺预览后的 PCB、母区或活动页已发生变化。');
      requireValue(canonicalJson(frameIds) === canonicalJson(plan.before.map(f => f.id)), 'POUR_SCOPE_MISMATCH',
        '宿主按整层重铺，须明确授权预览中的全部底层母区。');
      await verifyFocus(api, plan.doc);
      started = true;
      const regions = await api.pcb_PrimitivePour.rebuildCopperRegionsByLayer(2);
      await verifyFocus(api, plan.doc);
      result.rebuilt = regions.map(p => ({ id: p.getState_PrimitiveId(), parent: p.getState_PourPrimitiveId(),
        layer: p.getState_Layer(), fills: p.getState_PourFills().length }));
      result.after = await bottomFrames(api);
      const after = await canvasRecords(api, route.copyId);
      await verifyFocus(api, plan.doc);
      result.recordChanges = compareDerived(plan.records, after, frameIds);
      result.protectedRecordsVerified = result.recordChanges.every(c => c.authorized);
      requireValue(result.protectedRecordsVerified, 'PROTECTED_RECORD_CHANGED', '重铺改变了授权范围以外的原生记录。');
      requireValue(canonicalJson(result.after) === canonicalJson(result.before) &&
        result.rebuilt.every(p => {
          const raw = after.get(canonicalJson({type:'POURED',id:JSON.stringify(['POURED',p.parent])}));
          const fills = raw && JSON.parse(raw)?.pourFill;
          return named(p.id) && p.layer === 2 && p.fills > 0 && Array.isArray(fills) && fills.length === p.fills;
        }) &&
        canonicalJson(result.rebuilt.map(p => p.parent).sort()) === canonicalJson(frameIds) &&
        new Set(result.rebuilt.map(p => p.id)).size === frameIds.length,
      'REFILL_UNVERIFIED', '宿主未返回各授权母区唯一、非空的底层派生铜。');
      await verifyBoardCopyPairs(api, route.sourcePair, route.copyPair);
      requireValue(sameCanvas(after, await canvasRecords(api, route.copyId)), 'REFILL_CHANGED_BEFORE_SAVE',
        '核验原理图配对期间副本发生变化，检查当前副本后再处理。');
      await verifyFocus(api, plan.doc);
      result.saved = null;
      const saved = await api.pcb_Document.save();
      requireValue(saved === true, 'SAVE_UNCONFIRMED', '宿主未确认保存，请重新打开副本检查。');
      result.saved = true;
      await verifyFocus(api, plan.doc);
      const savedRecords = await canvasRecords(api, route.copyId);
      await verifyFocus(api, plan.doc);
      requireValue(sameCanvas(after, savedRecords), 'SAVE_READBACK_CHANGED', '保存回读与已核验的重铺结果不同。');
      result.state = 'completed';
    } catch (error) {
      result.state = started ? 'partial' : 'failed';
      result.error = { code: error instanceof BoardAccessError ? error.code : 'REFILL_HOST_ERROR',
        message: error instanceof Error ? error.message : String(error) };
    }
    return result;
  }

  const writes = new Map<string, { signature: string; result: ReturnType<typeof apply> }>();
  return {
    async previewRouteCopyRefill(fields: Fields) {
      const route = routeFor(fields);
      const { before, baselineId, designSha256 } = await inspect(api, route);
      return { status: 'preview', sourceBoardId: route.sourceBoardId, boardId: route.copyId, projectId: route.copyPair.projectId,
        routeRequestId: route.requestId, layer: 2, routeNet: route.net, frames: before, designSha256, baselineId,
        receiptDesignBinding: route.savedDesignSha256 ? 'saved-digest' : 'legacy-segment-readback' };
    },
    applyRouteCopyRefill(fields: Fields) {
      const route = routeFor(fields);
      const frameIds = fields.frameIds;
      requireValue(named(fields.requestId) && fields.requestId !== route.requestId && named(fields.baselineId) &&
        /^[a-f0-9]{64}$/.test(fields.baselineId) && Array.isArray(frameIds) && frameIds.length &&
        frameIds.every(named) && new Set(frameIds).size === frameIds.length,
      'INVALID_REFILL', '需要重铺预览、独立的 requestId 和无重复的母区 ID。');
      const ids = [...frameIds].sort(), signature = canonicalJson([route, fields.baselineId, ids]);
      const key = JSON.stringify([route.sourceBoardId, fields.requestId]);
      const prior = writes.get(key);
      if (prior) {
        requireValue(prior.signature === signature, 'REQUEST_CONFLICT', '同一 requestId 已用于其他重铺参数。');
        return prior.result;
      }
      const release = gate.acquire('applyRouteCopyRefill ' + fields.requestId);
      const result = apply(route, fields, ids).finally(release);
      writes.set(key, { signature, result });
      return result;
    }
  };
}
