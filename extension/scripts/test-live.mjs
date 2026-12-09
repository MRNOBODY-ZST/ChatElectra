import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs, promisify } from 'node:util';
import JSZip from 'jszip';

const exec = promisify(execFile);
const root = fileURLToPath(new URL('../', import.meta.url));
const { values } = parseArgs({ options: {
  cli: { type: 'string', default: 'lceda-pro' },
  routing: { type: 'boolean', default: false },
  help: { type: 'boolean', short: 'h' },
} });

if (values.help) {
  console.log('node scripts/test-live.mjs [--cli <lceda-pro>] [--routing]\n新建临时 PCB 和独立隐藏会话，从 .eext 加载编译入口，检查官方 MCP、工程接口和 DRC。\n--routing 追加一次实际副本布线，核实飞线、铜线、锁定对象和源板。');
  process.exit(0);
}

// Native CLI uses a JSON envelope even for many nonzero exit codes.
async function cli(...args) {
  let stdout;
  try {
    ({ stdout } = await exec(values.cli, args, { windowsHide: true, timeout: 65000, maxBuffer: 8 * 1024 * 1024 }));
  } catch (error) {
    if (!error.stdout?.trim()) throw error;
    stdout = error.stdout;
  }
  const result = JSON.parse(stdout.trim());
  if (result.ok !== true) throw new Error(`${result.error?.code}: ${result.error?.message}`);
  return result.value;
}

// Self-authored folder project: two copper layers, a rectangular outline and no
// source design. Generate new identities each run, even with parallel test processes.
async function fixture(dir) {
  const id = () => randomBytes(8).toString('hex');
  const boardId = id(), pcbId = id(), owner = randomBytes(16).toString('hex');
  const title = 'ChatElectraLive', pcbName = 'Probe', version = Date.now();
  const pcb = { uuid: pcbId, title: pcbName, board: boardId, parent_uuid: '', source: '', version: String(version), updateTime: version };
  const schId = id(), sheetId = id(), schName = 'Schematic1';
  const timestamp = new Date(version).toISOString().slice(0, 19).replace('T', ' ');
  const project = {
    name: title, owner_uuid: owner, creator_uuid: owner, modifier_uuid: owner,
    created_at: timestamp, updated_at: timestamp, content: '', archive: false, cbb_project: 0, thumb: '', block_symbol_attrs_groups: {},
    format: 'folder', pcb_count: 1, ticket: 1, g_ticket: 1, boards: [], branch_uuid: '', default_sheet: '',
    profile: { boards: { [boardId]: { uuid: boardId, title: 'Board1', zIndex: 1 } },
      schematics: { [schId]: { uuid: schId, name: schName, board: boardId, source: '', version: String(version), updateTime: version } },
      sheets: { [sheetId]: { uuid: sheetId, title: 'P1', schematic_uuid: schId, zIndex: 1, source: '', version: String(version), updateTime: version } },
      pcbs: { [pcbId]: pcb }, panels: {}, blockSymbols: {},
      owner: { uuid: owner }, simSchematics: {}, simulations: {} },
    config: { defaultSheet: '', settings: {} },
  };
  const atom = (head, data) => JSON.stringify(head) + '||' + JSON.stringify(data) + '|';
  const docHead = (docType, uuid) => atom({ type: 'DOCHEAD', ticket: 1 },
    { docType, client: id(), uuid, updateTime: version, version: String(version), editVersion: '2.3.0', user: {} });
  const lines = [
    docHead('PCB', pcbId),
    atom({ type: 'META', ticket: 2, id: 'META' }, { title: pcbName, board: boardId, parent: '', source: '', zIndex: null }),
    atom({ type: 'POLY', ticket: 3, id: id() }, { partitionId: '', groupId: 0, netName: '', layerId: 11, width: 10,
      path: ['R', 0, 1000, 1000, 1000, 0, 0], locked: false, zIndex: -1, polyType: 'BOARD_OUTLINE' }),
  ];
  const projectPath = path.join(dir, title + '.eprj3');
  await mkdir(path.join(dir, 'pcb'));
  // The native folder-project copy path needs a board with its schematic hierarchy.
  const sch = path.join(dir, 'sch', schName);
  await mkdir(sch, { recursive: true });
  await writeFile(path.join(sch, schName + '.ecfg'), docHead('SCH', schId) + '\n' +
    atom({ type: 'META', ticket: 2, id: 'META' }, { title: schName, source: '', board: boardId, zIndex: null }) + '\n');
  await writeFile(path.join(sch, schName + '.evar'), '');
  await writeFile(path.join(sch, 'P1.esch2'), docHead('SCH_PAGE', sheetId) + '\n' +
    atom({ type: 'META', ticket: 2, id: 'META' }, { title: 'P1', schematic: schId, source: '', zIndex: 1 }) + '\n');
  await writeFile(projectPath, JSON.stringify(project));
  await writeFile(path.join(dir, 'pcb', pcbName + '.epcb2'), lines.join('\n') + '\n');
  return { projectPath, pcbId };
}

