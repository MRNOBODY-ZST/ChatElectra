import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canvasRecords, openVerifiedCopy, sameCanvas, type BoardWriteGate, type CanvasRecords } from './board-copy';
import { inspectNet } from './net';
import { checkRouteLayers } from './route-options';
import { inspectNetRules } from './net-rules';

type Point = { x: number; y: number };
interface Path { net:string; layer:TPCB_LayersOfCopper; widthMil:number; points:Point[]; removeIds:string[] }
interface Preview { boardId:string; projectId:string; records:CanvasRecords; paths:Path[] }
interface Receipt { boardId:string; previewId:string; requestId:string; state:'failed'|'partial'|'completed';
  copyId?:string; removedIds:string[]; geometryVerified:boolean; protectedRecordsVerified:boolean; saved:boolean;
  error?:{code:string; message:string} }

function fail(code:string, message:string): never { throw new BoardAccessError(code,message); }
function id(v:unknown):string {
  if (typeof v!=='string'||!v.trim()) fail('INVALID_ECO','需要非空的图元、网或工程标识。');
  return v;
}
function point(v:unknown):Point {
  const p=v as Point;
  if (!p || !Number.isFinite(p.x) || !Number.isFinite(p.y)) fail('INVALID_ECO','坐标须为有限 mil 值。');
  return {x:p.x,y:p.y};
}
function pathsFrom(raw:unknown):Path[] {
  if(!Array.isArray(raw)||!raw.length||raw.length>8) fail('INVALID_ECO','单次支持 1–8 个有明确原铜的目标网。');
  const paths=raw.map((r:Partial<Path>)=>{
    if(!r || typeof r.layer!=='number' || !Number.isSafeInteger(r.layer)||r.layer<=0 || typeof r.widthMil!=='number'||!Number.isFinite(r.widthMil)||r.widthMil<=0 ||
      !Array.isArray(r.points)||r.points.length<2||r.points.length>129 ||
      !Array.isArray(r.removeIds)||!r.removeIds.length||r.removeIds.length>98) fail('INVALID_ECO','需有效层、线宽、路径及 1–98 个旧线段 ID。');
    const points=r.points.map(point);
    for(let i=1;i<points.length;i++) {
      const dx=Math.abs(points[i].x-points[i-1].x),dy=Math.abs(points[i].y-points[i-1].y);
      if(!Number.isFinite(dx+dy)||Math.max(dx,dy)<0.0001||Math.min(dx,dy)>0.0001&&Math.abs(dx-dy)>0.0001) fail('INVALID_ECO','相邻点须形成非零八向线段。');
    }
    return {net:id(r.net),layer:r.layer,widthMil:r.widthMil,points,removeIds:r.removeIds.map(id).sort()};
  });
  const all=paths.flatMap(p=>p.removeIds);
  if(new Set(paths.map(p=>p.net)).size!==paths.length||new Set(all).size!==all.length)fail('INVALID_ECO','网名、旧线段 ID 不可重复。');
  return paths;
}
const samePoint=(a:Point,b:Point)=>Math.abs(a.x-b.x)<0.0001&&Math.abs(a.y-b.y)<0.0001;

