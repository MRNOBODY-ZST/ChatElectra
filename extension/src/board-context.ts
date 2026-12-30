export class BoardAccessError extends Error {
  constructor(public readonly code: string, message: string) {
    super(message);
    this.name = 'BoardAccessError';
  }
}

export interface CanvasTarget { projectId: string; documentId: string }

export async function activeCanvas(api: EDA, target: CanvasTarget) {
  const project = await api.dmt_Project.getCurrentProjectInfo();
  const doc = await api.dmt_SelectControl.getCurrentDocumentInfo();
  if (!target.projectId || !target.documentId || project?.uuid !== target.projectId || !doc?.tabId ||
      doc.parentProjectUuid !== target.projectId || doc.uuid !== target.documentId || ![1, 3].includes(doc.documentType)) {
    throw Error('工程或 PCB / 原理图页不符');
  }
  return doc;
}

export function boardBounds(value: unknown, field: string): IPCB_BBox {
  const keys = ['left', 'right', 'bottom', 'top'] as const;
  const bounds = value as IPCB_BBox;
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).length !== 4 ||
      !keys.every(key => Object.hasOwn(value, key) && Number.isFinite(bounds[key])) ||
      bounds.left >= bounds.right || bounds.bottom >= bounds.top) {
    throw new BoardAccessError('INVALID_INPUT', field + ' 需要四个有限 mil 坐标，且 left < right、bottom < top。');
  }
  return bounds;
}

export async function activeBoard(api: EDA, expectedBoardId?: string) {
  const doc = await api.dmt_SelectControl.getCurrentDocumentInfo();
  // EDMT_EditorDocumentType.PCB is wire value 3. The editor SDK declares
  // ambient enums, but a CLI or iframe need not have a runtime enum binding.
  if (!doc?.uuid || !doc.tabId || doc.documentType !== 3) {
    throw new BoardAccessError('NO_ACTIVE_PCB', '请激活 PCB 标签。工程首页可先调用 listProjectBoards，再用 projectId 和 boardId 调用 openProjectBoard。');
  }
  if (expectedBoardId !== undefined && doc.uuid !== expectedBoardId) {
    throw new BoardAccessError('BOARD_CHANGED', '当前 PCB 与请求的工程不一致，请重新读取目标板。');
  }
  return doc;
}

export async function verifyFocus(api: EDA, original: IDMT_EditorDocumentItem) {
  const current = await activeBoard(api, original.uuid);
  if (current.parentProjectUuid !== original.parentProjectUuid || current.tabId !== original.tabId) {
    throw new BoardAccessError('BOARD_CHANGED', 'PCB 标签页或所属工程已变更，请重试。');
  }
}
