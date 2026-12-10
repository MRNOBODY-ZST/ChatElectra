import { execFile } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';

const exec = promisify(execFile);

// Native CLI uses a JSON envelope even for many nonzero exit codes.
export async function runCli(executable, ...args) {
  let stdout;
  try {
    ({ stdout } = await exec(executable, args, { windowsHide: true, timeout: 65000, maxBuffer: 8 * 1024 * 1024 }));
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
export async function createFixtureProject(dir, pcbRecords = [], { widthMil = 1000, heightMil = 1000 } = {}) {
  if (![widthMil,heightMil].every(n => Number.isFinite(n) && n > 0)) throw Error('Fixture outline dimensions must be positive mil values');
  const id = () => randomBytes(8).toString('hex');
  const boardId = id(), pcbId = id(), owner = randomBytes(16).toString('hex');
  const title = 'ChatElectraLive-' + boardId, pcbName = 'Probe-' + pcbId, version = Date.now();
  const pcb = { uuid: pcbId, title: pcbName, board: boardId, parent_uuid: '', source: '', version: String(version), updateTime: version };
  const schId = id(), sheetId = id(), schName = 'Schematic-' + schId;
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
      path: ['R', 0, heightMil, widthMil, heightMil, 0, 0], locked: false, zIndex: -1, polyType: 'BOARD_OUTLINE' }),
    ...pcbRecords.map(({ type, recordId, payload }, i) => atom({ type, id: recordId ?? id(), ticket: i + 4 }, payload)),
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
