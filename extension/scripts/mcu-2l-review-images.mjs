import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { copyFile, cp, mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { protectedRouteHash, verifyTargetCopper } from './mcu-2l-check.mjs';
import { readDesign, targetNets } from './mcu-2l-design.mjs';
import { verifyDesign } from './mcu-2l.mjs';
import { designHash, focus, violations, withFixtureSession } from './routing-benchmark.mjs';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const readJson = async file => JSON.parse(await readFile(file, 'utf8'));
const request = { fileName: 'board', width: 1800, height: 1600 };

// Executed in the bound editor. Export only while the expected document remains active.
async function manufacturePng({ boardId, fileName, width, height }) {
  const current = async () => (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid;
  if (await current() !== boardId) throw Error('wrong active PCB before PNG export');
  const api = eda.pcb_ManufactureData;
  if (typeof api?.getPngFile !== 'function') return { status: 'unsupported', reason: 'getPngFile is unavailable' };
  let file;
  try {
    file = await api.getPngFile(fileName, width, height);
  } catch (error) {
    return { status: 'export-failed', reason: String(error) };
  }
  if (await current() !== boardId) throw Error('active PCB changed during PNG export');
  if (!file?.size) return { status: 'export-failed', reason: 'getPngFile returned no image bytes' };
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 16384) binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return { status: 'exported', size: file.size, data: btoa(binary) };
}

async function exportImage(native, boardId, name, out) {
  let response;
  try {
    response = await native('return await (' + manufacturePng.toString() + ')(__CLI__.args);', { boardId, ...request });
  } catch (error) {
    return { status: 'invoke-failed', reason: error.message };
  }
  if (response.status !== 'exported') return response;
  const bytes = Buffer.from(response.data, 'base64');
  if (bytes.length !== response.size || bytes.length < 33 || bytes.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a'
      || bytes.subarray(12, 16).toString() !== 'IHDR' || bytes.subarray(-8, -4).toString() !== 'IEND') {
    return { status: 'export-failed', reason: 'incomplete PNG returned by getPngFile', bytes: bytes.length };
  }
  const width = bytes.readUInt32BE(16), height = bytes.readUInt32BE(20);
  if (width !== request.width || height !== request.height) {
    return { status: 'export-failed', reason: 'returned dimensions differ from requested dimensions', width, height };
  }
  const file = name + '.png';
  await writeFile(path.join(out, file), bytes, { flag: 'wx' });
  return { status: 'exported', file, width, height, bytes: bytes.length, sha256: sha256(bytes) };
}

async function review(from, out) {
  const pair = await readJson(path.join(from, 'pair.json'));
  const projectDir = path.join(from, 'project');
  const input = await readJson(path.join(projectDir, 'case-input.json'));
  assert.equal(pair.fixture, 'mcu-2l');
  assert.equal(pair.sourceBoardId, input.pcbId);
  assert.deepEqual(pair.candidates.map(c => [c.name, c.offsetMil]), [['reference', -45], ['alternate', -80]]);
  assert.equal(new Set([input.pcbId, ...pair.candidates.map(c => c.boardId)]).size, 3, 'expected three distinct PCBs');
  const reports = [];
  for (const candidate of pair.candidates) {
    assert.equal(candidate.report, candidate.name + '/report.json');
    const report = await readJson(path.join(from, candidate.report));
    assert.equal(report.sourceBoardId, input.pcbId);
    assert.equal(report.routedBoardId, candidate.boardId);
    assert.equal(report.sourceDesignHash, candidate.sourceDesignHash);
    assert.match(report.sourceDesignHash, /^[a-f0-9]{64}$/);
    assert.ok(report.engineeringDrcPassed && report.sourceUnchanged);
    assert.deepEqual(report.candidates.map(c => [c.offsetMil, c.conflicts]), [[candidate.offsetMil, []]]);
    assert.equal(report.candidates[0].copyId, report.layoutBoardId);
    assert.deepEqual(report.moved, candidate.moved);
    reports.push(report);
  }
  assert.equal(reports[0].sourceDesignHash, reports[1].sourceDesignHash);
  assert.deepEqual(reports[0].drcBefore, reports[1].drcBefore);
  const entries = (await readdir(projectDir)).filter(name => name.endsWith('.eprj3'));
  assert.deepEqual(entries, [path.basename(input.projectPath)]);

  await mkdir(out);
  const result = { fixture: pair.fixture, method: 'eda.pcb_ManufactureData.getPngFile', request,
    sourceBoardId: input.pcbId, status: 'failed', boards: [] };
  const staging = await mkdtemp(path.join(tmpdir(), 'chatelectra-review-images-'));
  try {
    // Session setup saves the active source and writes invoke.js. Keep the evidence project untouched.
    const projectPath = path.join(staging, entries[0]);
    await copyFile(path.join(projectDir, entries[0]), projectPath);
    for (const subdir of ['pcb', 'sch']) await cp(path.join(projectDir, subdir), path.join(staging, subdir), { recursive: true });
    await withFixtureSession({ projectPath, pcbId: input.pcbId }, 'lceda-pro', 'chatelectra-review-images', async ({ native, invoke, ids, bridge }) => {
      result.bridge = bridge;
      const expectedIds = [input.pcbId, ...reports.flatMap(r => [r.layoutBoardId, r.routedBoardId])].sort();
      assert.deepEqual(await ids(), expectedIds);
      const roles = [{ name: 'source', boardId: input.pcbId }, ...pair.candidates];
      for (const role of roles) {
        const { name, boardId, offsetMil } = role;
        await focus(native, boardId);
        const design = await native('return await (' + readDesign.toString() + ')(__CLI__.args.boardId);', { boardId });
        const drc = (await violations(invoke, boardId)).map(JSON.parse);
        const board = { name, boardId, parts: design.components.length, ratlines: design.ratlines.length, violations: drc.length };
        if (name === 'source') {
          verifyDesign(design);
          board.sourceDesignHash = designHash(design.raw);
          assert.equal(board.sourceDesignHash, reports[0].sourceDesignHash);
          assert.deepEqual([...design.ratlines].sort(), [...targetNets].sort());
          assert.deepEqual(drc, reports[0].drcBefore);
        } else {
          const report = reports.find(r => r.routedBoardId === boardId);
          verifyDesign(design, true, offsetMil);
          assert.deepEqual(design.ratlines, []);
          assert.deepEqual(drc, []);
          board.offsetMil = offsetMil;
          board.protectedHash = protectedRouteHash(design.raw);
          assert.equal(board.protectedHash, report.protectedHash);
          board.targetCopper = verifyTargetCopper(design);
          assert.equal(board.targetCopper.length, report.targetCopper.length);
          for (const { net, endpoints, vias, segments, lengthMil } of board.targetCopper) {
            const frozen = report.targetCopper.find(n => n.net === net);
            assert.ok(frozen, 'missing target net ' + net);
            assert.deepEqual(endpoints, frozen.endpoints);
            assert.equal(vias, frozen.vias);
            assert.equal(segments, frozen.segments);
            assert.ok(Math.abs(lengthMil - frozen.lengthMil) < 0.000001, 'reopened copper length differs for ' + net);
          }
          board.placements = report.moved.map(({ ref, to }) => {
            const { at } = design.components.find(c => c.ref === ref);
            assert.deepEqual(at.slice(0, 2), to.slice(0, 2));
            assert.equal(((at[2] - to[2]) % 360 + 360) % 360, 0);
            return { ref, at };
          });
        }
        result.boards.push(board);
        board.image = await exportImage(native, boardId, name, out);
      }
    });
    if (result.boards.some(b => b.image.status !== 'exported')) {
      throw Error('one or more getPngFile exports failed; see the per-board capability results');
    }
    assert.equal(new Set(result.boards.map(b => b.image.sha256)).size, 3, 'expected distinct native images');
    result.status = 'passed';
  } catch (error) {
    result.reason = error.message;
    throw error;
  } finally {
    try {
      await writeFile(path.join(out, 'review-images.json'), JSON.stringify(result, null, 2) + '\n', { flag: 'wx' });
    } finally {
      await rm(staging, { recursive: true, force: true, maxRetries: 3 });
    }
  }
  return result;
}

const { values } = parseArgs({ options: { from: { type: 'string' }, out: { type: 'string' }, help: { type: 'boolean', short: 'h' } } });
if (values.help || !values.from || !values.out) {
  console.log('node extension/scripts/mcu-2l-review-images.mjs --from COMPLETED_PAIR_DIRECTORY --out NEW_DIRECTORY');
  if (!values.help) process.exitCode = 1;
} else {
  try {
    const result = await review(path.resolve(values.from), path.resolve(values.out));
    console.log(JSON.stringify({ status: result.status, boards: result.boards.map(b => b.boardId), out: path.resolve(values.out) }));
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  }
}
