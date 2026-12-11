import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { readBoardPair, type BoardPair } from './board-pair';
import { sha256 } from 'js-sha256';

// Host write APIs operate on the active editor tab. Route and placement share
// one lease for this activation, including the lifetime of a submitted route.
export function createBoardWriteGate() {
  let owner: string | undefined;
  return {
    acquire(description: string) {
      if (owner !== undefined) throw new BoardAccessError('BOARD_WRITE_BUSY', '当前有进行中的 PCB 写操作：' + owner);
      owner = description;
      let released = false;
      return () => {
        if (!released) owner = undefined;
        released = true;
      };
    },
  };
}
export type BoardWriteGate = ReturnType<typeof createBoardWriteGate>;

const overlayIds = new Set(['0-DRC', '0-PROHIBITEDREGION', '0-BOARDSHAPE', '0-PARTITION']
  .map(name => JSON.stringify(['PRIMITIVE', name, 0])));

// copyPcb sometimes changes JSON object insertion order (e.g. component attrs).
// Array order is significant in native geometry and must be retained.
export function canonicalJson(value: unknown): string {
  return JSON.stringify(value, (_key, field) => {
    if (!field || typeof field !== 'object' || Array.isArray(field)) return field;
    return Object.fromEntries(Object.keys(field).sort().map(key => [key, field[key]]));
  });
}

export type CanvasRecords = Map<string, string>;

export function canvasDigest(records: CanvasRecords): string {
  return sha256(JSON.stringify([...records.keys()].sort().map(key => [key, records.get(key)])));
}

export async function canvasRecords(api: EDA, expectedBoardId?: string): Promise<CanvasRecords> {
  const text = await api.sys_FileManager.getDocumentSource();
  if (!text) throw new BoardAccessError('COPY_UNVERIFIABLE', '无法读取当前 PCB 的原生内容。');
  const records = new Map<string, string>();
  let pcbHeader = false;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const split = line.indexOf('||');
    if (split < 0) throw new BoardAccessError('COPY_UNVERIFIABLE', '当前 PCB 的记录格式不受支持。');
    const header = JSON.parse(line.slice(0, split));
    // The final record in a 4.1.128 canvas export can omit the trailing delimiter.
    const payload = JSON.parse(line.slice(split + 2, line.endsWith('|') ? -1 : undefined));
    if (header.type === 'DOCHEAD') {
      if (pcbHeader || payload.docType !== 'PCB' || (expectedBoardId && payload.uuid && payload.uuid !== expectedBoardId)) {
        throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 文档头或 UUID 与当前目标不符。');
      }
      pcbHeader = true;
      continue;
    }
    if (typeof header.type !== 'string' || header.id === undefined) {
      throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 记录缺少可匹配的身份。');
    }
    const { ticket: _ticket, ...identity } = header;
    const key = canonicalJson(identity);
    if (records.has(key)) throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 记录标识重复。');
    const id = typeof header.id === 'string' ? header.id : JSON.stringify(header.id);
    if (header.type === 'PRIMITIVE' && overlayIds.has(id) && payload?.display === true) delete payload.display;
    records.set(key, canonicalJson(payload));
  }
  if (!pcbHeader || !records.size) throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 快照不完整。');
  return records;
}

export function sameCanvas(left: CanvasRecords, right: CanvasRecords): boolean {
  if (left.size !== right.size) return false;
  for (const [key, payload] of left) if (right.get(key) !== payload) return false;
  return true;
}

// copyPcb clones the saved document even when the current editor has unsaved
// changes. Only return a writable tab if every native record matches.
export async function openVerifiedCopy(api: EDA, source: IDMT_EditorDocumentItem, original: CanvasRecords,
                                       onCreated: (id: string) => void) {
  if (!source.parentProjectUuid) throw new BoardAccessError('NO_PROJECT', '源 PCB 缺少工程标识。');
  await verifyFocus(api, source);
  const copyId = await api.dmt_Pcb.copyPcb(source.uuid);
  if (!copyId || copyId === source.uuid) throw new BoardAccessError('COPY_FAILED', '未获得独立的 PCB 副本标识。');
  onCreated(copyId);
  if (!await api.dmt_Project.waitForReady(source.parentProjectUuid)) {
    throw new BoardAccessError('COPY_NOT_READY', 'PCB 副本已创建，工程树尚未就绪。');
  }
  const copyInfo = await api.dmt_Pcb.getPcbInfo(copyId);
  if (copyInfo?.uuid !== copyId || copyInfo.parentProjectUuid !== source.parentProjectUuid) {
    throw new BoardAccessError('COPY_MISMATCH', 'PCB 副本的身份或所属工程不匹配。');
  }
  const focused = await activeBoard(api);
  if (focused.parentProjectUuid !== source.parentProjectUuid ||
      (focused.uuid !== copyId && (focused.uuid !== source.uuid || focused.tabId !== source.tabId))) {
    throw new BoardAccessError('BOARD_CHANGED', '等待副本就绪时活动 PCB 已改变。');
  }
  const tabId = await api.dmt_EditorControl.openDocument(copyId);
  if (!tabId || !await api.dmt_EditorControl.waitForDocumentReady(tabId)) {
    throw new BoardAccessError('COPY_NOT_READY', '副本标签页尚未就绪。');
  }
  const copy = await activeBoard(api, copyId);
  if (copy.tabId !== tabId || copy.parentProjectUuid !== source.parentProjectUuid) {
    throw new BoardAccessError('COPY_MISMATCH', '当前活动标签页不是本请求创建的 PCB 副本。');
  }
  const copied = await canvasRecords(api);
  await verifyFocus(api, copy);
  if (!sameCanvas(original, copied)) {
    throw new BoardAccessError('COPY_DIFFERS', '副本内容与源画布不一致。请核对并保存源 PCB，再以新 requestId 尝试。');
  }
  return copy;
}

