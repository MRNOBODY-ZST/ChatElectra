import { describe, expect, it, vi } from 'vitest';
import { createBoardWriteGate } from './board-copy';
import { createPathWriter } from './route-path';

function line(a: number, b: number, width = 8, net = 'SIG', layer = 1) {
  return { getState_PrimitiveId: () => 'line' + a, getState_StartX: () => a, getState_StartY: () => 0,
    getState_EndX: () => b, getState_EndY: () => 0, getState_LineWidth: () => width,
    getState_Net: () => net, getState_Layer: () => layer };
}
const baseCanvas = '{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"META","id":"a"}||{}|';
function trace(id: string, a: number, b: number, y = 0, width = 8) {
  return JSON.stringify({ type: 'LINE', id }) + '||' + JSON.stringify({
    partitionId: '', groupId: 0, netName: 'SIG', layerId: 1, startX: a, startY: y,
    endX: b, endY: y, width, locked: false, zIndex: -1
  }) + '|';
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
    pcb_Net: { getNet: async (net: string) => ({ net: net === 'ALT' ? 'ALT' : 'SIG' }) }, pcb_PrimitiveLine: { create, getAll }, pcb_Document: { save } };
  const args = { boardId: 'board', requestId: 'r', net: 'SIG', layer: 1, widthMil: 8, points: [{ x: 0, y: 0 }, { x: 100, y: 0 }] };
  const gate = createBoardWriteGate();
  const { routePathCopy: route, routePathsCopy: batch } = createPathWriter(api as unknown as EDA, gate);
  return { route, batch, args, create, getAll, copyPcb, gate, save, getDocumentSource,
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
  it('keeps a partial receipt when save changes a protected record and never saves again', async () => {
    const { route, args, save, getDocumentSource } = fixture();
    save.mockImplementationOnce(async () => {
      getDocumentSource.mockResolvedValue(baseCanvas.replace('{}', '{"locked":true}'));
      return true;
    });
    const first = await route(args);
    expect(first).toMatchObject({ state: 'partial', copyId: 'copy', saved: true,
      geometryVerified: false, protectedRecordsVerified: false,
      error: { code: 'SAVE_READBACK_CHANGED' }, verified: false });
    expect(first.savedDesignSha256).toBeUndefined();
    expect(await route(args)).toEqual(first);
    expect(save).toHaveBeenCalledOnce();
  });
  it('checks the focused copy again after reading the saved canvas', async () => {
    const { route, args, save, getDocumentSource, switchTab } = fixture();
    save.mockImplementationOnce(async () => {
      getDocumentSource.mockImplementationOnce(async () => { switchTab(); return baseCanvas; });
      return true;
    });
    expect(await route(args)).toMatchObject({ state: 'partial', saved: true, error: { code: 'BOARD_CHANGED' } });
    expect(save).toHaveBeenCalledOnce();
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
  it.each([
    { label: 'deleted remote branch', before: [trace('remote', 200, 300, 150)], after: [trace('path', 0, 100)] },
    { label: 'extended beyond endpoint', before: [], after: [trace('path', 0, 120)] },
    { label: 'changed remote width', before: [trace('remote', 200, 300, 150, 6)],
      after: [trace('path', 0, 100), trace('remote', 200, 300, 150, 8)] },
    { label: 'one mirrored branch moved to another Y', before: [trace('remote', 200, 300, -150)],
      after: [trace('path', 0, 100), trace('remote', 200, 300, 150)] },
    { label: 'gap in an old branch', before: [trace('remote', 200, 300, 150)], after: [
      trace('path', 0, 100), trace('part1', 200, 249, 150), trace('part2', 250, 300, 150)] },
  ])('rejects an out-of-scope same-net edit: $label', async ({ before, after }) => {
    const { route, args, save, getDocumentSource } = fixture();
    const original = [baseCanvas, ...before].join('\n');
    getDocumentSource.mockResolvedValueOnce(original).mockResolvedValueOnce(original)
      .mockResolvedValueOnce([baseCanvas, ...after].join('\n'));
    expect(await route(args)).toMatchObject({ state: 'partial', saved: false, geometryVerified: true,
      protectedRecordsVerified: false, error: { code: 'PROTECTED_RECORD_CHANGED' } });
    expect(save).not.toHaveBeenCalled();
  });

  it.each([
    { label: 'merge and reverse', before: [trace('prior', -40, 0)], after: [trace('merge', 100, -40)] },
    { label: 'split and renumber', before: [trace('old', 200, 300, 150)], after: [
      trace('part1', 250, 200, 150), trace('part2', 300, 250, 150), trace('path', 100, 0)] },
    { label: 'partially overlapping shared geometry', before: [trace('shared', 100, 150), trace('removed', 145, 200)],
      after: [trace('shared', 100, 150), trace('path', 0, 110), trace('rest', 150, 200)] }
  ])('preserves the union across native $label', async ({ before, after }) => {
    const { route, args, save, getDocumentSource } = fixture();
    const original = [baseCanvas, ...before].join('\n');
    getDocumentSource.mockResolvedValueOnce(original).mockResolvedValueOnce(original)
      .mockResolvedValue([baseCanvas, ...after].join('\n'));
    expect(await route(args)).toMatchObject({ state: 'completed', saved: true, geometryVerified: true,
      protectedRecordsVerified: true });
    expect(save).toHaveBeenCalledOnce();
  });
});

describe('routePathsCopy', () => {
  function multi() {
    const f = fixture();
    const { net, layer, widthMil, points } = f.args;
    const second = { net: 'ALT', layer, widthMil, points: [{ x: 140, y: 0 }, { x: 240, y: 0 }] };
    f.getAll.mockImplementation(async (name: string) => name === net ? [line(0,100)] : [line(140,240,8,'ALT')]);
    const request = { boardId: f.args.boardId, requestId: f.args.requestId,
      paths: [{ net, layer, widthMil, points }, second] };
    const final = [baseCanvas, trace('s',0,100), trace('a',140,240).replace('SIG','ALT')].join('\n');
    return { ...f, request, final };
  }
  it('writes two nets into exactly one verified copy and replays its receipt', async () => {
    const f = multi();
    f.getDocumentSource.mockResolvedValueOnce(baseCanvas).mockResolvedValueOnce(baseCanvas).mockResolvedValue(f.final);
    const [first,retry] = await Promise.all([f.batch(f.request), f.batch(f.request)]);
    expect(first).toMatchObject({ state: 'completed', copyId: 'copy', saved: true, protectedRecordsVerified: true,
      paths: [{net:'SIG',segments:[{id:'line0'}]}, {net:'ALT',segments:[{id:'line0'}]}] });
    expect(retry).toEqual(first);
    expect(f.copyPcb).toHaveBeenCalledOnce();
    expect(f.save).toHaveBeenCalledOnce();
    expect(() => f.route(f.args)).toThrow('requestId');
  });
  it('does not claim a complete batch if one path disappears during save', async () => {
    const f = multi();
    f.getDocumentSource.mockResolvedValueOnce(baseCanvas).mockResolvedValueOnce(baseCanvas).mockResolvedValueOnce(f.final)
      .mockResolvedValue([baseCanvas, trace('s',0,100)].join('\n'));
    const result = await f.batch(f.request);
    expect(result).toMatchObject({ state: 'partial', saved: true, geometryVerified: false,
      protectedRecordsVerified: false, error: { code: 'SAVE_READBACK_CHANGED' } });
    expect(await f.batch(f.request)).toEqual(result);
    expect(f.save).toHaveBeenCalledOnce();
    expect(f.copyPcb).toHaveBeenCalledOnce();
  });
  it('retains the first write receipt when the second net fails', async () => {
    const f = multi();
    f.create.mockResolvedValueOnce(line(0,100)).mockRejectedValueOnce(Error('stopped'));
    expect(await f.batch(f.request)).toMatchObject({ state:'partial', saved:false, paths:[{segments:[{}]},{segments:[]}] });
    expect(f.save).not.toHaveBeenCalled();
    await f.batch(f.request);
    expect(f.create).toHaveBeenCalledTimes(2);
  });
  it.each(['ALT','OTHER'])('detects out-of-scope geometry on %s after all writes', async net => {
    const f = multi();
    f.getDocumentSource.mockResolvedValueOnce(baseCanvas).mockResolvedValueOnce(baseCanvas)
      .mockResolvedValueOnce(f.final + '\n' + trace('extra',300,400).replace('SIG',net));
    expect(await f.batch(f.request)).toMatchObject({ state:'partial', error:{code:'PROTECTED_RECORD_CHANGED'},saved:false });
    expect(f.save).not.toHaveBeenCalled();
  });
  it('validates the full set before creating a copy', async () => {
    const f = multi();
    const [first,second] = f.request.paths;
    for (const paths of [[first],[first,first],[first,{...second,boardId:'wrong'}]]) {
      expect(() => f.batch({...f.request, paths})).toThrow(/路径|重复/);
    }
    expect(await f.batch({...f.request,paths:[first,{...second,net:'missing'}]})).toMatchObject({state:'failed', error:{code:'UNKNOWN_NET'}});
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
});
