import {inspectLengthGroup} from './length-inspect';
import type {OnlineMethods} from './online';

type Group=Awaited<ReturnType<typeof inspectLengthGroup>>;
type Model={
  source:string;
  layerPsPerMil:Record<string,number>;
  pinDelayPs:Record<string,number>;
  viaDelayPs:Record<string,number>;
};
function read(map:Record<string,number>|undefined,key:string) {
  if (!map||typeof map!=='object'||Array.isArray(map)||!Object.hasOwn(map,key)) return null;
  const value=map[key];
  if (!Number.isFinite(value)||value<0) throw Error('时延模型需要非负有限数值：'+key);
  return value;
}

// Model input is intentionally explicit: board dielectric alone does not
// describe microstrip velocity, pad packages or the actual layer transitions.
export function estimateDelays(group: Pick<Group,'nets'|'referenceNets'>, model:Model) {
  if (!model||typeof model.source!=='string'||!model.source.trim()) throw Error('需提供同版层叠和引脚时延的来源');
  const rows=group.nets.map(row=>{
    const issues:string[]=[];
    if (!row.comparable) issues.push('not-point-to-point');
    const pin=read(model.pinDelayPs,row.net);
    const via=row.viaCount?read(model.viaDelayPs,row.net):0;
    if (pin===null) issues.push('missing-pin-delay');
    if (via===null) issues.push('missing-via-delay');
    let trace=0;
    for(const l of row.byLayer) {
      const rate=read(model.layerPsPerMil,String(l.layer));
      if (rate===null||rate===0) issues.push('missing-layer-'+l.layer);
      else trace+=l.centerlineMil*rate;
    }
    const total=trace+(pin??0)+(via??0);
    if (!Number.isFinite(total)) throw Error('计算时延超出范围');
    return {net:row.net,tracePs:issues.some(x=>x.startsWith('missing-layer-'))||!row.comparable?null:trace,
      pinPs:pin,viaPs:via,totalPs:issues.length?null:total,issues};
  });
  const refs=group.referenceNets.map(n=>rows.find(r=>r.net===n)?.totalPs??null);
  const mean=refs.length&&refs.every((r):r is number=>r!==null)?refs.reduce((s,v)=>s+v/refs.length,0):null;
  return {modelSource:model.source,referenceMeanPs:mean,
    pairSkewPs:refs.length===2&&refs[0]!==null&&refs[1]!==null?refs[0]-refs[1]:null,
    nets:rows.map(r=>({...r,deviationPs:mean===null||r.totalPs===null?null:r.totalPs-mean})),
    note:'调用方模型估算，含分层传播、引脚与换层总延迟。缺项不推断，不含串扰及接收时序裕量。'};
}

export function installDelayInspector(api:EDA,methods:OnlineMethods) {
  const base=methods.get('inspectLengthGroup')!;
  methods.set('inspectLengthDelay',{
    description:'只读。在几何检查基础上按显式层速、引脚及过孔模型估算 ps 偏差。缺项、多端或分支不判匹配。',
    params:[...base.params,['model','object','{source,layerPsPerMil:{层号:每mil延迟},pinDelayPs:{网名:两端总和},viaDelayPs:{网名:过孔总和}}',true]],
    invoke:async input=>{
      const query=input as Parameters<typeof inspectLengthGroup>[1]&{model:Model};
      const group=await inspectLengthGroup(api,query);
      return {...group,delayEstimate:estimateDelays(group,query.model)};
    }
  });
}
