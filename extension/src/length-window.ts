import { boardBounds } from './board-context';
import { inspectRegion, segmentDistance } from './region';
import type { XY } from './length-pattern';

export type TunePath = {
  id: string; net: string; layer: TPCB_LayersOfCopper; width: number; points: XY[];
};
type Point = {x: number; y: number};
type Segment = {start: Point; end: Point};
const point = ([x,y]: XY) => ({x,y});

function distanceToBox(seg: Segment, box: IPCB_BBox) {
  const {left:x,right:u,bottom:y,top:v}=boardBounds(box,'障碍外框');
  const p=seg.start;
  if (p.x>=x && p.x<=u && p.y>=y && p.y<=v) return 0;
  const corners=[{x,y},{x:u,y},{x:u,y:v},{x,y:v}];
  return Math.min(...corners.map((start,i) =>
    segmentDistance(seg, {start,end:corners[(i+1)%4]})));
}

// Both straight tails stay in place. Check the displaced part AND the original
// span it replaces. A same-net tap there would otherwise silently disappear.
export async function inspectTuneWindow(api: EDA, boardId: string, paths: TunePath[], clearance: number) {
  const layer=paths[0].layer;
  const spans=paths.map(path => {
    const turns=path.points.slice(1,-1).map(point);
    const segments=turns.map((start,i)=>({start,end:turns[(i+1)%turns.length]}));
    return {segments,turns,width:path.width};
  });
  const all=spans.flatMap(s=>s.turns);
  const x=all.map(p=>p.x), y=all.map(p=>p.y);
  const margin=Math.max(...paths.map(p=>p.width))/2+clearance;
  const bbox={left:Math.min(...x)-margin,right:Math.max(...x)+margin,
    bottom:Math.min(...y)-margin,top:Math.max(...y)+margin};
  const conflicts: {id:string;type:string;net:string;gapMil:number}[]=[];
  const seen=new Set<string>();
  const cursors=new Set<string>();
  let cursor:string|undefined, pours=false, checked=0;
  let total:number|undefined;
  do {
    const page=await inspectRegion(api,{boardId,bbox,cursor,limit:100});
    if (typeof page.hasMore!=='boolean'||(total!==undefined && total!==page.total))
      throw Error('局部障碍清单不稳定');
    total=page.total;
    for (const item of page.items) {
      if (seen.has(item.id)) throw Error('局部图元分页重复，请重新预览');
      seen.add(item.id);
      if (paths.some(p=>p.id===item.id) || ['Component','Attribute','Dimension'].includes(item.type)) continue;
      if (item.type!=='Via' && item.type!=='Region' && ![layer,11,12].includes(item.layer)) continue;
      if (item.type==='Pour'||item.type==='Poured') { pours=true; continue; }
      const d=item.detail;
      let gap=Infinity;
      for (const {segments,width} of spans) for (const s of segments) {
        let distance;
        if (d.kind==='line' && d.widthMil>0) distance=segmentDistance(s,d)-d.widthMil/2;
        else if (d.kind==='via' && d.diameterMil>0) {
          distance=segmentDistance(s,{start:d.center,end:d.center})-d.diameterMil/2;
        } else {
          // Includes arcs, pads, keepouts, fills and any unknown copper primitives.
          distance=distanceToBox(s,item.bbox);
        }
        gap=Math.min(gap,distance-width/2);
      }
      if (!Number.isFinite(gap)) throw Error('障碍几何不完整：'+item.id);
      checked++;
      if (gap<clearance-1e-6) conflicts.push({id:item.id,type:item.type,net:item.net,gapMil:gap});
    }
    if (!page.hasMore) break;
    cursor=page.nextCursor;
    if (!cursor || cursors.has(cursor) || cursors.size>=100) throw Error('局部障碍未读全，缩小补长区域');
    cursors.add(cursor);
  } while (true);
  if (total!==undefined && total!==seen.size) throw Error('局部障碍清单不完整');
  return {bbox,checked,pours,clearanceMil:clearance,conflictCount:conflicts.length,conflicts:conflicts.slice(0,24)};
}
