import { describe, expect, it, vi } from 'vitest';
import { pcbBridge } from './editor-bridge';
import { inspectPcbFilters, setPcbFilters, setPourVisibility } from './pcb-filters';

vi.mock('./editor-bridge', () => ({ pcbBridge: vi.fn() }));

const boardId = 'pcb';
const api = {} as EDA;

function primitive(primitive: string, isPick = true, isVisible = true) {
  return { primitive, isPick, isVisible };
}

function fixture() {
  const state = {
    COMPONENT: primitive('COMPONENT'), PROPERTY: primitive('PROPERTY'), COMPONENTSILK: primitive('COMPONENTSILK'),
    COPPEROUTLINE: primitive('COPPEROUTLINE', false), TRACK: primitive('TRACK'),
    LOCKED: primitive('LOCKED'), GROUP: primitive('GROUP', false),
    ALL: primitive('ALL'), DESIGNATOR: primitive('PROPERTY'), PLANE: primitive('PLANE')
  };
  const rpc = vi.fn(async (_topic: string, _payload: unknown): Promise<unknown> => {
    if (_topic === 'getPcbScene') return [3];
    if (_topic === 'pcb/getFilterConfig') return {
      CopperOutline: state.COPPEROUTLINE.isVisible, CopperFilled: state.COPPEROUTLINE.isVisible
    };
    return structuredClone(state);
  });
  const publish = vi.fn(async (_topic: string, _payload: unknown) => {});
  const verify = vi.fn(async () => {});
  vi.mocked(pcbBridge).mockClear().mockResolvedValue({ rpc, publish, verify });
  const patch = (filters: unknown) => setPcbFilters(api, { boardId, filters });
  return { state, rpc, publish, verify, patch };
}

