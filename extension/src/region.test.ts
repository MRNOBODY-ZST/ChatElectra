import { describe, expect, it, vi } from 'vitest';
import { diagnoseConnection, inspectRegion } from './region';

const bbox = { left: -20, right: 120, bottom: -20, top: 20 };
const query = { boardId: 'pcb', net: 'SIG', layer: 1, widthMil: 6, clearanceMil: 3 };
const ratline = { primitiveId: 'rat', net: 'SIG', startId: 'a', endId: 'b',
  start: { x: 0, y: 0 }, end: { x: 100, y: 0 }, length: 100, locked: false };

function summary(primitiveId: string, type: string, layerId = 1, net = 'OTHER') {
  return { primitiveId, type, layerId, net, bbox, locked: true, componentId: undefined as string | undefined };
}
function line(id: string, x1: number, y1: number, x2: number, y2: number, width = 4) {
  return { getState_PrimitiveId: () => id, getState_StartX: () => x1, getState_StartY: () => y1,
    getState_EndX: () => x2, getState_EndY: () => y2, getState_LineWidth: () => width };
}
function fixture(items = [summary('cross', 'Line')], lines = [line('cross', 50, -10, 50, 10)]) {
  const doc = { uuid: 'pcb', documentType: 3, tabId: 'tab', parentProjectUuid: 'p' };
  const current = vi.fn(async () => doc);
  const geometry = vi.fn(async (_: unknown) => ({ items, total: items.length, hasMore: false, nextCursor: undefined as string | undefined }));
  const byType = vi.fn(async (ids: string[]) => lines.filter(item => ids.includes(item.getState_PrimitiveId())));
  const rats = vi.fn(async (_: unknown) => ({ items: [ratline], hasMore: false, total: 1 }));
  const calculation = vi.fn(async () => 'active' as string | undefined);
  const region = { getState_PrimitiveId: () => 'keepout', getState_RegionName: () => 'RF', getState_RuleType: () => [5] };
  const via = { getState_PrimitiveId: () => 'via', getState_X: () => 60, getState_Y: () => 8,
    getState_HoleDiameter: () => 4, getState_Diameter: () => 8, getState_ViaType: () => 0 };
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: current },
    pcb_Primitive: { findPrimitives: geometry }, pcb_PrimitiveLine: { get: byType },
    pcb_PrimitiveVia: { get: async () => [via] }, pcb_PrimitiveRegion: { get: async () => [region] },
    pcb_Document: { getRatlines: rats, getCalculatingRatlineStatus: calculation },
    pcb_Layer: { getAllLayers: async () => [{ id: 1, layerStatus: 1, type: 'SIGNAL' }] },
    pcb_Net: { getNet: async (name: string) => name === 'SIG' ? { net: 'SIG' } : undefined }
  } as unknown as EDA;
  return { api, doc, current, geometry, byType, rats, calculation };
}

