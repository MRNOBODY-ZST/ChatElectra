import { activeBoard, BoardAccessError } from './board-context';

async function tree(api: EDA) {
  const [boards, pcbs, schematics] = await Promise.all([
    api.dmt_Board.getAllBoardsInfo(), api.dmt_Pcb.getAllPcbsInfo(), api.dmt_Schematic.getAllSchematicsInfo()
  ]);
  if (![boards, pcbs, schematics].every(Array.isArray)) {
    throw new BoardAccessError('PROJECT_TREE_UNAVAILABLE', '宿主未返回完整的工程目录。');
  }
  return { boards, pcbs, schematics };
}

async function currentProject(api: EDA, expected?: string) {
  const project = await api.dmt_Project.getCurrentProjectInfo();
  let id = project?.uuid;
  if (!id) {
    // The SDK can lack a last-focused document on the project start page. The
    // current project's document collections retain their parent project UUID.
    const { boards, pcbs, schematics } = await tree(api);
    const owners = new Set([...boards, ...pcbs, ...schematics].map(d => d.parentProjectUuid));
    if (owners.size === 1) id = [...owners][0];
  }
  if (!id) throw new BoardAccessError('NO_PROJECT', '无法确认当前工程，请先打开目标工程。');
  if (expected !== undefined && expected !== id) {
    throw new BoardAccessError('PROJECT_CHANGED', '当前工程 UUID 与请求不一致。');
  }
  return { projectId: id, projectName: project?.friendlyName || project?.name || null };
}

async function readyProject(api: EDA, expected?: string) {
  const project = await currentProject(api, expected);
  if (!await api.dmt_Project.waitForReady(project.projectId)) {
    throw new BoardAccessError('PROJECT_NOT_READY', '工程目录尚未就绪，请重试。');
  }
  return project;
}

export async function listProjectBoards(api: EDA, expected?: string) {
  const project = await readyProject(api, expected);
  const { boards, pcbs, schematics } = await tree(api);
  const { projectId } = project;
  if (schematics.some(s => !Array.isArray(s.page))) {
    throw new BoardAccessError('PROJECT_TREE_UNAVAILABLE', '宿主尚未返回原理图的图页目录，请重试。');
  }
  const docIds = [...pcbs, ...schematics].map(d => d.uuid);
  const pageIds = schematics.flatMap(s => s.page.map(p => p.uuid));
  const allIds = [...docIds, ...pageIds];
  if ([...boards, ...pcbs, ...schematics].some(d => d.parentProjectUuid !== projectId) ||
      schematics.some(s => s.page.some(p => p.parentSchematicUuid !== s.uuid)) ||
      allIds.some(id => !id) || new Set(allIds).size !== allIds.length) {
    throw new BoardAccessError('PROJECT_TREE_UNAVAILABLE', '工程目录中的文档标识或父级不一致，请重试。');
  }
  const pcbIds = new Set(pcbs.map(p => p.uuid));
  const schIds = new Set(schematics.map(s => s.uuid));
  if (boards.some(b => (b.pcb && (b.pcb.parentProjectUuid !== projectId || !pcbIds.has(b.pcb.uuid))) ||
                        (b.schematic && (b.schematic.parentProjectUuid !== projectId || !schIds.has(b.schematic.uuid))))) {
    throw new BoardAccessError('PROJECT_TREE_UNAVAILABLE', 'Board 引用的图纸未出现在当前工程目录中，请重试。');
  }
  await currentProject(api, projectId);
  return {
    ...project,
    boards: boards.map(b => ({ name: b.name, boardId: b.pcb?.uuid ?? null, schematicId: b.schematic?.uuid ?? null })),
    pcbs: pcbs.map(p => ({ boardId: p.uuid, name: p.name, boardName: p.parentBoardName ?? null })),
    schematics: schematics.map(s => ({
      schematicId: s.uuid, name: s.name, boardName: s.parentBoardName ?? null,
      pages: s.page.map(p => ({ pageId: p.uuid, name: p.name }))
    }))
  };
}

export async function openProjectBoard(api: EDA, projectId: string, boardId: string) {
  await readyProject(api, projectId);
  const pcb = await api.dmt_Pcb.getPcbInfo(boardId);
  if (!pcb || pcb.uuid !== boardId || pcb.parentProjectUuid !== projectId) {
    throw new BoardAccessError('PCB_NOT_IN_PROJECT', '该 PCB UUID 不在指定工程中。');
  }
  await currentProject(api, projectId);
  const tabId = await api.dmt_EditorControl.openDocument(boardId);
  if (!tabId || !await api.dmt_EditorControl.waitForDocumentReady(tabId)) {
    throw new BoardAccessError('BOARD_NOT_READY', '宿主未能打开目标 PCB 或标签页尚未就绪。');
  }
  await currentProject(api, projectId);
  if (!await api.dmt_EditorControl.activateDocument(tabId)) {
    throw new BoardAccessError('BOARD_NOT_READY', '宿主未能激活目标 PCB 标签页。');
  }
  const doc = await activeBoard(api, boardId);
  if (doc.tabId !== tabId || doc.parentProjectUuid !== projectId) {
    throw new BoardAccessError('BOARD_CHANGED', '活动 PCB 标签或工程与打开请求不一致。');
  }
  return { projectId, boardId: doc.uuid, tabId: doc.tabId, documentType: doc.documentType };
}
