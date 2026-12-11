import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { guardBottomGap, projectedCopperBaseline } from '../scripts/bottom-gap-pour.mjs';

const capture = JSON.parse(readFileSync(new URL('../../evaluation/native-holdout/gap-pour-3/captures/2898928321aa49c4872df9766ebdf63b/native.json',import.meta.url)));
const { boardId, projectId, gap, ratlineId } = capture;
const tabId = capture.captureStart.tabId;
const proof = { projectId, tabId, gap, ratlineId, fillInventorySha256:capture.observedFillInventorySha256 };
const digest = value => createHash('sha256').update(value).digest('hex');

function replay(options = {}) {
  const frames = structuredClone(capture.frames);
  if (options.changeFill) frames[0].linked.fills[0].width += 0.01;
  function region(record) {
    return {
      getState_PrimitiveId:() => record.id, getState_PourPrimitiveId:() => record.parent,
      getState_Layer:() => record.layer, getState_PourFills:() => record.fills.map(f =>
        ({id:f.id, fill:f.fill, lineWidth:f.width, path:{getSourceStrictComplex:() => f.paths}}))
    };
  }
  let reads = 0;
  const eda = {
    dmt_SelectControl:{getCurrentDocumentInfo:() =>
      ({documentType:3, uuid:boardId, parentProjectUuid:projectId, tabId:(++reads === 2 && options.changedTab) || tabId})},
    pcb_PrimitivePour:{getAll:() => frames.map(f => ({getState_Layer:()=>f.layer, getState_Net:()=>f.net,
      getState_PrimitiveId:()=>f.id, getCopperRegion:()=>region(f.linked)}))},
    pcb_PrimitivePoured:{getAll:() => frames.map(f=>region(f.linked))}
  };
  // LCEDA may enumerate the two ends of the same gap in the opposite order.
  const rat = { primitiveId:ratlineId, startId:gap.endId, endId:gap.startId,
    start:{x:gap.end[0],y:gap.end[1]}, end:{x:gap.start[0],y:gap.start[1]} };
  if (options.changeTip) rat.end.y += 0.0001;
  const external = { chatElectra:{inspectNet:() => ({boardId, net:gap.net, ratlineCalculation:'active',
    ratlines:{items:[rat],hasMore:false}})} };
  const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
  const run = new AsyncFunction('eda','external','__CLI__','sha256',guardBottomGap);
  return run(eda,external,{args:{boardId,pourGuard:proof}},digest);
}

describe('same-invocation source check for plotted copper', () => {
  it('accepts the original inventory and either enumeration of the same terminals', async () => {
    await expect(replay()).resolves.toBeUndefined();
  });
  it.each([{changeFill:true},{changeTip:true},{changedTab:'another tab'}])('rejects drift %j', async options => {
    await expect(replay(options)).rejects.toThrow('STALE_BASELINE');
  });
  it('binds plot and pad geometry independently of capture location or text line numbers', () => {
    const make = (captureId, flashLine, lowerNm, hash) => projectedCopperBaseline({captureId,
      registeredPads:[{id:'C3.2',flashLine,clearanceLowerNm:lowerNm}], plotContentsSha256:{bottom:hash}});
    expect(make('one',20,150000,'a')).toEqual(make('two',21,150000,'a'));
    expect(make('one',20,150000,'a')).not.toEqual(make('two',21,149999,'a'));
    expect(make('one',20,150000,'a')).not.toEqual(make('two',21,150000,'b'));
  });
});