describe('local PCB geometry', () => {
  it('batches per type, keeps summary order and returns missing detail explicitly', async () => {
    const { api, geometry, byType } = fixture();
    const items = [summary('gone', 'Line'), summary('cross', 'Line'), summary('keepout', 'Region'), summary('silk', 'String', 3)];
    geometry.mockResolvedValue({ items, total: 7, hasMore: true, nextCursor: 'p3' });
    const page = await inspectRegion(api, { boardId: 'pcb', bbox, layers: [1, 3], limit: 4, cursor: 'p2' });
    expect(geometry).toHaveBeenCalledWith({ bbox, layers: [1, 3], limit: 4, cursor: 'p2' });
    expect(byType).toHaveBeenCalledExactlyOnceWith(['gone', 'cross']);
    expect(page).toMatchObject({ boardId: 'pcb', unit: 'mil', nextCursor: 'p3', hasMore: true, total: 7 });
    expect(page.items.map(item => item.detail.kind)).toEqual(['unavailable', 'line', 'region', 'summary']);
    expect(page.items[1]).toMatchObject({ id: 'cross', locked: true, detail: { widthMil: 4, start: { x: 50, y: -10 } } });
    expect(page.items[2].detail).toEqual({ kind: 'region', name: 'RF', ruleTypes: [5] });
  });

  it('looks up component pads once per parent and leaves large pad polygons out of the response', async () => {
    const items = ['p1', 'p2'].map(id => ({ ...summary(id, 'ComponentPad'), componentId: 'U1' }));
    const { api } = fixture(items);
    const getPins = vi.fn(async () => ['p1', 'p2', 'unrelated'].map(id => ({
      getState_PrimitiveId: () => id, getState_X: () => 10, getState_Y: () => 15,
      getState_PadNumber: () => 'A1', getState_Rotation: () => 90,
      getState_Pad: () => ['POLYGON', [0, 0, 1, 2]], getState_Hole: () => null
    })));
    Object.assign(api, { pcb_PrimitiveComponent: { getAllPinsByPrimitiveId: getPins } });
    const result = await inspectRegion(api, { boardId: 'pcb', bbox });
    expect(getPins).toHaveBeenCalledExactlyOnceWith('U1');
    expect(result.items).toHaveLength(2);
    expect(result.items[0].detail).toMatchObject({ kind: 'pad', padNumber: 'A1', shape: ['POLYGON'], hole: null });
  });

  it('reads the requested pour frames in one batch and distinguishes absent, empty, mismatched and observed copper', async () => {
    const ids = ['missing', 'empty', 'wrong-parent', 'wrong-layer', 'present', 'unreadable', 'absent-frame'];
    const { api } = fixture(ids.map(id => summary(id, 'Pour', 2, 'GND')));
    const frames = ids.slice(0, -1).map(id => ({
      getState_PrimitiveId: () => id, getState_Net: () => 'GND', getState_Layer: () => 2,
      getState_LineWidth: () => 0.2, getState_PourFillMethod: () => 'solid',
      getState_PourPriority: () => 1, getState_PreserveSilos: () => false,
      getCopperRegion: vi.fn(async () => {
        if (id === 'missing') return undefined;
        if (id === 'unreadable') throw Error('read failed');
        return { getState_PrimitiveId: () => 'fill', getState_PourPrimitiveId: () => id === 'wrong-parent' ? 'other' : id,
          getState_Layer: () => id === 'wrong-layer' ? 1 : 2, getState_PourFills: () => id === 'empty' ? [] : [
            { get path() { throw Error('unexpected contour transfer'); } }] };
      })
    }));
    const get = vi.fn(async () => frames);
    Object.assign(api, { pcb_PrimitivePour: { get } });
    await inspectRegion(api, { boardId:'pcb', bbox });
    expect(get).not.toHaveBeenCalled();
    const result = await inspectRegion(api, { boardId:'pcb', bbox, includePourState:true });
    expect(get).toHaveBeenCalledExactlyOnceWith(ids);
    expect(result.items.map(item => item.detail)).toMatchObject([
      { kind:'pour', frameWidthMil:0.2, method:'solid', priority:1, preserveSilos:false, link:{state:'no-linked-region'} },
      { link:{state:'linked-empty', fillCount:0} }, { link:{state:'identity-mismatch', parent:'other'} },
      { link:{state:'identity-mismatch', layer:1} },
      { link:{state:'linked-fills-observed', parent:'present', layer:2, id:'fill', fillCount:1} },
      { link:{state:'lookup-unavailable'} }, { kind:'unavailable' }
    ]);
  });

  it('validates spatial windows, bounded pages, cursors and document identity', async () => {
    const { api, current, geometry, doc } = fixture();
    for (const invalid of [{ bbox: { ...bbox, top: -100 } }, { bbox: { ...bbox, extra: 0 } },
      { bbox: { ...bbox, left: NaN } }, { limit: 101 }, { layers: [] }, { layers: [1, 1] },
      { cursor: '' }, { boardId: '' }, {includePourState:'true'}]) {
      await expect(inspectRegion(api, { boardId: 'pcb', bbox, ...invalid })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    expect(geometry).not.toHaveBeenCalled();
    geometry.mockResolvedValueOnce({ items: [], total: 5, hasMore: true, nextCursor: undefined });
    await expect(inspectRegion(api, { boardId: 'pcb', bbox })).rejects.toMatchObject({ code: 'INVALID_PAGE' });
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'elsewhere' });
    await expect(inspectRegion(api, { boardId: 'pcb', bbox })).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });
});

