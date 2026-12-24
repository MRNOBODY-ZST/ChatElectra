import { describe, expect, it, vi } from 'vitest';
import { createHost } from './host';

const doc = { documentType: 3, uuid: 'pcb-1', parentProjectUuid: 'prj', tabId: 'tab-1' };

function component(id: string) {
  return {
    getState_PrimitiveId: () => id, getState_PrimitiveType: () => 'Component',
    getState_Designator: () => 'R1', getState_Layer: () => 1,
    getState_X: () => 24, getState_Y: () => -48, getState_Rotation: () => 90,
    getState_PrimitiveLock: () => true,
  };
}

function fixture() {
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: vi.fn().mockResolvedValue(doc) },
    dmt_Pcb: { getPcbInfo: vi.fn().mockResolvedValue({ uuid: doc.uuid, parentProjectUuid: 'prj', name: 'Probe' }) },
    pcb_PrimitiveComponent: {
      getAllPrimitiveId: vi.fn().mockResolvedValue(['c3', 'c1', 'c2']),
      get: vi.fn(async (ids: string[]) => [...ids].reverse().map(component)),
    },
    pcb_Net: { getAllNetsName: vi.fn().mockResolvedValue(['D2', 'D1']) },
    pcb_Layer: { getAllLayers: vi.fn().mockResolvedValue([
      { id: 1, name: 'Top', type: 'SIGNAL', layerStatus: 1 },
      { id: 2, name: 'Bottom', type: 'SIGNAL', layerStatus: 2 },
      { id: 3, name: 'Silk', type: 'SILKSCREEN', layerStatus: 1 },
      { id: 15, name: 'In1', type: 'PLANE', layerStatus: 0 },
    ]) },
    pcb_Primitive: {
      findPrimitives: vi.fn().mockResolvedValue({ items: [], total: 0, hasMore: false }),
      getPrimitivesBBox: vi.fn().mockResolvedValue({ minX: 5, maxX: 25, minY: 10, maxY: 20 }),
    },
    pcb_SelectControl: { getAllSelectedPrimitives: vi.fn().mockResolvedValue([component('c3')]) },
    dmt_EditorControl: { zoomToRegion: vi.fn().mockResolvedValue(true), zoomTo: vi.fn() },
    pcb_Drc: { checkDetailed: vi.fn(), getDrcResult: vi.fn() },
    sys_Environment: { getEditorCurrentVersion: () => '4.1.128' },
  };
  return { api, host: createHost(api as unknown as EDA) };
}