describe('PCB filter panel', () => {
  it('reports editable dimensions only, without conflating selection and visibility', async () => {
    const { rpc, publish } = fixture();
    const result = await inspectPcbFilters(api, { boardId });
    expect(pcbBridge).toHaveBeenCalledWith(api, boardId);
    expect(rpc).toHaveBeenCalledWith('pcb/editor/getPrimitiveObj', '');
    expect(result).toEqual({ boardId, filters: [
      { key: 'COMPONENT', selectable: true, visible: true },
      { key: 'ATTR', selectable: true, visible: true }, { key: 'COMPONENTSILK', visible: true },
      { key: 'TRACK', selectable: true, visible: true }, { key: 'POUR', selectable: false, visible: true },
      { key: 'COMBINATION', selectable: false }, { key: 'LOCKED', selectable: true }
    ] });
    expect(publish).not.toHaveBeenCalled();
  });

  it('hides pours and confirms the result, without toggling pick, refilling or repeating a no-op', async () => {
    const { publish, state } = fixture();
    publish.mockImplementation(async () => { state.COPPEROUTLINE.isVisible = false; });
    const hide = () => setPourVisibility(api, { boardId, visible: false });
    expect(await hide()).toMatchObject({ verified: true, changes: [{
      before: { key: 'POUR', visible: true, selectable: false },
      after: { key: 'POUR', visible: false, selectable: false }
    }] });
    expect(publish).toHaveBeenCalledWith('applyFilter', [[{ lists: [{ key: 'POUR', visible: false }] }]]);
    expect((await hide()).changes).toEqual([]);
    expect(publish).toHaveBeenCalledTimes(1);
  });

  it('does not accept inconsistent fill or interrupt drawing to change a filter', async () => {
    const { rpc, publish, patch, state } = fixture();
    rpc.mockResolvedValueOnce(state).mockResolvedValueOnce([6,4]);
    await expect(patch([{ key:'POUR', visible:false }])).rejects.toMatchObject({code:'CANVAS_BUSY'});
    expect(publish).not.toHaveBeenCalled();
    rpc.mockResolvedValueOnce(state).mockResolvedValueOnce({CopperOutline:true,CopperFilled:false});
    await expect(setPourVisibility(api,{boardId,visible:true})).rejects.toMatchObject({code:'FILTER_NOT_CONFIRMED'});
    expect(publish).not.toHaveBeenCalled();
  });

  it('applies a batch in one panel message and retries only the readback', async () => {
    const { rpc, publish, state, patch } = fixture();
    publish.mockImplementation(async () => {
      rpc.mockResolvedValueOnce(structuredClone(state));
      state.LOCKED.isPick = state.TRACK.isVisible = false;
      state.COPPEROUTLINE.isPick = true;
    });
    const result = await patch([{ key: 'LOCKED', selectable: false }, { key: 'TRACK', visible: false },
      { key: 'POUR', selectable: true }]);
    expect(publish).toHaveBeenCalledWith('applyFilter', [[{ lists: [
      { key: 'LOCKED', checked: false }, { key: 'TRACK', visible: false }, { key: 'POUR', checked: true }
    ] }]]);
    expect(publish).toHaveBeenCalledTimes(1);
    expect(rpc).toHaveBeenCalledTimes(4);
    expect(result.changes).toHaveLength(3);
  });

  it('reports host cascades and handles explicit child overrides even when initially satisfied', async () => {
    const { state, publish, patch } = fixture();
    publish.mockImplementationOnce(async () => {
      state.COMPONENT.isVisible = state.PROPERTY.isVisible = state.COMPONENTSILK.isVisible = false;
    }).mockImplementationOnce(async () => { state.PROPERTY.isVisible = true; });
    const result = await patch([{ key: 'ATTR', visible: true }, { key: 'COMPONENT', visible: false }]);
    expect(publish.mock.calls).toEqual([
      ['applyFilter', [[{ lists: [{ key: 'COMPONENT', visible: false }] }]]],
      ['applyFilter', [[{ lists: [{ key: 'ATTR', visible: true }] }]]]
    ]);
    expect(result.changes.map(c => c.after?.key)).toEqual(['COMPONENT', 'COMPONENTSILK']);
  });

  it('rejects malformed or unsupported fields before binding to an editor', async () => {
    const { patch } = fixture();
    for (const value of [null, [], {}, [null], [{ key: 'TRACK' }], [{ key: 'TRACK', selectable: 1 }],
      [{ key: 'TRACK', checked: true }], [{ key: 'TRACK', visible: false, extra: true }],
      [{ key: 'LOCKED', visible: true }], [{ key: 'COMPONENTSILK', selectable: true }],
      [{ key: 'TRACK', visible: true }, { key: 'TRACK', selectable: false }],
      [{ key: 'constructor', visible: true }], [{ key: 'ALL', visible: true }]]) {
      await expect(patch(value)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    await expect(inspectPcbFilters(api, { boardId: ' ' })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    await expect(setPourVisibility(api, { boardId })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    await expect(setPourVisibility(api, { boardId, visible: 'false' })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    expect(pcbBridge).not.toHaveBeenCalled();
  });

  it('fails closed on absent or mismatched readbacks before dispatch', async () => {
    const { state, rpc, publish, patch } = fixture();
    rpc.mockResolvedValueOnce(undefined);
    await expect(inspectPcbFilters(api, { boardId })).rejects.toMatchObject({ code: 'FILTER_UNAVAILABLE' });
    state.COPPEROUTLINE.primitive = 'PLANE';
    await expect(patch([{ key: 'TRACK', visible: false }, { key: 'POUR', visible: false }]))
      .rejects.toMatchObject({ code: 'FILTER_UNAVAILABLE' });
    expect(publish).not.toHaveBeenCalled();
  });

  it('stops after a parent change if the host no longer reports its child or the editor lost focus', async () => {
    const { state, publish, patch } = fixture();
    publish.mockImplementationOnce(async () => {
      state.COMPONENT.isVisible = false;
      state.PROPERTY.primitive = 'missing';
    });
    await expect(patch([{ key: 'ATTR', visible: true }, { key: 'COMPONENT', visible: false }]))
      .rejects.toMatchObject({ code: 'FILTER_UNAVAILABLE' });
    expect(publish).toHaveBeenCalledTimes(1);
    publish.mockRejectedValueOnce(new Error('BOARD_CHANGED'));
    await expect(patch([{ key: 'TRACK', visible: false }])).rejects.toThrow('BOARD_CHANGED');
    expect(publish).toHaveBeenCalledTimes(2);
  });

  it('does not report success or repeat dispatch on timeout or a stale panel', async () => {
    const { rpc, publish, patch } = fixture();
    const change = () => patch([{ key: 'TRACK', selectable: false }]);
    publish.mockImplementationOnce(async () => { rpc.mockRejectedValueOnce(new Error('RPC_TIMEOUT')); });
    await expect(change()).rejects.toThrow('RPC_TIMEOUT');
    await expect(change()).rejects.toMatchObject({ code: 'FILTER_NOT_CONFIRMED' });
    expect(publish).toHaveBeenCalledTimes(2);
  });
});
