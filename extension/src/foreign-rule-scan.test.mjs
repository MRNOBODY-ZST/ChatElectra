import { afterEach, describe, expect, it, vi } from 'vitest';
import { scanBoardNetRules } from '../scripts/foreign-rule-scan.mjs';
import { inspectNetRules } from './net-rules';
import { readFileSync } from 'node:fs';

// Exercise the actual LCEDA invoke source and rule normalizer independently
// of the route planner. The rule matrix/assignments are from a saved PCB;
// synthetic large-board tests repeat its default assignment for new names.
const host = JSON.parse(readFileSync(new URL('../../evaluation/native-holdout/direct-gap-2.json',import.meta.url))).maskedHost;
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const boardId='example-board', projectId='example-project', net='LED';

function fixture(count, namesOverride, mutation={}) {
  const names=namesOverride??[net,...Array.from({length:count-1},(_,i)=>'N'+String(i).padStart(3,'0'))].sort();
  const ruleData=structuredClone(host.ruleData);
  if (!namesOverride) {
    const template = ruleData.assignments.find(r=>r.name==='KEY1');
    ruleData.assignments=names.map(name=>({...template,name}));
  }
  const doc={documentType:3,uuid:boardId,tabId:'tab',parentProjectUuid:projectId};
  const eda={dmt_SelectControl:{getCurrentDocumentInfo:async()=>doc},pcb_Net:{getNet:async name=>({net:name})},
    pcb_Drc:{getNetRules:async()=>ruleData.assignments,getCurrentRuleConfiguration:async()=>ruleData.rules,
      getAllDifferentialPairs:async()=>ruleData.diff}};
  const inspectBoard=vi.fn(async({offset,limit})=>{
    const nets=names.slice(offset,offset+limit);
    return {...initial,nets,offset,netsTruncated:offset+nets.length<names.length,...mutation};
  });
  const inspect=vi.fn(async({boardId,net})=>inspectNetRules(eda,boardId,net));
  const initial={boardId,projectId,unit:'mil',counts:{nets:names.length},offset:0,nets:names.slice(0,1),netsTruncated:names.length>1};
  const invoke=vi.fn((code,args)=>new AsyncFunction('eda','external','__CLI__',code)(
    eda,{chatElectra:{inspectBoard,inspectNetRules:inspect}},{args}));
  return {invoke,initial,names,inspectBoard,inspect,ruleData};
}

afterEach(()=>vi.useRealTimers());
describe('bounded foreign rule scan',()=>{
  it('resolves the whole real Key-Gle host assignment matrix and preserves the target rule',async()=>{
    const f=fixture(host.names.length,[...host.names].sort());
    const scan=await scanBoardNetRules(f.invoke,f.initial,'KEY1',5.9843);
    expect(scan).toMatchObject({netScan:{nets:21,pages:2,checkedForeignNets:20},clearanceMil:5.9843,foreignSpacing:[]});
    expect(f.inspect.mock.calls.map(([a])=>a.net)).toEqual(f.names.filter(n=>n!=='KEY1'));
  });

  it.each([70,201,256])('applies a larger far-end foreign clearance on %i nets',async count=>{
    const f=fixture(count);
    const category=f.ruleData.rules.config.Spacing['Safe Spacing'];
    const strict=structuredClone(category.copperThickness1oz);
    strict.isSetDefault=false;
    strict.tables['1'].content[0][0]=0.508;
    category['special-clearance']=strict;
    f.ruleData.assignments.at(-1)['Safe Spacing']='special-clearance';
    const scan=await scanBoardNetRules(f.invoke,f.initial,net,5.9843);
    expect(scan).toMatchObject({netScan:{nets:count,pages:1+Math.ceil((count-1)/100),checkedForeignNets:count-1},
      clearanceMil:20,foreignSpacing:[{net:f.names.at(-1),clearanceMil:20,spacing:{ruleKey:'special-clearance'}}]});
    expect(f.inspect.mock.calls.map(([a])=>a.net)).toEqual(f.names.filter(n=>n!==net));
    expect(f.invoke.mock.calls.length).toBe(Math.ceil((count-1)/100)+Math.ceil((count-1)/8));
  });

  it.each([{offset:0},{counts:{nets:71}},{boardId:'wrong'},{projectId:'changed'},{unit:'mm'},
    {netsTruncated:true},{nets:['LED']},{nets:Array(69).fill('repeated')}])('rejects inconsistent net pages %j',async change=>{
    const f=fixture(70,undefined,change);
    expect(await scanBoardNetRules(f.invoke,f.initial,net,6)).toMatchObject({reason:'incomplete-net-list'});
    expect(f.inspect).not.toHaveBeenCalled();
  });

  it('refuses ambiguous rules on a final batch without using an earlier partial maximum',async()=>{
    const f=fixture(70);
    f.ruleData.assignments.push({...f.ruleData.assignments.at(-1)});
    expect(await scanBoardNetRules(f.invoke,f.initial,net,6)).toMatchObject({reason:'unresolved-foreign-net-clearance',objectNet:f.names.at(-1)});
  });

  it('enforces one scan deadline even when an in-flight host read stalls',async()=>{
    vi.useFakeTimers();
    const f=fixture(70);
    f.invoke.mockImplementation(()=>new Promise(()=>{}));
    const pending=scanBoardNetRules(f.invoke,f.initial,net,6);
    await vi.advanceTimersByTimeAsync(45_000);
    expect(await pending).toMatchObject({status:'budget-exhausted',reason:'net-rule-scan-timeout',checkedForeignNets:0});
    expect(f.invoke).toHaveBeenCalledTimes(1);
  });

  it('reports the explicit work budget before issuing a rule or page query',async()=>{
    const f=fixture(257);
    expect(await scanBoardNetRules(f.invoke,f.initial,net,6)).toMatchObject({status:'budget-exhausted',reason:'net-rule-scan-limit',maxNets:256});
    expect(f.invoke).not.toHaveBeenCalled();
  });
});
