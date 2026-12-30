import { describe, expect, it, vi } from 'vitest';
import { inspectLengthGroup, installLengthInspection } from './length-inspect';
import type { OnlineMethods } from './online';

const target = { projectId: 'proj', documentId: 'board' };
const query = { ...target, nets: ['DQ', 'P', 'N'], referenceNets: ['P', 'N'] };
const doc = { uuid: 'board', tabId: 't', parentProjectUuid: 'proj', documentType: 3 };

type Trace = [number, number, number, number, number, number?]; // layer, XY, XY, optional arc angle
type Model = { traces: Trace[]; vias?: number[][]; pads: number[][]; rat?: boolean; extra?: string };
function straight(x: number): Model {
  return { traces: [[1, 0, 0, x, 0]], pads: [[1, 0, 0], [1, x, 0]] };
}

function host(model: Record<string, Model>) {
  const entries = Object.entries(model).flatMap(([net, group]) => {
    const item = (type: string, layerId: number, index: number, componentId?: string) => {
      const primitiveId = net + type + index;
      return { type, net, primitiveId, layerId, componentId, designator: componentId,
        getState_PrimitiveId: () => primitiveId, getState_Net: () => net, getState_Layer: () => layerId };
    };
    return [
      ...group.traces.map(([layer, x, y, u, v, angle], i) => ({
        ...item(angle === undefined ? 'Line' : 'Arc', layer, i),
        getState_StartX: () => x, getState_StartY: () => y, getState_EndX: () => u, getState_EndY: () => v,
        getState_LineWidth: () => 4, getState_ArcAngle: () => angle,
      })),
      ...(group.vias ?? []).map(([x, y, type = 0], i) => ({
        ...item('Via', 12, i), getState_X: () => x, getState_Y: () => y, getState_ViaType: () => type,
      })),
      ...group.pads.map(([layer, x, y], i) => ({
        ...item(layer === 12 ? 'Pad' : 'ComponentPad', layer, i, layer === 12 ? undefined : 'U' + i),
        getState_X: () => x, getState_Y: () => y, getState_PadNumber: () => net + '1',
      })),
      ...(group.extra ? [item(group.extra, 1, 0)] : []),
    ];
  });
  const current = vi.fn(async () => doc);
  const getPins = vi.fn(async (id: string) => entries.filter(e => e.componentId === id));
  const find = vi.fn(async ({ net, cursor }: {net: string; cursor?: string}) => {
    const filtered = entries.filter(e => e.net === net);
    const start = Number(cursor ?? 0), end = start + 2;
    const items = filtered.slice(start, end).map(({ type, net, primitiveId, layerId, componentId, designator }) =>
      ({ type, net, primitiveId, layerId, componentId, designator, locked: false }));
    return { items, total: filtered.length, hasMore: end < filtered.length, nextCursor: end < filtered.length ? String(end) : undefined };
  });
  const reader = (type: string) => ({ getAll: async (net: string) => entries.filter(e => e.type === type && e.net === net) });
  const api = {
    dmt_Project: { getCurrentProjectInfo: async () => ({ uuid: 'proj' }) },
    dmt_SelectControl: { getCurrentDocumentInfo: current },
    pcb_Net: { getNet: async (net: string) => model[net] ? { net, length: 9999 } : undefined },
    pcb_Drc: {
      getAllDifferentialPairs: async () => ({ pair: { name: 'CK', positiveNet: 'P', negativeNet: 'N' } }),
      getAllEqualLengthNetGroups: async () => [{ name: 'lane', nets: ['DQ', 'P', 'N'], color: null }],
    },
    pcb_Document: {
      getCalculatingRatlineStatus: async () => 'active',
      getRatlines: async ({ net }: {net: string}) => ({ items: model[net].rat ? [{ net }] : [], hasMore: false }),
    },
    pcb_Primitive: { findPrimitives: find },
    pcb_PrimitiveLine: reader('Line'), pcb_PrimitiveArc: reader('Arc'), pcb_PrimitiveVia: reader('Via'),
    pcb_PrimitivePad: { get: async (id: string) => entries.find(p => p.primitiveId === id) },
    pcb_PrimitiveComponent: { getAllPinsByPrimitiveId: getPins },
  } as unknown as EDA;
  return { api, current, getPins, find };
}