async function verifyCopyRouting(invoke, bridge, sourceId) {
  const netName = 'CE_ROUTE';
  await invoke(`
    const { boardId, netName } = __CLI__.args;
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong setup board');
    for (const [number, x] of [['P1', 100], ['P2', 800]]) {
      await eda.pcb_PrimitivePad.create(1, number, x, 500, 0, ['ELLIPSE', 70, 70], netName, null, 0, 0, 0, false, 0);
    }
    if (!await eda.pcb_Document.save()) throw Error('fixture save failed');
    return true;
  `, { boardId: sourceId, netName });
  const boardIds = () => invoke("return (await eda.dmt_Pcb.getAllPcbsInfo()).map(p => p.uuid).sort();");
  const originalBoards = await boardIds();
  assert.deepEqual(originalBoards, [sourceId]);
  async function readFixture(boardId) {
    return invoke(`
      const { boardId, netName } = __CLI__.args;
      if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong readback board');
      const lines = (await eda.pcb_PrimitiveLine.getAll()).map(l => ({
        id: l.getState_PrimitiveId(), net: l.getState_Net(), layer: l.getState_Layer(),
        start: [l.getState_StartX(), l.getState_StartY()], end: [l.getState_EndX(), l.getState_EndY()],
        width: l.getState_LineWidth(), locked: l.getState_PrimitiveLock(),
      })).sort((a, b) => a.id.localeCompare(b.id));
      const pads = (await eda.pcb_PrimitivePad.getAll()).map(p => ({
        id: p.getState_PrimitiveId(), number: p.getState_PadNumber(), net: p.getState_Net(),
        position: [p.getState_X(), p.getState_Y()], layer: p.getState_Layer(), shape: p.getState_Pad(),
      })).sort((a,b) => a.number.localeCompare(b.number));
      const rats = await eda.pcb_Document.getRatlines({net: netName, limit: 10});
      if (rats.hasMore) throw Error('unexpected excess ratlines');
      return {lines, pads, ratlines: rats.items.length};
    `, { boardId, netName });
  }
  async function focusSource() {
    await invoke(`
      const tab = await eda.dmt_EditorControl.openDocument(__CLI__.args.sourceId);
      if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 15000)) throw Error('source failed to reopen');
      return true;
    `, { sourceId });
  }
  // copyPcb duplicates the saved PCB. A new edit on an existing net must
  // stop the job before the router runs, even though both net names still match.
  await invoke(`
    const current = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (current?.uuid !== __CLI__.args.sourceId) throw Error('wrong edit board');
    const [line] = await eda.pcb_PrimitiveLine.getAll('PROBE_B');
    const changed = await eda.pcb_PrimitiveLine.modify(line.getState_PrimitiveId(), { endY: 215 });
    if (changed?.getState_EndY() !== 215) throw Error('unsaved edit was not applied');
    return true;
  `, { sourceId });
  const pending = await readFixture(sourceId);
  const refused = await bridge('routeCopy', { boardId: sourceId, nets: [netName], requestId: 'unsaved-' + sourceId });
  assert.equal(refused.error?.code, 'COPY_DIFFERS', JSON.stringify(refused));
  assert.equal(refused.state, 'failed');
  assert.equal(refused.jobId, undefined);
  assert.ok(refused.copyId && refused.copyId !== sourceId);
  await focusSource();
  assert.deepEqual(await readFixture(sourceId), pending, 'failed request lost the source edit');
  assert.equal(await invoke('return await eda.pcb_Document.save();'), true);
  const original = await readFixture(sourceId);
  assert.equal(original.ratlines, 1);
  assert.equal(original.pads.length, 2);
  assert.ok(original.pads.every(p => p.net === netName));
  assert.equal(original.lines.length, 2);
  assert.ok(original.lines.every(l => l.net !== netName));
  assert.ok(original.lines.some(l => l.locked));
  const request = { boardId: sourceId, requestId: 'live-' + sourceId, nets: [netName] };
  let job = await bridge('routeCopy', request);
  assert.ok(job.copyId && job.copyId !== sourceId && job.jobId, JSON.stringify(job));
  const deadline = Date.now() + 45000;
  while (['submitted', 'queued', 'running'].includes(job.state) && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 200));
    job = await bridge('routeStatus', { jobId: job.jobId });
  }
  assert.equal(job.state, 'completed', JSON.stringify(job));
  assert.equal(job.verified, false);
  const copy = await readFixture(job.copyId);
  assert.equal(copy.ratlines, 0);
  const targetLines = copy.lines.filter(l => l.net === netName);
  assert.ok(targetLines.length >= 1, 'router did not create target copper');
  assert.deepEqual(copy.lines.filter(l => l.net !== netName), original.lines, 'protected geometry changed');
  assert.deepEqual(copy.pads, original.pads, 'fixture endpoints changed on the copy');
  const again = await bridge('routeCopy', request);
  assert.equal(again.jobId, job.jobId);
  assert.equal(again.copyId, job.copyId);
  assert.deepEqual(await boardIds(), [...originalBoards, refused.copyId, job.copyId].sort(), 'duplicate copy');
  await invoke(`
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.copyId) throw Error('wrong copy before save');
    if (!await eda.pcb_Document.save()) throw Error('copy save failed');
    return true;
  `, { copyId: job.copyId });
  await focusSource();
  assert.deepEqual(await readFixture(sourceId), original, 'source PCB changed');
  return {
    state: job.state, sourceRatlines: original.ratlines, copyRatlines: copy.ratlines,
    newTargetLines: targetLines.length, protectedLines: original.lines.length,
    lockedLines: original.lines.filter(l => l.locked).length, sourceGeometryUnchanged: true,
    unsavedEdit: 'COPY_DIFFERS', refusedCopyRetained: true, additionalCopiesOnRetry: 0,
  };
}

