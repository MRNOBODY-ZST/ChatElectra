import test from 'node:test';
import assert from 'node:assert/strict';
import { readActiveCopper } from './capture-pour-clearance.mjs';
import { copperInventorySha256 } from './copper-inventory.mjs';

const request = {session: 'current', boardId: 'pcb', traceId: 'track', traceNet: 'SIG', pourNet: 'REF'};
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

function methods(fields) {
  return Object.fromEntries(Object.entries(fields).map(([key, value]) => ['getState_'+key, () => value]));
}

function fakeHost(options = {}) {
  const events = [];
  const board = {uuid: 'pcb', documentType: 3, tabId: 'tab'};
  const trace = methods({PrimitiveId: 'track', Net: 'SIG', Layer: options.traceLayer ?? 2, StartX: 1, StartY: 2,
    EndX: 3, EndY: 4, LineWidth: 10});
  const ref = id => ({id, net: 'REF', paths: [[0, 0, 'L', 10, 0, 10, 10, 0, 0]]});
  const frames = [ref('P1'), ref('P2'), {id: 'P3', net: '', paths: null}];
  if (options.mixed) frames[1].net = 'different';
  if (options.missing) frames[1].paths = null;
  const region = f => methods({PrimitiveId: 'region', PourPrimitiveId: f.id, Layer: 2, PourFills: [
    {id: 'local', lineWidth: 0, fill: true, path: {getSourceStrictComplex: () => structuredClone(f.paths)}},
  ]});
  const eda = {
    dmt_SelectControl: {getCurrentDocumentInfo: async () => ({...board})},
    sys_FileManager: {getDocumentSource: async () => {
      events.push('source');
      return JSON.stringify({type:'DOCHEAD'})+'||'+JSON.stringify({uuid:options.sourcePcb ?? 'pcb',docType:'PCB'})+'|\n'+
        '{"type":"LINE","id":"track"}||'+JSON.stringify({width: options.edited && events.includes('bottom-full') ? 9 : 10})+'|';
    }},
    pcb_PrimitiveLine: {get: async id => id === 'track' ? trace : null},
    pcb_PrimitivePour: {getAll: async () => {
      events.push('linked');
      return frames.map(f => ({...methods({PrimitiveId:f.id, Net:f.net, Layer:2}), getCopperRegion:async () => f.paths ? region(f) : null}));
    }},
    pcb_PrimitivePoured: {getAll: async () => {
      events.push('global');
      return frames.filter(f => f.paths && !(options.orphan && f.id === 'P2')).map(region);
    }},
    pcb_ManufactureData: {getGerberFile: async (name, silk, unit, format, other, layers, ...filters) => {
      events.push(name);
      assert.equal(unit, 'mm');
      assert.deepEqual(format, {integerNumber:4,decimalNumber:5});
      assert.deepEqual(layers, [{layerId:2,isMirror:false}]);
      assert.deepEqual(filters, name === 'bottom-full' ? [] : [['CopperFilled']]);
      if (name === 'bottom-copperfilled') {
        if (options.switchBoard) board.uuid = 'elsewhere';
        if (options.rebuild) frames[0].paths[0][0] += 1;
      }
      return new Blob(['fixture']);
    }},
  };
  const external = {chatElectra: {
    bridgeInfo: () => ({protocolVersion:1, unit:'mil', version:'fixture', hostVersion:'fixture'}),
    inspectBoard: () => ({boardId:'pcb', projectId:'project'}),
  }};
  return {events, invoke: (code, args) => new AsyncFunction('eda','external','__CLI__',code)(eda, external, {args})};
}

test('registered read-only calls capture two same-net pours, both exports and their complete time window', async () => {
  const {events, invoke} = fakeHost();
  const answer = await readActiveCopper(invoke, request);
  assert.deepEqual(events, ['source','linked','global','bottom-full','bottom-copperfilled','linked','global','source']);
  assert.deepEqual(answer.captureStart, answer.captureEnd);
  assert.deepEqual(answer.captureEnd.boardId, request.boardId);
  assert.equal(answer.captureStart.designSha256, answer.normalizedRecordSha256);
  assert.match(answer.normalizedRecordSha256, /^[a-f\d]{64}$/);
  assert.equal(answer.observedFillInventorySha256, copperInventorySha256(answer.frames, answer.trace));
  assert.equal(answer.captureEnd.fillInventorySha256, answer.observedFillInventorySha256);
  assert.deepEqual(answer.globalBottomPoured.map(row => [row.parent,row.net]), [['P1','REF'],['P2','REF']]);
  assert.equal(answer.trace.id, 'track');
});

test('union capture binds both explicitly named foreign nets to global bottom fills', async () => {
  const answer=await readActiveCopper(fakeHost({mixed:true}).invoke,{...request,additionalPourNets:['different']});
  assert.deepEqual(answer.globalBottomPoured.map(row=>row.net),['REF','different']);
  assert.deepEqual(answer.additionalPourNets,['different']);
});

for (const [label,options,query,reason] of [
  ['wrong board', {}, {boardId:'other'}, /active board/],
  ['source header belongs elsewhere', {sourcePcb:'other'}, {}, /PCB mismatch/],
  ['wrong line', {}, {traceId:'missing'}, /selected line/],
  ['wrong trace net', {}, {traceNet:'different'}, /selected line/],
  ['wrong physical layer', {traceLayer:1}, {}, /selected line/],
  ['same-net copper', {}, {traceNet:'REF'}, /distinct nets/],
  ['incomplete requested net', {missing:true}, {}, /incomplete or mixed/],
  ['mixed bottom copper', {mixed:true}, {}, /incomplete or mixed/],
  ['unobserved additional pour', {}, {additionalPourNets:['extra']}, /incomplete or mixed/],
  ['trace included in pour union', {}, {additionalPourNets:['SIG']}, /distinct nets/],
  ['orphaned linked region', {orphan:true}, {}, /Unmatched linked/],
  ['design changes during plots', {edited:true}, {}, /design changed/],
  ['derived fills change without design change', {rebuild:true}, {}, /fill inventory changed/],
  ['active document changes in export', {switchBoard:true}, {}, /wrong export PCB/],
]) {
  test(label, async () => {
    await assert.rejects(readActiveCopper(fakeHost(options).invoke, {...request, ...query}), reason);
  });
}
