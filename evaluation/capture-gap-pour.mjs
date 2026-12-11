// Read an unconnected bottom track-to-track ratline without drawing the proposed copper.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { connect, initialize, invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { checkpoint } from './capture-pour-clearance.mjs';
import { captureCopper } from './bmp280-export-copper.mjs';
import { copperInventorySha256, stable, sha } from './copper-inventory.mjs';

const text = value => typeof value === 'string' && value.trim() === value && !!value;
const point = value => Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
const equalPoint = (a,b) => a[0] === b[0] && a[1] === b[1];

// The 4.1.128 source serializer can round imported mil coordinates to four
// decimal places. Never move the candidate onto that grid: the SDK endpoints
// are bound to the live ratline and independently registered to the full Gerber.
export function sourceAnchorAgreement(row, anchor, host) {
  if (!row || row.netName!==anchor.net || row.layerId!==anchor.layer) return null;
  const source=[row.startX,row.startY,row.endX,row.endY,row.width];
  const observed=[...anchor.a,...anchor.b,anchor.widthMil];
  if (![...source,...observed].every(Number.isFinite)) return null;
  if (observed.every((v,i)=>v===source[i])) return {exact:true};
  if (host!=='4.1.128' || !observed.every((v,i)=>v===source[i] || Number(v.toFixed(4))===source[i])) return null;
  return {id:anchor.id,source,observed,sourceGridMil:0.0001};
}

async function observeGap(invoke, {boardId, net, startId, endId}, records, host) {
  const target = await invoke('const {boardId,net,limit}=__CLI__.args; return await external.chatElectra.inspectNet({boardId,net,limit});',
    {boardId, net, limit:2});
  if (target.boardId !== boardId || target.unit !== 'mil' || target.net !== net ||
      target.ratlineCalculation !== 'active' || target.ratlines?.hasMore !== false ||
      target.ratlines?.items?.length !== 1) throw Error('expected-one-current-ratline-on-target-net');
  const rat = target.ratlines.items[0];
  if (rat.net !== net || !text(rat.primitiveId) || ![startId,endId].every(id => [rat.startId,rat.endId].includes(id))) {
    throw Error('requested-anchor-ids-do-not-match-ratline');
  }
  const tip = id => {
    const p = id === rat.startId ? rat.start : rat.end;
    return [p?.x,p?.y];
  };
  const start = tip(startId), end = tip(endId);
  if (!point(start) || !point(end) || equalPoint(start,end)) throw Error('missing-or-coincident-ratline-endpoints');
  const anchors = await invoke(`
    const {boardId, ids} = __CLI__.args;
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong anchor PCB');
    const anchors = [];
    for (const id of ids) {
      const line = await eda.pcb_PrimitiveLine.get(id);
      if (!line || line.getState_PrimitiveId() !== id) throw Error('missing-straight-trace-anchor');
      anchors.push({id,net:line.getState_Net(),layer:line.getState_Layer(),
        a:[line.getState_StartX(),line.getState_StartY()],b:[line.getState_EndX(),line.getState_EndY()],
        widthMil:line.getState_LineWidth()});
    }
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong anchor PCB');
    return anchors;`, {boardId, ids:[startId,endId]});
  const roundedSources=[];
  for (const [i,id] of [startId,endId].entries()) {
    const a = anchors[i], p = i ? end : start, q = i ? start : end;
    if (!a || a.id !== id || a.net !== net || a.layer !== 2 || !point(a.a) || !point(a.b) ||
        !Number.isFinite(a.widthMil) || a.widthMil <= 0 || equalPoint(a.a,a.b) ||
        !(equalPoint(p,a.a) || equalPoint(p,a.b))) throw Error('ratline-is-not-at-the-end-of-a-bottom-line');
    const far = equalPoint(p,a.a) ? a.b : a.a;
    if ((far[0]-p[0])*(q[0]-p[0]) + (far[1]-p[1])*(q[1]-p[1]) > 0) throw Error('candidate-backtracks-over-anchor');
    const row = records.get(stable({type:'LINE',id}));
    const agreement=sourceAnchorAgreement(row,a,host);
    if (!agreement) throw Error('native-source-and-sdk-anchor-geometry-differ');
    if (!agreement.exact) roundedSources.push(agreement);
  }
  if (anchors[0].widthMil !== anchors[1].widthMil) throw Error('anchor-widths-differ');
  return {gap:{net,layer:2,startId,endId,start,end,widthMil:anchors[0].widthMil,anchors},ratlineId:rat.primitiveId,
    ...(roundedSources.length ? {roundedSources} : {})};
}