async function exercise(dir, session, pcbId, bundle, version, report) {
  const script = path.join(dir, 'invoke.js');
  async function invoke(code, args = {}) {
    await writeFile(script, code);
    return cli('invoke', '--session', session, '--code-file', script, '--args', JSON.stringify(args), '--timeout', '45000');
  }
  async function bridge(name, args = {}) {
    return invoke(`return await external.chatElectra.${name}(__CLI__.args);`, args);
  }
  // openDocument can return no tab while the folder project imports.
  const setup = await invoke(`
    const id = __CLI__.args.pcbId;
    let tab;
    for (let i = 0; i < 40 && !tab; i++) {
      tab = await eda.dmt_EditorControl.openDocument(id);
      if (!tab) await new Promise(r => setTimeout(r, 350));
    }
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 15000)) throw Error('fixture tab not ready');
    const current = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (current?.uuid !== id || current.tabId !== tab) throw Error('fixture board identity mismatch');
    const a = await eda.pcb_PrimitiveLine.create('PROBE_A', 1, 100, 100, 300, 100, 8, true);
    await eda.pcb_PrimitiveLine.create('PROBE_B', 1, 200, 80, 200, 200, 8, false);
    await eda.pcb_Document.save();
    const selected = a.getState_PrimitiveId();
    await eda.pcb_SelectControl.doSelectPrimitives([selected]);
    return {selected};
  `, { pcbId });

  // Execute the compiled archive entry in the editor's command space. This
  // exercises its registration and host APIs independently of GUI installation.
  await invoke(bundle + '\nedaEsbuildExportName.activate(); return true;');
  const info = await bridge('bridgeInfo');
  assert.equal(info.version, version);
  assert.equal(info.protocolVersion, 1);
  for (const name of ['inspectBoard', 'inspectSelection', 'inspectNet', 'locateObject', 'runDrc', 'routeCopy']) {
    assert.ok(info.tools.includes(name), 'bridge did not register ' + name);
  }
  const help = await invoke("return await eda.sys_Help.help('external', 'chatElectra', 'inspectNet');");
  assert.equal(help.title, 'inspectNet');
  report.hostVersion = info.hostVersion;
  report.registeredTools = info.tools;
  const board = await bridge('inspectBoard', { boardId: pcbId });
  assert.equal(board.boardId, pcbId);
  assert.equal(board.unit, 'mil');
  assert.equal(board.counts.tracks, 2);
  assert.equal(board.counts.copperLayers, 2);
  assert.deepEqual(board.nets, ['PROBE_A', 'PROBE_B']);
  report.board = board.counts;
  const net = await bridge('inspectNet', { boardId: pcbId, net: 'PROBE_A' });
  assert.equal(net.traces.lines, 1);
  assert.equal(net.net, 'PROBE_A');
  assert.ok(net.geometry.items.some(item => item.primitiveId === setup.selected));
  const located = await bridge('locateObject', { boardId: pcbId, id: setup.selected });
  assert.equal(located.located, true);
  const selection = await bridge('inspectSelection', { boardId: pcbId });
  assert.ok(selection.items.some(item => item.id === setup.selected && item.locked));
  const drc = await bridge('runDrc', { boardId: pcbId });
  assert.equal(drc.state, 'failed', 'crossed unlike nets must fail DRC');
  assert.equal(drc.failedItems, 0, 'host did not complete all checks');
  assert.ok(drc.totalCount > 0 && drc.violations.length > 0);
  report.drc = { state: drc.state, violations: drc.totalCount };
  const args = [path.join(root, 'scripts/smoke-mcp.mjs'), '--cli', values.cli, '--session', session, '--board', pcbId];
  let mcp;
  try {
    const { stdout } = await exec(process.execPath, args, { windowsHide: true, timeout: 65000 });
    mcp = JSON.parse(stdout);
  } catch (error) {
    throw new Error('MCP smoke: ' + (error.stdout?.trim() || error.stderr?.trim() || error.message));
  }
  assert.equal(mcp.ok, true, mcp.error);
  assert.equal(mcp.board.boardId, pcbId);
  report.mcp = mcp.milliseconds;
  if (values.routing) report.routing = await verifyCopyRouting(invoke, bridge, pcbId);
}

