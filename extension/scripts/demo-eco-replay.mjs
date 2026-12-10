// Time a real four-net ECO on a disposable copy of the competition fixture.
import assert from 'node:assert/strict';
import { cp, mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { captureSnapshot } from '../../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';
import { readInterface } from './eco-4l-board.mjs';
import { verifyReplacement } from './eco-4l-verify.mjs';
import { captureEvidence, focus, withFixtureSession } from './routing-benchmark.mjs';

const {values} = parseArgs({options: {out: {type: 'string'}, 'eco-project': {type: 'string'}}});
if (!values.out || !values['eco-project']) {
  throw Error('Supply --eco-project <generated B export with eco-report.json> --out <new-directory>');
}
const fixture = path.resolve(values['eco-project']);
const report = JSON.parse(await readFile(path.join(fixture, 'eco-report.json'), 'utf8'));
const contract = JSON.parse(await readFile(new URL('../../tests/cases/eco-4l/contract.json', import.meta.url), 'utf8'));
assert.equal(report.fixture, contract.name);
const variant = report.variants.find(v => v.input.name === 'north-east');
assert.ok(variant?.copyBoardId, 'Generate the complete fixture with eco-4l.mjs --replace --export first');
const out = path.resolve(values.out);
await mkdir(out);
const temp = await mkdtemp(path.join(tmpdir(), 'chatelectra-eco-replay-'));
try {
  const working = path.join(temp, 'project');
  await cp(fixture, working, {recursive: true});
  const entry = (await readdir(working)).find(f => f.endsWith('.eprj3'));
  const project = {projectPath: path.join(working, entry), pcbId: report.sourceBoardId};
  const proof = await withFixtureSession(project, 'lceda-pro', 'chatelectra-eco-replay', async ({native, invoke, session, bridge}) => {
    const region = {left: 70, bottom: 175, right: 900, top: 855};
    const call = (name, args) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);', args);
    const onBoard = (func, boardId) => native('return await (' + func.toString() + ')(__CLI__.args.boardId,__CLI__.args.contract);', {boardId, contract});
    const source = await onBoard(readInterface, project.pcbId);
    const baseline = await captureSnapshot(call, session, project.pcbId);
    const id = variant.copyBoardId;
    await focus(native, id);
    const placed = await onBoard(readInterface, id);
    const before = await captureEvidence(invoke, id, path.join(out, 'before.png'), region);
    const ratlines = Object.values(placed.ratlines).reduce((a, b) => a+b, 0);
    assert.equal(ratlines, 6);
    const events = [];
    const start = performance.now();
    const elapsed = () => Math.round(performance.now() - start);
    const timedCall = async (name, args) => {
      events.push({t: elapsed(), method: name, phase: 'call', boardId: args.boardId});
      const result = await call(name, args);
      let fields = {};
      if (name === 'previewEcoRoute') fields = {previewId: result.previewId, oldLines: args.paths.flatMap(p => p.removeIds).length};
      if (name === 'applyEcoRouteCopy') fields = {copyId: result.copyId, state: result.state, saved: result.saved};
      if (name === 'runDrc') fields = {state: result.state, totalCount: result.totalCount, failedItems: result.failedItems};
      events.push({t: elapsed(), method: name, phase: 'return', ...fields});
      return result;
    };
    const timedRead = async (func, boardId) => {
      const result = await onBoard(func, boardId);
      events.push({t: elapsed(), method: 'readInterface', phase: 'return', boardId, ratlines: result.ratlines});
      return result;
    };
    const result = await verifyReplacement({native, session, call: timedCall, onBoard: timedRead}, id, placed, baseline, source, contract);
    const totalMs = elapsed();
    assert.equal(result.boardDrcState, 'passed');
    assert.equal(result.protectedRecordsVerified, true);
    assert.ok(result.copperGraphs.every(g => g.status === 'single-chain'));
    await focus(native, result.copyId);
    const after = await captureEvidence(invoke, result.copyId, path.join(out, 'after.png'), region);
    return {fixture: report.fixture, input: variant.input, bridge, sourceBoardId: project.pcbId, placementBoardId: id,
      savedBoardId: result.copyId, region, initialRatlines: ratlines, before, after, events, totalMs,
      geometryVerified: result.geometryVerified, protectedRecordsVerified: result.protectedRecordsVerified};
  });
  await writeFile(path.join(out, 'events.json'), JSON.stringify(proof, null, 2) + '\n');
  console.log('Measured ' + proof.events.length + ' call and return events in ' + proof.totalMs + ' ms');
} finally {
  await rm(temp, {recursive: true, force: true, maxRetries: 4});
}
