import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { planTrace } from './route-planner.mjs';
import { straightGapClearsLine, continuesGapAnchor } from './exact-segments.mjs';
import { reviewBottomGap, guardBottomGap, projectedCopperBaseline } from './bottom-gap-pour.mjs';
import { scanBoardNetRules } from './foreign-rule-scan.mjs';
import { readCourtyardGraphics } from './footprint-courtyard.mjs';
import { readRoutingRevision } from './routing-context.mjs';
import { checkTwoLayerGapRegions } from './two-layer-gap-regions.mjs';
import { boardOutline, insideOutline, edgeObstacles } from './board-outline.mjs';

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
export function writeRoutingCopy(invoke, boardId, net, expected, write, batch = false, pourGuard) {
  const method = batch ? 'routePathsCopy' : 'routePathCopy';
  return invoke(revisionCall +
    "if (revision.revision !== __CLI__.args.expected) throw Error('[STALE_BASELINE] 源板已变化');" +
    (pourGuard ? guardBottomGap : '') +
    (write.copyScope === 'board-with-schematic'
      ? "if ((await external.chatElectra.bridgeInfo()).capabilities?.schematicBoardCopy !== true) throw Error('[UNSUPPORTED_BRIDGE] 需要支持连同原理图复制的插件');" : '') +
    'return await external.chatElectra.' + method + '(__CLI__.args.write);',
    { boardId, net, expected, write, ...(pourGuard ? {pourGuard} : {}) });
}
const unsupported = (reason, detail = {}) => ({ status: 'unsupported', reason, ...detail });
const validBox = b => b && [b.left,b.right,b.bottom,b.top].every(Number.isFinite) && b.left < b.right && b.bottom < b.top;
const overlaps = (a,b) => a.left <= b.right && a.right >= b.left && a.bottom <= b.top && a.top >= b.bottom;
const eps = 0.0001;
async function sharedGapLimits(invoke, board, bridge, rules, layer, anchorWidth, state, outline, rat) {
  const track=rules.track, row=track?.rows?.[0], assignment=rules.assignments?.[0];
  // Native DRC calibrations cover width bounds at existing trace ends for two
  // supported stack shapes. New routes still require their explicit layer row.
  if (!Number.isFinite(anchorWidth) || ![2,15,16].includes(layer) || bridge.hostVersion!=='4.1.128' ||
      track?.nativeStatus!==1 || track.state!=='resolved' || track.rows?.length!==1 ||
      row?.key!=='1' || row.layerId!==1 || track.source?.sourceUnit!=='mm' || track.source.reference!=='default' ||
      ![row.minMil,row.defaultMil,row.maxMil].every(Number.isFinite) || !(0<row.minMil && row.minMil<=row.defaultMil && row.defaultMil<=row.maxMil) ||
      rules.assignments?.length!==1 || assignment?.scope!=='net' || assignment.name!==rules.net || assignment.references?.Track!=='default') return;
  if (board.copperLayers.length===2 && layer===2 && track.source.ruleKey==='Default' && state.regionRulesAbsent===true &&
      board.projectId && [1,2].every(id=>board.copperLayers.some(l=>l.id===id && l.type==='SIGNAL'))) {
    const checked = await invoke('return await (' + checkTwoLayerGapRegions.toString() + ')(__CLI__.args);',
      {boardId:rules.boardId,projectId:board.projectId,outlineIds:[...outline.ids],rat,anchorWidth});
    if (checked?.boardId===rules.boardId && checked.projectId===board.projectId)
      return {...row,widthRegionCheck:checked};
    return;
  }
  if (board.copperLayers.length!==4 || ![1,2,15,16].every(id=>board.copperLayers.some(l=>l.id===id && l.type==='SIGNAL'))) return;
  const clear=await invoke(`const id=__CLI__.args.boardId;
    const focused=async()=>{if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)throw Error('[BOARD_CHANGED] wrong active board');};
    await focused();let regions;
    try{regions=await eda.pcb_PrimitiveRegion.getAll();}catch{regions=null;}
    await focused();return {boardId:id,noRegions:Array.isArray(regions)&&regions.length===0};`,{boardId:rules.boardId});
  if(clear?.boardId===rules.boardId && clear.noRegions===true) return row;
}

