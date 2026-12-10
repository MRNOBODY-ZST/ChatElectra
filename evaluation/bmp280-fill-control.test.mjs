import test from 'node:test';
import assert from 'node:assert/strict';
import { auditFillInventory, recordDiff } from './bmp280-fill-control.mjs';
import { nativeRecords } from './native-records.mjs';

test('two records sharing the normalized header cannot disappear into one comparison key', () => {
  const line = '{"type":"LINE","id":"a","ticket":1}||{"width":6}|';
  const duplicate = '{"ticket":2,"id":"a","type":"LINE"}||{"width":8}|';
  assert.throws(() => nativeRecords(line+'\n'+duplicate), /Duplicate normalized/);
  assert.throws(() => nativeRecords(line+'\n'+line), /Duplicate normalized/);
  assert.equal(nativeRecords(line+'\n'+duplicate.replace('"a"', '"b"')).size, 2);
});

function fixture() {
  const pathA=[0,0,'L',10,0,10,10,0,0],pathB=[20,0,'L',30,0,30,10,20,0];
  const fills=[{id:'a',fill:true,width:0,paths:[pathA,pathA,pathB]}, {id:'b',fill:false,width:1,paths:[pathB]}];
  const linked={id:'shared',parent:'frame',layer:2,fills};
  return {frames:[{id:'frame',layer:2,linked}], all:[structuredClone(linked)]};
}

test('matches reordered sibling subpaths and fills in independent reads, also across parents sharing a region ID', () => {
  const {frames,all}=fixture();
  all[0].fills[0].paths.reverse();
  all[0].fills.reverse();
  const other = {...structuredClone(all[0]),parent:'top',layer:1};
  all.push(other);
  frames.push({id:'top',layer:1,linked:structuredClone(other)},{id:'empty-frame',layer:2,linked:null});
  assert.doesNotThrow(()=>auditFillInventory(frames,all));
  assert.doesNotThrow(()=>auditFillInventory([{id:'unfilled',layer:2,linked:null}],[]));
});

for (const [name,alter] of [
  ['coordinates',a=>{a[0].fills[0].paths[0][0]++;}], ['fill identifier',a=>{a[0].fills[0].id='other';}],
  ['fill flag',a=>{a[0].fills[1].fill=true;}], ['stroke',a=>{a[0].fills[1].width=2;}],
  ['subpath multiplicity with equal count',a=>{const p=a[0].fills[0].paths;p[1]=structuredClone(p[2]);}],
  ['duplicate fill with equal count',a=>{a[0].fills[1]=structuredClone(a[0].fills[0]);}],
  ['lost path',a=>{a[0].fills[0].paths=null;}], ['global region omitted',a=>a.pop()],
  ['duplicate global region',a=>a.push(structuredClone(a[0]))],
  ['orphan global region',a=>a.push({...structuredClone(a[0]),id:'unlinked'})],
  ['plane without a parent',a=>a.push({...structuredClone(a[0]),parent:undefined})]
]) test('rejects '+name, () => {
  const {frames,all}=fixture(); alter(all);
  assert.throws(()=>auditFillInventory(frames,all),/Poured/);
});

test('locked or non-numeric-width new copper is outside the requested CS insertion', () => {
  const key='{"id":"line","type":"LINE"}', allowed={id:'line',a:{x:1,y:2},b:{x:1,y:3},widthMil:10};
  const good={netName:'CS',layerId:2,startX:1,startY:2,endX:1,endY:3,width:10,locked:false};
  for(const bad of [{...good,width:'10'}, {...good,locked:true}]) {
    const result=recordDiff(new Map(),new Map([[key,bad]]),allowed);
    assert.deepEqual(result.outsideTargetLine.added.LINE,['line']);
    assert.deepEqual(result.allowedRecords,[]);
  }
});
