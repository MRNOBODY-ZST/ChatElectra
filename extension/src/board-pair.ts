import { BoardAccessError } from './board-context';

export type BoardPair = {
  projectId: string;
  boardName: string;
  pcbId: string;
  schematicId: string;
  pageIds: string[];
};

function named(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function available(condition: unknown, detail: string): asserts condition {
  if (!condition) throw new BoardAccessError('BOARD_PAIR_UNAVAILABLE', detail);
}

function consistent(condition: unknown, detail: string): asserts condition {
  if (!condition) throw new BoardAccessError('BOARD_PAIR_AMBIGUOUS', detail);
}

function pageIds(schematic: IDMT_SchematicItem): string[] {
  available(Array.isArray(schematic.page) && schematic.page.length, '未读到原理图的图页清单。');
  const ids = schematic.page.map(page => {
    available(named(page?.uuid) && named(page.parentSchematicUuid), '原理图图页缺少标识或父原理图。');
    consistent(page.parentSchematicUuid === schematic.uuid, '图页反查的父原理图与当前原理图不符。');
    return page.uuid;
  });
  consistent(new Set(ids).size === ids.length, '原理图内出现重复的图页标识。');
  return ids.sort();
}

/** The caller waits for the project tree. These lookups neither open tabs nor change documents. */
export async function readBoardPair(api: EDA, projectId: string, pcbId: string): Promise<BoardPair> {
  if (!named(projectId) || !named(pcbId)) throw new BoardAccessError('INVALID_INPUT', '需要工程 UUID 和 PCB UUID。');
  try {
    const [pcb, boards, schematics] = await Promise.all([
      api.dmt_Pcb.getPcbInfo(pcbId), api.dmt_Board.getAllBoardsInfo(), api.dmt_Schematic.getAllSchematicsInfo(),
    ]);
    available(pcb && named(pcb.uuid) && named(pcb.parentProjectUuid) &&
      Array.isArray(boards) && Array.isArray(schematics), '未读到 PCB 详情或完整工程目录。');
    consistent(pcb.uuid === pcbId && pcb.parentProjectUuid === projectId, 'PCB 标识或所属工程与请求不符。');
    available(boards.every(b => named(b?.name) && named(b.parentProjectUuid) &&
      named(b.pcb?.uuid) && named(b.schematic?.uuid)), '工程 Board 目录缺少名称或子文档标识。');
    consistent(boards.every(b => b.parentProjectUuid === projectId), 'Board 目录包含其他工程的记录。');
    available(schematics.every(s => named(s?.uuid) && named(s.parentProjectUuid) && Array.isArray(s.page)),
      '工程原理图目录缺少标识或图页列表。');
    consistent(schematics.every(s => s.parentProjectUuid === projectId), '原理图目录包含其他工程的记录。');
    const owners = boards.filter(b => b.pcb.uuid === pcbId);
    if (pcb.parentBoardName == null && !owners.length) {
      // An empty/stale Board list while schematics still name parents cannot prove detachment.
      const names = new Map(boards.map(b => [b.schematic.uuid, b.name]));
      consistent(schematics.every(s => (s.parentBoardName ?? undefined) === names.get(s.uuid)),
        '原理图声明的父 Board 与 Board 目录不一致，无法确定 PCB 是否游离。');
      throw new BoardAccessError('BOARD_PAIR_DETACHED', '该 PCB 没有所属 Board，工程 Board 目录也没有收录该 PCB。');
    }
    consistent(named(pcb.parentBoardName) && owners.length === 1 && owners[0].name === pcb.parentBoardName,
      'PCB 的父 Board 与工程目录中的归属不一致或不唯一。');
    const board = owners[0];
    const boardName = board.name, schematicId = board.schematic.uuid;
    consistent(boards.filter(b => b.name === boardName).length === 1 &&
      boards.filter(b => b.schematic.uuid === schematicId).length === 1, 'Board 名称或原理图同时对应多项 Board。');
    for (const child of [board.pcb, board.schematic]) {
      available(named(child.parentProjectUuid), 'Board 子文档缺少所属工程标识。');
      consistent(child.parentProjectUuid === projectId &&
        (child.parentBoardName === undefined || child.parentBoardName === boardName), 'Board 子文档的归属与目录冲突。');
    }
    const listed = schematics.filter(s => s.uuid === schematicId);
    available(listed.length, '工程原理图目录尚未出现 Board 下的原理图。');
    consistent(listed.length === 1 && listed[0].parentBoardName === boardName &&
      schematics.filter(s => s.parentBoardName === boardName).length === 1, '原理图目录与 Board 不能双向唯一对应。');

    const detail = await api.dmt_Schematic.getSchematicInfo(schematicId);
    available(detail && named(detail.uuid) && named(detail.parentProjectUuid), '未读到 Board 下的原理图详情。');
    consistent(detail.uuid === schematicId && detail.parentProjectUuid === projectId &&
      detail.parentBoardName === boardName, '原理图详情与 Board 的工程或父子关系冲突。');
    const pages = pageIds(detail);
    for (const treeEntry of [listed[0], board.schematic]) {
      const treePages = pageIds(treeEntry);
      consistent(treePages.length === pages.length && treePages.every((id, index) => id === pages[index]),
        '原理图详情与工程树列出的图页不同。');
    }
    const documents = new Set([pcbId, schematicId, ...pages]);
    consistent(documents.size === pages.length + 2 &&
      boards.every(b => b === board || (!documents.has(b.pcb.uuid) && !documents.has(b.schematic.uuid))),
      'PCB、原理图或图页标识与其他文档重复。');
    for (const other of schematics.filter(s => s.uuid !== schematicId)) {
      available(other.page.every(p => named(p?.uuid)), '其他原理图存在无标识的图页，无法排除重复。');
      consistent(!documents.has(other.uuid) && other.page.every(p => !documents.has(p.uuid)),
        '相同的文档或图页标识出现在不同原理图下。');
    }
    return { projectId, boardName, pcbId, schematicId, pageIds: pages };
  } catch (error) {
    if (error instanceof BoardAccessError) throw error;
    throw new BoardAccessError('BOARD_PAIR_UNAVAILABLE', '宿主未能读全工程的 Board 与原理图目录。');
  }
}