function rulesForLayer(rules, layer, anchorWidth, sharedLimits) {
  const widths = rules.track?.rows?.filter(row => row.layerId === layer);
  const tables = rules.spacing?.tables;
  const stop = (field, observed) => unsupported('ambiguous-width-or-spacing', {
    boardId: rules.boardId, net: rules.net, layer, unit: 'mil', ruleIssue: { field, observed },
  });
  if (rules.assignments?.length !== 1 || rules.assignments[0].differences?.length) {
    return stop('assignments', { count: rules.assignments?.length ?? 0, matches: (rules.assignments ?? []).slice(0, 8) });
  }
  if (widths?.length !== 1 && !sharedLimits) {
    return stop('track.rows', { matchingRows: widths?.length ?? 0, source: rules.track?.source, reason: rules.track?.reason });
  }
  // Multiple tables may have native per-layer activation/override semantics.
  // Only a single unambiguous nominal spacing matrix is supported here.
  if (rules.spacing?.state !== 'resolved' || tables?.length !== 1) {
    return stop('spacing.tables', { state: rules.spacing?.state, reason: rules.spacing?.reason, source: rules.spacing?.source,
      count: tables?.length ?? 0, tables: (tables ?? []).slice(0, 8).map(t => ({ key: t.tableKey, status: t.nativeStatus,
        unknownCells: t.trackClearances?.filter(c => !Number.isFinite(c.clearanceMil)).map(c => c.other) })) });
  }
  const width = sharedLimits ?? widths[0];
  let widthMil = width.defaultMil;
  if (anchorWidth !== undefined) {
    // Bridging an existing trace takes its observed width, subject to known
    // limits for this net/layer. Missing limits do not authorize any width.
    if (!['partial','resolved'].includes(rules.track?.state) || !Number.isFinite(width.minMil) || width.minMil <= 0 || !Number.isFinite(width.maxMil) ||
        width.maxMil < width.minMil || anchorWidth < width.minMil*(1-1e-12) || anchorWidth > width.maxMil*(1+1e-12)) {
      return stop('track.anchorWidthMil', { anchorWidthMil: anchorWidth, minMil: width.minMil, maxMil: width.maxMil,
        state: rules.track?.state, source: rules.track?.source });
    }
    widthMil = anchorWidth;
  } else if (rules.track?.state !== 'resolved') {
    return stop('track.state', { state: rules.track?.state, reason: rules.track?.reason, source: rules.track?.source, row: width });
  }
  const lookup = name => tables[0].trackClearances.find(row => row.other === name)?.clearanceMil;
  const spacings = ['Track','SMD Pad','TH Pad','Via'].map(lookup);
  const edge = lookup('Board Outline');
  if (!Number.isFinite(widthMil) || widthMil <= 0) return stop('track.widthMil', { widthMil, source: rules.track?.source });
  if (![...spacings,edge].every(n => Number.isFinite(n) && n >= 0)) {
    return stop('spacing.trackClearances', { tableKey: tables[0].tableKey, trackClearances: tables[0].trackClearances,
      source: rules.spacing?.source });
  }
  // Across supported obstacle types use the most restrictive of the nominal gaps.
  return { widthMil, clearanceMil: Math.max(...spacings), edgeMil: edge,
    sources: { width: rules.track.source, ...(anchorWidth === undefined ? {} : { widthRangeMil:[width.minMil,width.maxMil] }),
      ...(sharedLimits ? {widthBoundsScope:'single-all-layer-row-for-existing-traces',widthBoundsRow:width.key} : {}),
      ...(sharedLimits?.widthRegionCheck ? {widthRegionCheck:sharedLimits.widthRegionCheck} : {}),
      spacing: rules.spacing.source, table: tables[0].tableKey } };
}

