// Reproduce a user-facing workbench route on a generated two-pad board.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdtemp, open, readFile, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createLockedGuardProject, designHash, focus, snapshot, verifyChain, withFixtureSession}
  from '../extension/scripts/routing-benchmark.mjs';
import {captureSnapshot, reviewSnapshots} from '../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';
import {readProjectLinks} from '../extension/scripts/project-schematic-links.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const fixture = JSON.parse(await readFile(new URL('../tests/cases/locked-guard/board.json', import.meta.url)));

function workbench(db, name, args) {
  const request = {jsonrpc:'2.0', id:1, method:'tools/call', params:{name, arguments:args}};
  const child = spawnSync('python', ['-X','utf8','companion/workbench_mcp.py'], {
    cwd:root, input:JSON.stringify(request)+'\n', encoding:'utf8', timeout:260000, windowsHide:true,
    env:{...process.env, CHATELECTRA_RECEIPT_DB:db},
  });
  if (child.error || child.status !== 0) throw Error(child.error?.message || child.stderr);
  const message = JSON.parse(child.stdout);
  if (message.error || message.result?.isError) throw Error(JSON.stringify(message));
  return JSON.parse(message.result.content[0].text);
}

if (process.argv.length !== 3) throw Error('node evaluation/probe-paired-workbench.mjs <new-report.json>');
const output = await open(process.argv[2], 'wx');
const dir = await mkdtemp(path.join(tmpdir(),'ce-paired-workbench-'));
const db = path.join(dir, 'receipts.sqlite3'), report = {fixture:fixture.name,status:'incomplete'};
try {
  const project = await createLockedGuardProject(dir);
  await withFixtureSession(project,'lceda-pro','chatelectra-workbench-paired-copy', async ({session,native,invoke,bridge,ids}) => {
    report.bridge = bridge;
    const call = (name, args) => invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const drc = board => captureSnapshot(call,session,board,(id,p) => readProjectLinks(invoke,id,p));
    const args = {session,boardId:project.pcbId,nets:[fixture.net],layer:fixture.layer,bounds:fixture.cases.detour,
      copyScope:'board-with-schematic'};
    const source = await snapshot(native,project.pcbId);
    report.before = await drc(project.pcbId);
    report.preview = workbench(db,'preview_routes',args);
    assert.equal(report.preview.status,'planned',JSON.stringify(report.preview));
    assert.equal(report.preview.copyScope,args.copyScope);
    const write = {...args,baselineId:report.preview.baselineId,requestId:randomUUID()};
    report.write = workbench(db,'apply_route_copy',write);
    assert.equal(report.write.state,'completed',JSON.stringify(report.write));
    const {copyId,sourcePair,copyPair} = report.write;
    assert.ok(report.write.saved && report.write.geometryVerified && report.write.protectedRecordsVerified);
    assert.equal(sourcePair.pcbId,project.pcbId);
    assert.equal(copyPair.pcbId,copyId);
    assert.notEqual(sourcePair.schematicId,copyPair.schematicId);
    await focus(native,copyId,true);
    const saved = await snapshot(native,copyId);
    report.after = await drc(copyId);
    report.drc = reviewSnapshots(report.before, report.after);
    assert.equal(report.drc.status,'no-new-drc',JSON.stringify(report.drc));
    assert.equal(report.drc.schematicContext.comparison,'different-schematics');
    assert.equal(report.drc.schematicContext.source.schematic,sourcePair.schematicId);
    assert.equal(report.drc.schematicContext.copy.schematic,copyPair.schematicId);
    const copper = saved.lines.filter(l=>l.net===fixture.net);
    const lengthMil = verifyChain(copper, report.preview.widthMil, report.preview.lengthMil, args.bounds);
    assert.deepEqual(saved.pads,source.pads);
    assert.deepEqual(saved.lines.filter(l=>l.net!==fixture.net),source.lines);
    assert.equal(designHash(saved.raw,[fixture.net],fixture.layer), designHash(source.raw,[fixture.net],fixture.layer));
    assert.equal(saved.ratlines,0);
    assert.equal(source.ratlines,1);
    await focus(native,project.pcbId);
    await focus(native,project.pcbId,true);
    assert.equal(designHash((await snapshot(native,project.pcbId)).raw),designHash(source.raw));
    assert.deepEqual(workbench(db,'apply_route_copy',write),report.write);
    report.pcbIdsAfterRetry = await ids();
    assert.deepEqual(report.pcbIdsAfterRetry,[copyId,project.pcbId].sort());
    report.reopened = {segments:copper, lengthMil,sourceRatlines:source.ratlines,copyRatlines:saved.ratlines,sourceUnchanged:true};
  });
  report.offlineReceipt = workbench(db,'route_copy_receipt',{boardId:project.pcbId,requestId:report.write.requestId});
  assert.deepEqual(report.offlineReceipt,report.write);
  report.status = 'passed';
} catch (error) {
  report.reason = error.message;
  process.exitCode = 1;
} finally {
  await output.writeFile(JSON.stringify(report,null,2)+'\n');
  await output.close();
  await rm(dir,{recursive:true,force:true,maxRetries:3});
}
console.log(JSON.stringify({status:report.status, reason:report.reason, bridge:report.bridge}));
