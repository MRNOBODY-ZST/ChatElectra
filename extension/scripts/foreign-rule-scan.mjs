const unsupported = (reason, detail = {}) => ({ status: 'unsupported', reason, ...detail });
const NET_PAGE_LIMIT = 100; // inspectBoard caps limit at 100 and sorts names before slicing.
const MAX_RULE_SCAN_NETS = 256;
const RULE_BATCH_SIZE = 8;
const RULE_SCAN_MS = 45_000;
const MIN_GROUPED_NETS = 32;

// Run in Node for a single read and in the official editor invoke for a batch.
// Each net keeps its own assignment, rule source and matrix resolution.
function foreignClearance(rule, boardId, net) {
  const tables = rule?.spacing?.tables;
  if (rule?.boardId !== boardId || rule.net !== net || rule.unit !== 'mil' ||
      rule.spacing?.state !== 'resolved' || tables?.length !== 1 || rule.assignments?.length !== 1 ||
      !rule.assignments[0] || rule.assignments[0].differences?.length) return null;
  const table = tables[0];
  if (!Array.isArray(table?.trackClearances) || !rule.spacing.source || !table.tableKey) return null;
  const values = [];
  for (const kind of ['Track','Via','SMD Pad','TH Pad']) {
    const cells = table.trackClearances.filter(row => row?.other === kind);
    if (cells.length !== 1 || !Number.isFinite(cells[0].clearanceMil) || cells[0].clearanceMil < 0) return null;
    values.push(cells[0].clearanceMil);
  }
  return { net, clearanceMil:Math.max(...values), spacing:rule.spacing.source, table:table.tableKey };
}

// A bounded sequential chunk avoids concurrent reads of editor state. The native
// bridge still checks focus and rule assignment for every name. Only compact
// rows cross the MCP boundary. The host stops dispatching when its budget expires.
const batchRuleCode = `const summarize = (${foreignClearance.toString()});
  const {boardId, projectId, names, remainingMs} = __CLI__.args;
  const until = Date.now() + remainingMs;
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (!doc?.tabId || doc.documentType!==3 || doc.uuid!==boardId || doc.parentProjectUuid!==projectId) throw Error('[BOARD_CHANGED] wrong PCB for rule scan');
  const rows = [];
  for (const name of names) {
    if (Date.now() >= until) return {expired:true};
    const raw = await external.chatElectra.inspectNetRules({boardId,net:name});
    const row = summarize(raw, boardId, name);
    if (!row) return {boardId, unresolved:name};
    rows.push(row);
  }
  const after = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (after?.tabId!==doc.tabId || after.uuid!==boardId || after.parentProjectUuid!==projectId) throw Error('[BOARD_CHANGED] PCB changed during rule scan');
  return {boardId,rows};`;

