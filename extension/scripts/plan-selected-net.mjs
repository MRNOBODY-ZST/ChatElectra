import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { planTrace } from './route-planner.mjs';
import { readRoutingRevision } from './routing-context.mjs';

// Official MCP invoke exposes a restricted editor sandbox. Use the pinned
// browser-compatible hash implementation there without depending on WebCrypto.
const hashLibrary = await readFile(new URL(import.meta.resolve('js-sha256/build/sha256.min.js')), 'utf8');
const revisionCall = 'const sha256 = (() => { const module = {exports:{}}, process = undefined;\n' +
  hashLibrary + '\nreturn module.exports.sha256; })();\nconst revision = await (' + readRoutingRevision.toString() + ')(__CLI__.args.boardId, __CLI__.args.net, sha256);';
export function readSourceRevision(invoke, boardId, net) {
  return invoke(revisionCall + 'return revision;', { boardId, net });
}

// Recheck the source inside the same host invocation that dispatches the copy.
// Mode is fixed by the caller; the board and write data are passed as structured arguments.
export function writeRoutingCopy(invoke, boardId, net, expected, write, batch = false) {
  const method = batch ? 'routePathsCopy' : 'routePathCopy';
  return invoke(revisionCall +
    "if (revision.revision !== __CLI__.args.expected) throw Error('[STALE_BASELINE] 源板已变化');" +
    'return await external.chatElectra.' + method + '(__CLI__.args.write);',
    { boardId, net, expected, write });
}
const unsupported = (reason, detail = {}) => ({ status: 'unsupported', reason, ...detail });
const validBox = b => b && [b.left,b.right,b.bottom,b.top].every(Number.isFinite) && b.left < b.right && b.bottom < b.top;
const overlaps = (a,b) => a.left <= b.right && a.right >= b.left && a.bottom <= b.top && a.top >= b.bottom;
const eps = 0.0001;

function rectangularOutline(state) {
  if (state.outlines.length !== 1) return;
  const [shape] = state.outlines;
  const p = shape.path;
  if (shape.layer !== 11 || shape.type !== 'POLY' || shape.kind !== 'BOARD_OUTLINE' || !Array.isArray(p) ||
      p.length !== 7 || p[0] !== 'R' || p[5] !== 0 || p[6] !== 0 || !p.slice(1).every(Number.isFinite) ||
      !(p[3] > 0 && p[4] > 0 && Number.isFinite(shape.width) && shape.width >= 0)) return;
  return { id: shape.id, width: shape.width, left: p[1], right: p[1] + p[3], bottom: p[2] - p[4], top: p[2] };
}

function rulesForLayer(rules, layer) {
  const widths = rules.track?.rows?.filter(row => row.layerId === layer);
  const tables = rules.spacing?.tables;
  // Multiple tables may have native per-layer activation/override semantics.
  // Only a single unambiguous nominal spacing matrix is supported here.
  if (rules.track?.state !== 'resolved' || widths?.length !== 1 || rules.spacing?.state !== 'resolved' ||
      tables?.length !== 1 || rules.assignments?.length !== 1 || rules.assignments[0].differences?.length) return;
  const widthMil = widths[0].defaultMil;
  const lookup = name => tables[0].trackClearances.find(row => row.other === name)?.clearanceMil;
  const spacings = ['Track','SMD Pad','TH Pad','Via'].map(lookup);
  const edge = lookup('Board Outline');
  if (!Number.isFinite(widthMil) || widthMil <= 0 || ![...spacings,edge].every(n => Number.isFinite(n) && n >= 0)) return;
  // Across supported obstacle types use the most restrictive of the nominal gaps.
  return { widthMil, clearanceMil: Math.max(...spacings), edgeMil: edge,
    sources: { width: rules.track.source, spacing: rules.spacing.source, table: tables[0].tableKey } };
}

async function regionItems(call, boardId, bbox) {
  const all = [], seen = new Set(), ids = new Set();
  let cursor;
  for (let page = 0; page < 40; page++) {
    const result = await call('inspectRegion', { boardId, bbox, limit: 50, cursor });
    if (result.boardId !== boardId || result.unit !== 'mil' || !Array.isArray(result.items)) throw Error('[INVALID_REGION] 局部几何不完整。');
    for (const item of result.items) {
      if (!item.id || ids.has(item.id)) throw Error('[INVALID_PAGE] 区域查询返回重复或缺失的图元 ID。');
      all.push(item);
      ids.add(item.id);
    }
    if (result.hasMore === false) return all;
    if (!result.hasMore || !result.nextCursor || seen.has(result.nextCursor)) throw Error('[INVALID_PAGE] 无法可靠读取区域续页。');
    cursor = result.nextCursor;
    seen.add(cursor);
  }
}

