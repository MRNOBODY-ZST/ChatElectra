import {describe,expect,it} from 'vitest';
import {estimateDelays} from './length-delay';

type Row=Parameters<typeof estimateDelays>[0]['nets'][number];
function row(net:string, layer:number, viaCount:number):Row {
  return {net,comparable:true,byLayer:[{layer,centerlineMil:100,lineCount:1,arcCount:0}],
    viaCount,centerlineMil:100,padCount:2,topology:'point-to-point',pads:[],issues:[],deviationMil:0};
}
const group={nets:[row('P',1,0),row('N',1,0),row('D',16,2)],referenceNets:['P','N']};
const model={source:'test-only',layerPsPerMil:{1:0.15,16:0.18},pinDelayPs:{P:5,N:7,D:8},viaDelayPs:{D:3}};
describe('per-layer delay model',()=>{
  it('separates equal geometric lengths from unequal estimated flight times',()=>{
    const r=estimateDelays(group,model);
    expect(r.pairSkewPs).toBe(-2);
    expect(r.referenceMeanPs).toBe(21);
    expect(r.nets[2]).toMatchObject({tracePs:18,viaPs:3,pinPs:8,totalPs:29,deviationPs:8});
  });
  it('keeps unknowns explicit and never substitutes a branched-net total',()=>{
    const r=estimateDelays(group,{...model,pinDelayPs:{P:0,D:0},viaDelayPs:{}});
    expect(r.nets[2].issues).toContain('missing-via-delay');
    expect(r.nets[0].totalPs).toBe(15);
    expect(r.referenceMeanPs).toBeNull();expect(r.pairSkewPs).toBeNull();
    const nets=[{...group.nets[0],comparable:false},...group.nets.slice(1)];
    expect(estimateDelays({...group,nets},model).nets[0].totalPs).toBeNull();
    expect(estimateDelays(group,{...model,layerPsPerMil:{1:0.2}}).nets[2].totalPs).toBeNull();
    expect(()=>estimateDelays(group,{...model,source:''})).toThrow();
    expect(()=>estimateDelays(group,{...model,viaDelayPs:{D:-1}})).toThrow();
  });
});
