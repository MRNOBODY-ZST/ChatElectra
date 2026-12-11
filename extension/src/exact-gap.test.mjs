import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { straightGapClearsLine, continuesGapAnchor } from '../scripts/exact-segments.mjs';

const gap = {start:{x:0,y:0}, end:{x:30,y:0}};
function track(x1,y1,x2,y2,widthMil=2) {
  return [{kind:'line', start:{x:x1,y:y1}, end:{x:x2,y:y2}, widthMil},
    {left:Math.min(x1,x2)-widthMil/2,right:Math.max(x1,x2)+widthMil/2,
     bottom:Math.min(y1,y2)-widthMil/2,top:Math.max(y1,y2)+widthMil/2}];
}

describe('fixed direct gap against a finite-width line', () => {
  it('replays the queried TinyFPGA LED continuation from its native endpoints and envelope', () => {
    const file = new URL('../../evaluation/rule-regression/tinyfpga-imported-layer/tinyfpga-bx-R1-deterministic-1.json',import.meta.url);
    const {plan,calls} = JSON.parse(readFileSync(file)).diagnostic;
    const line = calls.flatMap(c => c.response.items ?? []).find(o => o.id === 'ie1064');
    expect(straightGapClearsLine({start:plan.endpoints[0],end:plan.endpoints[1]},plan.widthMil,
      plan.clearanceMil,line.detail,line.bbox)).toBe(true);
    expect(straightGapClearsLine({start:plan.endpoints[0],end:plan.endpoints[1]},plan.widthMil,
      4.4,line.detail,line.bbox)).toBe(false);
  });
  it.each([
    ['crossed interiors', 10,-10,10,20, false],
    ['collinear overlap',10,0,20,0,false],
    ['touching end caps',33,4,45,20,false],
    ['separate end caps',33.001,4,45,20,true],
    ['tangent parallel lines',5,5,25,5,false],
    ['separated parallel lines',5,5.001,25,5.001,true],
    ['diagonal close to an endpoint',31,-4,35,0,false],
  ])('%s', (_case,x1,y1,x2,y2,expected) => {
    expect(straightGapClearsLine(gap,2,3,...track(x1,y1,x2,y2))).toBe(expected);
    expect(straightGapClearsLine({start:gap.end,end:gap.start},2,3,...track(x2,y2,x1,y1))).toBe(expected);
  });
  it('retains inconsistent envelopes and unavailable centerlines as obstacles', () => {
    const [line, bbox] = track(40,40,50,50);
    expect(straightGapClearsLine(gap,2,3,line,{...bbox,left:0})).toBe(false);
    expect(straightGapClearsLine(gap,2,3,{kind:'summary'},bbox)).toBe(false);
    expect(straightGapClearsLine(gap,2,3,...track(40,40,40,40))).toBe(false);
  });
});

describe('same-net continuation beyond a direct gap', () => {
  const rat = {startId:'left', endId:'right', start:{x:65,y:60}, end:{x:138.9815,y:60}};
  function wire(x1,y1,x2,y2) {
    const [detail, bbox] = track(x1,y1,x2,y2,5);
    return {type:'Line', layer:2, net:'KEY1', detail, bbox};
  }
  const anchors = new Map([['right', wire(139.7408,60.7593,138.9815,60)]]);
  const check = item => continuesGapAnchor(item, anchors, rat, 'KEY1', 2, 5);
  it('accepts the existing KEY1 conductor on the far end of the short right anchor', () => {
    expect(check(wire(165.3885,60.7593,139.7408,60.7593))).toBe(true);
  });
  it('keeps backtracking, detached, mismatched or foreign copper as obstacles', () => {
    const item = wire(139.7408,60.7593,165.3885,60.7593);
    for (const other of [wire(139.7408,60.7593,135,60), wire(139.74081,60.7593,165.3885,60.7593),
      {...item, net:'3V3'}, {...item, layer:1}, {...item, bbox:{...item.bbox,left:0}},
      {...item, detail:{...item.detail,widthMil:4}}]) {
      expect(check(other)).toBe(false);
    }
  });
});
