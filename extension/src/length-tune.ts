import { activeCanvas, verifyFocus, type CanvasTarget } from './board-context';
import { canvasDigest, canvasRecords, canonicalJson, openVerifiedCopy, sameCanvas,
  type BoardWriteGate, type CanvasRecords } from './board-copy';
import { verifyEcoRecords } from './eco-route';
import { lengthPattern, type XY } from './length-pattern';
import { inspectTuneWindow, type TunePath } from './length-window';
import type { OnlineMethods } from './online';
import { checkRouteLayers } from './route-options';

type Settings = Parameters<typeof lengthPattern>[1];
type Input = CanvasTarget & Settings & {
  lineIds: string[]; clearanceMil: number; startMil?: number; spanMil?: number;
};
type Apply = CanvasTarget & {previewId:string;requestId:string};
type Plan = CanvasTarget & {tabId:string;digest:string;paths:TunePath[];clearance:number};
type Trace = Omit<TunePath,'points'> & {start:XY;end:XY};
const tol=1e-5;
const distance=([x,y]:XY,[u,v]:XY)=>Math.hypot(x-u,y-v);

function readTraces(records:CanvasRecords, ids:string[]): Trace[] {
  if (!Array.isArray(ids) || ![1,2].includes(ids.length) || new Set(ids).size!==ids.length ||
      ids.some(id=>typeof id!=='string'||!id.trim())) throw Error('指定一根直线或一对平行直线的图元 ID');
  const traces=new Map<string,Trace>();
  for (const [identity,payload] of records) {
    const {type,id}=JSON.parse(identity);
    if (type!=='LINE'||!ids.includes(id)) continue;
    const {netName:net,layerId:layer,width,startX:x,startY:y,endX:u,endY:v,locked,groupId}=JSON.parse(payload);
    if (traces.has(id) || typeof net!=='string'||!net.trim()||locked!==false||groupId||
        !Number.isSafeInteger(layer)||![x,y,u,v,width].every(Number.isFinite)||width<=0||
        Math.hypot(x-u,y-v)<tol||Math.min(Math.abs(x-u),Math.abs(y-v),Math.abs(Math.abs(x-u)-Math.abs(y-v)))>tol) {
      throw Error('只支持有网、未锁定、未编组的水平、垂直或 45 度直线');
    }
    traces.set(id,{id,net,layer,width,start:[x,y],end:[u,v]});
  }
  if (traces.size!==ids.length) throw Error('未找到全部指定直线');
  return ids.map(id=>traces.get(id)!);
}

// Select only the common parallel interval. Preserve the incoming/outgoing
// straight portions even if the other leg is reversed or extends further.
function shape(traces:Trace[], args:Input) {
  const [a,b]=traces, len=distance(a.start,a.end);
  const dx=(a.end[0]-a.start[0])/len,dy=(a.end[1]-a.start[1])/len;
  const project=([x,y]:XY)=>(x-a.start[0])*dx+(y-a.start[1])*dy;
  let left=0,right=len,edgeGapMil:number|undefined;
  if (b) {
    if (project(b.start)>project(b.end)) [b.start,b.end]=[b.end,b.start];
    const lateral=([x,y]:XY)=>(y-a.start[1])*dx-(x-a.start[0])*dy;
    edgeGapMil=Math.abs(lateral(b.start))-(a.width+b.width)/2;
    if (a.layer!==b.layer || a.net===b.net || a.width!==b.width ||
        Math.abs(lateral(b.end)-lateral(b.start))>1e-7 || edgeGapMil<args.clearanceMil-tol) {
      throw Error('需要同层、同宽、间距足够的平行差分线');
    }
    left=Math.max(0,project(b.start)); right=Math.min(len,project(b.end));
  }
  const from=args.startMil??left;
  const end=args.spanMil===undefined ? right : from+args.spanMil;
  if (!Number.isFinite(from)||!Number.isFinite(end)||from<left-tol||end>right+tol||end-from<tol) {
    throw Error('调节窗口必须位于指定线段的共同投影内');
  }
  const section=traces.map(t=>{
    const at=(d:number):XY=>[t.start[0]+dx*(d-project(t.start)),t.start[1]+dy*(d-project(t.start))];
    return {start:at(from),end:at(end),width:t.width};
  });
  const pattern=lengthPattern(section,args);
  const paths=traces.map(({start,end,id,net,layer,width},i)=>{
    const points=pattern.paths[i].slice();
    points[0]=start; points[points.length-1]=end;
    const beforeMil=distance(start,end);
    const afterMil=points.slice(1).reduce((sum,p,k)=>sum+distance(points[k],p),0);
    const addedMil=afterMil-beforeMil;
    if (!Number.isFinite(afterMil)||Math.abs(addedMil-args.addMil)>tol) throw Error('补长增量未通过复算');
    return {id,net,layer,width,points,beforeMil,afterMil,addedMil};
  });
  return {paths,edgeGapMil,heightMil:pattern.heightMil,startMil:from,spanMil:end-from};
}

