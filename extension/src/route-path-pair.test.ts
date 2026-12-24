import { describe, expect, it, vi } from 'vitest';
import { createBoardWriteGate } from './board-copy';
import { createPathWriter } from './route-path';

const projectId = 'project';
const request = { boardId: 'pcb-a', requestId: 'draw-1', net: 'BUTTON', layer: 2, widthMil: 5,
  points: [{ x: 0, y: 6 }, { x: 48, y: 6 }] };
const whole = { ...request, copyScope: 'board-with-schematic' };
const base = '{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"META","id":"guard"}||{"locked":true}|';
const copper = { netName: 'BUTTON', layerId: 2, startX: 0, startY: 6, endX: 48, endY: 6, width: 5, locked: false };
const nativeLine = {
  getState_PrimitiveId: () => 'added', getState_StartX: () => copper.startX, getState_StartY: () => copper.startY,
  getState_EndX: () => copper.endX, getState_EndY: () => copper.endY, getState_LineWidth: () => copper.width,
  getState_Net: () => copper.netName, getState_Layer: () => copper.layerId,
};

function board(name: string, suffix: string) {
  const parent = { parentBoardName: name as string | undefined, parentProjectUuid: projectId };
  return { name, parentProjectUuid: projectId, pcb: { ...parent, uuid: 'pcb-' + suffix },
    schematic: { ...parent, uuid: 'sch-' + suffix,
      page: [{ uuid: 'page-' + suffix, parentSchematicUuid: 'sch-' + suffix }] } };
}

function fixture() {
  const source = board('Key Gle', 'a'), copy = board('Key Gle_1', 'b');
  const boards = [source];
  const state = { focus: source.pcb.uuid, tracks: new Set<string>(), saved: [] as string[] };
  const copyBoard = vi.fn(async (_name: string) => { boards.push(copy); return copy.name; });
  const copyPcb = vi.fn(async (_id: string) => copy.pcb.uuid);
  const getAllBoardsInfo = vi.fn(async () => boards);
  const getAllSchematicsInfo = vi.fn(async () => boards.map(b => b.schematic));
  const getSchematicInfo = vi.fn(async (id: string) => boards.find(b => b.schematic.uuid === id)?.schematic);
  const getPcbInfo = vi.fn(async (id: string) => [source, copy].find(b => b.pcb.uuid === id)?.pcb);
  const openDocument = vi.fn(async (id: string) => { state.focus = id; return 'tab-' + id; });
  const create = vi.fn(async (..._args: unknown[]) => { state.tracks.add(state.focus); return nativeLine; });
  const save = vi.fn(async () => { state.saved.push(state.focus); return true; });
  const getDocumentSource = vi.fn(async () => state.tracks.has(state.focus)
    ? base + '\n{"type":"LINE","id":"added"}||' + JSON.stringify(copper) + '|' : base);
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: async () => ({ uuid: state.focus, documentType: 3,
      tabId: 'tab-' + state.focus, parentProjectUuid: projectId }) },
    dmt_Project: { waitForReady: async () => true },
    dmt_Board: { copyBoard, getAllBoardsInfo }, dmt_Pcb: { copyPcb, getPcbInfo },
    dmt_Schematic: { getAllSchematicsInfo, getSchematicInfo },
    dmt_EditorControl: { openDocument, waitForDocumentReady: async () => true },
    sys_FileManager: { getDocumentSource },
    pcb_Net: { getNet: async (net: string) => ({ net }) },
    pcb_Layer: { getAllLayers: async () => [{ type: 'SIGNAL', id: 2, layerStatus: 1, locked: false }] },
    pcb_PrimitiveLine: { create, getAll: async () => state.tracks.has(state.focus) ? [nativeLine] : [] },
    pcb_Document: { save },
  };
  const { routePathCopy: route } = createPathWriter(api as unknown as EDA, createBoardWriteGate());
  return { route, source, copy, boards, state, copyPcb, copyBoard, getAllBoardsInfo, getAllSchematicsInfo,
    getSchematicInfo, getPcbInfo, openDocument, getDocumentSource, create, save };
}

