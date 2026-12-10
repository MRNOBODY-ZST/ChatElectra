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
    const key = JSON.stringify(header, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);
    if (records.has(key)) throw Error('Duplicate normalized native record: ' + key);
    records.set(key, data);
  }
  if (!records.size) throw Error('Empty native design records');
  if (expectedBoardId && pcbHeaders !== 1) throw Error('missing or ambiguous PCB source document header');
  return records;
}
