import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { checkTwoLayerGapRegions } from '../scripts/two-layer-gap-regions.mjs';
import { readRoutingRevision } from '../scripts/routing-context.mjs';

const actual=JSON.parse(readFileSync(new URL('../../evaluation/rule-regression/esp32-poe-r1-target/track-calibration.json',import.meta.url)));
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
function fixture() {
  const samples=structuredClone(actual.regionSummaries), regions=structuredClone(actual.regions);
  const page={items:samples,hasMore:false,total:samples.length};
  const args={boardId:actual.boardId,projectId:'project',rat:actual.rat,anchorWidth:6,outlineIds:['ie3787']};
  const eda={dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:args.boardId,parentProjectUuid:'project',documentType:3,tabId:'tab'})},
    pcb_PrimitiveRegion:{getAll:async()=>regions.map(r=>({getState_PrimitiveId:()=>r.id,getState_RuleType:()=>r.types,getState_Layer:()=>r.layer}))},
    pcb_Primitive:{findPrimitives:async()=>page}};
  const assess=()=>new AsyncFunction('eda','args','return await ('+checkTwoLayerGapRegions.toString()+')(args)')(eda,args);
  return {regions,samples,page,args,assess};
}
describe('two-layer gap limit eligibility',()=>{
  it('replays all real ESP32-PoE regional primitives and the second SDK inventory',async()=>{
    const f=fixture(),result=await f.assess();
    expect(result.checkedRegionSummaries).toBe(actual.regionSummaries.length);
    expect(result.regions).toHaveLength(8);
    expect(result.regions.find(r=>r.id==='ie3780')).toMatchObject({layer:2,types:[5,7],gapLowerBoundMil:1243.543});
  });
  it.each(['bottom wire keepout','unknown type','named rules region','missing summary','truncation','wrong outline','unbound footprint'])(
    'rejects %s',async kind=>{
      const f=fixture();
      const native=f.regions.find(r=>r.id==='ie3780'), row=f.samples.find(r=>r.primitiveId===native.id);
      if (kind==='bottom wire keepout') row.bbox={left:3643,right:3645,bottom:-5050,top:-5010};
      if (kind==='unknown type') native.types=[11];
      if (kind==='named rules region') native.types=[9];
      if (kind==='missing summary') {f.page.items=f.samples.filter(r=>r!==row);f.page.total--;}
      if (kind==='truncation') f.page.hasMore=true;
      if (kind==='wrong outline') f.args.outlineIds=[];
      if (kind==='unbound footprint') delete f.samples.find(r=>r.componentId).componentId;
      expect(await f.assess()).toBeNull();
    });
  it('distinguishes bottom pour-only areas from top wire keepouts at the same position',async()=>{
    const f=fixture();
    for(const id of ['ie3773','ie3779']) f.samples.find(r=>r.primitiveId===id).bbox={left:3643,right:3645,bottom:-5050,top:-5010};
    expect((await f.assess()).regions.filter(r=>r.gapLowerBoundMil===0).map(r=>r.id)).toEqual(['ie3773','ie3779']);
  });
  it('invalidates a routing revision if named region rules appear or become unreadable',async()=>{
    const doc={uuid:'pcb',parentProjectUuid:'p',documentType:3,tabId:'t'};
    const src='{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"LINE","id":"id"}||{"layerId":1}|';
    let regionRules=[];
    const eda={dmt_SelectControl:{getCurrentDocumentInfo:()=>doc},sys_FileManager:{getDocumentSource:()=>src},
      pcb_Drc:{getNetByNetRules:()=>({}),getCurrentRuleConfiguration:()=>({config:{}}),getNetRules:()=>[],
        getAllEqualLengthNetGroups:()=>[],getAllPadPairGroups:()=>[],getAllDifferentialPairs:()=>[],
        getRegionRules:()=>regionRules}};
    const read=()=>new AsyncFunction('eda','return await ('+readRoutingRevision.toString()+')("pcb","net",x=>x)')(eda);
    const empty=await read();
    expect(empty.regionRulesAbsent).toBe(true);
    regionRules=[{name:'RF'}];
    const present=await read();
    expect(present.revision).not.toBe(empty.revision);
    expect(present.regionRulesAbsent).toBe(false);
    eda.pcb_Drc.getRegionRules=()=>{throw Error('read failed');};
    const unknown=await read();
    expect(unknown.revision).not.toBe(empty.revision);
    expect(unknown.regionRulesAbsent).toBe(false);
  });
});
