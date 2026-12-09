import { describe, expect, it, vi } from 'vitest';
import { createBoardWriteGate } from './board-copy';
import { createRoutePath } from './route-path';

function line(a: number, b: number, width = 8, net = 'SIG', layer = 1) {
  return { getState_PrimitiveId: () => 'line' + a, getState_StartX: () => a, getState_StartY: () => 0,
    getState_EndX: () => b, getState_EndY: () => 0, getState_LineWidth: () => width,
    getState_Net: () => net, getState_Layer: () => layer };
}
function fixture() {
  let focused = 'board';
  const doc = () => ({ uuid: focused, documentType: 3, tabId: focused + '-tab', parentProjectUuid: 'project' });
  const create = vi.fn().mockResolvedValue(line(0, 100));
  const getAll = vi.fn().mockResolvedValue([line(50, 0), line(50, 100)]);
  const copyPcb = vi.fn().mockResolvedValue('copy');
  const save = vi.fn().mockResolvedValue(true);
  const getDocumentSource = vi.fn().mockResolvedValue('{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"META","id":"a"}||{}|');
  const api = { dmt_SelectControl: { getCurrentDocumentInfo: async () => doc() },
    dmt_Project: { waitForReady: async () => true },
    dmt_Pcb: { copyPcb, getPcbInfo: async () => ({ uuid: 'copy', parentProjectUuid: 'project' }) },
    dmt_EditorControl: { openDocument: async () => { focused = 'copy'; return 'copy-tab'; }, waitForDocumentReady: async () => true },
    sys_FileManager: { getDocumentSource },
    pcb_Layer: { getAllLayers: async () => [{ type: 'SIGNAL', id: 1, layerStatus: 1, locked: false }] },
    pcb_Net: { getNet: async () => ({ net: 'SIG' }) }, pcb_PrimitiveLine: { create, getAll }, pcb_Document: { save } };
  const args = { boardId: 'board', requestId: 'r', net: 'SIG', layer: 1, widthMil: 8, points: [{ x: 0, y: 0 }, { x: 100, y: 0 }] };
  const gate = createBoardWriteGate();
  return { route: createRoutePath(api as unknown as EDA, gate), args, create, getAll, copyPcb, gate, save, getDocumentSource,
    switchTab: () => { focused = 'board'; } };
}

describe('routePathCopy', () => {
  it('accepts reversed and natively split geometry and deduplicates in flight', async () => {
    const { route, args, create, copyPcb } = fixture();
    const results = await Promise.all([route(args), route(args)]);
    expect(results[1]).toMatchObject({ copyId: 'copy', state: 'completed', geometryVerified: true, saved: true, verified: false });
    expect(copyPcb).toHaveBeenCalledTimes(1);
    expect(create).toHaveBeenCalledExactlyOnceWith('SIG', 1, 0, 0, 100, 0, 8, false);
    expect(() => route({ ...args, widthMil: 12 })).toThrow('requestId');
  });
  it.each([
    [line(0, 49), line(50, 100)], [line(0, 100, 9)], [line(0, 100, 8, 'other')],
    [line(0, 100, 8, 'SIG', 2)], [line(0, 0.1)],
  ].map(lines => ({ lines })))('reports unverified geometry on partial coverage or different copper', async ({ lines }) => {
    const { route, args, getAll } = fixture();
    getAll.mockResolvedValue(lines);
    expect(await route(args)).toMatchObject({ copyId: 'copy', state: 'partial', geometryVerified: false,
      error: { code: 'PATH_READBACK_MISMATCH' } });
  });
  it('stops before the next segment on focus change and never repeats an attempted write', async () => {
    const { route, args, create, switchTab } = fixture();
    create.mockImplementationOnce(async () => { switchTab(); return line(0, 100); });
    const request = { ...args, points: [...args.points, { x: 100, y: 120 }] };
    const first = await route(request);
    expect(first).toMatchObject({ state: 'partial', error: { code: 'BOARD_CHANGED' } });
    expect(first.segments).toHaveLength(1);
    expect(await route(request)).toEqual(first);
    expect(create).toHaveBeenCalledTimes(1);
  });
  it('checks points, net, enabled layer and cross-operation lease before copying', async () => {
    const { route, args, copyPcb, gate } = fixture();
    expect(() => route({ ...args, points: [] })).toThrow();
    expect(() => route({ ...args, points: [args.points[0], args.points[0]] })).toThrow();
    const release = gate.acquire('other');
    expect(() => route(args)).toThrow('进行中');
    release();
    expect(await route({ ...args, net: 'unknown' })).toMatchObject({ state: 'failed', error: { code: 'UNKNOWN_NET' } });
    expect(await route({ ...args, layer: 3, requestId: 'r2' })).toMatchObject({ state: 'failed', error: { code: 'INVALID_ROUTE_LAYER' } });
    expect(copyPcb).not.toHaveBeenCalled();
  });
  it('distinguishes verified canvas geometry from a failed save', async () => {
    const { route, args, save } = fixture();
    save.mockResolvedValue(false);
    expect(await route(args)).toMatchObject({ state: 'partial', saved: false, geometryVerified: true, error: { code: 'COPY_SAVE_FAILED' } });
  });
  it.each([
    { netName: 'SIG', layerId: 1, locked: true }, { netName: 'other', layerId: 1, locked: false },
    { netName: 'SIG', layerId: 2, locked: false },
  ])('does not save changes to a protected record', async record => {
    const { route, args, save, getDocumentSource } = fixture();
    const base = '{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"META","id":"a"}||{}|';
    const before = base + '\n{"type":"LINE","id":"locked"}||' + JSON.stringify(record) + '|';
    getDocumentSource.mockResolvedValueOnce(before).mockResolvedValueOnce(before).mockResolvedValueOnce(base);
    expect(await route(args)).toMatchObject({ state: 'partial', saved: false, geometryVerified: true,
      protectedRecordsVerified: false, error: { code: 'PROTECTED_RECORD_CHANGED' } });
    expect(save).not.toHaveBeenCalled();
  });
});
