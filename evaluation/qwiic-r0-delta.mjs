// Read-only forensic replay of Qwiic Twist round-two R0 receipts.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { nativeRecords } from './native-records.mjs';

const net = 'ENCODER_A';
const dir = 'holdout-v2/qwiic-twist-r0/';
const sha = text => createHash('sha256').update(text).digest('hex');
const canonical = obj => JSON.stringify(obj, (_, value) =>
  value && typeof value === 'object' && !Array.isArray(value)
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);

async function frozenJson(file, digest) {
  const text = (await readFile(new URL(file, import.meta.url), 'utf8')).replaceAll('\r\n', '\n');
  assert.equal(sha(text), digest, file);
  return JSON.parse(text);
}

// The 31527b6 runner hashed its entire normalized record map, sorted using
// the default JS array comparator. A saved disk board can encode different
// payloads from getDocumentSource(), even for the same board UUID.
async function checkedNative(file, boardId, digest) {
  const text = await readFile(file, 'utf8');
  const records = nativeRecords(text, boardId);
  assert.equal(sha(canonical([...records].sort())), digest, 'full native record digest differs');
  return records;
}

export async function recover(sourcePath, copyPath, receipt) {
  const before = await checkedNative(sourcePath, receipt.sourceBoardId, receipt.sourceDesignHash);
  const after = await checkedNative(copyPath, receipt.copyBoardId, receipt.postDesignHash);
  const addedTarget = [], addedOther = [], edited = [], removed = [];
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const was = before.get(key), now = after.get(key);
    if (canonical(was) === canonical(now)) continue;
    const header = JSON.parse(key);
    if (!after.has(key)) removed.push({ header, before: was });
    else if (before.has(key)) edited.push({ header, before: was, after: now });
    else if (header.type === 'LINE' && now.netName === net) addedTarget.push({ header, after: now });
    else addedOther.push({ header, after: now });
  }
  const types = rows => rows.map(row => row.header.type).sort();
  assert.deepEqual(types([...edited, ...addedOther]), [...receipt.changedOtherTypes].sort());
  assert.deepEqual(types(removed), [...receipt.removedTypes].sort());
  assert.deepEqual(addedTarget.map(x => canonical(x.after)).sort(), receipt.actualCopper.map(canonical).sort());
  return { addedTarget, addedOther, edited, removed };
}

async function replay(trial, sourcePath, copyPath) {
  const index = await frozenJson(dir + 'runs.json', '17621a720cb31e72e615c673be1bccbe502a326ddecd081036466018bc1a4747');
  const slot = index.find(row => row.trial === trial);
  const receipt = await frozenJson(dir + slot.evidenceFile, slot.evidenceSha256);
  const inputs = await frozenJson('holdout-native-import.json', '5150bdd245d8db6ace81568db536b192e326e4215fc1171d6742d89196a25477');
  const pre = inputs.boards.find(b => b.id === 'qwiic-twist');
  assert.equal(slot.board, pre.id);
  assert.equal(receipt.runnerRevision, '31527b6bda0c62c8c4206d402279a6b2516602c4');
  assert.equal(receipt.maskedSha256, pre.maskedSha256);
  assert.equal(receipt.sourceBoardId, pre.masked.boardId);
  assert.equal(receipt.save.copyId, receipt.copyBoardId);
  assert.equal(receipt.save.saved, true);
  assert.equal(pre.targetNet, net);
  assert.deepEqual(receipt.save.nets, [net]);
  assert.equal(receipt.actualCopper.length, 1);

  const [layer, refA, refB, width] = pre.targetCopperDiff.removedGeometryMil[0];
  const line = receipt.actualCopper[0];
  assert.equal(line.netName, net);
  const a = [line.startX, line.startY], b = [line.endX, line.endY];
  const byXY = ([x,y], [u,v]) => x-u || y-v;
  const ordered = [a,b].sort(byXY), reference = [refA,refB].sort(byXY);
  const errors = ordered.map(([x,y], i) => Math.hypot(x-reference[i][0], y-reference[i][1]));
  const deltaWidth = line.width - width;
  const accepts = line.layerId === layer && Math.abs(deltaWidth) <= 0.001 && errors.every(d => d <= 0.001);
  assert.equal(accepts, receipt.maskRestored);
  const violations = receipt.introducedViolations.map(text => JSON.parse(text));
  const typeCounts = {};
  for (const type of receipt.changedOtherTypes) typeCounts[type] = (typeCounts[type] ?? 0) + 1;
  return {
    trial, sourceBoardId: receipt.sourceBoardId, copyBoardId: receipt.copyBoardId,
    sourceDesignHash: receipt.sourceDesignHash, postDesignHash: receipt.postDesignHash,
    authorizedAddition: { net, layer: line.layerId, a, b, widthMil: line.width, primitiveIdInReceipt: null },
    exactMaskCheck: { reference: [layer,refA,refB,width], endErrorsMil: errors,
      signedWidthErrorMil: deltaWidth, toleranceMil: 0.001, acceptTargetAlone: accepts },
    otherDifferences: { editedOrAddedOutsideAuthorizedAddition: typeCounts, removedTypes: receipt.removedTypes,
      preflightTargetLines: pre.masked.nativeCounts.targetLines, perObjectInventory: sourcePath ? 'recovered' : 'missing' },
    hostRatlines: [receipt.beforeRatlines, receipt.reopenedRats], drc: [receipt.beforeDrc, receipt.afterDrc],
    introducedViolations: violations, sealedStatus: slot.status,
    ...(sourcePath && { recovered: await recover(sourcePath, copyPath, receipt) })
  };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const { values } = parseArgs({ options: {
    trial: { type: 'string' }, 'source-native': { type: 'string' }, 'copy-native': { type: 'string' }
  }});
  const sourcePath = values['source-native'], copyPath = values['copy-native'];
  if ((values.trial !== undefined && !['2','3'].includes(values.trial)) ||
      Boolean(sourcePath) !== Boolean(copyPath) || (sourcePath && !values.trial)) {
    throw Error('Use --trial 2 or 3; native recovery requires --trial, --source-native and --copy-native together');
  }
  const rows = [];
  for (const trial of values.trial ? [Number(values.trial)] : [2,3]) rows.push(await replay(trial, sourcePath, copyPath));
  console.log(JSON.stringify(rows, null, 2));
}
