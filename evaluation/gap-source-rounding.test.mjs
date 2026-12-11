import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { sourceAnchorAgreement } from './capture-gap-pour.mjs';

const capture=JSON.parse(readFileSync(new URL('./rule-regression/esp32-poe-r1-calibrated/manufacturing/anchor-observation.json',import.meta.url)));
test('the two observed ESP32 trace records exactly reproduce source-grid rounding on the calibrated host',()=>{
  for (const anchor of capture.anchors) {
    const row=capture.sourceAnchors.find(r=>r.head.id===anchor.id).data;
    const result=sourceAnchorAgreement(row,anchor,capture.bridge.host);
    assert.equal(result.id,anchor.id);
    assert.equal(result.sourceGridMil,0.0001);
    assert.deepEqual(result.observed,[...anchor.a,...anchor.b,anchor.widthMil]);
    assert.equal(sourceAnchorAgreement(row,anchor,'4.1.129'),null);
    assert.equal(sourceAnchorAgreement({...row,startX:row.startX+0.0001},anchor,capture.bridge.host),null);
    assert.equal(sourceAnchorAgreement({...row,endY:row.endY+0.000001},anchor,capture.bridge.host),null);
    assert.equal(sourceAnchorAgreement({...row,width:row.width+0.0001},anchor,capture.bridge.host),null);
    assert.equal(sourceAnchorAgreement({...row,netName:'OTHER'},anchor,capture.bridge.host),null);
    assert.equal(sourceAnchorAgreement({...row,layerId:1},anchor,capture.bridge.host),null);
    const exact={...row,startX:anchor.a[0],startY:anchor.a[1],endX:anchor.b[0],endY:anchor.b[1],width:anchor.widthMil};
    assert.deepEqual(sourceAnchorAgreement(exact,anchor,'unknown'),{exact:true});
  }
});
