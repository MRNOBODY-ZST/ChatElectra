import { BoardAccessError } from './board-context';
import { listProjectBoards } from './project-navigation';

type Fields = Record<string, unknown>;
type Page = {
  documentId: string;
  documentType: 1 | 3;
  name: string;
  boardName: string | null;
  schematicId?: string;
};
type EditorTab = {
  tabId: string;
  splitScreenId: string;
  title: string;
  documentId: string;
  documentType: 1 | 3 | 12 | 15;
};

function required(fields: Fields, key: string) {
  const value = fields[key];
  if (typeof value !== 'string' || !value.trim()) throw new BoardAccessError('INVALID_INPUT', key + ' 须为非空字符串。');
  return value;
}

function readTabs(tree: IDMT_EditorSplitScreenItem | undefined, projectId: string, pages: Page[]) {
  const byId = new Map(pages.map(p => [p.documentId, p]));
  const seen = new Set<string>();
  const tabs: EditorTab[] = [];
  function visit(node: IDMT_EditorSplitScreenItem | undefined) {
    if (!node?.id || Array.isArray(node.children) === Array.isArray(node.tabs)) {
      throw new BoardAccessError('EDITOR_TABS_UNAVAILABLE', '宿主未返回完整的分屏与标签页目录。');
    }
    if (node.children) return node.children.forEach(visit);
    for (const item of node.tabs!) {
      const { tabId, documentType, title } = item;
      if (!tabId || seen.has(tabId)) {
        throw new BoardAccessError('EDITOR_TABS_UNAVAILABLE', '标签页标识缺失或重复，请重新读取。');
      }
      seen.add(tabId);
      if (documentType !== 1 && documentType !== 3 && documentType !== 12 && documentType !== 15) continue;
      // Pro 4.1.148 returns uuid@projectId and optional data.pid. The 2d-/3d-
      // preview prefixes are reversed in this build. Only the type tells us the view.
      const owner = (item as IDMT_EditorTabItem & {data?: {pid?: string}}).data?.pid;
      const [rawId, project, ...extra] = tabId.split('@');
      if (extra.length || (owner && owner !== projectId) || (project ?? owner) !== projectId) continue;
      const preview = documentType === 12 || documentType === 15;
      const documentId = preview ? rawId.replace(/^[23]d-/, '') : rawId;
      const page = byId.get(documentId);
      if (!page || page.documentType !== (preview ? 3 : documentType)) continue;
      tabs.push({ tabId, title, splitScreenId: node.id, documentId, documentType });
    }
  }
  visit(tree);
  return { tabs, ignoredTabCount: seen.size - tabs.length };
}

export async function listEditorPages(api: EDA, expected?: string) {
  const { projectId, projectName, pcbs, schematics } = await listProjectBoards(api, expected);
  const pages: Page[] = [
    ...pcbs.map(p => ({ documentId: p.boardId, documentType: 3 as const, name: p.name, boardName: p.boardName })),
    ...schematics.flatMap(s => s.pages.map(p => ({
      documentId: p.pageId, documentType: 1 as const, name: p.name, boardName: s.boardName, schematicId: s.schematicId
    })))
  ];
  const tree = await api.dmt_EditorControl.getSplitScreenTree();
  const { tabs, ignoredTabCount } = readTabs(tree, projectId, pages);
  const doc = await api.dmt_SelectControl.getCurrentDocumentInfo();
  const active = tabs.find(t => t.tabId === doc?.tabId) ?? null;
  if (doc?.parentProjectUuid && doc.parentProjectUuid !== projectId) {
    throw new BoardAccessError('PROJECT_CHANGED', '焦点文档与目标工程不一致，请重新读取。');
  }
  if (active && doc) {
    const preview = active.documentType === 12 || active.documentType === 15;
    if (active.documentType !== doc.documentType ||
        !(doc.uuid === active.documentId || (preview && doc.uuid === active.tabId.split('@')[0])) ||
        (!preview && doc.parentProjectUuid !== projectId)) {
      throw new BoardAccessError('DOCUMENT_CHANGED', '焦点文档与分屏标签页不一致，请重新读取。');
    }
  }
  return { projectId, projectName, pages, tabs, ignoredTabCount, active };
}