describe('routePathCopy with schematic ownership', () => {
  it('waits for the copied schematic pages without cloning a second Board', async () => {
    const f = fixture();
    let firstCopyRead = true;
    f.getSchematicInfo.mockImplementation(async id => {
      const sch = f.boards.find(b => b.schematic.uuid === id)?.schematic;
      if (sch === f.copy.schematic && firstCopyRead) {
        firstCopyRead = false;
        return { ...sch, page: [] };
      }
      return sch;
    });
    expect(await f.route(whole)).toMatchObject({ state: 'completed', saved: true, copyPair: { pageIds: ['page-b'] } });
    expect(f.copyBoard).toHaveBeenCalledOnce();
    expect(f.create).toHaveBeenCalledOnce();
  });
  it('saves the copper on the independent paired PCB and returns both complete Board identities', async () => {
    const f = fixture();
    const [first, replay] = await Promise.all([f.route(whole), f.route(whole)]);
    expect(first).toMatchObject({ state: 'completed', saved: true, geometryVerified: true, protectedRecordsVerified: true,
      verified: false, copyScope: 'board-with-schematic', copyBoardName: 'Key Gle_1', copyId: 'pcb-b',
      sourcePair: { projectId, boardName: 'Key Gle', pcbId: 'pcb-a', schematicId: 'sch-a', pageIds: ['page-a'] },
      copyPair: { projectId, boardName: 'Key Gle_1', pcbId: 'pcb-b', schematicId: 'sch-b', pageIds: ['page-b'] },
      segments: [{ id: 'added', start: request.points[0], end: request.points[1] }] });
    expect(replay).toEqual(first);
    expect(f.copyBoard).toHaveBeenCalledExactlyOnceWith('Key Gle');
    expect(f.copyPcb).not.toHaveBeenCalled();
    expect(f.create).toHaveBeenCalledExactlyOnceWith('BUTTON', 2, 0, 6, 48, 6, 5, false);
    expect([...f.state.tracks]).toEqual(['pcb-b']);
    expect(f.state.saved).toEqual(['pcb-b']);
    expect(first.savedDesignSha256).toMatch(/^[0-9a-f]{64}$/);
    expect(f.getDocumentSource.mock.invocationCallOrder.at(-1)).toBeGreaterThan(f.save.mock.invocationCallOrder[0]);
  });

  it('withholds the paired digest when the saved canvas belongs to another document', async () => {
    const f = fixture();
    f.save.mockImplementationOnce(async () => {
      f.getDocumentSource.mockResolvedValueOnce(base.replace('"PCB"', '"PCB","uuid":"pcb-a"') +
        '\n{"type":"LINE","id":"added"}||' + JSON.stringify(copper) + '|');
      return true;
    });
    const result = await f.route(whole);
    expect(result).toMatchObject({ state: 'partial', saved: true, copyId: 'pcb-b', error: { code: 'COPY_UNVERIFIABLE' } });
    expect(result.savedDesignSha256).toBeUndefined();
    expect(f.save).toHaveBeenCalledOnce();
  });

  it('does not save edits made while the schematic pair was being checked', async () => {
    const f = fixture();
    f.getSchematicInfo.mockImplementation(async id => {
      if (f.state.tracks.has('pcb-b')) f.getDocumentSource.mockResolvedValue(base);
      return f.boards.find(b => b.schematic.uuid === id)?.schematic;
    });
    expect(await f.route(whole)).toMatchObject({ state: 'partial', copyId: 'pcb-b', saved: false,
      geometryVerified: false, protectedRecordsVerified: false,
      error: { code: 'PROTECTED_RECORD_CHANGED' } });
    expect(f.save).not.toHaveBeenCalled();
  });

  it('preserves the default PCB-only path and rejects a new copy scope under a used request ID', async () => {
    const f = fixture();
    const pending = f.route(request);
    expect(() => f.route(whole)).toThrow(expect.objectContaining({ code: 'REQUEST_CONFLICT' }));
    expect(await pending).toMatchObject({ state: 'completed', saved: true, copyScope: 'pcb-only' });
    expect(await f.route({ ...request, copyScope: 'pcb-only' })).toEqual(await pending);
    expect(f.copyPcb).toHaveBeenCalledExactlyOnceWith('pcb-a');
    for (const call of [f.copyBoard, f.getAllBoardsInfo, f.getAllSchematicsInfo, f.getSchematicInfo]) {
      expect(call).not.toHaveBeenCalled();
    }
  });

  it('retains the allocated Board name and suppresses duplicate creation when its PCB is still missing', async () => {
    const f = fixture();
    f.copyBoard.mockResolvedValueOnce(f.copy.name);
    const first = await f.route(whole);
    expect(first).toMatchObject({ state: 'partial', saved: false, copyBoardName: f.copy.name,
      error: { code: 'BOARD_COPY_MISMATCH' } });
    expect(first.copyId).toBeUndefined();
    expect(first.copyPair).toBeUndefined();
    expect(await f.route(whole)).toEqual(first);
    expect(f.copyBoard).toHaveBeenCalledOnce();
    expect(f.openDocument).not.toHaveBeenCalled();
    expect(f.create).not.toHaveBeenCalled();
  });

  it('does not allocate any document when the source Board ownership is uncertain', async () => {
    const f = fixture();
    f.source.pcb.parentBoardName = undefined;
    expect(await f.route(whole)).toMatchObject({ state: 'failed', saved: false, error: { code: 'BOARD_PAIR_AMBIGUOUS' } });
    expect(f.copyBoard).not.toHaveBeenCalled();
    expect(f.copyPcb).not.toHaveBeenCalled();
    expect(f.create).not.toHaveBeenCalled();
  });

  it('does not write when the source still looks paired but its page identity changed during copying', async () => {
    const f = fixture();
    f.copyBoard.mockImplementationOnce(async () => {
      f.source.schematic.page[0].uuid = 'unexpected-replacement';
      f.boards.push(f.copy);
      return f.copy.name;
    });
    expect(await f.route(whole)).toMatchObject({ state: 'partial', copyId: 'pcb-b', saved: false,
      sourcePair: { pageIds: ['page-a'] }, error: { code: 'BOARD_PAIR_CHANGED' } });
    expect(f.openDocument).not.toHaveBeenCalled();
    expect(f.create).not.toHaveBeenCalled();
    expect(f.save).not.toHaveBeenCalled();
  });

  it.each(['schematic', 'page'])('rejects a Board whose new PCB aliases the source %s', async which => {
    const f = fixture();
    if (which === 'schematic') {
      f.copy.schematic.uuid = f.source.schematic.uuid;
      f.copy.schematic.page[0].parentSchematicUuid = f.source.schematic.uuid;
    } else {
      f.copy.schematic.page[0].uuid = f.source.schematic.page[0].uuid;
    }
    const result = await f.route(whole);
    expect(result).toMatchObject({ state: 'partial', copyBoardName: 'Key Gle_1', copyId: 'pcb-b', saved: false });
    expect(['BOARD_PAIR_AMBIGUOUS', 'BOARD_COPY_MISMATCH']).toContain(result.error?.code);
    expect(result.copyPair).toBeUndefined();
    expect(f.create).not.toHaveBeenCalled();
    expect(f.save).not.toHaveBeenCalled();
  });

  it('preserves a user-selected third tab during pair verification and never opens the copy over it', async () => {
    const f = fixture();
    f.getPcbInfo.mockImplementation(async id => {
      if (f.boards.length > 1 && id === f.source.pcb.uuid) f.state.focus = 'user-selected';
      return [f.source, f.copy].find(b => b.pcb.uuid === id)?.pcb;
    });
    expect(await f.route(whole)).toMatchObject({ state: 'partial', saved: false, error: { code: 'BOARD_CHANGED' } });
    expect(f.state.focus).toBe('user-selected');
    expect(f.openDocument).not.toHaveBeenCalled();
    expect(f.create).not.toHaveBeenCalled();
  });
});
