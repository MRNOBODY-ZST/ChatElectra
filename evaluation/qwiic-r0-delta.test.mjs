import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { recover } from './qwiic-r0-delta.mjs';

test('separate a changed existing target key and an added foreign key in the same LINE bucket', async t => {
  const dir = await mkdtemp(path.join(tmpdir(), 'chatelectra-qwiic-record-test-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  // Keys and fields are deliberately written in sorted order for independently
  // computing the archived digest of this small example.
  const zero = { layerId: 1, netName: 'ENCODER_A', width: 6 };
  const updated = { ...zero, width: 5.98 };
  const foreign = { layerId: 2, netName: 'GND', width: 12 };
  async function board(id, lines) {
    const file = path.join(dir, id);
    const pairs = lines.map(([key, data]) => [JSON.stringify({ id: key, type: 'LINE' }), data]);
    const header = JSON.stringify({ type: 'DOCHEAD' }) + '||' + JSON.stringify({ docType: 'PCB', uuid: id }) + '|';
    const text = [header, ...pairs.map(([key,data]) => key + '||' + JSON.stringify(data) + '|')].join('\n');
    await writeFile(file, text);
    return { file, hash: createHash('sha256').update(JSON.stringify(pairs)).digest('hex') };
  }
  const source = await board('source', [['a',zero],['d',foreign]]);
  const copy = await board('copy', [['a',updated],['b',zero],['c',foreign]]);
  const receipt = {
    sourceBoardId: 'source', copyBoardId: 'copy', sourceDesignHash: source.hash, postDesignHash: copy.hash,
    actualCopper: [zero], changedOtherTypes: ['LINE','LINE'], removedTypes: ['LINE']
  };
  const recovered = await recover(source.file, copy.file, receipt);
  assert.deepEqual(recovered.edited, [{ header: { id: 'a', type: 'LINE' }, before: zero, after: updated }]);
  assert.deepEqual(recovered.addedTarget.map(x => x.header.id), ['b']);
  assert.deepEqual(recovered.addedOther.map(x => x.header.id), ['c']);
  assert.deepEqual(recovered.removed.map(x => x.header.id), ['d']);
  await assert.rejects(recover(source.file, copy.file, { ...receipt, postDesignHash: source.hash }), /digest differs/);
  await assert.rejects(recover(copy.file, source.file, receipt), /PCB mismatch/);
});