async function regionItems(call, boardId, bbox, includePourState = false) {
  const all = [], seen = new Set(), ids = new Set();
  let cursor;
  for (let page = 0; page < 40; page++) {
    const result = await call('inspectRegion', { boardId, bbox, limit: 50, cursor, ...(includePourState ? {includePourState:true} : {}) });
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

function unmodeledObject(item, roi) {
  const {id, type, layer, net, bbox, detail} = item;
  const object = { id, type, layer, net, bbox, ...(item.componentId ? {componentId:item.componentId, designator:item.designator} : {}) };
  if (type === 'Pour') {
    // findPrimitives reports the stroked frame's bounding box. A search box
    // inside it says nothing about the presence, freshness or shape of copper.
    const contains = bbox.left <= roi.left && bbox.right >= roi.right && bbox.bottom <= roi.bottom && bbox.top >= roi.top;
    const frameBboxRelation = contains ? 'contains-query-bbox' : 'overlaps-query-bbox';
    const pour = detail?.kind === 'pour' ? detail : undefined;
    return { ...object, frameBboxRelation, cause: pour?.link?.state ?? 'pour-detail-unavailable', pour,
      requiredEvidence: 'current-linked-fill-contours-and-applicable-track-to-pour-spacing' };
  }
  if (type === 'Region') return { ...object, cause:'regional-rules-unresolved', ruleTypes:detail?.ruleTypes };
  if (type === 'Fill' || type === 'Hole') return { ...object, cause:'geometry-and-applicable-spacing-unresolved' };
  return { ...object, cause:'unsupported-primitive-type' };
}

function compileGeometry(items, rat, outline, layer, roi, net, board, gap, widthMil, clearanceMil, reportLimit=12) {
  const ignoredLayers = new Set([3,4,5,6,7,8,9,10]);
  const endpoints = [rat.startId,rat.endId];
  const anchors = new Map(gap ? items.filter(p=>endpoints.includes(p.id)).map(p=>[p.id,p]) : []);
  const obstacles = [], unmodeled = [], separatedLineIds = [], continuationIds = [];
  const boardLayers = board.copperLayers.map(l => l.id);
  for (const item of items) {
    if (outline.ids.has(item.id)) continue;
    // Silkscreen labels can have a point bbox when their text is hidden.
    // Keep region rules and holes subject to the checks below on every layer.
    if (ignoredLayers.has(item.layer) && ['Attribute','String','Line','Arc','Polyline','Fill'].includes(item.type)) continue;
    if (!validBox(item.bbox)) return unsupported('unavailable-object-bounds', { objectId: item.id });
    if (!overlaps(item.bbox, roi)) continue;
    if (endpoints.includes(item.id)) continue;
    if (item.type === 'Region' || item.type === 'Hole' || (item.layer === layer && ['Fill','Pour'].includes(item.type))) {
      // Their local rules / clearance matrix cells are not resolved by inspectNetRules.
      unmodeled.push(unmodeledObject(item, roi));
    } else if (item.type === 'Via' || (item.layer === 12 && ['Pad','ComponentPad'].includes(item.type))) {
      obstacles.push({ id: item.id, bbox: item.bbox });
    } else if (item.type === 'Component') {
      // Footprint pads are queried individually. A component outline is not electrical copper.
      continue;
    } else if ((boardLayers.includes(item.layer) && item.layer !== layer) || ignoredLayers.has(item.layer)) {
      continue;
    } else if (item.layer === layer && ['Line','Arc','Polyline','Pad','ComponentPad'].includes(item.type)) {
      if (gap && continuesGapAnchor(item,anchors,rat,net,layer,widthMil)) {
        continuationIds.push(item.id);
        continue;
      }
      if (gap && item.type === 'Line' && straightGapClearsLine(rat,widthMil,clearanceMil,item.detail,item.bbox)) {
        separatedLineIds.push(item.id);
        continue;
      }
      obstacles.push({ id: item.id, bbox: item.bbox });
    } else {
      unmodeled.push(unmodeledObject(item, roi));
    }
  }
  if (unmodeled.length) {
    const objects = unmodeled.slice(0, reportLimit);
    return unsupported('unmodeled-region-geometry', { objectIds: objects.map(item => item.id), objectCount: unmodeled.length,
      objects, queryBbox: roi, connectionMode: gap ? 'trace-end-gap' : 'two-pads' });
  }
  if (gap) {
    if (!endpoints.every(id => items.some(item => item.id === id))) return unsupported('missing-trace-gap-anchors');
    return { obstacles: obstacles.sort((a,b) => a.id.localeCompare(b.id)), separatedLineIds, continuationIds };
  }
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

const span = (a,b,margin) => ({
  left:Math.min(a.x,b.x)-margin, right:Math.max(a.x,b.x)+margin,
  bottom:Math.min(a.y,b.y)-margin, top:Math.max(a.y,b.y)+margin,
});

async function readGapWidth(call, boardId, net, layer, rat) {
  const {start,end}=rat;
  if (![start?.x,start?.y,end?.x,end?.y].every(Number.isFinite) || samePoint(start,end)) return;
  const items=await regionItems(call, boardId, span(start,end,eps));
  if (!items) return;
  const widths = [];
  for (const [id,p,q] of [[rat.startId,start,end],[rat.endId,end,start]]) {
    const line = items.find(item=>item.id===id);
    if (line?.type !== 'Line' || line.net !== net || line.layer !== layer || line.detail?.kind !== 'line') return;
    const d=line.detail;
    if (!Number.isFinite(d.widthMil) || d.widthMil <= 0 ||
        ![d.start?.x,d.start?.y,d.end?.x,d.end?.y].every(Number.isFinite)) return;
    // Both terminals must be at genuine ends. The direct bridge must leave
    // each existing segment without backtracking over its copper.
    const atStart=samePoint(p,d.start), atEnd=samePoint(p,d.end);
    if (atStart === atEnd) return;
    const other=atStart ? d.end : d.start;
    if ((other.x-p.x)*(q.x-p.x)+(other.y-p.y)*(q.y-p.y) > 0) return;
    widths.push(d.widthMil);
  }
  if (Math.abs(widths[0]-widths[1]) > Number.EPSILON*16*Math.max(...widths)) return;
  return widths[0];
}

function checkedInput({ session, boardId, net, layer, bounds, gridMil = 10, maxStates = 20000, copyScope = 'pcb-only' }) {
  if (!['pcb-only', 'board-with-schematic'].includes(copyScope)) throw Error('[INVALID_INPUT] 未识别的 copyScope。');
  if (![session,boardId,net].every(v => typeof v === 'string' && v.trim()) ||
      !Number.isSafeInteger(layer) || layer <= 0 || !validBox(bounds) ||
      !Number.isFinite(gridMil) || gridMil <= 0 || !Number.isSafeInteger(maxStates) || maxStates < 1) {
    throw Error('[INVALID_INPUT] 需要 session、源板 UUID、精确网名、图层、正面积 mil 窗口和有效搜索预算。');
  }
  const { left, bottom, right, top } = bounds;
  // Older previews and receipt signatures omit the default scope.
  return { session, boardId, net, layer, bounds: { left,bottom,right,top }, gridMil, maxStates,
    ...(copyScope === 'pcb-only' ? {} : { copyScope }) };
}

export async function loadRoutingProblem(options) {
  const input = checkedInput(options), { invoke } = options;
  const { boardId, net, layer, bounds, gridMil, maxStates } = input;
  const call = (name, args) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);', args);
  const bridge = await call('bridgeInfo', {});
  const required = ['inspectBoard','inspectNet','inspectNetRules','inspectRegion','diagnoseConnection'];
  if (bridge.namespace !== 'chatElectra' || bridge.protocolVersion !== 1 || bridge.unit !== 'mil' ||
      !required.every(name => bridge.tools?.includes(name))) return unsupported('incompatible-bridge-protocol');
  if (input.copyScope && bridge.capabilities?.schematicBoardCopy !== true) {
    return unsupported('schematic-board-copy-unavailable', { boardId, copyScope: input.copyScope });
  }
  const board = await call('inspectBoard', { boardId, limit: 1 });
  if (board.boardId !== boardId || board.unit !== 'mil') throw Error('[BOARD_CHANGED] 未能绑定预期 PCB。');
  if (!board.copperLayers.some(l => l.id === layer && l.type === 'SIGNAL' && !l.locked)) return unsupported('layer-unavailable');
  const readState = () => readSourceRevision(invoke, boardId, net);
  const state = await readState();
  const outline = boardOutline(state.outlines);
  if (!outline) return unsupported('unsupported-board-outline');
  if (state.hasPairOverrides) return unsupported('net-pair-rule-overrides');
  if (state.lengthControlled) return unsupported('length-matching-constraints');
  const rules = await call('inspectNetRules', { boardId, net });
  if (rules.boardId !== boardId || rules.net !== net || rules.unit !== 'mil') throw Error('[INVALID_RULES] 宿主规则身份或单位不匹配。');
  if (rules.differentialPairs?.state !== 'resolved' || rules.differentialPairs.items.length) return unsupported('differential-pair-or-unknown-membership');
  const target = await call('inspectNet', { boardId, net, limit: 100 });
  if (target.boardId !== boardId || target.net !== net || target.ratlineCalculation !== 'active') return unsupported('no-current-connectivity');
  const networkItems = target.geometry?.items;
  if (target.geometry?.hasMore !== false || !Array.isArray(networkItems) || target.ratlines?.hasMore !== false ||
      target.ratlines.items.length !== 1) return unsupported('requires-one-unrouted-two-pad-net');
  const targetRat = target.ratlines.items[0];
  const gap = targetRat.startId !== targetRat.endId && [targetRat.startId,targetRat.endId].every(
    id=>networkItems.some(p=>p.primitiveId === id && p.type === 'Line' && p.layerId === layer && p.net === net));
  if (!gap && (networkItems.length !== 2 || !networkItems.every(p => ['Pad','ComponentPad'].includes(p.type)) ||
      Object.values(target.traces).some(n => n !== 0))) return unsupported('requires-one-unrouted-two-pad-net');
  const anchorWidth = gap ? await readGapWidth(call, boardId, net, layer, targetRat) : undefined;
  if (gap && anchorWidth === undefined) return unsupported('unsupported-trace-gap-anchors');
  const sharedLimits=await sharedGapLimits(invoke,board,bridge,rules,layer,anchorWidth,state,outline,targetRat);
  const settings = rulesForLayer(rules, layer, anchorWidth, sharedLimits);
  if (settings.status) return settings;
  const { widthMil, edgeMil } = settings;
  let { clearanceMil } = settings;
  const inset = edgeMil + outline.width / 2;
  const area = { left: Math.max(bounds.left, outline.left + inset), right: Math.min(bounds.right, outline.right - inset),
    bottom: Math.max(bounds.bottom, outline.bottom + inset), top: Math.min(bounds.top, outline.top - inset) };
  if (!validBox(area)) return unsupported('window-outside-usable-board');
  // A foreign net can specify a larger clearance even when its copper is just
  // outside the window. Enumerate the board's net names before sizing the ROI.
  const scanned = await scanBoardNetRules(invoke,board,net,clearanceMil);
  if (scanned.status) return scanned;
  const { foreignSpacing, netScan } = scanned;
  clearanceMil = scanned.clearanceMil;
  const ruleSources = { ...settings.sources, foreignSpacing, netScan };
  const diagnosis = await call('diagnoseConnection', { boardId, net, layer, widthMil, clearanceMil, limit: 50 });
  let rat = diagnosis.ratline;
  if (diagnosis.status !== 'analyzed' || rat?.net !== net || rat.startId === rat.endId ||
      ![rat.startId,rat.endId].every(id => networkItems.some(p => p.primitiveId === id)) ||
      rat.primitiveId !== target.ratlines.items[0].primitiveId) return unsupported('inconsistent-ratline');
  if (gap && !((rat.startId===targetRat.startId && rat.endId===targetRat.endId && samePoint(rat.start,targetRat.start) && samePoint(rat.end,targetRat.end)) ||
    (rat.startId===targetRat.endId && rat.endId===targetRat.startId && samePoint(rat.start,targetRat.end) && samePoint(rat.end,targetRat.start)))) {
    return unsupported('inconsistent-ratline');
  }
  // The native ratsnest has no directional semantics. Make a reversed read
  // produce the same search, path and approval digest.
  if (rat.start.x > rat.end.x || (rat.start.x === rat.end.x && rat.start.y > rat.end.y)) {
    rat = { ...rat, start: rat.end, end: rat.start, startId: rat.endId, endId: rat.startId };
  }
  if (![rat.start,rat.end].every(p => insideOutline(p,outline))) {
    return { status:'blocked', reason:'endpoint-outside-board-contour' };
  }
  const halo = clearanceMil + widthMil / 2;
  const roi = gap ? span(rat.start,rat.end,halo) :
    { left: area.left - halo, right: area.right + halo, top: area.top + halo, bottom: area.bottom - halo };
  const items = await regionItems(call, boardId, roi, bridge.capabilities?.regionPourState === true);
  if (!items) return { status: 'budget-exhausted', reason: 'region-page-budget' };
  const courtyardGraphics = await readCourtyardGraphics(invoke,board,items);
  const courtyardIds = new Set(courtyardGraphics.map(graphic=>graphic.id));
  const assessedRegions = new Map((sharedLimits?.widthRegionCheck?.regions ?? []).map(r=>[r.id,r]));
  const nonTrackRegions = [];
  const candidates = items.filter(item=>{
    if (courtyardIds.has(item.id)) return false;
    const region = item.type==='Region' ? assessedRegions.get(item.id) : undefined;
    if (region && region.layer===item.layer && item.detail?.kind==='region' &&
        JSON.stringify(item.detail.ruleTypes)===JSON.stringify(region.types) &&
        (region.layer!==layer || region.types.every(t=>t===7))) {
      nonTrackRegions.push({id:item.id,layer:region.layer,types:region.types});
      return false;
    }
    return true;
  });
  const compile = (rows, limit) => compileGeometry(rows, rat, outline, layer, roi, net, board,gap,widthMil,clearanceMil,limit);
  const canReviewPour = options.reviewSingleGap === true && gap && layer===2 && bridge.hostVersion==='4.1.128';
  let geometry = compile(candidates, canReviewPour ? candidates.length : 12);
  const geometrySources = courtyardGraphics.length ? {courtyardGraphics} : {};
  if (nonTrackRegions.length) geometrySources.nonTrackRegions=nonTrackRegions;
  if (canReviewPour && geometry.reason==='unmodeled-region-geometry') {
    try {
      const proof=await reviewBottomGap(invoke, input, board, rat, widthMil, clearanceMil, candidates, geometry);
      if (proof) {
        const reviewed = new Set([...proof.coveredPourIds,...proof.footprintGraphics.map(p=>p.id),...proof.registeredPads.map(p=>p.id)]);
        geometry=compile(candidates.filter(p=>!reviewed.has(p.id)));
        geometrySources.bottomGapPour=proof;
      }
    } catch(error) {
      geometrySources.pourReviewFailure=error.message;
    }
    if (geometry.objects?.length>12) {
      geometry.objects=geometry.objects.slice(0,12);
      geometry.objectIds=geometry.objects.map(p=>p.id);
    }
  }
  if (geometry.separatedLineIds?.length) geometrySources.directGapClearedLines = {
    count:geometry.separatedLineIds.length, ids:geometry.separatedLineIds.sort().slice(0,32)
  };
  if (geometry.continuationIds?.length) geometrySources.connectedAnchorContinuations=geometry.continuationIds.sort();
  if (geometry.status) return { ...geometry, boardId, net, layer, unit:'mil', widthMil, clearanceMil,
    ruleSources, ...geometrySources,
    endpoints:[{id:rat.startId,...rat.start}, {id:rat.endId,...rat.end}] };
  const boundary = edgeObstacles(outline,edgeMil,clearanceMil);
  const trace = { start: rat.start, end: rat.end, bounds: area, widthMil, clearanceMil,
    obstacles: [...geometry.obstacles,...boundary], directOnly:gap, gridMil, maxStates };
  const metadata = { boardId, net, layer, bounds: input.bounds, usableBounds: area, widthMil, clearanceMil, gridMil, maxStates,
    ...(input.copyScope ? { copyScope: input.copyScope } : {}),
    sourceRevision: state.revision, ruleSources, ...geometrySources, endpointIds: [rat.startId,rat.endId],
    obstacleCount: geometry.obstacles.length, connectionMode:gap ? 'trace-end-gap' : 'two-pads',
    widthSelection:gap ? 'matching-existing-traces-within-layer-limits' : 'layer-default',
    boardOutline:{ kind:outline.kind, records:outline.ids.size,
      edgeClearanceMil:edgeMil, edgeBoxes:boundary.length }, directProbe: { verdict: diagnosis.probe.verdict,
      conflictIds: diagnosis.probe.conflicts.map(c => c.id), hasMore: diagnosis.probe.hasMore } };
  return { input, trace, metadata };
}

export async function planSelectedNet(options) {
  const problem = await loadRoutingProblem({...options,reviewSingleGap:true});
  if (problem.status) return problem;
  const { input, trace, metadata } = problem;
  const route = planTrace(trace);
  const current = await readSourceRevision(options.invoke, input.boardId, input.net);
  if (current.revision !== metadata.sourceRevision) throw Error('[STALE_BASELINE] 规划期间源工程或规则已变化。');
  const result = { ...route, ...metadata };
  if (route.status !== 'planned') return result;
  const signature = ['route-selected-nets/v1', input, metadata.sourceRevision, route.points, trace.widthMil, trace.clearanceMil];
  if (metadata.bottomGapPour) signature.push(projectedCopperBaseline(metadata.bottomGapPour));
  const baselineId = createHash('sha256').update(JSON.stringify(signature)).digest('hex');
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
  const proof = plan.bottomGapPour;
  const guard = proof && {projectId:proof.projectId,tabId:proof.tabId,gap:proof.gap,
    ratlineId:proof.ratlineId,fillInventorySha256:proof.fillInventorySha256};
  return writeRoutingCopy(options.invoke, boardId, net, plan.sourceRevision,
    { boardId, net, layer, widthMil, points, requestId: options.requestId, ...(plan.copyScope ? { copyScope: plan.copyScope } : {}) },false,guard);
}

async function main() {
  const { values: v } = parseArgs({ options: {
    session: { type: 'string' }, board: { type: 'string' }, net: { type: 'string' }, layer: { type: 'string' },
    bounds: { type: 'string' }, 'grid-mil': { type: 'string' }, 'max-states': { type: 'string' },
    'copy-scope': { type: 'string' }, apply: { type: 'boolean' }, baseline: { type: 'string' }, 'request-id': { type: 'string' },
    help: { type: 'boolean', short: 'h' },
  } });
  if (v.help) { console.log('node extension/scripts/plan-selected-net.mjs --session ID --board UUID --net NAME --layer ID --bounds "left,bottom,right,top" [--grid-mil N] [--max-states N] [--copy-scope pcb-only|board-with-schematic] [--apply --baseline HASH --request-id ID]'); return; }
  const coords = v.bounds?.split(',');
  if (coords?.length !== 4 || coords.some(c => !c.trim())) throw Error('--bounds 需要 left,bottom,right,top 四个 mil 坐标');
  if (!v.apply && (v.baseline || v['request-id'])) throw Error('写入参数需要 --apply');
  const [left,bottom,right,top] = coords.map(Number);
  const options = checkedInput({ session: v.session, boardId: v.board, net: v.net, layer: Number(v.layer), bounds: { left,bottom,right,top },
    copyScope: v['copy-scope'],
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