describe('inspectLengthGroup', () => {
  it('reads paged component pads, signed major arcs and via swaps without adding barrel length', async () => {
    const { api, getPins, find } = host({ P: straight(120), N: straight(80), DQ: {
      traces: [[1, 0, 0, 30, 40], [16, 30, 40, 40, 50, -270]], vias: [[30, 40]], pads: [[1, 0, 0], [12, 40, 50]],
    } });
    const methods: OnlineMethods = new Map();
    installLengthInspection(api, methods);
    const result = await methods.get('inspectLengthGroup')!.invoke(query) as Awaited<ReturnType<typeof inspectLengthGroup>>;
    expect(result).toMatchObject({ ...target, unit: 'mil', tabId: 't', referenceMeanMil: 100, pairSkewMil: 40,
      differentialPairs: { state: 'resolved', items: [{ name: 'CK', pairSkewMil: 40 }] },
      equalLengthGroups: { state: 'resolved', items: [{ name: 'lane', nets: query.nets }] } });
    const [dq, p, n] = result.nets;
    expect(dq).toMatchObject({ net: 'DQ', topology: 'point-to-point', comparable: true, viaCount: 1, padCount: 2,
      byLayer: [{ layer: 1, lineCount: 1, arcCount: 0, centerlineMil: 50 }, { layer: 16, lineCount: 0, arcCount: 1 }] });
    expect(dq.centerlineMil).toBeCloseTo(50 + 15 * Math.PI, 8);
    expect(dq.deviationMil).toBeCloseTo(15 * Math.PI - 50, 8);
    expect([p.deviationMil, n.deviationMil]).toEqual([20, -20]);
    expect(getPins).toHaveBeenCalledTimes(2);
    expect(find).toHaveBeenCalledWith(expect.objectContaining({ cursor: '4', net: 'DQ' }));
  });

  it('shows when adjusting the reference alone cannot fix member skew', async () => {
    const {api} = host({P:straight(100), N:straight(100), D0:straight(91), D1:straight(161),
      open:{...straight(300),rat:true}});
    const result=await inspectLengthGroup(api,{...query,nets:['P','N','D0','D1','open']});
    expect(result.referenceOnlyBound).toMatchObject({shortestNet:'D0',longestNet:'D1',
      bestPossibleWorstErrorMil:35, included:2, excluded:['open']});
  });

  it('accepts a through via at the SMD center when the track starts on the other layer', async () => {
    const { api } = host({ VIP: { traces: [[2, 0, 0, 90, 0]], vias: [[0, 0]], pads: [[1, 0, 0], [2, 90, 0]] }, P: straight(70) });
    const result = await inspectLengthGroup(api, { ...target, nets: ['VIP', 'P'], referenceNets: ['VIP'] });
    expect(result).toMatchObject({ referenceMeanMil: 90, pairSkewMil: null,
      nets: [{ viaCount: 1, comparable: true }, { deviationMil: -20 }] });
  });

  it('does not treat a shared trunk as a reference or infer a match from the remaining good leg', async () => {
    const { api } = host({ P: { ...straight(120), pads: [[1, 0, 0], [1, 60, 0], [1, 120, 0]] }, N: straight(80), DQ: straight(90) });
    const result = await inspectLengthGroup(api, query);
    expect(result.nets[1]).toMatchObject({ centerlineMil: 120, comparable: false, topology: 'multi-terminal', padCount: 3 });
    expect(result).toMatchObject({ referenceMeanMil: null, pairSkewMil: null, differentialPairs: { items: [{ pairSkewMil: null }] } });
    expect(result.nets.every(r => r.deviationMil === null)).toBe(true);
  });

  it('rejects branches, missing layer transitions, ratlines, blind holes, isolated loops, crossings and other copper', async () => {
    const { api } = host({
      tap: { ...straight(100), traces: [[1, 0, 0, 50, 0], [1, 50, 0, 100, 0], [1, 50, 0, 50, 20]] },
      layers: { traces: [[1, 0, 0, 50, 0], [2, 50, 0, 100, 0]], pads: [[1, 0, 0], [2, 100, 0]] },
      open: { ...straight(100), rat: true },
      blind: { traces: [[1, 0, 0, 50, 0], [2, 50, 0, 100, 0]], pads: [[1, 0, 0], [2, 100, 0]], vias: [[50, 0, 1]] },
      loop: { ...straight(100), traces: [[1, 0, 0, 100, 0], [2, 0, 0, 20, 0, 180], [2, 20, 0, 0, 0, 180]] },
      cross: { ...straight(100), traces: [[1, 0, 0, 100, 50], [1, 100, 50, 0, 50], [1, 0, 50, 100, 0]] },
      fill: { ...straight(100), extra: 'Fill' },
    });
    const r = await inspectLengthGroup(api, { ...target, nets: ['tap', 'layers', 'open', 'blind', 'loop', 'cross', 'fill'] });
    expect(r.nets.map(n => n.topology)).toEqual(['branched', 'unknown', 'disconnected', 'unknown', 'unknown', 'unknown', 'unknown']);
    expect(r.nets.every(n => !n.comparable)).toBe(true);
  });

  it('keeps raw lengths if group metadata or pad inventory is unavailable', async () => {
    const { api, find } = host({ DQ: straight(90) });
    Object.assign(api, { pcb_Drc: undefined });
    find.mockRejectedValue(new Error('unsupported'));
    const result = await inspectLengthGroup(api, { ...target, nets: ['DQ'] });
    expect(result).toMatchObject({ equalLengthGroups: {state: 'unknown'}, differentialPairs: {state: 'unknown'},
      nets: [{ padCount: null, topology: 'unknown', centerlineMil: 90, deviationMil: null }] });
  });

  it('does not silently accept stale ratlines or an incomplete last page', async () => {
    const { api, find } = host({ P: straight(100), N: straight(80) });
    Object.assign(api.pcb_Document, { getCanvasUpdateCalculationStatus: async () => 'inactive' });
    const first = await find({ net: 'P' });
    find.mockResolvedValueOnce({ ...first, hasMore: false, nextCursor: undefined });
    const result = await inspectLengthGroup(api, { ...target, nets: ['P', 'N'], referenceNets: ['N'] });
    expect(result.referenceMeanMil).toBeNull();
    expect(result.nets[0].issues).toContain('inventory-unavailable');
    expect(result.nets[1].issues).toContain('ratline-calculation-inactive');
    expect(result.nets[1].comparable).toBe(false);
  });

  it('validates references, geometry and board identity before and after reads', async () => {
    const { api, current } = host({ P: straight(20), N: straight(10), DQ: { ...straight(10), traces: [[1, 0, 0, 10, 0, 360]] } });
    for (const referenceNets of [[], ['Z'], ['P', 'P'], ['P', 'N', 'DQ']]) {
      await expect(inspectLengthGroup(api, { ...query, referenceNets })).rejects.toThrow('referenceNets');
    }
    await expect(inspectLengthGroup(api, { ...query, nets: ['P', 'P'] })).rejects.toThrow('nets');
    await expect(inspectLengthGroup(api, query)).rejects.toThrow('圆弧');
    await expect(inspectLengthGroup(api, { ...query, projectId: 'wrong' })).rejects.toThrow('工程');
    current.mockResolvedValueOnce({ ...doc, documentType: 1 });
    await expect(inspectLengthGroup(api, query)).rejects.toThrow('PCB');
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'other' });
    await expect(inspectLengthGroup(api, { ...target, nets: ['P'] })).rejects.toThrow('标签');
  });
});
