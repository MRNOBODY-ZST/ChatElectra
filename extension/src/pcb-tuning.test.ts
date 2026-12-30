import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BoardAccessError } from './board-context';
import { pcbBridge } from './editor-bridge';
import { pcbTuning } from './pcb-tuning';

vi.mock('./editor-bridge', () => ({ pcbBridge: vi.fn() }));
beforeEach(() => vi.resetAllMocks());

const settings = { corner: 'line45', singleSide: true, gapMil: 15, minAmplitudeMil: 21.5 };
const pair = { name: 'USB', positiveNet: 'D+', negativeNet: 'D-' };

function fixture() {
  const doc = { uuid: 'pcb', tabId: 'tab', parentProjectUuid: 'project', documentType: 3 };
  const current = vi.fn(async () => doc);
  const getPairs = vi.fn<() => Promise<unknown>>(async () => [pair]);
  const getGroups = vi.fn<() => Promise<unknown>>(async () => [{ name: 'bus', nets: ['D+', 'D-', 'S'] }]);
  const getNets = vi.fn(async () => [
    { net: 'D+', length: 120 }, { net: 'D-', length: 130.5 }, { net: 'S', length: 0 },
    { net: 'A', length: 42 }, { net: 'GND', length: 500 }
  ]);
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: current },
    pcb_Drc: { getAllDifferentialPairs: getPairs, getAllEqualLengthNetGroups: getGroups },
    pcb_Net: { getAllNets: getNets }
  } as unknown as EDA;
  const publish = vi.fn(async () => {});
  const verify = vi.fn(async () => {});
  const rpc = vi.fn<() => Promise<unknown>>().mockResolvedValueOnce([3]).mockResolvedValue([6, 4]);
  vi.mocked(pcbBridge).mockResolvedValue({ publish, rpc, verify });
  const run = (action: string, fields: Record<string, unknown> = {}) => pcbTuning(api, { boardId: 'pcb', action, ...fields });
  return { run, api, doc, current, getPairs, getNets, getGroups, publish, rpc, verify };
}

describe('PCB tuning readback', () => {
  it('reads whole-net lengths in mil and group deltas without a private UI bridge', async () => {
    const { run } = fixture();
    expect(await run('inspect', { nets: ['A', 'S'] })).toMatchObject({
      boardId: 'pcb', unit: 'mil', incomplete: false, scope: 'whole-net',
      differentialPairs: [{ ...pair, differenceMil: 10.5 }],
      equalLengthGroups: [{ name: 'bus', nets: ['D+', 'D-', 'S'], spreadMil: 130.5 }],
      netLengths: [{ net: 'A', lengthMil: 42 }, { net: 'S', lengthMil: 0 },
        { net: 'D+', lengthMil: 120 }, { net: 'D-', lengthMil: 130.5 }]
    });
    expect(pcbBridge).not.toHaveBeenCalled();
  });

  it('accepts keyed pairs, reports ambiguous or unavailable lengths and unknown formats', async () => {
    const { run, getPairs, getGroups, getNets } = fixture();
    getPairs.mockResolvedValue({ usb: pair, broken: { name: 'no members' } });
    getGroups.mockResolvedValue([{ name: 'bus', nets: ['D+', 'D-'] }, { name: 'x', nets: 'wrong' }]);
    getNets.mockResolvedValue([{ net: 'D+', length: 10 }, { net: 'D+', length: 20 }, { net: 'D-', length: NaN }]);
    expect(await run('inspect', { nets: ['missing'] })).toMatchObject({
      incomplete: true, differentialPairs: [{ ...pair, differenceMil: null }], equalLengthGroups: [{ spreadMil: null }],
      netLengths: [{ net: 'missing', lengthMil: null }, { net: 'D+', lengthMil: null }, { net: 'D-', lengthMil: null }],
      unmodeled: { differentialPairs: 1, equalLengthGroups: 1 }
    });
  });

  it('rejects a changed target or failed SDK read instead of reporting empty groups', async () => {
    const { run, doc, current, getPairs } = fixture();
    await expect(run('inspect', { boardId: 'other' })).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(getPairs).not.toHaveBeenCalled();
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'elsewhere' });
    await expect(run('inspect')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    getPairs.mockResolvedValue(undefined);
    await expect(run('inspect')).rejects.toMatchObject({ code: 'TUNING_UNAVAILABLE' });
  });
});

