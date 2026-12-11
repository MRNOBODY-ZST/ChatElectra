// This tolerance identifies an existing SDK endpoint for the planner's trace-gap model.
export const anchorTipToleranceMil = 0.0001;

export function samePoint(a, b) {
  return Number.isFinite(a?.x) && Number.isFinite(a?.y) && Number.isFinite(b?.x) && Number.isFinite(b?.y) &&
    Math.hypot(a.x-b.x, a.y-b.y) <= anchorTipToleranceMil;
}

export function traceGapWidth(items, rat, net, layer) {
  if (!rat || rat.startId===rat.endId || samePoint(rat.start,rat.end)) return;
  const widths = [];
  for (const [id,p,q] of [[rat.startId,rat.start,rat.end],[rat.endId,rat.end,rat.start]]) {
    const line = items.find(item=>item.id===id);
    if (line?.type !== 'Line' || line.net !== net || line.layer !== layer || line.detail?.kind !== 'line') return;
    const d=line.detail;
    if (!Number.isFinite(d.widthMil) || d.widthMil <= 0 ||
        ![p?.x,p?.y,q?.x,q?.y,d.start?.x,d.start?.y,d.end?.x,d.end?.y].every(Number.isFinite)) return;
    // Both terminals must be genuine ends; the direct bridge must head away from each stub.
    const atStart=samePoint(p,d.start), atEnd=samePoint(p,d.end);
    if (atStart === atEnd) return;
    const other=atStart ? d.end : d.start;
    if ((other.x-p.x)*(q.x-p.x)+(other.y-p.y)*(q.y-p.y) > 0) return;
    widths.push(d.widthMil);
  }
  if (Math.abs(widths[0]-widths[1]) > Number.EPSILON*16*Math.max(...widths)) return;
  return widths[0];
}
