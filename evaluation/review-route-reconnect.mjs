// Offline review of a live two-client receipt. No editor or model is required.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { targetNets } from '../extension/scripts/mcu-2l-design.mjs';
import { verifyTargetCopper } from '../extension/scripts/mcu-2l-check.mjs';
import { newlyIntroduced } from '../extension/scripts/routing-benchmark.mjs';

if (process.argv.length !== 3) throw Error('node evaluation/review-route-reconnect.mjs <live-report.json>');
const report = JSON.parse(await readFile(process.argv[2], 'utf8'));
assert.equal(report.status, 'verified-transport-reconnection');
const stages = report.events.map(event => event.stage);
const timeline = ['submit-on-first-client', 'status-before-first-client-exit', 'first-client-exited',
  'second-client-initialized', 'reopen-saved-copy', 'verified'];
let last = -1;
for (const stage of timeline) {
  const index = stages.indexOf(stage);
  assert.ok(index > last, 'missing or unordered stage: ' + stage);
  last = index;
}
assert.ok(report.session && report.firstTransportClosed === true);
assert.ok(['running', 'queued'].includes(report.beforeDisconnect.state), 'transport closed after job was terminal');
assert.ok(['running', 'queued'].includes(report.rediscovered.state), 'second client did not observe live work');
const { copyId, sourceBoardId } = report.submitted;
for (const receipt of [report.beforeDisconnect, report.rediscovered, report.terminal, report.saved]) {
  for (const key of ['requestId', 'sourceBoardId', 'jobId', 'copyId']) {
    assert.ok(receipt[key]);
    assert.equal(receipt[key], report.submitted[key]);
  }
  assert.deepEqual([...receipt.nets].sort(), [...targetNets].sort());
}
assert.ok(sourceBoardId !== copyId && report.boardsBefore.includes(sourceBoardId) && !report.boardsBefore.includes(copyId));
assert.deepEqual(report.projectBoards, [...report.boardsBefore, copyId].sort());
assert.equal(report.terminal.state, 'completed');
assert.equal(report.saved.saved, true);
assert.deepEqual([...report.ratlines.source].sort(), [...targetNets].sort());
assert.deepEqual(report.ratlines.copy, []);
const deltas = newlyIntroduced(report.drc.source.map(v => JSON.stringify(v)), report.drc.copy.map(v => JSON.stringify(v)));
assert.deepEqual(report.drc.introduced, deltas.map(s => JSON.parse(s)));
assert.equal(report.drc.copy.length, 0);
assert.match(report.sourceHashes.before, /^[a-f0-9]{64}$/);
assert.equal(report.sourceHashes.before, report.sourceHashes.after);
assert.match(report.protectedHashes.source, /^[a-f0-9]{64}$/);
assert.equal(report.protectedHashes.source, report.protectedHashes.copy);
const copper = verifyTargetCopper(report.copperEvidence);
assert.deepEqual(copper, report.copper);
console.log(JSON.stringify({ status: 'verified', sourceBoardId, copyId, jobId: report.saved.jobId,
  coveredNets: copper.length, segments: copper.reduce((n, row) => n + row.segments, 0),
  vias: copper.reduce((n, row) => n + row.vias, 0), remainingDrc: report.drc.copy.length }));