describe('PCB interactive tools', () => {
  it.each([
    ['single', 'equalLengthTuning', false],
    ['differential', 'equalLengthTuning', true],
    ['routeDifferential', 'tool', 'draw(difftrack)']
  ] as const)('dispatches %s without committing geometry', async (action, topic, payload) => {
    const { run, api, rpc, publish, verify } = fixture();
    expect(await run(action)).toMatchObject({
      action, dispatched: true, state: 'drawing', before: [3], after: [6, 4],
      requiresInteraction: true, toolVerified: false, geometryVerified: false
    });
    expect(pcbBridge).toHaveBeenCalledWith(api, 'pcb');
    expect(rpc.mock.calls).toEqual([['getPcbScene', ''], ['getPcbScene', '']]);
    expect(publish.mock.calls).toEqual([[topic, payload]]);
    expect(verify).toHaveBeenCalledTimes(2);
  });

  it.each([
    ['single', { ...settings, additionalLengthMil: 12.3 }, { restrictLength: true, additionalLength: 1.23 }],
    ['differential', { ...settings, corner: 'arc90', singleSide: false, targetLengthMil: 920 },
      { restrictLength: true, addedTo: 92, additionalLength: 0 }],
    ['single', { ...settings, corner: 'line90' }, { restrictLength: false, additionalLength: 0 }]
  ] as const)('converts %s settings once, without a global preference update', async (action, options, length) => {
    const { run, publish } = fixture();
    expect(await run(action, { settings: options })).toMatchObject({ requestedSettings: options });
    expect(publish.mock.calls).toEqual([['toggle', {
      command: 'draw(snake_track)', isDiffPair: action === 'differential',
      data: { type: options.corner, isSingleSide: options.singleSide, width: 1.5, minHeight: 2.15, ...length }
    }]]);
  });

  it('handles cancellation and avoids sending a command to an idle canvas', async () => {
    const { run, publish, rpc } = fixture();
    expect(await run('cancel')).toMatchObject({ dispatched: false, state: 'idle' });
    expect(publish).not.toHaveBeenCalled();
    rpc.mockResolvedValueOnce([6, 4]).mockResolvedValueOnce([2]);
    expect(await run('cancel')).toMatchObject({ dispatched: true, state: 'idle', requiresInteraction: false });
    expect(publish.mock.calls).toEqual([['userCancelCurrentCommand', { command: true }]]);
  });

  it('does not interrupt a drawing, placement, malformed scene or changed tab', async () => {
    const { run, publish, verify, rpc } = fixture();
    verify.mockRejectedValueOnce(new Error('focus changed'));
    await expect(run('single')).rejects.toThrow('focus changed');
    await expect(run('differential')).rejects.toMatchObject({ code: 'CANVAS_BUSY' });
    rpc.mockResolvedValueOnce([5]).mockResolvedValueOnce([]);
    await expect(run('cancel')).rejects.toMatchObject({ code: 'CANVAS_BUSY' });
    await expect(run('routeDifferential')).rejects.toMatchObject({ code: 'TUNING_UNAVAILABLE' });
    expect(publish).not.toHaveBeenCalled();
  });

  it('reports an unconfirmed dispatch without retrying', async () => {
    const { run, publish, rpc } = fixture();
    rpc.mockRejectedValueOnce(new Error('timeout'));
    expect(await run('single')).toMatchObject({ dispatched: true, state: 'unconfirmed', after: null });
    expect(publish).toHaveBeenCalledTimes(1);
  });

  it('propagates a changed board during readback after a single dispatch', async () => {
    const { run, publish, rpc } = fixture();
    rpc.mockRejectedValueOnce(new BoardAccessError('BOARD_CHANGED', 'changed'));
    await expect(run('single')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(publish).toHaveBeenCalledTimes(1);
  });

  it('rejects unknown controls, incompatible fields and invalid units before accessing the host', async () => {
    const { run, current } = fixture();
    for (const invalid of [null, [], {}, { ...settings, singleSide: 'true' }, { ...settings, corner: '45' },
      { ...settings, gapMil: 0 }, { ...settings, minAmplitudeMil: Infinity }, { ...settings, startPoint: {} },
      { ...settings, additionalLengthMil: -1 }, { ...settings, targetLengthMil: '200' },
      { ...settings, additionalLengthMil: 10, targetLengthMil: 100 }]) {
      await expect(run('single', { settings: invalid })).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    for (const [action, fields] of [['inspect', { settings }], ['inspect', { nets: ['A', 'A'] }],
      ['inspect', { nets: [''] }], ['single', { boardId: '' }], ['routeDifferential', { settings }],
      ['cancel', { nets: [] }], ['single', { command: 'anything' }], ['toggle', {}]] as const) {
      await expect(run(action, fields)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    expect(current).not.toHaveBeenCalled();
    expect(pcbBridge).not.toHaveBeenCalled();
  });
});
