import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { applyMultipleNets, planMultipleNets } from './multi-net.mjs';
import { captureEvidence, designHash, edgeClearance, focus, nativeFixture, newlyIntroduced,
  snapshot, verifyChain, violations, withFixtureSession } from './routing-benchmark.mjs';

const source = (await readFile(new URL('../../tests/cases/shared-corridor/board.json', import.meta.url), 'utf8')).replace(/\r\n/g,'\n');
const fixture = JSON.parse(source);
const nets = fixture.nets.map(n => n.net);
const pads = fixture.nets.flatMap(({ net, start, end }, i) =>
  [start, end].map((p, j) => ({ ...p, net, number: 'P' + (i*2 + j + 1), diameter: fixture.padDiameterMil })));
const { layer, bounds, gridMil, maxStatesPerOrder, guard } = fixture;

async function createBoard(folder) {
  return createFixtureProject(folder, nativeFixture(pads, [{ ...guard, width: guard.widthMil, locked: true }], layer));
}

// A native solver may land anywhere on these circular surface pads. Check
// connectivity by copper contact rather than requiring our centerline template.
function connectedRoundPads(lines, endpoints) {
  if (!lines.length || endpoints.length !== 2 || lines.some(l => l.layer !== layer)) return false;
  const objects = [...lines, ...endpoints.map(p => ({a:[p.x,p.y],b:[p.x,p.y],width:p.diameter}))];
  const visited = new Set([0]), pending = [0];
  while (pending.length) {
    const object = objects[pending.pop()];
    for (let i = 0; i < objects.length; i++) {
      if (visited.has(i) || edgeClearance(object,objects[i]) > 0.0001) continue;
      visited.add(i);
      pending.push(i);
    }
  }
  return visited.size === objects.length;
}

async function compareNative(invoke, native, boardId, base, beforeDrc) {
  const call = (name,args) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);',args);
  const started = performance.now();
  let job = await call('routeCopy',{boardId, nets, layers:[layer], requestId:'native-' + boardId});
  if (!job.jobId) throw Error('原生引擎未受理任务：' + JSON.stringify(job));
  const deadline = Date.now() + 60000;
  while (['submitted','queued','running'].includes(job.state) && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve,250));
    job = await call('routeStatus',{jobId:job.jobId});
  }
  if (job.state !== 'completed') throw Error('原生作业未完成：' + JSON.stringify(job));
  const saved = await call('saveRouteCopy',{jobId:job.jobId});
  assert.equal(saved.saved,true);
  await focus(native,job.copyId,true);
  const report = [];
  for (const net of nets) {
    const current = await snapshot(native,job.copyId,net);
    const lines = current.lines.filter(l => l.net === net);
    const lengthMil = lines.reduce((sum,l) => sum + Math.hypot(l.a[0]-l.b[0],l.a[1]-l.b[1]),0);
    const copperWithinWindow = lines.every(l => [l.a,l.b].every(([x,y]) =>
      x-l.width/2 >= bounds.left && x+l.width/2 <= bounds.right && y-l.width/2 >= bounds.bottom && y+l.width/2 <= bounds.top));
    const query = await call('inspectNet',{boardId:job.copyId,net,limit:100});
    const lineOnly = query.traces.arcs === 0 && query.traces.polylines === 0 && query.traces.vias === 0;
    const verifiedChain = lineOnly && connectedRoundPads(lines, pads.filter(p => p.net === net));
    const minForeignGapMil = lines.length ? Math.min(...lines.flatMap(l =>
      current.lines.filter(f => f.net !== net).map(f => edgeClearance(l,f)))) : null;
    report.push({net, ratlines:current.ratlines, lineSegments:lines.length, nativeTraceCounts:query.traces, lineLengthMil:lengthMil,
      copperWithinWindow, verifiedChain, minForeignGapMil, actualWidthsMil:[...new Set(lines.map(l=>l.width))],
      protectedHashMatches:designHash(current.raw,nets,layer) === designHash(base.raw,nets,layer)});
  }
  const afterDrc = await violations(invoke,job.copyId);
  return { copyId:job.copyId, request:{nets,layers:[layer]}, hostAcceptsWindow:false, milliseconds:Math.round(performance.now()-started),
    nets:report, afterDrc:afterDrc.map(JSON.parse), introducedViolations:newlyIntroduced(beforeDrc,afterDrc).map(JSON.parse) };
}

