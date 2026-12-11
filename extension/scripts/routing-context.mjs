// Serialized by the local Harness and executed in LCEDA's official invoke sandbox.
// Return a digest and the outline description rather than transferring the PCB source to the model.
export async function readRoutingRevision(boardId, net, sha256) {
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (!doc?.tabId || doc.documentType !== 3 || doc.uuid !== boardId) throw Error('[BOARD_CHANGED] 请激活指定的源 PCB。');
  const [text, pairRules, config, netRules, equalLengthGroups, padPairGroups, differentialPairs, regionRules] = await Promise.all([
    eda.sys_FileManager.getDocumentSource(), eda.pcb_Drc.getNetByNetRules(),
    eda.pcb_Drc.getCurrentRuleConfiguration(), eda.pcb_Drc.getNetRules(),
    eda.pcb_Drc.getAllEqualLengthNetGroups(), eda.pcb_Drc.getAllPadPairGroups(), eda.pcb_Drc.getAllDifferentialPairs(),
    Promise.resolve().then(() => eda.pcb_Drc.getRegionRules()).catch(() => null),
  ]);
  if (!text || !config || !Array.isArray(netRules)) throw Error('[INCOMPLETE_SOURCE] 无法读取工程快照或规则。');
  const canonical = value => JSON.stringify(value, (_key, v) => {
    if (!v || typeof v !== 'object' || Array.isArray(v)) return v;
    return Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]]));
  });
  const records = [], outlines = [];
  let pcbHeader = false;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const i = line.indexOf('||');
    if (i < 0) throw Error('[UNSUPPORTED_SOURCE] 无法识别当前工程记录。');
    const { ticket: _ticket, ...header } = JSON.parse(line.slice(0, i));
    const data = JSON.parse(line.slice(i + 2, line.endsWith('|') ? -1 : undefined));
    if (header.type === 'DOCHEAD') { pcbHeader = data.docType === 'PCB'; continue; }
    records.push(canonical([header, data]));
    if (header.type !== 'LAYER' && (data?.layerId === 11 || data?.polyType === 'BOARD_OUTLINE')) {
      const path = header.type === 'LINE' ? [data.startX,data.startY,'L',data.endX,data.endY] : data.path;
      outlines.push({ id: header.id, type: header.type, layer: data.layerId, kind: data.polyType, path, width: data.width });
    }
  }
  if (!pcbHeader || !records.length) throw Error('[INCOMPLETE_SOURCE] PCB 快照不完整。');
  const regionRulesAbsent = Array.isArray(regionRules) && regionRules.length === 0;
  // Preserve previous digests for boards with a confirmed empty region table.
  // A populated or unreadable table must invalidate a preview relying on it.
  const normalized = canonical([doc.uuid, doc.parentProjectUuid, records.sort(), config, netRules, pairRules, equalLengthGroups,
    padPairGroups, differentialPairs, ...(regionRulesAbsent ? [] : [{regionRules}])]);
  const digest = sha256(normalized);
  const focused = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (focused?.uuid !== doc.uuid || focused.tabId !== doc.tabId || focused.parentProjectUuid !== doc.parentProjectUuid) {
    throw Error('[BOARD_CHANGED] 读取期间 PCB 焦点发生变化。');
  }
  const hasPairOverrides = !pairRules || Array.isArray(pairRules) || typeof pairRules !== 'object' ||
    Object.values(pairRules).some(list => !Array.isArray(list) || list.length > 0);
  const lengthControlled = !Array.isArray(equalLengthGroups) || equalLengthGroups.some(g => !Array.isArray(g.nets) || g.nets.includes(net)) ||
    !Array.isArray(padPairGroups) || padPairGroups.length > 0;
  return { revision: digest, outlines, hasPairOverrides, lengthControlled, regionRulesAbsent };
}