describe('straight candidate clearance evidence', () => {
  it('reports crossed unlike copper, round through vias and missing geometry on the selected page', async () => {
    const items = [summary('cross', 'Line'), summary('far', 'Line'), summary('same', 'Line', 1, 'SIG'),
      summary('back', 'Line', 2), summary('via', 'Via', 12), summary('keepout', 'Region'),
      summary('gone', 'Line'), summary('edge', 'Line', 11)];
    const { api, geometry, rats } = fixture(items, [line('cross', 50, -10, 50, 10),
      line('far', 0, 8, 100, 8), line('same', 10, -3, 10, 3), line('back', 20, -4, 20, 4)]);
    geometry.mockResolvedValue({ items, hasMore: true, nextCursor: 'p2', total: 14 });
    const result = await diagnoseConnection(api, { ...query, marginMil: 0.5, limit: 8, cursor: 'p1', ratlineCursor: 'r1' });
    expect(rats).toHaveBeenCalledWith({ net: 'SIG', cursor: 'r1', limit: 1 });
    expect(geometry).toHaveBeenCalledWith({ bbox: { left: -6, right: 106, bottom: -6, top: 6 },
      cursor: 'p1', limit: 8, layers: undefined });
    expect(result).toMatchObject({ status: 'analyzed', ratline, probe: { verdict: 'clearance-conflict',
      checked: 3, conflicts: [{ id: 'cross', edgeClearanceMil: -5, shortfallMil: 8 }, { id: 'via', edgeClearanceMil: 1, shortfallMil: 2 }],
      unmodeled: [{ id: 'keepout' }, { id: 'gone' }, { id: 'edge' }], hasMore: true, nextCursor: 'p2', verified: false } });
  });

  it('distinguishes a collinear gap, an overlapping segment, and the exact clearance threshold', async () => {
    const items = [summary('overlap', 'Line'), summary('beyond', 'Line'), summary('near', 'Line')];
    const { api } = fixture(items, [line('overlap', -10, 0, 4, 0), line('beyond', 108, 0, 120, 0), line('near', 10, 7.5, 20, 7.5)]);
    expect(await diagnoseConnection(api, query)).toMatchObject({ probe: { checked: 3,
      conflicts: [{ id: 'overlap', edgeClearanceMil: -5 }, { id: 'near', edgeClearanceMil: 2.5, shortfallMil: 0.5 }] } });
  });

  it('limits a negative result to modeled objects and requires the caller to supply the width and clearance', async () => {
    const { api, geometry } = fixture([summary('far', 'Line'), summary('pour', 'Pour')], [line('far', 0, 20, 100, 20)]);
    expect(await diagnoseConnection(api, query)).toMatchObject({ probe: {
      verdict: 'no-conflict-in-checked-primitives', checked: 1, conflicts: [], unmodeled: [{ id: 'pour' }], verified: false } });
    geometry.mockClear();
    expect(await diagnoseConnection(api, { boardId: 'pcb', net: 'SIG', widthMil: 6 })).toMatchObject({ status: 'analyzed',
      probe: { verdict: 'parameters-needed', missing: ['layer', 'clearanceMil'], verified: false } });
    expect(geometry).not.toHaveBeenCalled();
  });

  it('does not interpret inactive or empty ratlines as connectivity proof', async () => {
    const { api, calculation, rats, geometry } = fixture();
    calculation.mockResolvedValueOnce('inactive').mockResolvedValueOnce(undefined);
    expect(await diagnoseConnection(api, query)).toMatchObject({ status: 'calculation-unavailable', probe: null });
    expect(await diagnoseConnection(api, query)).toMatchObject({ status: 'calculation-unavailable' });
    rats.mockResolvedValue({ items: [], hasMore: false, total: 0 });
    expect(await diagnoseConnection(api, query)).toMatchObject({ status: 'no-ratline', ratline: null, probe: null });
    expect(geometry).not.toHaveBeenCalled();
  });

  it('rejects invalid rules, disabled layers, unknown nets, unexpected endpoints and a later tab switch', async () => {
    const { api, rats, current, doc } = fixture();
    for (const invalid of [{ widthMil: 0 }, { clearanceMil: -1 }, { marginMil: NaN },
      { layer: 3 }, { layer: 15 }, { net: ' ' }]) {
      await expect(diagnoseConnection(api, { ...query, ...invalid })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    await expect(diagnoseConnection(api, { ...query, net: 'MISSING' })).rejects.toMatchObject({ code: 'UNKNOWN_NET' });
    rats.mockResolvedValueOnce({ items: [{ ...ratline, net: 'GND' }], hasMore: false, total: 1 });
    await expect(diagnoseConnection(api, query)).rejects.toMatchObject({ code: 'INVALID_RATLINE' });
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'later' });
    await expect(diagnoseConnection(api, query)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });
});
