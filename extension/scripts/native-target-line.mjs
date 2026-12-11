import { samePoint, traceGapWidth } from './trace-gap-anchors.mjs';

// Each function also runs inside the editor's restricted official MCP invoke.
export async function sdkLines(eda, ids) {
  const lines=await eda.pcb_PrimitiveLine.get(ids);
  if (!Array.isArray(lines) || lines.length!==ids.length) throw Error('SDK line inventory incomplete');
  const rows=lines.map(line=>({id:line.getState_PrimitiveId(),type:'Line',net:line.getState_Net(),layer:line.getState_Layer(),
    locked:line.getState_PrimitiveLock(),detail:{kind:'line',widthMil:line.getState_LineWidth(),
      start:{x:line.getState_StartX(),y:line.getState_StartY()},end:{x:line.getState_EndX(),y:line.getState_EndY()}}}));
  if (!ids.every(id=>rows.filter(row=>row.id===id).length===1)) throw Error('SDK returned different line IDs');
  return rows;
}

export async function sourceGap(eda, net) {
  const page=await eda.pcb_Document.getRatlines({net,limit:2});
  const status=await eda.pcb_Document.getCalculatingRatlineStatus();
  if (status!=='active' || page?.hasMore!==false || page.items?.length!==1 || (page.total!==undefined && page.total!==1)) {
    throw Error('Source requires one current target ratline');
  }
  const rat=page.items[0];
  if (rat.net!==net || ![rat.startId,rat.endId].every(id=>typeof id==='string' && id) || rat.startId===rat.endId) {
    throw Error('Source ratline identity is incomplete');
  }
  return {rat,anchors:await sdkLines(eda,[rat.startId,rat.endId])};
}

export async function inspectTargetLine(eda, before, after, audit, net, gap) {
  if (audit.verdict!=='out-of-scope' || audit.counts.unknown || audit.counts.allowed!==1 ||
      !audit.groups.every(g=>g.change==='added' && g.type==='LINE' && typeof g.newNet==='string' && g.newNet &&
        (g.newNet===net)===(g.scope==='allowed'))) throw Error('Requires one allowed target line and exclusively foreign line additions');
  const entries=[];
  for (const [key,raw] of after) {
    if (before.has(key)) continue;
    const {type,id}=JSON.parse(key), p=JSON.parse(raw);
    if (type==='LINE' && p?.netName===net) entries.push({id,p});
  }
  if (entries.length!==1) throw Error('Target line identity is ambiguous');
  const {id,p}=entries[0];
  const [line]=await sdkLines(eda,[id]);
  const {start,end,widthMil}=line.detail;
  // Native design text may round SDK values to four fractional mil digits.
  const agrees=(sdk,raw)=>Number.isFinite(sdk) && (sdk===raw || Number(sdk.toFixed(4))===raw);
  if (line.net!==net || line.layer!==p.layerId || line.locked!==false || !(widthMil>0) ||
      ![[start.x,p.startX],[start.y,p.startY],[end.x,p.endX],[end.y,p.endY],[widthMil,p.width]].every(([s,r])=>agrees(s,r))) {
    throw Error('Candidate SDK and native line geometry disagree');
  }
  if (gap.reason) return {status:'unknown',reason:gap.reason,line};
  const {rat,anchors}=gap;
  const anchorWidth=traceGapWidth(anchors,rat,net,line.layer);
  if (anchorWidth===undefined) return {status:'unknown',reason:'Source requires two outward-facing equal-width line anchors on this layer',line};
  const dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  const tips=[[rat.startId,rat.start],[rat.endId,rat.end]].map(([id,target])=>{
    const d=anchors.find(a=>a.id===id).detail;
    return samePoint(d.start,target)?d.start:d.end;
  });
  const forward=[dist(start,tips[0]),dist(end,tips[1])], reverse=[dist(end,tips[0]),dist(start,tips[1])];
  const reversed=Math.max(...reverse)<Math.max(...forward);
  const offsets=reversed?reverse:forward;
  // This checks literal SDK readback identity. Electrical contact and manufacturing tolerances are separate measurements.
  const exact=offsets.every(n=>n===0) && widthMil===anchorWidth && anchors.every(a=>a.detail.widthMil===widthMil);
  return {status:exact?'same-anchor-geometry':'different-anchor-geometry',unit:'mil',line,sourceRatline:rat,sourceAnchors:anchors,anchorTips:tips,
    anchorWidthMil:anchorWidth,candidateOrder:reversed?'end-to-start':'start-to-end',endpointOffsetsMil:offsets,
    widthDeltaMil:widthMil-anchorWidth,excludedForeignLines:audit.counts.outside,
    unverified:['rule-applicability','clearance-to-copper','post-refill-copper','connectivity','drc']};
}