// Runs in the editor. Reuse a normalized matrix only for identical direct
// assignments in the same rule configuration. A fresh scan has no cache.
async function readDirectGroups(args, summarize) {
  const {boardId, projectId, names, net, remainingMs, maxGroups} = args;
  const until = Date.now() + remainingMs;
  const focused = async () => {
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (!doc?.tabId || doc.documentType !== 3 || doc.uuid !== boardId || doc.parentProjectUuid !== projectId)
      throw Error('[BOARD_CHANGED] wrong PCB for grouped rule scan');
    return doc.tabId;
  };
  const tab = await focused();
  const snapshot = async () => {
    try {
      const [assignments, config, pairs, regions, regionRules] = await Promise.all([eda.pcb_Drc.getNetRules(),
        eda.pcb_Drc.getCurrentRuleConfiguration(), eda.pcb_Drc.getNetByNetRules(),
        eda.pcb_PrimitiveRegion.getAll(), eda.pcb_Drc.getRegionRules()]);
      if (!Array.isArray(assignments) || !config?.config || !pairs || typeof pairs !== 'object' || Array.isArray(pairs) ||
          !Object.values(pairs).every(list => Array.isArray(list) && !list.length) || !Array.isArray(regions) || regions.length ||
          !Array.isArray(regionRules) || regionRules.length) return null;
      return {assignments, signature:JSON.stringify([assignments,config,pairs])};
    } catch { return null; }
  };
  const initial = await snapshot();
  if (!initial || initial.assignments.length !== names.length) return {fallback:true};
  const byName = new Map(), groups = new Map();
  // Only the direct assignment schema captured from the editor is eligible.
  const fields = new Set(['type','name','targetNet','Safe Spacing','Copper Safe Spacing','Plane Safe Spacing',
    'Track','Net Length Range','Net Length Tolerance','Blind/Buried Via','Via Size','Plane Zone','Copper Zone',
    'Solder Mask Expansion','Paste Mask Expansion','Creepage Distance']);
  for (const assignment of initial.assignments) {
    if (assignment?.type !== 'net' || typeof assignment.name !== 'string' || byName.has(assignment.name) ||
        assignment.targetNet != null || typeof assignment['Safe Spacing'] !== 'string' || !assignment['Safe Spacing'].trim() ||
        !Object.entries(assignment).every(([key,v]) => fields.has(key) && (v === null || typeof v === 'string'))) return {fallback:true};
    byName.set(assignment.name,assignment);
  }
  for (const name of names) {
    const assignment = byName.get(name);
    if (!assignment) return {fallback:true};
    if (name === net) continue;
    const key = JSON.stringify(Object.keys(assignment).filter(k => k !== 'name').sort().map(k => [k,assignment[k]]));
    if (!groups.has(key)) groups.set(key, {names:[], reference:assignment['Safe Spacing']});
    groups.get(key).names.push(name);
  }
  if (groups.size > maxGroups) return {fallback:true};
  const rows = [];
  for (const group of groups.values()) {
    if (Date.now() >= until) return {expired:true};
    const name = group.names[0];
    const rule = await external.chatElectra.inspectNetRules({boardId,net:name});
    const row = summarize(rule,boardId,name);
    if (!row || rule.assignments[0].scope !== 'net' || rule.assignments[0].name !== name ||
        row.spacing.reference !== group.reference) return {boardId,unresolved:name};
    rows.push({row,names:group.names});
  }
  const final = await snapshot();
  if (await focused() !== tab || !final || final.signature !== initial.signature) return {changed:true};
  return {boardId,groups:rows};
}
const groupedRuleCode = `return await (${readDirectGroups.toString()})(__CLI__.args, (${foreignClearance.toString()}));`;

