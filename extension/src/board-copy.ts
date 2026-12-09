import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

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

export async function canvasRecords(api: EDA): Promise<CanvasRecords> {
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
      if (pcbHeader || payload.docType !== 'PCB') throw new BoardAccessError('COPY_UNVERIFIABLE', 'PCB 文档头无效。');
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