async function main(report) {
  const pkg = JSON.parse(await readFile(path.join(root, 'package.json'), 'utf8'));
  const eext = path.join(root, 'build', `${pkg.name}-${pkg.version}.eext`);
  const archive = await JSZip.loadAsync(await readFile(eext));
  const manifest = JSON.parse(await archive.file('extension.json').async('string'));
  assert.equal(manifest.version, pkg.version);
  const bundle = await archive.file(manifest.entry.replace(/^\.\//, '') + '.js').async('string');
  const dir = await mkdtemp(path.join(tmpdir(), 'chatelectra-live-'));
  let session;
  try {
    const { projectPath, pcbId } = await fixture(dir);
    const opened = await cli('open', '--path', projectPath, '--headless', 'true');
    assert.equal(opened.headless, true);
    assert.equal(path.resolve(opened.path), projectPath);
    assert.equal(typeof opened.sessionId, 'string');
    assert.ok(opened.sessionId);
    session = opened.sessionId;
    await exercise(dir, session, pcbId, bundle, manifest.version, report);
  } finally {
    // Destroy only the hidden session returned from opening our own temp file.
    if (session) {
      const closed = await cli('session', 'close', '--session', session, '--destroy', 'true');
      assert.equal(closed.sessionId, session);
      assert.equal(closed.status, 'closed');
    }
    await rm(dir, { recursive: true, force: true, maxRetries: 3 });
  }
}

const report = { ok: false, mode: 'packaged-entry-in-hidden-editor' };
try {
  await main(report);
  report.ok = true;
} catch (error) {
  report.error = error.message;
  process.exitCode = 1;
}
console.log(JSON.stringify(report, null, 2));