async function requirePCB(api:EDA, args:CanvasTarget) {
  const doc=await activeCanvas(api,args);
  if (doc.documentType!==3) throw Error('请激活指定 PCB');
  return doc;
}

async function checkConnected(api:EDA, paths:TunePath[]) {
  if (await api.pcb_Document.getCalculatingRatlineStatus()!=='active')
    throw Error('飞线计算未开启或状态未知');
  for (const path of paths) {
    const rats=await api.pcb_Document.getRatlines({net:path.net,limit:1});
    if (!rats || rats.hasMore!==false || rats.total!==0 || rats.items?.length!==0)
      throw Error('请先核查目标网飞线：'+path.net);
  }
}

async function drc(api:EDA) {
  const report=await api.pcb_Drc.checkDetailed({includeGroups:true});
  if (!report || report.failedItems!==0 || !Array.isArray(report.violations) ||
      report.totalCount!==report.violations.length || report.state!==(report.totalCount?'failed':'passed'))
    throw Error('DRC 结果不完整');
  // The host renumbers entries after a fresh check. Keep object IDs, location,
  // rule, actual clearance and multiplicity so equal counts cannot mask drift.
  return report.violations.map(({globalIndex:_,...item})=>canonicalJson(item));
}
function newViolations(before:string[],after:string[]) {
  const counts=new Map<string,number>();
  for(const k of before) counts.set(k,(counts.get(k)??0)+1);
  return after.filter(k=>{
    const n=counts.get(k)??0;
    if (!n) return true;
    counts.set(k,n-1); return false;
  });
}

function authored(records:CanvasRecords) {
  return new Map([...records].filter(([key,data])=>
    JSON.parse(key).type!=='POURED' || JSON.parse(data).locked===true));
}
function assertWrite(before:CanvasRecords, after:CanvasRecords, paths:TunePath[]) {
  const eco=paths.map(({id,net,layer,width,points})=>({
    net,layer,widthMil:width,removeIds:[id],points:points.map(([x,y])=>({x,y}))
  }));
  if (!verifyEcoRecords(authored(before),authored(after),eco))
    throw Error('回读未能确认指定线段或保护对象一致');
}

