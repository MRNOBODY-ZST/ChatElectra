import { afterEach, describe, expect, it, vi } from 'vitest';
import { inspectPcbLayers, setPcbLayers } from './pcb-layers';

function fixture() {
  const doc = { documentType: 3, uuid: 'a', tabId: 'a@p', parentProjectUuid: 'p' };
  const frame = { contentWindow: {}, getAttribute: (key: string) => key === 'c_dbid' ? doc.tabId : '3' };
  const document = { getElementById: vi.fn().mockReturnValue(frame), querySelectorAll: vi.fn().mockReturnValue([]) };
  const raw = [
    { layerId: 1, name: 'Top Layer', type: 'TOP', active: true, visible: true, layerStatus: 1, locked: false },
    { layerId: 2, name: 'Bottom Layer', type: 'BOTTOM', active: false, visible: true, layerStatus: 1, locked: false },
    { layerId: 4, name: 'Silk', type: 'BOT_SILK', active: false, visible: false, layerStatus: 2, locked: true },
    { layerId: 15, name: 'Inner1', type: 'SIGNAL', active: false, visible: false, layerStatus: 0, locked: false },
    { layerId: 47, name: 'Hole', type: 'HOLE', active: false, visible: true, layerStatus: 1, locked: false }
  ];
  const scene = vi.fn().mockReturnValue([3]);
  const rpcCall = vi.fn(async (topic: string) => {
    if (topic === 'getTabIdAndDocType') return { message: { tabId: doc.tabId, docType: 3 } };
    if (topic === 'getPcbScene') return { message: scene() };
    if (topic === 'pcb/extensionAPI/pcblayer-getAllLayers') return { message: raw };
    throw new Error('unknown RPC');
  });
  vi.stubGlobal('document', document);
  vi.stubGlobal('gVars', { windowBridge: { rpcCall, publish: vi.fn() } });
  const setVisibility = (ids: number[], visible: boolean) => {
    raw.forEach(row => {
      if (ids.includes(row.layerId)) Object.assign(row, { visible, layerStatus: visible ? 1 : 2 });
    });
    return true;
  };
  const select = vi.fn(async (id: number) => {
    raw.forEach(row => { row.active = row.layerId === id; });
    return true;
  });
  const show = vi.fn(async (ids: number[]) => setVisibility(ids, true));
  const hide = vi.fn(async (ids: number[]) => setVisibility(ids, false));
  const api = { dmt_SelectControl: { getCurrentDocumentInfo: vi.fn().mockResolvedValue(doc) },
    pcb_Layer: { selectLayer: select, setLayerVisible: show, setLayerInvisible: hide } } as unknown as EDA;
  const inspect = () => inspectPcbLayers(api, { boardId: 'a' });
  const set = (input: object) => setPcbLayers(api, { boardId: 'a', ...input });
  return { set, inspect, raw, rpcCall, scene, doc, document, select, show, hide };
}

afterEach(() => vi.unstubAllGlobals());

describe('PCB layer panel', () => {
  it('reads the actual active layer and only exposes enabled, selectable panel rows', async () => {
    const { inspect, select, show, hide } = fixture();
    expect(await inspect()).toEqual({ boardId: 'a', activeLayerId: 1, verified: true, layers: [
      { id: 1, name: 'Top Layer', type: 'TOP', visible: true, locked: false },
      { id: 2, name: 'Bottom Layer', type: 'BOTTOM', visible: true, locked: false },
      { id: 4, name: 'Silk', type: 'BOT_SILK', visible: false, locked: true }
    ] });
    for (const fn of [select, show, hide]) expect(fn).not.toHaveBeenCalled();
  });

  it('changes only the requested controls, checks readback and never sends empty layer arrays', async () => {
    const { set, select, show, hide } = fixture();
    const input = { activeLayerId: 2, layers: [{ id: 1, visible: false }, { id: 4, visible: true }] };
    expect(await set(input)).toMatchObject({ previousActiveLayerId: 1, activeLayerId: 2, verified: true,
      layers: [{ id: 1, visible: false }, { id: 2, visible: true }, { id: 4, visible: true, locked: true }],
      changes: [{ id: 1, before: true, visible: false }, { id: 4, before: false, visible: true }] });
    expect(await set(input)).toMatchObject({ previousActiveLayerId: 2, changes: [] });
    expect(select.mock.calls).toEqual([[2]]);
    expect(show.mock.calls).toEqual([[[4], false]]);
    expect(hide.mock.calls).toEqual([[[1], false]]);
  });

  it('accounts for the native single-layer display mode when calculating visibility', async () => {
    const { set, raw, select, show } = fixture();
    select.mockImplementationOnce(async () => {
      Object.assign(raw[0], { active: false, visible: false, layerStatus: 2 });
      raw[1].active = true;
      return true;
    });
    expect(await set({ activeLayerId: 2, layers: [{ id: 1, visible: true }] })).toMatchObject({ changes: [] });
    expect(show).toHaveBeenCalledWith([1], false);
  });

  it('checks the entire patch before any mutation, including enabled membership and unknown fields', async () => {
    const { set, select, show, hide } = fixture();
    for (const invalid of [{}, { boardId: '', activeLayerId: 1 }, { activeLayerId: 15 }, { activeLayerId: 1.1 },
      { activeLayerId: '1' }, { layers: [] }, { layers: [{ id: 1, visible: 0 }] },
      { layers: [{ id: 1, visible: true, locked: false }] }, { layers: [{ id: 47, visible: false }] },
      { activeLayerId: 2, layers: [{ id: 4, visible: true }, { id: 15, visible: true }] },
      { layers: [{ id: 1, visible: true }, { id: 1, visible: false }] }]) {
      await expect(set(invalid)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    for (const fn of [select, show, hide]) expect(fn).not.toHaveBeenCalled();
  });

  it('rejects stale state, busy scenes and ambiguous activation', async () => {
    const { scene, set, raw, document, select } = fixture();
    await expect(set({ boardId: 'b', activeLayerId: 2 })).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    scene.mockReturnValueOnce([6, 4]);
    await expect(set({ activeLayerId: 2 })).rejects.toMatchObject({ code: 'CANVAS_BUSY' });
    document.querySelectorAll.mockReturnValueOnce([{ getClientRects: () => [1] }]);
    await expect(set({ activeLayerId: 2 })).rejects.toMatchObject({ code: 'EDITOR_BUSY' });
    raw[1].active = true;
    await expect(set({ activeLayerId: 2 })).rejects.toMatchObject({ code: 'LAYER_UNAVAILABLE' });
    expect(select).not.toHaveBeenCalled();
  });

  it('does not trust successful SDK responses if activation, visibility or locks disagree', async () => {
    const { set, select, show, hide, raw } = fixture();
    select.mockResolvedValueOnce(true);
    await expect(set({ activeLayerId: 2, layers: [{ id: 4, visible: true }] })).rejects.toMatchObject({ code: 'LAYER_NOT_CONFIRMED' });
    expect(show).not.toHaveBeenCalled();
    show.mockResolvedValueOnce(true);
    await expect(set({ layers: [{ id: 4, visible: true }, { id: 2, visible: false }] }))
      .rejects.toMatchObject({ code: 'LAYER_NOT_CONFIRMED' });
    expect(hide).not.toHaveBeenCalled();
    select.mockImplementationOnce(async () => {
      raw[0].active = false;
      raw[1].active = true;
      raw[2].locked = false;
      return true;
    });
    await expect(set({ activeLayerId: 2 })).rejects.toMatchObject({ code: 'LAYER_NOT_CONFIRMED' });
  });
});
