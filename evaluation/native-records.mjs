export const canonicalNative = value => JSON.stringify(value, (_, item) =>
  item && typeof item === 'object' && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);

// Keys intentionally exclude the host's transient ticket. Do not collapse
// two physical records just because that normalization makes their keys equal.
export function nativeRecords(raw, expectedBoardId) {
  const records = new Map();
  let pcbHeaders = 0;
  for (const line of raw.split(/\r?\n/).filter(line => line.trim())) {
    const split = line.indexOf('||');
    const header = JSON.parse(line.slice(0, split));
    const data = JSON.parse(line.slice(split + 2, line.endsWith('|') ? -1 : undefined));
    if (header.type === 'DOCHEAD') {
      if (expectedBoardId) {
        if (data.docType !== 'PCB' || (data.uuid && data.uuid !== expectedBoardId)) throw Error('source document PCB mismatch');
        pcbHeaders++;
      }
      continue;
    }
    if (header.type === 'META') continue;
    if (header.type === 'PRIMITIVE' && /0-(DRC|PROHIBITEDREGION|BOARDSHAPE|PARTITION)/.test(String(header.id))) delete data.display;
    delete header.ticket;
    const key = canonicalNative(header);
    if (records.has(key)) throw Error('Duplicate normalized native record: ' + key);
    records.set(key, data);
  }
  if (!records.size) throw Error('Empty native design records');
  if (expectedBoardId && pcbHeaders !== 1) throw Error('missing or ambiguous PCB source document header');
  return records;
}

// Preserve both payloads of an edit and the IDs of newly added foreign copper.
export function routeRecordDelta(before, after, net) {
  const addedTarget = [], addedOther = [], edited = [], removed = [];
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const was = before.get(key), now = after.get(key);
    if (canonicalNative(was) === canonicalNative(now)) continue;
    const header = JSON.parse(key);
    if (!after.has(key)) removed.push({ header, before: was });
    else if (before.has(key)) edited.push({ header, before: was, after: now });
    else if (header.type === 'LINE' && now.netName === net) addedTarget.push({ header, after: now });
    else addedOther.push({ header, after: now });
  }
  return { addedTarget, addedOther, edited, removed };
}
