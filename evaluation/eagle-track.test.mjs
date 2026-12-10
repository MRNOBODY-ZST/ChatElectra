import test from 'node:test';
import assert from 'node:assert/strict';
import { projectBottomTrackRow } from './eagle-track.mjs';

function fixture() {
  return { net:'CS', layer:2, host:'4.1.128', regions:[],
    source:{outerLayersOnly:true,targetUsesDefaultClass:true,minWidthMm:0.2032,
      classes:{default:{classWidthMm:0,remainingTargetWidthsMm:[0.254]}}},
    layers:[1,2].map(id=>({id,type:'SIGNAL',layerStatus:1})),
    assignments:[{type:'net',name:'CS',Track:'default'}],
    tracks:{trackWidth:{unit:'mm',isSetDefault:true,form:{status:1,
      data:{'1':{minValue:0.2032,defaultValue:0.254,maxValue:2.54}}}}} };
}

test('preserves the source minimum, observed nominal and host global maximum',()=>{
  const input=fixture();
  const out=projectBottomTrackRow(input);
  assert.deepEqual(out.row,input.tracks.trackWidth.form.data['1']);
  assert.notEqual(out.row,input.tracks.trackWidth.form.data['1']);
  assert.equal(out.layer,2);
  assert.equal(out.sourceNominalMm,0.254);
  assert.equal(out.maximumBasis,'existing-native-global-row');
  assert.equal(input.tracks.trackWidth.form.data['2'],undefined);
});

for (const [name,change] of [
  ['explicit bottom override',i=>i.tracks.trackWidth.form.data['2']={minValue:0.5,defaultValue:0.7,maxValue:2.54}],
  ['unclassified regional rules',i=>i.regions.push({})],
  ['conflicting assignment',i=>i.assignments.push({type:'netClass',name:'power',sub:[{name:'CS'}]})],
  ['other rule variant',i=>i.tracks.trackWidth.form.status=2],
  ['other host',i=>i.host='4.1.129'],
  ['cross-layer stack',i=>i.layers.push({id:15,type:'PLANE',layerStatus:1})],
  ['multilayer source',i=>i.source.outerLayersOnly=false],
  ['source class override',i=>i.source.targetUsesDefaultClass=false],
  ['inconsistent width',i=>i.source.classes.default.remainingTargetWidthsMm.push(0.3)],
  ['inconsistent minimum',i=>i.source.minWidthMm=0.3],
  ['unrecognized row field',i=>i.tracks.trackWidth.form.data['1'].special=true],
]) {
  test('preserves '+name,()=>{
    const input=fixture();change(input);const before=structuredClone(input);
    assert.equal(projectBottomTrackRow(input),undefined);assert.deepEqual(input,before);
  });
}
