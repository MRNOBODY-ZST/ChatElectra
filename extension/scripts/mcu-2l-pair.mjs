import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { evaluate } from './mcu-2l-check.mjs';
import { spec, targetNets } from './mcu-2l-design.mjs';
import { generateInput } from './mcu-2l.mjs';

const { values } = parseArgs({ options: { out: { type: 'string' }, help: { type: 'boolean', short: 'h' } } });
if (values.help || !values.out) {
  console.log('node extension/scripts/mcu-2l-pair.mjs --out NEW_DIRECTORY');
  if (!values.help) process.exitCode = 1;
} else {
  const root = path.resolve(values.out);
  await mkdir(root);
  const project = path.join(root, 'project');
  await mkdir(project);
  const input = await generateInput(project);
  const candidates = [];
  for (const [name, offsetMil] of [['reference', -45], ['alternate', -80]]) {
    const folder = path.join(root, name);
    await mkdir(folder);
    // Each run starts from the identical source document and must pass at its assigned position.
    const report = await evaluate(input, folder, false, [offsetMil]);
    await writeFile(path.join(folder, 'report.json'), JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
    assert.equal(report.sourceBoardId, input.pcbId);
    assert.ok(report.engineeringDrcPassed && report.sourceUnchanged);
    assert.deepEqual(report.drcAfter, []);
    assert.deepEqual(report.remainingRatlines, []);
    assert.deepEqual(report.targetCopper.map(net => net.net).sort(), [...targetNets].sort());
    assert.equal(report.verifiedRefs, 25);
    assert.equal(report.moved.length, 8);
    assert.ok(report.candidates.length === 1 && report.candidates[0].offsetMil === offsetMil);
    assert.equal(report.candidates[0].conflicts.length, 0);
    assert.equal(report.manufacturingReview.status, 'passed');
    assert.equal(report.manufacturingReview.boardId, report.routedBoardId);
    const { width, height, sha256 } = report.afterImage;
    candidates.push({
      name, offsetMil, sourceDesignHash: report.sourceDesignHash, boardId: report.routedBoardId,
      moved: report.moved, verifiedParts: report.verifiedRefs, connectedTargets: report.targetCopper.length,
      ratlines: report.remainingRatlines.length, violations: report.drcAfter.length,
      segments: report.targetCopper.reduce((sum, n) => sum + n.segments, 0),
      vias: report.targetCopper.reduce((sum, n) => sum + n.vias, 0),
      lengthMil: report.targetCopper.reduce((sum, n) => sum + n.lengthMil, 0),
      image: { file: name + '/after.png', width, height, sha256 }, report: name + '/report.json'
    });
  }
  const [reference, alternate] = candidates;
  assert.equal(reference.sourceDesignHash, alternate.sourceDesignHash);
  assert.notEqual(reference.boardId, alternate.boardId);
  assert.equal(reference.image.width, alternate.image.width);
  assert.equal(reference.image.height, alternate.image.height);
  assert.notEqual(reference.image.sha256, alternate.image.sha256);
  for (const move of reference.moved) {
    const other = alternate.moved.find(m => m.ref === move.ref);
    assert.deepEqual(other.from, move.from);
    assert.deepEqual(other.to, [move.to[0] - 35, move.to[1], move.to[2]]);
  }
  const pair = { fixture: 'mcu-2l', sourceBoardId: input.pcbId,
    viewportMil: { left: 0, bottom: 0, right: spec.outline.widthMil, top: spec.outline.heightMil }, candidates };
  await writeFile(path.join(root, 'pair.json'), JSON.stringify(pair, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ source: input.pcbId, boards: candidates.map(c => c.boardId), report: path.join(root, 'pair.json') }));
}
