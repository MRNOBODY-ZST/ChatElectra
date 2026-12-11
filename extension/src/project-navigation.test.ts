import { describe, expect, it, vi } from 'vitest';
import { registerBridge } from './index';

function fixture() {
  const methods = new Map<string, (args?: unknown) => Promise<unknown>>();
  const project = { uuid: 'prj', friendlyName: 'Main project' };
  const p = { uuid: 'pcb', name: 'Main PCB', parentProjectUuid: 'prj', parentBoardName: 'Main' };
  const loose = { uuid: 'loose', name: 'Standalone', parentProjectUuid: 'prj' };
  const sch = { uuid: 'sch', name: 'Power', parentProjectUuid: 'prj', parentBoardName: 'Main',
    page: [{ uuid: 'page1', name: 'Input', parentSchematicUuid: 'sch' }] };
  const boards: {name: string; parentProjectUuid: string; pcb?: typeof p; schematic?: typeof sch}[] = [
    { name: 'Main', parentProjectUuid: 'prj', pcb: p, schematic: sch }
  ];
  const list = { boards,
    pcbs: [p, loose], schematics: [sch] };
  let active: { uuid: string; tabId: string; parentProjectUuid: string; documentType: number } | undefined;
  const api = {
    sys_ExternalApi: { register: (_: string, name: string, fn: (args?: unknown) => Promise<unknown>) => methods.set(name, fn) },
    sys_Environment: { getEditorCurrentVersion: () => '4.1.128' },
    dmt_Project: { getCurrentProjectInfo: vi.fn(async (): Promise<typeof project | undefined> => project),
      waitForReady: vi.fn(async () => true) },
    dmt_Board: { getAllBoardsInfo: vi.fn(async () => list.boards) },
    dmt_Schematic: { getAllSchematicsInfo: vi.fn(async () => list.schematics) },
    dmt_Pcb: { getAllPcbsInfo: vi.fn(async () => list.pcbs), getPcbInfo: vi.fn(async (id: string) => list.pcbs.find(x => x.uuid === id)) },
    dmt_EditorControl: { openDocument: vi.fn(async (id: string) => id + '-tab'), waitForDocumentReady: vi.fn(async () => true),
      activateDocument: vi.fn(async (tabId: string) => { active = { uuid: tabId.slice(0, -4), tabId, parentProjectUuid: 'prj', documentType: 3 }; return true; }) },
    dmt_SelectControl: { getCurrentDocumentInfo: vi.fn(async () => active) }
  };
  registerBridge(api as unknown as EDA);
  return { api, list, methods, inventory: methods.get('listProjectBoards')!, open: methods.get('openProjectBoard')!,
    request: { projectId: 'prj', boardId: 'pcb' } };
}

describe('project navigation via the external bridge', () => {
  it('discovers both calls and lists detached PCBs and real pages without opening a tab', async () => {
    const { api, methods, inventory } = fixture();
    expect(await methods.get('bridgeInfo')!()).toMatchObject({tools: expect.arrayContaining(['listProjectBoards','openProjectBoard'])});
    expect(await inventory()).toEqual({ projectId: 'prj', projectName: 'Main project',
      boards: [{ name: 'Main', boardId: 'pcb', schematicId: 'sch' }],
      pcbs: [{ name: 'Main PCB', boardId: 'pcb', boardName: 'Main' }, { name: 'Standalone', boardId: 'loose', boardName: null }],
      schematics: [{ name: 'Power', schematicId: 'sch', boardName: 'Main', pages: [{ pageId: 'page1', name: 'Input' }] }]
    });
    expect(api.dmt_EditorControl.openDocument).not.toHaveBeenCalled();
    expect(api.dmt_SelectControl.getCurrentDocumentInfo).not.toHaveBeenCalled();
  });

  it('uses a unique tree owner on the project start page with no focused drawing', async () => {
    const { api, list, inventory, open, request } = fixture();
    api.dmt_Project.getCurrentProjectInfo.mockResolvedValue(undefined);
    delete list.boards[0].pcb;
    expect(await inventory()).toMatchObject({projectId:'prj', boards:[{boardId:null,schematicId:'sch'}]});
    expect(await open(request)).toEqual({projectId:'prj',boardId:'pcb',tabId:'pcb-tab',documentType:3});
    expect(api.dmt_EditorControl.activateDocument).toHaveBeenCalledWith('pcb-tab');
  });

  it('returns empty lists for a known empty project, and requires a confirmed owner when it cannot identify one', async () => {
    const { api, list, inventory } = fixture();
    list.boards.length = list.pcbs.length = list.schematics.length = 0;
    expect(await inventory()).toMatchObject({projectId:'prj',boards:[],pcbs:[],schematics:[]});
    api.dmt_Project.getCurrentProjectInfo.mockResolvedValue(undefined);
    await expect(inventory()).rejects.toThrow('NO_PROJECT');
  });

  it('rejects stale or ambiguous identity before opening', async () => {
    const { api, list, open, request, inventory } = fixture();
    await expect(open({boardId:'pcb'})).rejects.toThrow('projectId');
    await expect(open({...request,projectId:'another'})).rejects.toThrow('PROJECT_CHANGED');
    await expect(open({...request,boardId:'page1'})).rejects.toThrow('PCB_NOT_IN_PROJECT');
    api.dmt_Project.getCurrentProjectInfo.mockResolvedValueOnce({uuid:'prj',friendlyName:'Main'})
      .mockResolvedValueOnce({uuid:'changed',friendlyName:'Other'});
    await expect(open(request)).rejects.toThrow('PROJECT_CHANGED');
    list.schematics[0].page[0].parentSchematicUuid = 'other';
    await expect(inventory()).rejects.toThrow('PROJECT_TREE_UNAVAILABLE');
    expect(api.dmt_EditorControl.openDocument).not.toHaveBeenCalled();
  });

  it('requires a ready, activated PCB tab with exact document, project and tab identities', async () => {
    const { api, open, request } = fixture();
    api.dmt_EditorControl.waitForDocumentReady.mockResolvedValueOnce(false);
    await expect(open(request)).rejects.toThrow('BOARD_NOT_READY');
    expect(api.dmt_EditorControl.activateDocument).not.toHaveBeenCalled();
    api.dmt_EditorControl.activateDocument.mockResolvedValueOnce(false);
    await expect(open(request)).rejects.toThrow('BOARD_NOT_READY');
    const ok = {uuid:'pcb',tabId:'pcb-tab',parentProjectUuid:'prj',documentType:3};
    for (const wrong of [{uuid:'other'}, {parentProjectUuid:'other'}, {tabId:'other'}, {documentType:1}]) {
      api.dmt_SelectControl.getCurrentDocumentInfo.mockResolvedValueOnce({...ok, ...wrong});
      await expect(open(request)).rejects.toThrow(/BOARD_CHANGED|NO_ACTIVE_PCB/);
    }
  });
});