async function checkPaths(api:EDA, boardId:string, paths:Path[]) {
  await checkRouteLayers(api,[...new Set(paths.map(p=>p.layer))]);
  const [lengths,padPairs] = await Promise.all([api.pcb_Drc.getAllEqualLengthNetGroups(), api.pcb_Drc.getAllPadPairGroups()]);
  if (!Array.isArray(lengths)||!Array.isArray(padPairs)||padPairs.length||
      lengths.some(g=>!Array.isArray(g.nets)||g.nets.some(n=>paths.some(p=>p.net===n)))) {
    fail('INVALID_ECO_WRITESET','目标属于等长组，或无法判定焊盘对局部约束。');
  }
  for(const p of paths) {
    const [net,pads,rules]=await Promise.all([inspectNet(api,{boardId,net:p.net,limit:100}),
      api.pcb_PrimitivePad.getAll(undefined,p.net),inspectNetRules(api,boardId,p.net)]);
    const geometry=net.geometry.items, lines=geometry.filter(o=>o.type==='Line');
    const ids=lines.map(o=>o.primitiveId).sort();
    if(net.geometry.hasMore||pads.length!==2||geometry.length!==lines.length+2||
        !geometry.every(o=>o.type==='Line'||o.type==='ComponentPad'||o.type==='Pad')||
        lines.some(o=>o.layerId!==p.layer||o.locked!==false)||JSON.stringify(ids)!==JSON.stringify(p.removeIds)) {
      fail('INVALID_ECO_WRITESET','只允许置换该双端网上逐个指明的全部同层未锁直线：'+p.net);
    }
    if(rules.differentialPairs.state!=='resolved'||rules.differentialPairs.items.length)fail('INVALID_ECO_WRITESET','这个网络可能属于差分对：'+p.net);
    const width=rules.track.rows.find(r=>r.layerId===p.layer);
    if(!width || width.minMil===null||width.maxMil===null||p.widthMil<width.minMil||p.widthMil>width.maxMil)fail('INVALID_ECO','新线宽超出目标层规则或规则不完整。');
    const ends=pads.map(pad=>({x:pad.getState_X(),y:pad.getState_Y()}));
    if(pads.some(pad=>pad.getState_Net()!==p.net||![p.layer,12].includes(pad.getState_Layer()))||
      !ends.some((a,i)=>samePoint(a,p.points[0])&&samePoint(ends[1-i],p.points[p.points.length-1]))) {
      fail('INVALID_ECO_ENDPOINTS','路径两端需与本网络两个已回读焊盘的中心相符。');
    }
  }
}

// Split/merge across collinear segments is allowed by the routing writer. This
// bounded ECO writer deliberately verifies exact segment multisets instead.
export function verifyEcoRecords(before:CanvasRecords,after:CanvasRecords,paths:Path[]):boolean {
  const remove=new Set(paths.flatMap(p=>p.removeIds));
  const expected=new Map<string,number>();
  const coordinateKey=(p:Point)=>[Math.round(p.x*10000),Math.round(p.y*10000)].join(',');
  const seg=(net:string,l:number,w:number,a:Point,b:Point)=>JSON.stringify([net,l,w,[coordinateKey(a),coordinateKey(b)].sort()]);
  for(const p of paths)for(let i=1;i<p.points.length;i++){
    const key=seg(p.net,p.layer,p.widthMil,p.points[i-1],p.points[i]);expected.set(key,(expected.get(key)??0)+1);
  }
  const keep=new Map(before);
  for(const [key] of before) {
    const h=JSON.parse(key);
    if(h.type==='LINE'&&remove.delete(h.id))keep.delete(key);
  }
  if(remove.size)return false;
  for(const [key,payload] of after) {
    if(keep.get(key)===payload) {keep.delete(key);continue;}
    const h=JSON.parse(key),l=JSON.parse(payload);
    if(keep.has(key)||h.type!=='LINE'||l.locked!==false)return false;
    const k=seg(l.netName,l.layerId,l.width,{x:l.startX,y:l.startY},{x:l.endX,y:l.endY});
    const n=expected.get(k);
    if(!n)return false;
    if(n===1)expected.delete(k);else expected.set(k,n-1);
  }
  return keep.size===0&&expected.size===0;
}

