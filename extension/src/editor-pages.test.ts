import { describe, expect, it, vi } from 'vitest';
import { listEditorPages, openPcbPreview, switchEditorPage } from './editor-pages';

function fixture() {
  const project = { uuid: 'prj' };
  const pcb = { uuid: 'pcb', name: 'Main', parentProjectUuid: 'prj', parentBoardName: 'Board' };
  const sch = { uuid: 'sch', name: 'Inputs', parentProjectUuid: 'prj', parentBoardName: 'Board',
    page: ['s1', 's2'].map(uuid => ({ uuid, name: 'Sheet', parentSchematicUuid: 'sch' })) };
  const item = (tabId: string, documentType: number) => ({ tabId, documentType, title: 'Same', data: { pid: documentType >= 12 ? undefined : 'prj', private: 'ignored' } });
  const left = [item('pcb@prj', 3), item('library', 2)];
  const right = [item('s1@prj', 1)];
  const tree = { id: 'main', children: [{ id: 'a', tabs: left }, { id: 'b', tabs: right }] };
  let focus: IDMT_EditorDocumentItem | undefined;
  function select(tabId: string) {
    const tab = [...left, ...right].find(t => t.tabId === tabId);
    focus = tab && { tabId, documentType: tab.documentType, uuid: tabId.split('@')[0],
      parentProjectUuid: tab.documentType < 10 ? project.uuid : undefined };
    return !!tab;
  }
  select('pcb@prj');
  const control = {
    getSplitScreenTree: vi.fn(async () => tree),
    activateDocument: vi.fn(async (tabId: string) => select(tabId)),
    waitForDocumentReady: vi.fn(async (tabId: string) => focus?.tabId === tabId),
    openDocument: vi.fn(async (uuid: string) => {
      const tabId = uuid + '@prj';
      right.push(item(tabId, 1));
      return tabId;
    }),
    openPcb2DPreview: vi.fn(async (id: string) => {
      const tabId = '3d-' + id;
      right.push(item(tabId, 12));
      return tabId;
    }),
    openPcb3DPreview: vi.fn(async (id: string) => {
      const tabId = '2d-' + id;
      right.push(item(tabId, 15));
      return tabId;
    })
  };
  const getCurrentDocumentInfo = vi.fn(async () => focus);
  const api = {
    dmt_Project: { getCurrentProjectInfo: vi.fn(async () => project), waitForReady: vi.fn(async () => true) },
    dmt_Board: { getAllBoardsInfo: async () => [] },
    dmt_Pcb: { getAllPcbsInfo: async () => [pcb] },
    dmt_Schematic: { getAllSchematicsInfo: async () => [sch] },
    dmt_EditorControl: control,
    dmt_SelectControl: { getCurrentDocumentInfo }
  } as unknown as EDA;
  const go = (request: Record<string, unknown>) => switchEditorPage(api, {projectId: 'prj', ...request});
  const preview = (mode: string) => openPcbPreview(api, {projectId: 'prj', boardId: 'pcb', mode});
  return { api, go, preview, project, control, select, left, right, getCurrentDocumentInfo };
}

describe('editor page inventory', () => {
  it('joins split tabs with the project tree by ID and excludes foreign, unverified and library tabs', async () => {
    const { api, left, right, control } = fixture();
    left.push({ ...left[0], tabId: 'tab_page1', documentType: -1 }, { ...left[0], tabId: 'pcb@other' });
    right.push({ ...right[0], tabId: 's2@prj', data: {pid: 'other', private: 'ignored'} });
    const result = await listEditorPages(api);
    expect(result.pages.map(p => p.documentId)).toEqual(['pcb', 's1', 's2']);
    expect(result.pages[2].schematicId).toEqual('sch');
    expect(result.tabs).toEqual([
      {tabId: 'pcb@prj', title: 'Same', documentType: 3, documentId: 'pcb', splitScreenId: 'a'},
      {tabId: 's1@prj', title: 'Same', documentType: 1, documentId: 's1', splitScreenId: 'b'}
    ]);
    expect(result.ignoredTabCount).toBe(4);
    expect(result.active).toEqual(result.tabs[0]);
    expect(control.openDocument).not.toHaveBeenCalled();
    expect(control.activateDocument).not.toHaveBeenCalled();
  });

  it('rejects an ambiguous split tree and inconsistent focused document', async () => {
    const { api, left, right, getCurrentDocumentInfo } = fixture();
    left.push(right[0]);
    await expect(listEditorPages(api)).rejects.toMatchObject({code: 'EDITOR_TABS_UNAVAILABLE'});
    left.pop();
    getCurrentDocumentInfo.mockResolvedValueOnce({uuid: 'pcb', tabId: 'pcb@prj', parentProjectUuid: 'prj', documentType: 1});
    await expect(listEditorPages(api)).rejects.toMatchObject({code: 'DOCUMENT_CHANGED'});
  });
});

