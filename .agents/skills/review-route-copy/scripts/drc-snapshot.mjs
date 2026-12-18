import { open, readFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from '../../../../extension/scripts/official-mcp.mjs';
import { readProjectLinks } from '../../../../extension/scripts/project-schematic-links.mjs';

const format = 'chatelectra-drc-v1';
const present = value => typeof value === 'string' && value.trim().length > 0;
const count = value => Number.isSafeInteger(value) && value >= 0;

function fingerprint(row) {
  if (!row || ![row.ruleName, row.errorType, row.obj1Type].every(present) || typeof row.obj1 !== 'string' ||
      !Array.isArray(row.layerIds) || !row.layerIds.every(Number.isSafeInteger) ||
      !Number.isFinite(row.position?.x) || !Number.isFinite(row.position?.y) ||
      (row.obj2 !== undefined && typeof row.obj2 !== 'string') || (row.obj2 && !present(row.obj2Type)) ||
      (row.obj2Type !== undefined && typeof row.obj2Type !== 'string') ||
      ![row.clearance, row.minDistance].every(value => value === undefined || Number.isFinite(value))) {
    throw Error('DRC 违规记录缺少有效的类别、对象、位置或测量值。');
  }
  const objects = [[row.obj1Type, row.obj1]];
  // Whole-document checks (e.g. Import Changes) can carry only object types.
  if (row.obj2Type) objects.push([row.obj2Type, row.obj2 ?? '']);
  // The editor can swap the two objects or renumber globalIndex on a rerun.
  objects.sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b), 'en'));
  return JSON.stringify({ rule: row.ruleName, kind: row.errorType, layers: [...row.layerIds].sort((a,b) => a-b),
    objects, position: {x: row.position.x, y: row.position.y}, clearance: row.clearance, minDistance: row.minDistance });
}

export async function captureSnapshot(call, session, boardId, readRelations) {
  const info = await call('bridgeInfo', {});
  if (info.namespace !== 'chatElectra' || info.protocolVersion !== 1 || !info.tools?.includes('runDrc')) {
    throw Error('当前会话的 ChatElectra 接口不支持所需 DRC。');
  }
  const board = await call('inspectBoard', { boardId, limit: 1 });
  if (board.boardId !== boardId || ![board.projectId,board.hostVersion,info.version].every(present)) {
    throw Error('无法绑定 PCB、工程和工具版本。');
  }
  const captureRelations = async () => {
    try { return await readRelations(boardId, board.projectId); }
    catch (error) { return {error: String(error?.message || error)}; }
  };
  const initialLinks = readRelations ? await captureRelations() : undefined;
  const first = await call('runDrc', { boardId, limit: 100 });
  const { state, checkedAt, totalCount, failedItems, availableCount } = first;
  if (!['passed','failed','incomplete'].includes(state) || ![totalCount,failedItems,availableCount].every(count)) {
    throw Error('首次 DRC 响应无有效的状态或计数。');
  }
  let page = first;
  const violations = [];
  while (true) {
    if (page.boardId !== boardId || page.unit !== 'mil' || page.checkedAt !== checkedAt || page.state !== state ||
        page.totalCount !== totalCount || page.failedItems !== failedItems || page.availableCount !== availableCount ||
        !Array.isArray(page.violations) || page.offset !== violations.length || typeof page.truncated !== 'boolean') {
      throw Error('翻页期间 DRC 身份、总数或偏移改变，需重新取第一页。');
    }
    for (const row of page.violations) {
      fingerprint(row);
      violations.push(row);
    }
    if (!page.truncated) break;
    if (!count(checkedAt) || !page.violations.length || violations.length >= availableCount) {
      throw Error('缺少可续读的 DRC 报告时间戳或页。');
    }
    page = await call('runDrc', { boardId, limit: 100, expectedCheckedAt: checkedAt, offset: violations.length });
  }
  if (violations.length !== availableCount) throw Error('DRC 明细未读全。');
  const snapshot = { format, session, projectId: board.projectId, boardId, hostVersion: board.hostVersion, bridgeVersion: info.version,
    unit: 'mil', checkedAt, state, totalCount, availableCount, failedItems, violations };
  if (readRelations) snapshot.projectLinkWindow = {before:initialLinks, after:await captureRelations()};
  return snapshot;
}

function readRows(snapshot) {
  if (snapshot?.format !== format || ![snapshot.boardId,snapshot.projectId,snapshot.hostVersion,snapshot.bridgeVersion].every(present) ||
      snapshot.unit !== 'mil' || !Array.isArray(snapshot.violations)) throw Error('快照身份或格式无效。');
  const result = new Map();
  for (const row of snapshot.violations) {
    const key = fingerprint(row);
    result.set(key, (result.get(key) ?? 0) + 1);
  }
  return result;
}