function samePoint(a, b) {
  return Number.isFinite(a?.x) && Number.isFinite(a?.y) && Number.isFinite(b?.x) && Number.isFinite(b?.y) &&
    Math.hypot(a.x - b.x, a.y - b.y) <= eps;
}

function compileGeometry(items, rat, outline, layer, roi, net, board) {
  const ignoredLayers = new Set([3,4,5,6,7,8,9,10]);
  const endpoints = [rat.startId,rat.endId];
  const obstacles = [], unsupportedIds = [];
  const boardLayers = board.copperLayers.map(l => l.id);
  for (const item of items) {
    if (item.id === outline.id) continue;
    if (!validBox(item.bbox)) return unsupported('unavailable-object-bounds', { objectId: item.id });
    if (!overlaps(item.bbox, roi)) continue;
    if (endpoints.includes(item.id)) continue;
    if (item.type === 'Region' || item.type === 'Hole' || (item.layer === layer && ['Fill','Pour'].includes(item.type))) {
      // Their local rules / clearance matrix cells are not resolved by inspectNetRules.
      unsupportedIds.push(item.id);
    } else if (item.type === 'Via' || (item.layer === 12 && ['Pad','ComponentPad'].includes(item.type))) {
      obstacles.push({ id: item.id, bbox: item.bbox });
    } else if (item.type === 'Component') {
      // Footprint pads are queried individually. A component outline is not electrical copper.
      continue;
    } else if ((boardLayers.includes(item.layer) && item.layer !== layer) || ignoredLayers.has(item.layer)) {
      continue;
    } else if (item.layer === layer && ['Line','Arc','Polyline','Pad','ComponentPad'].includes(item.type)) {
      obstacles.push({ id: item.id, bbox: item.bbox });
    } else {
      unsupportedIds.push(item.id);
    }
  }
  if (unsupportedIds.length) return unsupported('unmodeled-region-geometry', { objectIds: unsupportedIds.slice(0, 12) });
  for (const [i, id] of endpoints.entries()) {
    const pad = items.find(item => item.id === id);
    if (!pad || !['Pad','ComponentPad'].includes(pad.type) || pad.net !== net || pad.layer !== layer ||
        pad.detail?.kind !== 'pad' || pad.detail.hole !== null ||
        !['ELLIPSE','RECT'].includes(pad.detail.shape?.[0]) || !samePoint(pad.detail.center, i ? rat.end : rat.start)) {
      return unsupported('endpoint-is-not-a-supported-pad-on-layer', { objectId: id });
    }
  }
  return { obstacles: obstacles.sort((a,b) => a.id.localeCompare(b.id)) };
}

function checkedInput({ session, boardId, net, layer, bounds, gridMil = 10, maxStates = 20000 }) {
  if (![session,boardId,net].every(v => typeof v === 'string' && v.trim()) ||
      !Number.isSafeInteger(layer) || layer <= 0 || !validBox(bounds) ||
      !Number.isFinite(gridMil) || gridMil <= 0 || !Number.isSafeInteger(maxStates) || maxStates < 1) {
    throw Error('[INVALID_INPUT] 需要 session、源板 UUID、精确网名、图层、正面积 mil 窗口和有效搜索预算。');
  }
  const { left, bottom, right, top } = bounds;
  return { session, boardId, net, layer, bounds: { left,bottom,right,top }, gridMil, maxStates };
}