export function createEcoRouteWriter(api:EDA, gate:BoardWriteGate) {
  const previews=new Map<string,Preview>();
  const receipts=new Map<string,{boardId:string;previewId:string;result:Promise<Receipt>}>();
  const activation=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  let seq=0;
  async function previewEcoRoute(fields:Record<string,unknown>) {
    const boardId=id(fields.boardId),paths=pathsFrom(fields.paths);
    const board=await activeBoard(api,boardId);
    if(!board.parentProjectUuid)fail('NO_PROJECT','缺少工程 UUID。');
    const records=await canvasRecords(api);
    await checkPaths(api,boardId,paths);
    if(!sameCanvas(records,await canvasRecords(api)))fail('STALE_BASELINE','预览期间源板变化。');
    await verifyFocus(api,board);
    const previewId='eco-'+activation+'-'+(++seq);
    if(previews.size>=6)previews.delete(previews.keys().next().value!);
    previews.set(previewId,{boardId,projectId:board.parentProjectUuid,records,paths});
    return {boardId,previewId,nets:paths.map(p=>p.net),removedLineCount:paths.flatMap(p=>p.removeIds).length,
      newSegmentCount:paths.reduce((n,p)=>n+p.points.length-1,0)};
  }
  async function write(plan:Preview,previewId:string,requestId:string):Promise<Receipt>{
    const {boardId,paths,records}=plan;
    const out:Receipt={boardId,requestId,previewId,state:'failed',saved:false,geometryVerified:false,protectedRecordsVerified:false,removedIds:[]};
    let dispatched=false;
    try{
      const source=await activeBoard(api,boardId);
      if(source.parentProjectUuid!==plan.projectId||!sameCanvas(records,await canvasRecords(api)))fail('STALE_BASELINE','预览后的源板已变化。');
      await checkPaths(api,boardId,paths);
      const copy=await openVerifiedCopy(api,source,records,v=>{out.copyId=v;});
      await checkPaths(api,copy.uuid,paths);
      for (const p of paths) {
        await verifyFocus(api,copy);
        dispatched=true;
        if(!await api.pcb_PrimitiveLine.delete(p.removeIds))fail('ECO_DELETE_UNCONFIRMED','旧铜删除未获宿主确认。');
        out.removedIds.push(...p.removeIds);
        for(let i=1;i<p.points.length;i++) {
          await verifyFocus(api,copy);
          const a=p.points[i-1],b=p.points[i];
          if(!(await api.pcb_PrimitiveLine.create(p.net,p.layer,a.x,a.y,b.x,b.y,p.widthMil,false))?.getState_PrimitiveId()){
            fail('ECO_WRITE_UNCONFIRMED','新铜尚未确认，检查返回的副本。');
          }
        }
      }
      const after=await canvasRecords(api);await verifyFocus(api,copy);
      if(!verifyEcoRecords(records,after,paths))fail('ECO_READBACK_MISMATCH','回验所得新铜或保护记录与预览不符。');
      out.geometryVerified=out.protectedRecordsVerified=true;
      if(!await api.pcb_Document.save())fail('COPY_SAVE_FAILED','保存副本未获宿主确认。');
      out.saved=true;await verifyFocus(api,copy);out.state='completed';
    }catch(e){
      out.state=dispatched?'partial':'failed';out.error={code:e instanceof BoardAccessError?e.code:'ECO_HOST_ERROR',message:e instanceof Error?e.message:String(e)};
    }
    return out;
  }
  async function applyEcoRouteCopy(fields:Record<string,unknown>) {
    const boardId=id(fields.boardId),previewId=id(fields.previewId),requestId=id(fields.requestId);
    const receipt=receipts.get(requestId);
    if(receipt) {
      if(receipt.boardId!==boardId||receipt.previewId!==previewId)fail('REQUEST_CONFLICT','此 requestId 已用于其他 ECO。');
      return receipt.result;
    }
    const plan=previews.get(previewId);
    if(!plan||plan.boardId!==boardId)fail('UNKNOWN_PREVIEW','需在同一会话重新取得该板的 ECO 预览。');
    const release=gate.acquire('applyEcoRouteCopy '+requestId);
    const result=write(plan,previewId,requestId).finally(release);
    receipts.set(requestId,{boardId,previewId,result});return result;
  }
  return {previewEcoRoute,applyEcoRouteCopy};
}