export async function openVerifiedBoardCopy(api: EDA, source: IDMT_EditorDocumentItem, original: CanvasRecords,
                                            sourcePair: BoardPair, onBoard: (name: string) => void,
                                            onPcb: (id: string) => void, onPair: (pair: BoardPair) => void) {
  if (!source.parentProjectUuid) throw new BoardAccessError('NO_PROJECT', '源 PCB 缺少工程标识。');
  await verifyFocus(api, source);
  const copyName = await api.dmt_Board.copyBoard(sourcePair.boardName);
  if (!copyName || copyName === sourcePair.boardName) {
    throw new BoardAccessError('BOARD_COPY_FAILED', '宿主未创建独立的整板副本。');
  }
  onBoard(copyName);
  if (!await api.dmt_Project.waitForReady(source.parentProjectUuid)) {
    throw new BoardAccessError('COPY_NOT_READY', '整板副本已创建，工程树尚未就绪。');
  }
  const boards = await api.dmt_Board.getAllBoardsInfo();
  const matches = boards.filter(board => board.name === copyName && board.parentProjectUuid === source.parentProjectUuid);
  if (matches.length !== 1 || !matches[0].pcb?.uuid) {
    throw new BoardAccessError('BOARD_COPY_MISMATCH', '整板副本的 Board、PCB 或工程身份不唯一。');
  }
  const pcb = matches[0].pcb.uuid;
  if (pcb === sourcePair.pcbId) throw new BoardAccessError('BOARD_COPY_MISMATCH', '新 Board 引用了源 PCB。');
  onPcb(pcb);
  // A copied Board and its PCB appear in the tree before the copied schematic
  // pages become available. Retry only incomplete reads of this exact PCB.
  let pair: BoardPair;
  const deadline = Date.now() + 6500;
  for (;;) {
    try {
      pair = await readBoardPair(api, source.parentProjectUuid, pcb);
      break;
    } catch (error) {
      if (!(error instanceof BoardAccessError) || error.code !== 'BOARD_PAIR_UNAVAILABLE' || Date.now() >= deadline) throw error;
      await new Promise(resolve => setTimeout(resolve, 200));
    }
  }
  if (pair.boardName !== copyName || pair.pcbId === sourcePair.pcbId || pair.schematicId === sourcePair.schematicId ||
      pair.projectId !== sourcePair.projectId || pair.pageIds.length !== sourcePair.pageIds.length ||
      pair.pageIds.some(id => sourcePair.pageIds.includes(id))) {
    throw new BoardAccessError('BOARD_COPY_MISMATCH', '整板副本没有独立的 PCB 与原理图配对。');
  }
  onPair(pair);
  const focused = await activeBoard(api);
  if (focused.parentProjectUuid !== source.parentProjectUuid ||
      (focused.uuid !== pair.pcbId && (focused.uuid !== source.uuid || focused.tabId !== source.tabId))) {
    throw new BoardAccessError('BOARD_CHANGED', '等待整板副本就绪时活动 PCB 已改变。');
  }
  await verifyBoardCopyPairs(api, sourcePair, pair);
  await verifyFocus(api, focused);
  const tabId = await api.dmt_EditorControl.openDocument(pair.pcbId);
  if (!tabId || !await api.dmt_EditorControl.waitForDocumentReady(tabId)) {
    throw new BoardAccessError('COPY_NOT_READY', '整板副本的 PCB 标签页尚未就绪。');
  }
  const copy = await activeBoard(api, pair.pcbId);
  if (copy.tabId !== tabId || copy.parentProjectUuid !== source.parentProjectUuid) {
    throw new BoardAccessError('COPY_MISMATCH', '当前活动标签页不是本请求创建的整板 PCB 副本。');
  }
  const copied = await canvasRecords(api);
  await verifyFocus(api, copy);
  if (!sameCanvas(original, copied)) {
    throw new BoardAccessError('COPY_DIFFERS', '整板副本的 PCB 内容与源画布不一致。');
  }
  return copy;
}

export async function verifyBoardCopyPairs(api: EDA, source: BoardPair, copy: BoardPair) {
  for (const pair of [source, copy]) {
    const observed = await readBoardPair(api, pair.projectId, pair.pcbId);
    if (canonicalJson(observed) !== canonicalJson(pair)) {
      throw new BoardAccessError('BOARD_PAIR_CHANGED', '源板或整板副本的原理图配对在写入期间发生变化。');
    }
  }
}