export async function scanBoardNetRules(invoke, board, net, targetClearance) {
  const { boardId } = board;
  const count = board.counts?.nets;
  const incomplete = () => unsupported('incomplete-net-list', { observedNets:count });
  if (!Number.isSafeInteger(count) || count < 1) return incomplete();
  const names = [], foreignSpacing = [];
  let pages = 0, checked = 0, clearanceMil = targetClearance;
  const budget = reason => ({status:'budget-exhausted', reason, observedNets:count, checkedForeignNets:checked,
    maxNets:MAX_RULE_SCAN_NETS, timeLimitMs:RULE_SCAN_MS});
  if (count > MAX_RULE_SCAN_NETS) return budget('net-rule-scan-limit');

  const end = performance.now() + RULE_SCAN_MS;
  const expired = Symbol('rule-scan-timeout');
  let timer;
  const watchdog = new Promise(resolve => { timer = setTimeout(() => resolve(expired), RULE_SCAN_MS); });
  const call = (code,args) => Promise.race([invoke(code,args),watchdog]);
  const unresolved = name => unsupported('unresolved-foreign-net-clearance',{objectNet:name});
  try {
    let page = board;
    for (;;) {
      const offset = names.length;
      // The first page is the already-bound board read. Continuations must
      // explicitly acknowledge the requested offset, even for older clients.
      if (page.boardId !== boardId || page.projectId !== board.projectId || page.unit !== 'mil' ||
          page.counts?.nets !== count || (pages ? page.offset !== offset : (page.offset ?? 0) !== 0) ||
          !Array.isArray(page.nets) || !page.nets.length || page.nets.length > NET_PAGE_LIMIT ||
          (pages && page.nets.length !== Math.min(NET_PAGE_LIMIT,count-offset))) return incomplete();
      for (const name of page.nets) {
        if (typeof name !== 'string' || !name.trim() || (names.length && name <= names.at(-1))) return incomplete();
        names.push(name);
      }
      pages++;
      if (names.length > count || page.netsTruncated !== (names.length < count)) return incomplete();
      if (names.length === count) break;
      page = await call('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId,offset:names.length,limit:NET_PAGE_LIMIT});
      if (page === expired || performance.now() >= end) return budget('net-rule-scan-timeout');
      if (!page) return incomplete();
    }
    if (!names.includes(net)) return incomplete();
    const foreign = names.filter(name => name !== net);
    if (count >= MIN_GROUPED_NETS && board.projectId) {
      const result = await call(groupedRuleCode,{boardId,projectId:board.projectId,names,net,
        remainingMs:Math.ceil(end-performance.now()),maxGroups:RULE_BATCH_SIZE});
      if (result === expired || result?.expired || performance.now() >= end) return budget('net-rule-scan-timeout');
      if (result?.changed) return unsupported('source-rules-changed-during-scan');
      if (!result?.fallback) {
        if (result?.boardId !== boardId) return incomplete();
        if (foreign.includes(result.unresolved)) return unresolved(result.unresolved);
        if (!Array.isArray(result.groups) || !result.groups.length) return incomplete();
        const members = new Map();
        for (const {row,names:group} of result.groups) {
          if (!Array.isArray(group) || !row || row.net !== group[0] || !row.spacing?.reference || !row.table ||
              !Number.isFinite(row.clearanceMil) || row.clearanceMil < 0) return incomplete();
          for (const name of group) {
            if (members.has(name)) return incomplete();
            members.set(name,row);
          }
        }
        if (members.size !== foreign.length) return incomplete();
        for (const name of foreign) {
          const row = members.get(name);
          if (!row) return incomplete();
          if (row.clearanceMil > targetClearance) foreignSpacing.push({...row,net:name});
          clearanceMil=Math.max(clearanceMil,row.clearanceMil);
        }
        return {clearanceMil,foreignSpacing,netScan:{nets:count,pages,checkedForeignNets:members.size,
          strategy:'identical-direct-assignments',inspectedRepresentatives:result.groups.length}};
      }
    }
    // Preserve the low-latency single calls on small boards.
    const size = foreign.length < RULE_BATCH_SIZE ? 1 : RULE_BATCH_SIZE;
    for (let offset=0; offset<foreign.length; offset+=size) {
      const chunk = foreign.slice(offset,offset+size);
      const remainingMs = Math.ceil(end-performance.now());
      if (remainingMs <= 0) return budget('net-rule-scan-timeout');
      let rows;
      if (size === 1) {
        const result = await call('return await external.chatElectra.inspectNetRules(__CLI__.args);',{boardId,net:chunk[0]});
        if (result===expired || performance.now()>=end) return budget('net-rule-scan-timeout');
        rows = [foreignClearance(result,boardId,chunk[0])];
      } else {
        if (!board.projectId) return incomplete();
        const result = await call(batchRuleCode,{boardId,projectId:board.projectId,names:chunk,remainingMs});
        if (result===expired || result?.expired===true || performance.now()>=end) return budget('net-rule-scan-timeout');
        if (result?.boardId!==boardId) return incomplete();
        if (chunk.includes(result.unresolved)) return unresolved(result.unresolved);
        rows = result.rows;
      }
      if (!Array.isArray(rows) || rows.length!==chunk.length) return incomplete();
      for (const [i,row] of rows.entries()) {
        if (row?.net!==chunk[i] || !Number.isFinite(row.clearanceMil) || row.clearanceMil<0 || !row.spacing || !row.table) return unresolved(chunk[i]);
        checked++;
        if (row.clearanceMil>targetClearance) foreignSpacing.push(row);
        clearanceMil=Math.max(clearanceMil,row.clearanceMil);
      }
    }
    return {clearanceMil,foreignSpacing,netScan:{nets:count,pages,checkedForeignNets:checked}};
  } finally {
    clearTimeout(timer);
  }
}