export async function loadRoutingProblem(options) {
  const input = checkedInput(options), { invoke } = options;
  const { boardId, net, layer, bounds, gridMil, maxStates } = input;
  const call = (name, args) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);', args);
  const bridge = await call('bridgeInfo', {});
  const required = ['inspectBoard','inspectNet','inspectNetRules','inspectRegion','diagnoseConnection'];
  if (bridge.namespace !== 'chatElectra' || bridge.protocolVersion !== 1 || bridge.unit !== 'mil' ||
      !required.every(name => bridge.tools?.includes(name))) return unsupported('incompatible-bridge-protocol');
  const board = await call('inspectBoard', { boardId, limit: 1 });
  if (board.boardId !== boardId || board.unit !== 'mil') throw Error('[BOARD_CHANGED] 未能绑定预期 PCB。');
  if (!board.copperLayers.some(l => l.id === layer && l.type === 'SIGNAL' && !l.locked)) return unsupported('layer-unavailable');
  const readState = () => readSourceRevision(invoke, boardId, net);
  const state = await readState();
  const outline = rectangularOutline(state);
  if (!outline) return unsupported('unsupported-board-outline');
  if (state.hasPairOverrides) return unsupported('net-pair-rule-overrides');
  if (state.lengthControlled) return unsupported('length-matching-constraints');
  const rules = await call('inspectNetRules', { boardId, net });
  if (rules.boardId !== boardId || rules.net !== net || rules.unit !== 'mil') throw Error('[INVALID_RULES] 宿主规则身份或单位不匹配。');
  if (rules.differentialPairs?.state !== 'resolved' || rules.differentialPairs.items.length) return unsupported('differential-pair-or-unknown-membership');
  const settings = rulesForLayer(rules, layer);
  if (!settings) return unsupported('ambiguous-width-or-spacing');
  const { widthMil, edgeMil } = settings;
  let { clearanceMil } = settings;
  const inset = edgeMil + outline.width / 2;
  const area = { left: Math.max(bounds.left, outline.left + inset), right: Math.min(bounds.right, outline.right - inset),
    bottom: Math.max(bounds.bottom, outline.bottom + inset), top: Math.min(bounds.top, outline.top - inset) };
  if (!validBox(area)) return unsupported('window-outside-usable-board');
  const target = await call('inspectNet', { boardId, net, limit: 100 });
  if (target.boardId !== boardId || target.net !== net || target.ratlineCalculation !== 'active') return unsupported('no-current-connectivity');
  const pads = target.geometry?.items;
  if (target.geometry?.hasMore !== false || pads?.length !== 2 || !pads.every(p => ['Pad','ComponentPad'].includes(p.type)) ||
      target.ratlines?.hasMore !== false || target.ratlines.items.length !== 1 || Object.values(target.traces).some(n => n !== 0)) {
    return unsupported('requires-one-unrouted-two-pad-net');
  }
  // A foreign net can specify a larger clearance even when its copper is just
  // outside the window. Enumerate the board's net names before sizing the ROI.
  const netNames = new Set(board.nets);
  const count = board.counts.nets;
  if (!Number.isSafeInteger(count) || count > 64) return unsupported('net-rule-scan-limit');
  if (board.netsTruncated) {
    const page = await call('inspectBoard', { boardId, limit: 100 });
    if (page.boardId !== boardId || page.netsTruncated) return unsupported('net-rule-scan-limit');
    for (const name of page.nets) netNames.add(name);
  }
  if (netNames.size !== count || !netNames.has(net)) return unsupported('incomplete-net-list');
  const foreignSpacing = [];
  for (const name of [...netNames].sort()) {
    if (name === net) continue;
    const other = await call('inspectNetRules', { boardId, net: name });
    const rows = other.spacing?.tables;
    if (other.boardId !== boardId || other.net !== name || other.unit !== 'mil' ||
        other.spacing?.state !== 'resolved' || rows?.length !== 1 || other.assignments?.length !== 1 ||
        other.assignments[0].differences?.length) return unsupported('unresolved-foreign-net-clearance', { objectNet: name });
    const gaps = ['Track','Via','SMD Pad','TH Pad'].map(kind => rows[0].trackClearances.find(r => r.other === kind)?.clearanceMil);
    if (!gaps.every(n => Number.isFinite(n) && n >= 0)) return unsupported('unresolved-foreign-net-clearance', { objectNet:name });
    const gap = Math.max(...gaps);
    if (gap > settings.clearanceMil) foreignSpacing.push({ net: name, clearanceMil: gap, spacing: other.spacing.source, table: rows[0].tableKey });
    clearanceMil = Math.max(clearanceMil, gap);
  }
  const diagnosis = await call('diagnoseConnection', { boardId, net, layer, widthMil, clearanceMil, limit: 50 });
  let rat = diagnosis.ratline;
  if (diagnosis.status !== 'analyzed' || rat?.net !== net || rat.startId === rat.endId ||
      ![rat.startId,rat.endId].every(id => pads.some(p => p.primitiveId === id)) ||
      rat.primitiveId !== target.ratlines.items[0].primitiveId) return unsupported('inconsistent-ratline');
  // The native ratsnest has no directional semantics. Make a reversed read
  // produce the same search, path and approval digest.
  if (rat.start.x > rat.end.x || (rat.start.x === rat.end.x && rat.start.y > rat.end.y)) {
    rat = { ...rat, start: rat.end, end: rat.start, startId: rat.endId, endId: rat.startId };
  }
  const halo = clearanceMil + widthMil / 2;
  const roi = { left: area.left - halo, right: area.right + halo, top: area.top + halo, bottom: area.bottom - halo };
  const items = await regionItems(call, boardId, roi);
  if (!items) return { status: 'budget-exhausted', reason: 'region-page-budget' };
  const geometry = compileGeometry(items, rat, outline, layer, roi, net, board);
  if (geometry.status) return geometry;
  const trace = { start: rat.start, end: rat.end, bounds: area, widthMil, clearanceMil, obstacles: geometry.obstacles, gridMil, maxStates };
  const metadata = { boardId, net, layer, bounds: input.bounds, usableBounds: area, widthMil, clearanceMil, gridMil, maxStates,
    sourceRevision: state.revision, ruleSources: { ...settings.sources, foreignSpacing }, endpointIds: [rat.startId,rat.endId],
    obstacleCount: geometry.obstacles.length, directProbe: { verdict: diagnosis.probe.verdict,
      conflictIds: diagnosis.probe.conflicts.map(c => c.id), hasMore: diagnosis.probe.hasMore } };
  return { input, trace, metadata };
}