export async function readGapCopper(invoke, request) {
  const {session,boardId,net,startId,endId,pourNet,additionalPourNets=[],designSha256} = request;
  const names = [net,pourNet,...(Array.isArray(additionalPourNets) ? additionalPourNets : [])];
  if (!Array.isArray(additionalPourNets) || ![session,boardId,startId,endId,...names].every(text) ||
      startId === endId || new Set(names).size !== names.length ||
      (designSha256 !== undefined && !/^[0-9a-f]{64}$/.test(designSha256))) throw Error('invalid-gap-capture-request');
  const bridge = await invoke('return await external.chatElectra.bridgeInfo();');
  if (bridge.protocolVersion !== 1 || bridge.unit !== 'mil') throw Error('unknown-bridge-protocol-or-units');
  const board = await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);', {boardId,limit:1});
  const before = await checkpoint(invoke,boardId);
  if (board.boardId !== boardId || !text(board.projectId) || board.projectId !== before.projectId || !text(before.tabId)) {
    throw Error('active-board-project-or-tab-not-identified');
  }
  if (designSha256 && before.identity.designSha256 !== designSha256) throw Error('requested-design-revision-differs');
  // Each native/bridge call below reads the focused tab. Check that exact project and tab
  // inside the host invocation before and after each operation as well as at the two checkpoints.
  const boundInvoke = (code,args={}) => invoke(`
    const verifyBoundTab = async () => {
      const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
      const bound = __CLI__.args.__bound;
      if (doc?.documentType!==3 || doc.uuid!==bound.boardId || doc.tabId!==bound.tabId ||
          doc.parentProjectUuid!==bound.projectId) throw Error('source-project-board-or-tab-changed');
    };
    await verifyBoundTab(); const result = await (async () => {${code}})(); await verifyBoundTab(); return result;`,
    {...args,__bound:{boardId,tabId:before.tabId,projectId:before.projectId}});
  const observed = await observeGap(boundInvoke,request,before.records,bridge.hostVersion);
  const readRuleSnapshot = () => boundInvoke(`
    const [rules,assignments,pairs] = await Promise.all([eda.pcb_Drc.getCurrentRuleConfiguration(),
      eda.pcb_Drc.getNetRules(),eda.pcb_Drc.getNetByNetRules()]);
    return {rules,assignments,pairs};`);
  const ruleSnapshot = await readRuleSnapshot();
  const result = await captureCopper({native:boundInvoke,id:boardId,lineId:startId,traceNet:net,pourNet,additionalPourNets,
    records:before.records,read:{normalizedRecordSha256:before.identity.designSha256},verifyInventoryWindow:true,returnEndFrames:true});
  if (stable(result.trace) !== stable(observed.gap.anchors[0])) throw Error('anchor-changed-before-export');
  const confirmed = await observeGap(boundInvoke,request,before.records,bridge.hostVersion);
  const ruleEndSha256 = sha(await readRuleSnapshot());
  const after = await checkpoint(invoke,boardId);
  if (stable(observed) !== stable(confirmed)) throw Error('ratline-or-anchor-changed-during-export');
  if (after.identity.designSha256 !== before.identity.designSha256 || before.projectId !== after.projectId ||
      before.tabId !== after.tabId) throw Error('board-revision-project-or-tab-changed-during-export');
  const {gap,ratlineId} = observed;
  const fillInventorySha256 = copperInventorySha256(result.frames,gap);
  const captureStart = {...before.identity, projectId:before.projectId, tabId:before.tabId,sessionId:session,
    ratlineId:observed.ratlineId,ruleSha256:sha(ruleSnapshot),fillInventorySha256};
  const captureEnd = {...after.identity, projectId:after.projectId, tabId:after.tabId,sessionId:session,ratlineId:confirmed.ratlineId,ruleSha256:ruleEndSha256,
    fillInventorySha256:copperInventorySha256(result.endFrames,confirmed.gap)};
  if (stable(captureStart) !== stable(captureEnd)) throw Error('gap-or-bottom-fill-inventory-changed');
  return {kind:'unrouted-bottom-gap/v1', ...before.identity, normalizedRecordSha256:before.identity.designSha256,
    projectId:board.projectId, sessionId:session, unit:'mil', bridge:{version:bridge.version,host:bridge.hostVersion},
    gap, ratlineId, ...(observed.roundedSources ? {roundedSources:observed.roundedSources} : {}),
    ratlineCalculation:'active', ratlineCount:1, pourNet, additionalPourNets,ruleSnapshot,
    nativeRecordTypes:[...new Set([...before.records.keys()].map(key=>JSON.parse(key).type))].sort(),
    observedFillInventorySha256:fillInventorySha256, captureStart, captureEnd,
    frames:result.frames,globalBottomPoured:result.globalBottomPoured,plots:result.plots};
}

async function main() {
  const request = JSON.parse(readFileSync(0,'utf8')), timeout = 45_000;
  const client = connect('lceda-pro',timeout);
  try {
    await initialize(client,'chatelectra-gap-pour-preview');
    const invoke = (code,args) => invokeExternal(client,request.session,timeout,code,args);
    process.stdout.write(JSON.stringify(await readGapCopper(invoke,request)));
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.error(error.message); process.exitCode = 1; });
}
