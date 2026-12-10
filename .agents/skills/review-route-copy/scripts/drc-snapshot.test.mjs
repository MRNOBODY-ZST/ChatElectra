import assert from 'node:assert/strict';
import test from 'node:test';
import { captureSnapshot, compareSnapshots } from './drc-snapshot.mjs';

const row = { ruleName: 'Clearance', errorType: 'Track spacing', obj1: 'a', obj1Type: 'Track', obj2: 'b', obj2Type: 'Via',
  position: {x: 5, y: 10}, layerIds: [2, 1], clearance: 4, minDistance: 6, globalIndex: '1' };
const snap = (id, rows, overrides = {}) => ({format: 'chatelectra-drc-v1', session: 's', boardId: id, projectId: 'project',
  hostVersion: '4.1.128', bridgeVersion: '0.2.0', unit: 'mil', checkedAt: 10, state: rows.length ? 'failed' : 'passed',
  availableCount: rows.length, totalCount: rows.length, failedItems: 0, violations: rows, ...overrides});

test('pairs reversed objects and reordered layers while retaining measurement changes and duplicates', () => {
  const reversed = {...row, obj1:'b', obj1Type:'Via', obj2:'a', obj2Type:'Track', layerIds:[1,2], globalIndex:'9'};
  const changed = {...row, clearance:3};
  const result = compareSnapshots(snap('source',[row, row]), snap('copy',[reversed, changed]));
  assert.equal(result.before, result.remaining);
  assert.equal(result.status,'new-drc');
  assert.deepEqual(result.added.map(r => [r.clearance,r.count]), [[3,1]]);
  assert.deepEqual(result.removed.map(r => [r.clearance,r.count]), [[4,1]]);
  assert.equal(compareSnapshots(snap('source',[row]),snap('copy',[reversed])).status,'no-new-drc');
});

test('withholds a conclusion for unrelated boards, partial groups or missing detail', () => {
  const before = snap('src',[]);
  for (const copy of [before, snap('dst',[],{projectId:'other'}), snap('dst',[],{failedItems:1}), snap('dst',[],{totalCount:1}),
    snap('dst',[],{state:'incomplete'}), snap('dst',[],{hostVersion:'other'})]) {
    const result = compareSnapshots(before, copy);
    assert.equal(result.status,'inconclusive');
    assert.ok(result.reasons.length);
  }
});

test('binds all DRC pages to the same board, timestamp and offset', async () => {
  const page = {boardId:'b', unit:'mil', totalCount:2, availableCount:2, failedItems:0, state:'failed', checkedAt:99};
  const calls = [];
  let next = {...page, offset:1, truncated:false, violations:[row]};
  const call = async (name, args) => {
    calls.push([name,args]);
    if (name === 'bridgeInfo') return {namespace:'chatElectra',protocolVersion:1,version:'0.2.0',tools:['runDrc']};
    if (name === 'inspectBoard') return {boardId:'b',projectId:'p',hostVersion:'4.1.128'};
    return args.offset ? next : {...page,offset:0,truncated:true,violations:[row]};
  };
  const report = await captureSnapshot(call,'s','b');
  assert.equal(report.violations.length,2);
  assert.deepEqual(calls.at(-1), ['runDrc',{boardId:'b',limit:100,expectedCheckedAt:99,offset:1}]);
  next = {...next,checkedAt:100};
  await assert.rejects(captureSnapshot(call,'s','b'), /翻页期间/);
});

test('a malformed violation cannot be mistaken for a matching fingerprint', () => {
  assert.throws(() => compareSnapshots(snap('source',[{...row,position:{}}]),snap('copy',[row])), /违规记录/);
});

test('preserves document-level netlist DRC whose associated objects have no primitive IDs', () => {
  const mismatch = {ruleName:'Import Changes',errorType:'Netlist Error',layerIds:[],position:{x:0,y:0},
    obj1:'',obj1Type:'Schematic Netlist',obj2Type:'PCB Netlist'};
  const result = compareSnapshots(snap('source',[]),snap('copy',[mismatch]));
  assert.equal(result.status,'new-drc');
  assert.deepEqual(result.added[0].objects,[['PCB Netlist',''],['Schematic Netlist','']]);
});
