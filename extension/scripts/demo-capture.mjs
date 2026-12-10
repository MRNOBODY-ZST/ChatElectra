// Reopen self-generated competition fixtures and capture the actual editor canvas.
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs, promisify } from 'node:util';
import { captureEvidence, focus, snapshot, violations, withFixtureSession } from './routing-benchmark.mjs';

const run = promisify(execFile);
const here = fileURLToPath(new URL('./', import.meta.url));

async function captureInterfaceBoards(eco, out) {
  const report = JSON.parse(await readFile(path.join(eco, 'eco-report.json'), 'utf8'));
  const projectFile = (await readdir(eco)).find(file => file.endsWith('.eprj3'));
  assert.equal(report.fixture, 'eco-4l-interface');
  assert.ok(projectFile, 'The report must be next to its generated EDA project');
  const variants = report.variants.map(variant => ({
    input: variant.input,
    initialBoard: variant.copyBoardId,
    ratlines: variant.ratlinesAfterPlacement,
    finalBoard: variant.replacement.copyId,
    finalRatlines: variant.replacement.ratlines,
    drc: variant.replacement.boardDrcState,
    geometryVerified: variant.replacement.geometryVerified,
    protectedRecordsVerified: variant.replacement.protectedRecordsVerified,
  }));
  const north = variants.find(v => v.input.name === 'north-east');
  const south = variants.find(v => v.input.name === 'south-east');
  assert.ok(north && south);
  const boards = [
    ['b-source', report.sourceBoardId],
    ['b-north-open', north.initialBoard],
    ['b-north-finish', north.finalBoard],
    ['b-south-finish', south.finalBoard],
  ];
  const project = { projectPath: path.join(eco, projectFile), pcbId: report.sourceBoardId };
  return withFixtureSession(project, 'lceda-pro', 'chatelectra-demo-b', async ({native, invoke, bridge}) => {
    const region = { left: 70, bottom: 175, right: 900, top: 855 };
    const frames = [];
    for (const [name, boardId] of boards) {
      await focus(native, boardId);
      const result = await violations(invoke, boardId);
      const image = await captureEvidence(invoke, boardId, path.join(out, name + '.png'), region);
      frames.push({boardId, region, drcCount: result.length, image});
    }
    return {bridge, frames, backendDurationMs: report.durationMs, sourceDrc: report.sourceDrc.total, variants};
  });
}

async function captureSealedBoard(temp, out) {
  const created = await run(process.execPath, [
    path.join(here, 'blocked-channel.mjs'), '--export', path.join(temp, 'sealed'),
  ], {windowsHide: true});
  const project = JSON.parse(created.stdout);
  return withFixtureSession(project, 'lceda-pro', 'chatelectra-demo-c', async ({native, invoke, bridge}) => {
    const state = await snapshot(native, project.pcbId, 'KEY_IN');
    const guards = state.lines.filter(line => line.net === 'GUARD' && line.locked);
    assert.deepEqual(guards.map(line => line.layer).sort(), [1, 1, 1, 1, 2, 2, 2, 2]);
    assert.equal(state.ratlines, 1);
    const region = {left: 160, bottom: 210, right: 925, top: 760};
    const image = await captureEvidence(invoke, project.pcbId, path.join(out, 'c-sealed.png'), region);
    return {bridge, boardId: project.pcbId, region, guards: guards.length, layers: [1, 2], ratlines: state.ratlines, image};
  });
}

const {values} = parseArgs({ options: {
  out: {type: 'string'}, 'eco-project': {type: 'string'}, help: {type: 'boolean', short: 'h'},
}});
if (values.help) {
  console.log('node extension/scripts/demo-capture.mjs --out <new-directory> [--eco-project <generated B folder with eco-report.json>]');
} else {
  if (!values.out) throw Error('--out must be a new directory under an existing parent');
  const out = path.resolve(values.out);
  await mkdir(out);
  const temp = await mkdtemp(path.join(tmpdir(), 'ce-demo-'));
  try {
    const eco = values['eco-project'] ? path.resolve(values['eco-project']) : path.join(temp, 'eco');
    if (!values['eco-project']) {
      await run(process.execPath, [path.join(here, 'eco-4l.mjs'), '--export', eco, '--replace'], {
        windowsHide: true, timeout: 240000,
      });
    }
    const caseB = await captureInterfaceBoards(eco, out);
    const caseC = await captureSealedBoard(temp, out);
    await writeFile(path.join(out, 'capture.json'), JSON.stringify({caseB, caseC}, null, 2) + '\n');
    console.log('Saved real host screenshots to ' + out);
  } finally {
    await rm(temp, {recursive: true, force: true, maxRetries: 4});
  }
}
