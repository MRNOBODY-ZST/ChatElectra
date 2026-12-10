import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createFixtureProject } from '../extension/scripts/fixture-project.mjs';
import { nativeFixture, withFixtureSession, focus, snapshot, designHash, violations, newlyIntroduced } from '../extension/scripts/routing-benchmark.mjs';
import { planSelectedNet, applySelectedNet } from '../extension/scripts/plan-selected-net.mjs';

// Use a self-authored native fixture so frozen holdouts are left intact.
const out = process.argv[2];
if (!out) throw Error('usage: node evaluation/trace-gap-regression.mjs <new-report.json>');
const net = 'TEST_IO';
const layer = 1;
const width = 8;
const pads = [
  { number: '1', x: 200, y: 400, diameter: 40, net },
  { number: '2', x: 800, y: 400, diameter: 40, net },
];
const traces = [
  { net, layer, start: { x: 200, y: 400 }, end: { x: 300, y: 500 }, width, locked: false },
  { net, layer, start: { x: 800, y: 400 }, end: { x: 700, y: 500 }, width, locked: false },
  { net: 'GUARD', layer, start: { x: 320, y: 560 }, end: { x: 680, y: 560 }, width: 12, locked: true },
];
const tmp = await mkdtemp(path.join(tmpdir(), 'ce-trace-gap-'));
try {
  const project = await createFixtureProject(tmp, nativeFixture(pads, traces, layer));
  const report = await withFixtureSession(project, 'lceda-pro', 'chatelectra-trace-gap-regression', async ({ session, invoke, native, bridge }) => {
    const boardId = project.pcbId;
    const before = await snapshot(native, boardId, net);
    const originalDrc = await violations(invoke, boardId);
    assert.equal(before.ratlines, 1);

    const args = { boardId, session, invoke, net, layer, bounds: { left: 260, right: 740, bottom: 450, top: 550 } };
    const preview = await planSelectedNet(args);
    assert.equal(preview.status, 'planned', JSON.stringify(preview));
    assert.equal(preview.connectionMode, 'trace-end-gap');
    const receipt = await applySelectedNet({ ...args, baselineId: preview.baselineId, requestId: 'trace-gap-' + boardId });
    assert.ok(receipt.state === 'completed' && receipt.geometryVerified && receipt.saved && receipt.protectedRecordsVerified,
      JSON.stringify(receipt));

    await focus(native, receipt.copyId, true);
    const after = await snapshot(native, receipt.copyId, net);
    const savedDrc = await violations(invoke, receipt.copyId);
    assert.equal(after.ratlines, 0);
    const originalIds = new Set(before.lines.map(line => line.id));
    assert.deepEqual(after.lines.filter(line => originalIds.has(line.id)), before.lines);
    assert.deepEqual(after.pads, before.pads);
    assert.equal(designHash(before.raw, [net], layer), designHash(after.raw, [net], layer));
    const added = after.lines.filter(line => !originalIds.has(line.id));
    assert.equal(added.length, 1);
    assert.deepEqual([added[0].a, added[0].b].sort(), [[300, 500], [700, 500]]);
    assert.equal(added[0].net, net);
    assert.equal(added[0].layer, layer);
    assert.equal(added[0].width, width);
    const introduced = newlyIntroduced(originalDrc, savedDrc);
    assert.deepEqual(introduced, []);

    await focus(native, boardId);
    await focus(native, boardId, true);
    const finalSource = await snapshot(native, boardId, net);
    assert.equal(designHash(finalSource.raw), designHash(before.raw));
    assert.equal(finalSource.ratlines, 1);
    return {
      case: 'self-authored-native-trace-gap', bridge, source: boardId, copy: receipt.copyId, preview,
      saved: receipt.saved, reopened: true, ratlines: [before.ratlines, after.ratlines],
      drc: [originalDrc.length, savedDrc.length], introducedViolations: introduced, retainedCopperIds: [...originalIds],
      added, sourceHash: designHash(before.raw), sourceUnchanged: true,
    };
  });
  await writeFile(out, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ out, ratlines: report.ratlines, drc: report.drc, added: report.added.length }));
} finally {
  await rm(tmp, { recursive: true, force: true, maxRetries: 3 });
}