describe('editor page switching', () => {
  it('opens a page UUID from the project home, activates before waiting, and reuses open tabs', async () => {
    const { control, go, select } = fixture();
    select('home');
    await expect(go({direction: 'next'})).rejects.toMatchObject({code: 'NO_ACTIVE_PAGE'});
    expect((await go({documentId: 's2'})).active).toMatchObject({tabId: 's2@prj', documentId: 's2', documentType: 1});
    expect(control.openDocument).toHaveBeenCalledWith('s2');
    expect(control.activateDocument).toHaveBeenCalledBefore(control.waitForDocumentReady);
    expect((await go({documentId: 'pcb'})).active.documentType).toBe(3);
    expect((await go({tabId: 's2@prj'})).active.documentType).toBe(1);
    expect(control.openDocument).toHaveBeenCalledTimes(1);
  });

  it('cycles in split tree order, skipping unsupported tabs and wrapping in both directions', async () => {
    const { go } = fixture();
    for (const direction of ['next','previous']) {
      expect((await go({direction})).active.documentId).toBe('s1');
      expect((await go({direction})).active.documentId).toBe('pcb');
    }
  });

  it('rejects conflicting selectors, stale projects, hidden tabs and a schematic parent UUID before activation', async () => {
    const { go, control } = fixture();
    for (const bad of [{}, {direction:'forward'}, {tabId:' '}, {tabId:'s1@prj',documentId:'s1'}]) {
      await expect(go(bad)).rejects.toMatchObject({code:'INVALID_INPUT'});
    }
    await expect(go({projectId:'other',documentId:'pcb'})).rejects.toMatchObject({code:'PROJECT_CHANGED'});
    await expect(go({tabId:'library'})).rejects.toMatchObject({code:'TAB_NOT_IN_PROJECT'});
    await expect(go({documentId:'sch'})).rejects.toMatchObject({code:'DOCUMENT_NOT_IN_PROJECT'});
    expect(control.activateDocument).not.toHaveBeenCalled();
    expect(control.openDocument).not.toHaveBeenCalled();
  });

  it('checks actual focus and project after waiting, including activation failures', async () => {
    const { control, go, select, project } = fixture();
    control.activateDocument.mockResolvedValueOnce(false);
    await expect(go({documentId:'s1'})).rejects.toMatchObject({code:'DOCUMENT_NOT_READY'});
    expect(control.waitForDocumentReady).not.toHaveBeenCalled();
    control.waitForDocumentReady.mockResolvedValueOnce(false);
    await expect(go({tabId:'s1@prj'})).rejects.toMatchObject({code:'DOCUMENT_NOT_READY'});
    control.waitForDocumentReady.mockImplementationOnce(async () => select('pcb@prj'));
    await expect(go({tabId:'s1@prj'})).rejects.toMatchObject({code:'DOCUMENT_CHANGED'});
    control.waitForDocumentReady.mockImplementationOnce(async () => { project.uuid = 'other'; return true; });
    await expect(go({tabId:'s1@prj'})).rejects.toMatchObject({code:'PROJECT_CHANGED'});
  });
});

describe('PCB preview tabs', () => {
  it.each([['2d',12], ['3d',15]] as const)('reads back the actual %s preview and returns to the source by UUID', async (mode, type) => {
    const { preview, control, go } = fixture();
    const result = await preview(mode);
    expect(result.active).toMatchObject({ documentId: 'pcb', documentType: type });
    expect(result.sourceTabId).toBe('pcb@prj');
    expect(mode === '2d' ? control.openPcb2DPreview : control.openPcb3DPreview).toHaveBeenCalledWith('pcb@prj');
    expect((await go({documentId: 'pcb'})).active.tabId).toBe(result.sourceTabId);
    expect((await go({tabId: result.active.tabId})).active.documentType).toBe(type);
    expect(control.openDocument).not.toHaveBeenCalled();
  });

  it('rejects an invalid mode, wrong source and wrong returned document type', async () => {
    const { preview, control, select } = fixture();
    await expect(preview('bad')).rejects.toMatchObject({code:'INVALID_INPUT'});
    select('s1@prj');
    await expect(preview('3d')).rejects.toMatchObject({code:'NO_ACTIVE_PCB'});
    expect(control.openPcb3DPreview).not.toHaveBeenCalled();
    select('pcb@prj');
    control.openPcb3DPreview.mockResolvedValueOnce('pcb@prj');
    await expect(preview('3d')).rejects.toMatchObject({code:'DOCUMENT_CHANGED'});
  });
});
