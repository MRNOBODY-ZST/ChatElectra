import test from 'node:test';
import assert from 'node:assert/strict';
import { readGapCopper } from './capture-gap-pour.mjs';
import { copperInventorySha256 } from './copper-inventory.mjs';

const query = {session:'lab',boardId:'source',net:'KEY',startId:'L',endId:'R',pourNet:'GND'};
const left = {id:'L',net:'KEY',layer:2,a:[0,0],b:[-4,4],widthMil:5};
const right = {id:'R',net:'KEY',layer:2,a:[20,0],b:[24,4],widthMil:5};
const rat = {primitiveId:'rat',net:'KEY',startId:'L',endId:'R',start:{x:0,y:0},end:{x:20,y:0}};
const fill = {id:'fill',parent:'outline',layer:2,fills:[{id:'sub',fill:true,width:0,paths:[[0,0,'L',20,20]]}]};
const frames = [{id:'outline',net:'GND',layer:2,linked:fill}];

function host(edit = () => {}) {
  const calls = [];
  const invoke = async (code,args) => {
    if (code.includes('bridgeInfo')) return {protocolVersion:1,unit:'mil',version:'fixture'};
    if (code.includes('inspectBoard')) return {boardId:'source',projectId:'project'};
    let action, answer;
    if (code.includes('inspectNet')) {
      assert(!code.includes('inspectNet(__CLI__.args)'), 'bridge schema rejects internal focus-binding arguments');
      action='rat';
      answer={boardId:'source',unit:'mil',net:'KEY',ratlineCalculation:'active',ratlines:{hasMore:false,items:[rat]}};
    } else if (code.includes('getCurrentRuleConfiguration')) {
      action='rules'; answer={assignments:[],rules:{config:{}},pairs:{}};
    } else if (code.includes('const anchors = []')) {
      action='anchors'; answer=[left,right];
    } else if (code.includes('getDocumentSource')) {
      action='source';
      const lines = [left,right].map(a => JSON.stringify({type:'LINE',id:a.id})+'||'+JSON.stringify({
        layerId:2,netName:'KEY',startX:a.a[0],startY:a.a[1],endX:a.b[0],endY:a.b[1],width:5})+'|');
      answer={projectId:'project',tabId:'tab',boardId:'source',source:['{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"source"}|',...lines].join('\n')};
    } else if (code.includes('getCopperRegion')) {
      action='copper'; answer={frames,global:[fill],trace:left};
    } else if (code.includes('getGerberFile')) {
      calls.push(args.options.fileName); return 'fixture-archive';
    } else throw Error('unexpected host call');
    answer=structuredClone(answer);
    edit(action,answer,calls);
    calls.push(action); return answer;
  };
  return {invoke,calls};
}

test('capture binds a unique live straight gap, stable anchors and bottom copper before and after both plots', async () => {
  const {invoke,calls}=host();
  const result=await readGapCopper(invoke,query);
  assert.deepEqual(result.captureStart,result.captureEnd);
  assert.equal(result.observedFillInventorySha256,copperInventorySha256(frames,result.gap));
  assert.deepEqual(result.gap.anchors,[left,right]);
  assert.equal('trace' in result,false);
  assert.deepEqual(calls,['source','rat','anchors','rules','copper','bottom-full','bottom-copperfilled','copper','rat','anchors','rules','source']);
});

for (const [label, mutate, change, reason] of [
  ['wrong requested revision',()=>{}, {designSha256:'0'.repeat(64)}, /revision/],
  ['different pair',()=>{}, {startId:'old'}, /anchor-ids/],
  ['same endpoint IDs',()=>{}, {endId:'L'}, /invalid-gap/],
  ['incomplete rats',(k,o)=>{if(k==='rat')o.ratlines.hasMore=true;},{},/expected-one/],
  ['multiple gaps',(k,o)=>{if(k==='rat')o.ratlines.items.push(rat);},{},/expected-one/],
  ['ratline disabled',(k,o)=>{if(k==='rat')o.ratlineCalculation='inactive';},{},/expected-one/],
  ['stale raw anchor',(k,o)=>{if(k==='anchors')o[0].b=[-3,4];},{},/source-and-sdk/],
  ['anchor no longer at tip',(k,o)=>{if(k==='rat')o.ratlines.items[0].start.y=1;},{},/end-of-a-bottom/],
  ['anchor project changes',(k,o,c)=>{if(k==='source' && c.includes('copper'))o.projectId='other';},{},/project-or-tab/],
  ['new ratline identity',(k,o,c)=>{if(k==='rat' && c.includes('copper'))o.ratlines.items[0].primitiveId='new';},{},/ratline-or-anchor/],
  ['changed spacing rules',(k,o,c)=>{if(k==='rules' && c.includes('copper'))o.pairs.changed=true;},{},/inventory-changed/],
  ['source edited during export',(k,o,c)=>{if(k==='source' && c.includes('copper'))o.source=o.source.replace('"width":5','"width":6');},{},/revision-project/],
]) test(label, async () => assert.rejects(readGapCopper(host(mutate).invoke,{...query,...change}),reason));