describe('PCB host access', () => {
  it('reads bounded batches in stable order and counts only used copper layers', async () => {
    const { api, host } = fixture();
    const result = await host.inspectBoard({ limit: 2 });
    expect(api.pcb_PrimitiveComponent.get).toHaveBeenCalledWith(['c1', 'c2']);
    expect(api.pcb_Primitive.findPrimitives).toHaveBeenCalledWith({
      types: ['Line', 'Arc', 'Polyline'], layers: [1, 2], limit: 1,
    });
    expect(result).toMatchObject({
      boardId: 'pcb-1', counts: { components: 3, nets: 2, copperLayers: 2 },
      components: [{ id: 'c1', x: 24, y: -48, locked: true }, { id: 'c2' }],
      componentsTruncated: true, nets: ['D1', 'D2'], netsTruncated: false,
    });
    await expect(host.inspectBoard({ offset: 2, limit: 1 })).resolves.toMatchObject({
      components: [{ id: 'c3' }], componentsTruncated: false,
    });
  });

  it('does not convert missing page totals into falsely complete counts', async () => {
    const { api, host } = fixture();
    api.pcb_Primitive.findPrimitives.mockImplementation(async query => {
      if (query.layers) return { total: 0, items: [], hasMore: false };
      if (query.cursor) return { items: [{}, {}], hasMore: false };
      return { items: [{}], hasMore: true, nextCursor: 'p2' };
    });
    expect((await host.inspectBoard()).counts.vias).toBe(3);
  });

  it('rejects wrong-document and mid-operation focus changes', async () => {
    const { api, host } = fixture();
    api.dmt_SelectControl.getCurrentDocumentInfo.mockResolvedValueOnce({ ...doc, documentType: 1 });
    await expect(host.inspectBoard()).rejects.toMatchObject({ code: 'NO_ACTIVE_PCB' });
    expect(api.dmt_Pcb.getPcbInfo).not.toHaveBeenCalled();
    api.dmt_SelectControl.getCurrentDocumentInfo.mockResolvedValueOnce(doc)
      .mockResolvedValueOnce({ ...doc, tabId: 'second-tab' });
    await expect(host.inspectSelection(doc.uuid)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });

  it('uses the native selection wrappers and reports an empty selection accurately', async () => {
    const { api, host } = fixture();
    expect((await host.inspectSelection()).items[0]).toMatchObject({ id: 'c3', type: 'Component', locked: true });
    api.pcb_SelectControl.getAllSelectedPrimitives.mockResolvedValueOnce([]);
    expect((await host.inspectSelection()).total).toBe(0);
  });

  it('zooms the original tab only when a valid object was found', async () => {
    const { api, host } = fixture();
    await expect(host.locateObject('c1', 'other-board')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    api.pcb_Primitive.getPrimitivesBBox.mockResolvedValueOnce(undefined);
    await expect(host.locateObject('deleted', doc.uuid)).rejects.toMatchObject({ code: 'OBJECT_NOT_FOUND' });
    expect(api.dmt_EditorControl.zoomToRegion).not.toHaveBeenCalled();
    await expect(host.locateObject('c1', doc.uuid)).resolves.toEqual({ boardId: doc.uuid, located: true, id: 'c1' });
    expect(api.dmt_EditorControl.zoomToRegion).toHaveBeenCalledWith(-7, 37, 32, -2, 'tab-1');
    expect(api.dmt_EditorControl.zoomTo).not.toHaveBeenCalled();
  });

  it('centers a scaled view in the target tab and preserves native viewport coordinates', async () => {
    const { api, host } = fixture();
    const bounds = { left: 579.737785, right: 602.769035, top: -415.07881, bottom: -434.82881 };
    api.dmt_EditorControl.zoomTo.mockResolvedValue(bounds);
    api.pcb_Primitive.getPrimitivesBBox.mockResolvedValue({ minX: 5800, maxX: 6025, minY: -4300, maxY: -4200 });
    await expect(host.locateObject('c1', doc.uuid, 32.5)).resolves.toEqual({
      boardId: doc.uuid, located: true, id: 'c1', nativeViewportBounds: bounds,
    });
    expect(api.dmt_EditorControl.zoomTo).toHaveBeenCalledWith(5912.5, -4250, 32.5, doc.tabId);
    expect(api.dmt_EditorControl.zoomToRegion).not.toHaveBeenCalled();
  });

  it('rejects invalid ratios, failed zooms and malformed native boundaries', async () => {
    const { api, host } = fixture();
    for (const ratio of [null, '32', 0, -2, Infinity, NaN]) {
      await expect(host.locateObject('c1', doc.uuid, ratio)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    expect(api.pcb_Primitive.getPrimitivesBBox).not.toHaveBeenCalled();
    const bounds = { left: 0, right: 2, top: 3, bottom: 1 };
    for (const invalid of [false, {}, { ...bounds, top: Infinity }, { ...bounds, left: 2 }, { ...bounds, top: 0 }]) {
      api.dmt_EditorControl.zoomTo.mockResolvedValueOnce(invalid);
      await expect(host.locateObject('c1', doc.uuid, 32)).rejects.toMatchObject({ code: 'LOCATE_FAILED' });
    }
  });

  it('detects a tab switch before returning explicit zoom bounds', async () => {
    const { api, host } = fixture();
    api.dmt_EditorControl.zoomTo.mockResolvedValue({ left: 0, right: 2, top: 3, bottom: 1 });
    api.dmt_SelectControl.getCurrentDocumentInfo.mockResolvedValueOnce(doc).mockResolvedValueOnce(doc)
      .mockResolvedValueOnce({ ...doc, tabId: 'other-tab' });
    await expect(host.locateObject('c1', doc.uuid, 32)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });

  it('keeps incomplete checks separate from a clean DRC result', async () => {
    const { api, host } = fixture();
    const clean = { state: 'passed', totalCount: 0, failedItems: 0, violations: [] };
    api.pcb_Drc.checkDetailed.mockResolvedValueOnce({ ...clean, failedItems: 1 })
      .mockResolvedValueOnce({ ...clean, totalCount: 1 }).mockResolvedValueOnce(clean);
    expect((await host.runDrc(doc.uuid)).state).toBe('incomplete');
    expect((await host.runDrc(doc.uuid)).state).toBe('incomplete');
    expect((await host.runDrc(doc.uuid)).state).toBe('passed');
  });

  it('pages a timestamped DRC result without repeating the check or mixing revisions', async () => {
    const { api, host } = fixture();
    const report = {
      state: 'failed', totalCount: 2, failedItems: 0, checkedAt: 42,
      groups: [{ name: 'clearance', count: 2, violations: ['host-private'] }],
      violations: [{ globalIndex: '1' }, { globalIndex: '2' }],
    };
    api.pcb_Drc.checkDetailed.mockResolvedValue(report);
    api.pcb_Drc.getDrcResult.mockResolvedValueOnce(report).mockResolvedValueOnce({ ...report, checkedAt: 43 });
    expect(await host.runDrc(doc.uuid, { limit: 1 })).toMatchObject({
      state: 'failed', totalCount: 2, violations: [{ globalIndex: '1' }], truncated: true,
    });
    const next = await host.runDrc(doc.uuid, { offset: 1, limit: 1, expectedCheckedAt: 42 });
    expect(next.groups).toEqual([{ name: 'clearance', count: 2 }]);
    expect(next.violations).toEqual([{ globalIndex: '2' }]);
    await expect(host.runDrc(doc.uuid, { offset: 1, expectedCheckedAt: 42 }))
      .rejects.toMatchObject({ code: 'DRC_REPORT_CHANGED' });
    expect(api.pcb_Drc.checkDetailed).toHaveBeenCalledTimes(1);
  });

  it.each([undefined, NaN, 2.5])('rejects a truncated report without a reusable timestamp (%s)', async checkedAt => {
    const { api, host } = fixture();
    api.pcb_Drc.checkDetailed.mockResolvedValue({ state: 'failed', totalCount: 2, failedItems: 0, checkedAt,
      violations: [{ globalIndex: '1' }, { globalIndex: '2' }] });
    await expect(host.runDrc(doc.uuid, { limit: 1 })).rejects.toMatchObject({ code: 'INVALID_DRC_RESULT' });
  });

  it('pages groups independently when only checkDetailed returns them, with no second DRC', async () => {
    const { api, host } = fixture();
    const report = { state: 'failed', totalCount: 1, failedItems: 0, checkedAt: 47, violations: [{ globalIndex: '1' }] };
    const groups = Array.from({ length: 205 }, (_, i) => ({ name: 'g' + i, count: i === 0 ? 1 : 0 }));
    api.pcb_Drc.checkDetailed.mockResolvedValue({ ...report, groups });
    api.pcb_Drc.getDrcResult.mockResolvedValue(report);
    const first = await host.runDrc(doc.uuid);
    expect(first).toMatchObject({ truncated: false, groupsTruncated: true, groupCount: 205, groupOffset: 0, nextGroupOffset: 100 });
    const second = await host.runDrc(doc.uuid, { groupOffset: first.nextGroupOffset, expectedCheckedAt: 47 });
    expect(second).toMatchObject({ groupsTruncated: true, groupOffset: 100, nextGroupOffset: 200 });
    const last = await host.runDrc(doc.uuid, { groupOffset: second.nextGroupOffset, expectedCheckedAt: 47 });
    expect(last.groupsTruncated).toBe(false);
    expect(last.nextGroupOffset).toBeUndefined();
    expect([...(first.groups ?? []), ...(second.groups ?? []), ...(last.groups ?? [])]).toEqual(groups);
    expect(api.pcb_Drc.checkDetailed).toHaveBeenCalledOnce();
    expect(api.pcb_Drc.getDrcResult).toHaveBeenCalledTimes(2);
  });

  it('rejects group continuation without a report ID or with a new tab or timestamp', async () => {
    const { api, host } = fixture();
    const report = { state: 'passed', totalCount: 0, failedItems: 0, checkedAt: 42, violations: [] };
    const groups = Array.from({ length: 101 }, (_, i) => ({ name: 'g' + i, count: 0 }));
    const page = { groupOffset: 100, expectedCheckedAt: 42 };
    api.pcb_Drc.checkDetailed.mockResolvedValue({ ...report, groups });
    api.pcb_Drc.getDrcResult.mockResolvedValue(report);
    await expect(host.runDrc(doc.uuid, { groupOffset: -1 })).rejects.toMatchObject({ code: 'INVALID_PAGE' });
    await expect(host.runDrc(doc.uuid, { groupOffset: 100 })).rejects.toMatchObject({ code: 'MISSING_REPORT_ID' });
    expect(api.pcb_Drc.checkDetailed).not.toHaveBeenCalled();
    await host.runDrc(doc.uuid);
    await expect(host.runDrc(doc.uuid, { ...page, groupOffset: 101 })).rejects.toMatchObject({ code: 'INVALID_PAGE' });
    api.pcb_Drc.getDrcResult.mockResolvedValueOnce({ ...report, failedItems: 1 });
    await expect(host.runDrc(doc.uuid, page)).rejects.toMatchObject({ code: 'DRC_REPORT_CHANGED' });
    api.pcb_Drc.getDrcResult.mockResolvedValueOnce({ ...report, checkedAt: 43 });
    await expect(host.runDrc(doc.uuid, page)).rejects.toMatchObject({ code: 'DRC_REPORT_CHANGED' });
    api.dmt_SelectControl.getCurrentDocumentInfo.mockResolvedValue({ ...doc, tabId: 'other' });
    await expect(host.runDrc(doc.uuid, page)).rejects.toMatchObject({ code: 'DRC_REPORT_CHANGED' });
  });

  it('also requires a timestamp if only the group list exceeds its page size', async () => {
    const { api, host } = fixture();
    api.pcb_Drc.checkDetailed.mockResolvedValue({ state: 'passed', totalCount: 0, failedItems: 0, violations: [],
      groups: Array.from({ length: 101 }, (_, i) => ({ name: 'g' + i, count: 0 })) });
    await expect(host.runDrc(doc.uuid)).rejects.toMatchObject({ code: 'INVALID_DRC_RESULT' });
  });
});