function complete(snapshot) {
  return snapshot.failedItems === 0 && count(snapshot.totalCount) && snapshot.totalCount === snapshot.availableCount &&
    snapshot.totalCount === snapshot.violations.length && (snapshot.totalCount === 0 ? snapshot.state === 'passed' : snapshot.state === 'failed');
}

function subtract(a, b) {
  const rows = [];
  for (const [key, n] of a) {
    const delta = n - (b.get(key) ?? 0);
    if (delta > 0) rows.push({ ...JSON.parse(key), count: delta });
  }
  return rows;
}

export function compareSnapshots(before, after) {
  const source = readRows(before), copy = readRows(after);
  const ids = { sourceBoardId: before.boardId, copyBoardId: after.boardId };
  const reasons = [];
  if (before.boardId === after.boardId) reasons.push('identical-board-id');
  if (before.projectId !== after.projectId) reasons.push('different-projects');
  if (before.hostVersion !== after.hostVersion || before.bridgeVersion !== after.bridgeVersion) reasons.push('different-tool-version');
  if (!complete(before)) reasons.push('incomplete-source-drc');
  if (!complete(after)) reasons.push('incomplete-copy-drc');
  if (reasons.length) return { ...ids, status: 'inconclusive', reasons };
  const added = subtract(copy, source);
  return { ...ids, status: added.length ? 'new-drc' : 'no-new-drc',
    before: before.totalCount, remaining: after.totalCount, added, removed: subtract(source, copy) };
}

export function reviewSnapshots(before, after) {
  const drc = compareSnapshots(before, after);
  const summary = [before,after].map(({boardId,projectId,projectLinkWindow}) => ({boardId,projectId,projectLinkWindow}));
  const script = fileURLToPath(new URL('../../../../evaluation/drc_schematic_context.py', import.meta.url));
  const configured = process.env.CHATELECTRA_PYTHON;
  const verify = executable => spawnSync(executable, ['-B', script], {
    input:JSON.stringify(summary), encoding:'utf8', windowsHide:true, timeout:15000, maxBuffer:2*1024*1024,
  });
  let result = verify(configured || 'python');
  // A python3-only installation is common on macOS. Never hide a verifier
  // failure, a timeout, or a broken explicitly configured interpreter.
  if (!configured && result.error?.code === 'ENOENT') result = verify('python3');
  const context = result.status === 0 ? JSON.parse(result.stdout) : {
    source:{status:'unknown'}, copy:{status:'unknown'}, comparison:'unknown',
    reason:'schematic-context-verifier-unavailable', netlistConsistency:'unverified',
  };
  const isNetlistCheck = (rule, kind) => rule === 'Import Changes' && kind === 'Netlist Error';
  const countNetlistChecks = snapshot => snapshot.violations.filter(row=>isNetlistCheck(row.ruleName,row.errorType)).length;
  return {...drc, schematicContext:context, importChanges:{
    before:countNetlistChecks(before), after:countNetlistChecks(after),
    removed:(drc.removed || []).filter(row=>isNetlistCheck(row.rule,row.kind)), countAsRoutingRepair:false,
  }, comparisonScope:'reported-pcb-drc-fingerprints', copyLineage:'verify-against-write-receipt'};
}

async function main(args) {
  const [command, ...rest] = args;
  if (!command || command === '--help' || command === '-h') {
    console.log('drc-snapshot.mjs capture --session ID --board UUID --out new.json\ndrc-snapshot.mjs compare --before source.json --after copy.json');
    return;
  }
  if (!['compare','capture'].includes(command)) throw Error('请选择 capture 或 compare。');
  const keys = command === 'compare' ? ['before','after'] : ['session','board','out'];
  const { values } = parseArgs({ args: rest, options: Object.fromEntries(keys.map(k => [k, {type: 'string'}])) });
  if (!keys.every(k => present(values[k]))) throw Error('缺少 ' + keys.join(' / ') + ' 参数。');
  if (command === 'compare') {
    const files = await Promise.all([values.before,values.after].map(async file => JSON.parse(await readFile(file,'utf8'))));
    const comparison = reviewSnapshots(...files);
    console.log(JSON.stringify(comparison, null, 2));
    process.exitCode = comparison.status === 'no-new-drc' ? 0 : comparison.status === 'new-drc' ? 2 : 3;
    return;
  }
  const client = connect('lceda-pro', 120000);
  try {
    await initialize(client, 'chatelectra-review-route-copy');
    const invoke = (code,input) => invokeExternal(client, values.session, 120000, code, input);
    const call = (name,input) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);', input);
    const report = await captureSnapshot(call, values.session, values.board, (id,project)=>readProjectLinks(invoke,id,project));
    const file = await open(values.out, 'wx');
    try { await file.writeFile(JSON.stringify(report, null, 2) + '\n'); }
    finally { await file.close(); }
    console.log(JSON.stringify({ file: values.out, boardId: report.boardId, state: report.state, totalCount: report.totalCount }));
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main(process.argv.slice(2)).catch(error => { console.error(error.message); process.exitCode = 1; });
}
