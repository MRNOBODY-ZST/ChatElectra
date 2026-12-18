import assert from 'node:assert/strict';
import test from 'node:test';
import { captureSnapshot, compareSnapshots, reviewSnapshots } from './drc-snapshot.mjs';
import { mkdtemp, readFile, rm, rmdir, writeFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';
import { readProjectLinks } from '../../../../extension/scripts/project-schematic-links.mjs';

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

test('relation capture brackets the complete DRC read and preserves a failed final tree read', async () => {
  const order = [];
  const call = async (name) => {
    order.push(name);
    if (name === 'bridgeInfo') return {namespace:'chatElectra',protocolVersion:1,version:'0.5.1',tools:['runDrc']};
    if (name === 'inspectBoard') return {boardId:'s',projectId:'project',hostVersion:'4.1.128'};
    return {boardId:'s',unit:'mil',checkedAt:3,totalCount:0,availableCount:0,failedItems:0,
      state:'passed',violations:[],offset:0,truncated:false};
  };
  const snapshot = await captureSnapshot(call,'session','s',async (id,project) => {
    order.push('links');
    if (order.includes('runDrc')) throw Error('document-switched');
    return {pcb:id,project};
  });
  assert.deepEqual(order,['bridgeInfo','inspectBoard','links','runDrc','links']);
  assert.equal(snapshot.projectLinkWindow.after.error,'document-switched');
  const old = snap('old',[]);
  assert.equal(reviewSnapshots(old,snapshot).schematicContext.copy.status, 'unknown');
});

test('actual Key-Gle geometry and contacts stay distinct from the missing schematic check', async () => {
  const raw = await readFile(new URL('../../../../evaluation/native-holdout/direct-gap-2.json',import.meta.url));
  const {verification} = JSON.parse(raw);
  // Replay real native rows and relationship inventories into a synthetic DRC window.
  // The archived research read sampled each board's tree once, not twice around DRC.
  function converted(host) {
    const rows = host.drc.map(({rule,kind,layers,objects,position,clearance,minDistance}) => ({
      ruleName:rule,errorType:kind,layerIds:layers,obj1Type:objects[0][0],obj1:objects[0][1],
      obj2Type:objects[1]?.[0],obj2:objects[1]?.[1],position,clearance,minDistance,
    }));
    return snap(host.boardId,rows,{projectId:host.projectLinks.project,
      projectLinkWindow:{before:host.projectLinks,after:host.projectLinks}});
  }
  const before = converted(verification.sourceHost), after = converted(verification.copyHost);
  const result = reviewSnapshots(before,after);
  assert.equal(result.status,'no-new-drc');
  assert.deepEqual([result.before,result.remaining,result.importChanges.before,result.importChanges.after],[14,11,1,0]);
  assert.deepEqual(result.removed.filter(v=>v.kind==='No Connection').map(v=>v.objects[0][1]).sort(),['e271','e276']);
  assert.equal(result.schematicContext.source.status,'paired');
  assert.equal(result.schematicContext.copy.status,'detached');
  assert.equal(result.schematicContext.comparison,'copy-detached');
  assert.equal(result.schematicContext.netlistConsistency,'unverified');
  assert.equal(result.importChanges.removed.length,1);
  assert.equal(result.importChanges.countAsRoutingRepair,false);
  const added = snap(after.boardId,[...after.violations,row],{
    projectId:after.projectId,projectLinkWindow:after.projectLinkWindow});
  assert.equal(reviewSnapshots(before,added).status,'new-drc');
  const wrongProject = {...after,projectId:'incorrect-ownership'};
  assert.equal(reviewSnapshots(before,wrongProject).schematicContext.copy.status,'unknown');
  assert.equal(reviewSnapshots(snap('a',[]),snap('b',[])).schematicContext.comparison,'unknown');

  const work = await mkdtemp(join(tmpdir(),'ChatElectra DRC 复核 '));
  try {
    await writeFile(join(work,'source.json'),JSON.stringify(before));
    await writeFile(join(work,'copy.json'),JSON.stringify(after));
    const script = fileURLToPath(new URL('./drc-snapshot.mjs',import.meta.url));
    const cli = spawnSync(process.execPath,[script,'compare','--before','source.json','--after','copy.json'],
      {cwd:work,encoding:'utf8',windowsHide:true});
    assert.equal(cli.status,0,cli.stderr);
    assert.deepEqual(JSON.parse(cli.stdout),result);
    const unavailable = spawnSync(process.execPath,[script,'compare','--before','source.json','--after','copy.json'],
      {cwd:work,encoding:'utf8',windowsHide:true,env:{...process.env,CHATELECTRA_PYTHON:join(work,'missing-python')}});
    const missing = JSON.parse(unavailable.stdout);
    assert.equal(missing.schematicContext.reason,'schematic-context-verifier-unavailable');
    assert.equal(missing.schematicContext.comparison,'unknown');
    assert.equal(missing.schematicContext.netlistConsistency,'unverified');
  } finally {
    await Promise.all(['source.json','copy.json'].map(file=>rm(join(work,file),{force:true})));
    await rmdir(work);
  }
});

test('official tree capture binds project, waits for readiness, rejects missing lists and changed tabs', async () => {
  const doc = {uuid:'pcb',documentType:3,tabId:'tab',parentProjectUuid:'project'};
  let ready = false, returned = [], sw = false, reads=0;
  const eda = {
    dmt_SelectControl:{getCurrentDocumentInfo:async()=>sw&&++reads===2?{...doc,tabId:'other'}:doc},
    dmt_Pcb:{getPcbInfo:async()=>({uuid:'pcb',parentProjectUuid:'project'})},
    dmt_Project:{waitForReady:async()=>{ready=true;return true;}},
    dmt_Board:{getAllBoardsInfo:async()=>{assert.ok(ready);return [];}},
    dmt_Schematic:{getAllSchematicsInfo:async()=>returned},
  };
  const invoke=(code,args)=>runInNewContext('(async()=>{'+code+'})()', {eda,__CLI__:{args}});
  const result = await readProjectLinks(invoke,'pcb','project');
  assert.equal(result.parentBoardName,null);
  await assert.rejects(readProjectLinks(invoke,'pcb','other'),/binding/);
  returned = undefined;
  await assert.rejects(readProjectLinks(invoke,'pcb','project'),/inventory/);
  returned = [{uuid:'unloaded'}];
  await assert.rejects(readProjectLinks(invoke,'pcb','project'),/inventory/);
  returned=[];sw=true;
  await assert.rejects(readProjectLinks(invoke,'pcb','project'),/changed/);
});