export async function planSelectedNet(options) {
  const problem = await loadRoutingProblem(options);
  if (problem.status) return problem;
  const { input, trace, metadata } = problem;
  const route = planTrace(trace);
  const current = await readSourceRevision(options.invoke, input.boardId, input.net);
  if (current.revision !== metadata.sourceRevision) throw Error('[STALE_BASELINE] 规划期间源工程或规则已变化。');
  const result = { ...route, ...metadata };
  if (route.status !== 'planned') return result;
  const baselineId = createHash('sha256').update(JSON.stringify(['route-selected-nets/v1', input, metadata.sourceRevision, route.points,
    trace.widthMil, trace.clearanceMil])).digest('hex');
  return { ...result, baselineId };
}

export async function applySelectedNet(options) {
  if (!/^[a-f0-9]{64}$/.test(options.baselineId ?? '') || typeof options.requestId !== 'string' || !options.requestId.trim()) {
    throw Error('[INVALID_APPLY] 写入需要预览返回的 baselineId 和非空 requestId。');
  }
  const plan = await planSelectedNet(options);
  if (plan.status !== 'planned' || plan.baselineId !== options.baselineId) {
    throw Error('[STALE_BASELINE] 当前源板、规则、请求范围或候选与先前预览不符，请重新规划。');
  }
  const { boardId, net, layer, widthMil, points } = plan;
  return writeRoutingCopy(options.invoke, boardId, net, plan.sourceRevision,
    { boardId, net, layer, widthMil, points, requestId: options.requestId });
}

async function main() {
  const { values: v } = parseArgs({ options: {
    session: { type: 'string' }, board: { type: 'string' }, net: { type: 'string' }, layer: { type: 'string' },
    bounds: { type: 'string' }, 'grid-mil': { type: 'string' }, 'max-states': { type: 'string' },
    apply: { type: 'boolean' }, baseline: { type: 'string' }, 'request-id': { type: 'string' },
    help: { type: 'boolean', short: 'h' },
  } });
  if (v.help) { console.log('node extension/scripts/plan-selected-net.mjs --session ID --board UUID --net NAME --layer ID --bounds "left,bottom,right,top" [--grid-mil N] [--max-states N] [--apply --baseline HASH --request-id ID]'); return; }
  const coords = v.bounds?.split(',');
  if (coords?.length !== 4 || coords.some(c => !c.trim())) throw Error('--bounds 需要 left,bottom,right,top 四个 mil 坐标');
  if (!v.apply && (v.baseline || v['request-id'])) throw Error('写入参数需要 --apply');
  const [left,bottom,right,top] = coords.map(Number);
  const options = checkedInput({ session: v.session, boardId: v.board, net: v.net, layer: Number(v.layer), bounds: { left,bottom,right,top },
    gridMil: v['grid-mil'] === undefined ? undefined : Number(v['grid-mil']), maxStates: v['max-states'] === undefined ? undefined : Number(v['max-states']) });
  const client = connect('lceda-pro', 45000);
  try {
    await initialize(client, 'chatelectra-route-selected-nets');
    const invoke = (code,args) => invokeExternal(client, options.session, 45000, code, args);
    const result = v.apply ? await applySelectedNet({ ...options, invoke, baselineId: v.baseline, requestId: v['request-id'] })
      : await planSelectedNet({ ...options, invoke });
    console.log(JSON.stringify(result, null, 2));
    if (v.apply && result.state !== 'completed') process.exitCode = 2;
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.error(JSON.stringify({ status: 'error', reason: error.message })); process.exitCode = 1; });
}