async function apply(api:EDA,plan:Plan,input:Apply) {
  const {projectId,documentId,requestId,previewId}=input;
  const {paths}=plan;
  const receipt={
    projectId,documentId,requestId,previewId,copyId:undefined as string|undefined,
    state:'failed' as 'failed'|'partial'|'completed',saved:false as boolean|null,
    removedIds:[] as string[],createdIds:[] as string[],geometryVerified:false,
    drcBefore:null as number|null,drcAfter:null as number|null,newViolations:null as number|null,
    needsReview:['重开核对副本和实际线长','检查参考面、换层回流、串扰和时延'],
    error:undefined as string|undefined,
  };
  try {
    const source=await requirePCB(api,input);
    const before=await canvasRecords(api,documentId);
    if (source.tabId!==plan.tabId || canvasDigest(before)!==plan.digest) throw Error('预览已失效，目标或板上对象已变');
    await verifyFocus(api,source);
    await checkConnected(api,paths);
    const copy=await openVerifiedCopy(api,source,before,id=>{receipt.copyId=id;});
    const focus=()=>verifyFocus(api,copy);
    await checkRouteLayers(api,[paths[0].layer]);
    await checkConnected(api,paths);
    const check=await inspectTuneWindow(api,copy.uuid,paths,plan.clearance);
    if (check.conflictCount) throw Error('副本调节区域存在障碍');
    await focus();
    const original=await drc(api);
    receipt.drcBefore=original.length;
    if (!sameCanvas(before,await canvasRecords(api,copy.uuid))) throw Error('写入前副本变化');
    await focus();
    const ids=paths.map(p=>p.id);
    if (!await api.pcb_PrimitiveLine.delete(ids)) throw Error('删除旧线未获确认');
    receipt.removedIds=ids;
    for (const {points,net,layer,width} of paths) for (let i=1;i<points.length;i++) {
      const [x,y]=points[i-1], [u,v]=points[i];
      await focus();
      const line=await api.pcb_PrimitiveLine.create(net,layer,x,y,u,v,width,false);
      const id=line?.getState_PrimitiveId();
      if (!id||receipt.createdIds.includes(id)) throw Error('创建新线未获独立图元标识');
      receipt.createdIds.push(id);
    }
    await focus();
    if ([...before.keys()].some(k=>['POUR','POURED'].includes(JSON.parse(k).type))) {
      const fills=await api.pcb_PrimitivePour.rebuildAllCopperRegions();
      if (!Array.isArray(fills)||(!fills.length && [...before.keys()].some(k=>JSON.parse(k).type==='POURED')))
        throw Error('重铺结果未确认');
    }
    await focus();
    const after=await drc(api);
    receipt.drcAfter=after.length;
    receipt.newViolations=newViolations(original,after).length;
    if (receipt.newViolations) throw Error('存在新增 DRC 项，未请求保存');
    await checkConnected(api,paths);
    const verified=await canvasRecords(api,copy.uuid);
    await focus();
    assertWrite(before,verified,paths);
    receipt.geometryVerified=true;
    receipt.saved=null;
    if (!await api.pcb_Document.save()) throw Error('副本保存结果未确认');
    receipt.saved=true;
    await focus();
    const saved=await canvasRecords(api,copy.uuid);
    await focus();
    if (!sameCanvas(verified,saved)) throw Error('保存后画布变化，请重新核查副本');
    receipt.state='completed';
  } catch(e) {
    if (receipt.copyId) receipt.state='partial';
    receipt.error=String(e)+'。先核对工程及副本，勿自动重放。';
  }
  return receipt;
}