async function evaluate(project, images, nativeBaseline) {
  return withFixtureSession(project, 'lceda-pro', 'chatelectra-multi-net-benchmark', async ({ session, invoke, native, bridge, ids }) => {
    const boardId = project.pcbId;
    const args = { session, invoke, boardId, nets, layer, bounds, gridMil, maxStates: maxStatesPerOrder };
    const before = await snapshot(native, boardId, nets[0]);
    assert.deepEqual(before.pads.map(p => [p.net,p.number,...p.center]), pads.map(p => [p.net,p.number,p.x,p.y]));
    assert.equal(before.lines.length, 1);
    assert.equal(before.lines[0].locked, true);
    assert.equal(before.ratlines, 1);
    assert.equal((await snapshot(native, boardId, nets[1])).ratlines, 1);
    const beforeDrc = await violations(invoke, boardId);
    const sourceHash = designHash(before.raw);
    const preview = await planMultipleNets(args);
    assert.equal(preview.status, 'planned', JSON.stringify(preview));
    assert.deepEqual(preview.orders.map(o => o.completedNets), [2, 1]);
    assert.deepEqual(preview.winner.order, ['KEY_B','LED_A']);
    assert.deepEqual(await ids(), [boardId]);
    const request = { ...args, baselineId: preview.baselineId, requestId: 'shared-corridor-' + boardId };
    const receipt = await applyMultipleNets(request);
    assert.equal(receipt.state, 'completed', JSON.stringify(receipt));
    assert.ok(receipt.copyId && receipt.copyId !== boardId && receipt.saved && receipt.geometryVerified && receipt.protectedRecordsVerified);
    const copyId = receipt.copyId;
    assert.deepEqual(await ids(), [boardId,copyId].sort());
    await focus(native,copyId,true);
    const saved = await snapshot(native, copyId, nets[0]);
    assert.deepEqual(saved.pads,before.pads);
    assert.deepEqual(saved.lines.filter(l => !nets.includes(l.net)), before.lines);
    const protectedHash = designHash(before.raw, nets, layer);
    assert.equal(designHash(saved.raw,nets,layer), protectedHash);
    const checks = [];
    for (const route of preview.winner.routes) {
      const copper = saved.lines.filter(l => l.net === route.net);
      const ratlines = (await snapshot(native, copyId, route.net)).ratlines;
      assert.equal(ratlines,0);
      const endpoints = pads.filter(p => p.net === route.net);
      const lengthMil = verifyChain(copper, route.widthMil, route.lengthMil, bounds, endpoints, layer);
      const minForeignGapMil = Math.min(...copper.flatMap(l =>
        saved.lines.filter(foreign => foreign.net !== route.net).map(foreign => edgeClearance(l,foreign))));
      assert.ok(minForeignGapMil >= route.clearanceMil - 0.001);
      checks.push({ net: route.net, widthMil: route.widthMil, layer, endpointIds: route.endpointIds, points: route.points,
        ratlinesBefore: 1, ratlinesAfter: ratlines, segments: copper.length, lengthMil, minForeignGapMil, clearanceMil: route.clearanceMil });
    }
    const afterDrc = await violations(invoke, copyId);
    assert.deepEqual(newlyIntroduced(beforeDrc,afterDrc), []);
    const pictures = images ? { after:await captureEvidence(invoke,copyId,path.join(images,'after.png'),bounds) } : undefined;
    await focus(native,boardId);
    if (images) pictures.before = await captureEvidence(invoke,boardId,path.join(images,'before.png'),bounds);
    const again = await applyMultipleNets(request);
    assert.equal(again.copyId,copyId);
    assert.deepEqual(await ids(),[boardId,copyId].sort());
    assert.equal(designHash((await snapshot(native,boardId,nets[0])).raw), sourceHash);
    const nativeComparison = nativeBaseline ? await compareNative(invoke,native,boardId,before,beforeDrc) : undefined;
    return { ok:true, fixture:fixture.name, fixtureSha256:createHash('sha256').update(source).digest('hex'),
      bridge, boardId, copyId, bounds, layer, gridMil, maxStatesPerOrder, sourceHash, protectedHash, baselineId: preview.baselineId,
      orders: preview.orders.map(({order,completedNets,totalLengthMil,totalBends,expandedStates,failures}) =>
        ({order,completedNets,totalLengthMil,totalBends,expandedStates,failures})),
      persisted:checks, beforeDrc:beforeDrc.map(JSON.parse), afterDrc:afterDrc.map(JSON.parse), introducedViolations:[],
      sourceUnchanged:true, protectedRecordsVerified:true, copiesCreated:1, additionalCopiesOnRetry:0, images:pictures, nativeComparison };
  });
}

async function main() {
  const { values } = parseArgs({ options: { export:{type:'string'}, report:{type:'string'}, images:{type:'string'}, native:{type:'boolean'}, help:{type:'boolean', short:'h'} } });
  if (values.help) return console.log('node extension/scripts/multi-net-benchmark.mjs [--native] [--report <new.json>] [--images <new-directory>] | --export <new-directory>');
  if (values.export) {
    if (values.report || values.images || values.native) throw Error('--export 与评测选项应分开运行');
    const folder = path.resolve(values.export);
    await mkdir(folder);
    console.log(JSON.stringify(await createBoard(folder),null,2));
    return;
  }
  if (values.images) await mkdir(values.images);
  const temp = await mkdtemp(path.join(tmpdir(),'CE-shared-corridor-'));
  try {
    const report = await evaluate(await createBoard(temp),values.images,values.native);
    const json = JSON.stringify(report,null,2);
    if (values.report) await writeFile(values.report,json + '\n',{ flag:'wx' });
    console.log(json);
  } finally { await rm(temp,{recursive:true,force:true,maxRetries:3}); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.error(error); process.exitCode=1; });
}