async function activate(api: EDA, projectId: string, tabId: string | undefined,
                        documentId: string, documentType: EditorTab['documentType']) {
  const control = api.dmt_EditorControl;
  // A lazy tab is not loaded until activated.
  if (!tabId || !await control.activateDocument(tabId) || !await control.waitForDocumentReady(tabId)) {
    throw new BoardAccessError('DOCUMENT_NOT_READY', '目标标签未打开、激活或就绪，请先重新读取当前标签。');
  }
  const { active } = await listEditorPages(api, projectId);
  if (!active || active.tabId !== tabId || active.documentId !== documentId || active.documentType !== documentType) {
    throw new BoardAccessError('DOCUMENT_CHANGED', '实际活动标签、文档或类型与目标不一致。');
  }
  return { projectId, active };
}

export async function switchEditorPage(api: EDA, fields: Fields) {
  const projectId = required(fields, 'projectId');
  const keys = ['documentId', 'tabId', 'direction'].filter(k => fields[k] !== undefined);
  if (keys.length !== 1) throw new BoardAccessError('INVALID_INPUT', 'documentId、tabId、direction 必须且只能指定一个。');
  const target = required(fields, keys[0]);
  if (keys[0] === 'direction' && target !== 'next' && target !== 'previous') {
    throw new BoardAccessError('INVALID_INPUT', 'direction 仅支持 next 或 previous。');
  }
  const { tabs, pages, active } = await listEditorPages(api, projectId);
  if (keys[0] === 'documentId') {
    const page = pages.find(p => p.documentId === target);
    if (!page) throw new BoardAccessError('DOCUMENT_NOT_IN_PROJECT', '请提供本工程的 PCB 或原理图图页 UUID。');
    const existing = tabs.find(t => t.documentId === target && t.documentType === page.documentType);
    const tabId = existing?.tabId ?? await api.dmt_EditorControl.openDocument(target);
    return activate(api, projectId, tabId, target, page.documentType);
  }
  let tab: EditorTab | undefined;
  if (keys[0] === 'direction') {
    if (!active) throw new BoardAccessError('NO_ACTIVE_PAGE', '请先用 documentId 或 tabId 激活一个本工程的标签页。');
    const step = target === 'next' ? 1 : -1;
    tab = tabs[(tabs.indexOf(active) + step + tabs.length) % tabs.length];
  } else {
    tab = tabs.find(t => t.tabId === target);
  }
  if (!tab) throw new BoardAccessError('TAB_NOT_IN_PROJECT', '未找到本工程中可核对的目标标签，请重新读取。');
  return activate(api, projectId, tab.tabId, tab.documentId, tab.documentType);
}

export async function openPcbPreview(api: EDA, fields: Fields) {
  const projectId = required(fields, 'projectId');
  const boardId = required(fields, 'boardId');
  const mode = required(fields, 'mode');
  if (mode !== '2d' && mode !== '3d') throw new BoardAccessError('INVALID_INPUT', 'mode 仅支持 2d 或 3d。');
  const { active } = await listEditorPages(api, projectId);
  if (!active || active.documentType !== 3 || active.documentId !== boardId) {
    throw new BoardAccessError('NO_ACTIVE_PCB', '请先用 switchEditorPage 激活目标 PCB 的编辑标签。');
  }
  const control = api.dmt_EditorControl;
  const tabId = mode === '2d' ? await control.openPcb2DPreview(active.tabId) : await control.openPcb3DPreview(active.tabId);
  const result = await activate(api, projectId, tabId, boardId, mode === '2d' ? 12 : 15);
  return { ...result, boardId, mode, sourceTabId: active.tabId };
}