export function createLengthTuning(api:EDA,gate:BoardWriteGate,used:Set<string>) {
  // Receipts survive a reconnect for this activation. A new connection must
  // make its own previews, and cannot revive a prior session's approval.
  const receipts=new Map<string,{key:string;result:ReturnType<typeof apply>}>();
  return (methods:OnlineMethods,write:boolean)=>{
    const plans=new Map<string,Plan>();
    const target=[['projectId','string','工程 UUID',true],['documentId','string','源 PCB UUID',true]];
    methods.set('previewLengthTune',{
      description:'只读。按指定直线与方向生成单线或双线等增量 45° 补长。净距由调用方按本板规则给定。只在无局部障碍时返回预览编号。',
      params:[...target,['lineIds','string[]','一条直线，或同一差分对两条线的 ID',true],
        ['addMil','number','每条增加的平面长度',true],['side','string','按第一段原方向 left / right',true],
        ['maxHeightMil','number','最大振幅',true],['spacingMil','number','折返铜边下限',true],
        ['clearanceMil','number','对其他铜的最小净距',true],['lobes','number','折数 1 至 31',true],
        ['startMil','number','从第一段起点算的起始位置'],['spanMil','number','沿第一段可用长度']],
      invoke:async input=>{
        const args=input as Input;
        if (!args||!Number.isFinite(args.clearanceMil)||args.clearanceMil<=0||
            !Number.isFinite(args.spacingMil)||args.spacingMil<args.clearanceMil)
          throw Error('需要正净距且折返间距不得小于净距');
        const doc=await requirePCB(api,args);
        const records=await canvasRecords(api,args.documentId);
        const traces=readTraces(records,args.lineIds);
        await checkRouteLayers(api,[traces[0].layer]);
        const geometry=shape(traces,args);
        let pair;
        if (traces.length===2) {
          const raw=await api.pcb_Drc.getAllDifferentialPairs();
          const nets=traces.map(t=>t.net);
          const pairs=Object.values(raw??{}).filter(p=>p &&
            (nets.includes(p.positiveNet)||nets.includes(p.negativeNet)));
          if (pairs.length!==1||pairs[0].positiveNet===pairs[0].negativeNet||
              !nets.includes(pairs[0].positiveNet)||!nets.includes(pairs[0].negativeNet))
            throw Error('宿主未确认唯一差分对；请核两端球号、极性和分组');
          const {name,positiveNet,negativeNet}=pairs[0];
          pair={name,positiveNet,negativeNet};
        }
        const window=await inspectTuneWindow(api,doc.uuid,geometry.paths,args.clearanceMil);
        await verifyFocus(api,doc);
        const digest=canvasDigest(records);
        if (digest!==canvasDigest(await canvasRecords(api,doc.uuid))) throw Error('预览期间 PCB 变化');
        await verifyFocus(api,doc);
        let previewId;
        if (!window.conflictCount && write) {
          previewId='length-'+Array.from(crypto.getRandomValues(new Uint32Array(4)),n=>n.toString(16)).join('-');
          if (plans.size>=12) plans.delete(plans.keys().next().value!);
          plans.set(previewId,{projectId:args.projectId,documentId:args.documentId,tabId:doc.tabId,
            digest,paths:geometry.paths,clearance:args.clearanceMil});
        }
        return {projectId:args.projectId,documentId:args.documentId,previewId,unit:'mil',pair,
          ...geometry,window,canApply:!!previewId && write,
          scope:'只比较指定段平面几何。核对物理极性、叠层、局部规则、铺铜和回流。需要独立授权创建副本。'};
      }
    });
    if (!write) return;
    methods.set('applyLengthTuneCopy',{
      description:'写入。只在新 PCB 副本补长，重铺、回读并核 DRC 差分后保存。异常请按副本和请求号核查，不得重发。',
      params:[...target,['previewId','string','同连接有效预览号',true],['requestId','string','唯一请求号',true]],
      invoke:async input=>{
        const args=input as Apply;
        const {projectId,documentId,requestId,previewId}=args??{};
        const key=JSON.stringify([projectId,documentId,previewId]);
        if (typeof requestId!=='string'||!requestId.trim()) throw Error('需要 requestId');
        const previous=receipts.get(requestId);
        if (previous?.key===key) return previous.result;
        if (used.has(requestId)) throw Error('requestId 已用于其他请求');
        const plan=plans.get(previewId);
        if (!plan||projectId!==plan.projectId||documentId!==plan.documentId) throw Error('需要同一 PCB 有效预览');
        const release=gate.acquire('applyLengthTuneCopy '+requestId);
        plans.delete(previewId);
        used.add(requestId);
        const result=apply(api,plan,args).finally(release);
        receipts.set(requestId,{key,result});
        return result;
      }
    });
  };
}
