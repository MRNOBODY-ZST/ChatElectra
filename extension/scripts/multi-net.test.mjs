import { readFileSync } from 'node:fs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyMultipleNets, compareNetOrders, planMultipleNets } from './multi-net.mjs';
import { loadRoutingProblem, readSourceRevision, writeRoutingCopy } from './plan-selected-net.mjs';

vi.mock('./plan-selected-net.mjs', () => ({ loadRoutingProblem: vi.fn(), readSourceRevision: vi.fn(), writeRoutingCopy: vi.fn() }));
const fixture = JSON.parse(readFileSync(new URL('../../tests/cases/shared-corridor/board.json', import.meta.url)));
const session = 'S', boardId = 'BOARD', layer = 1;
const box = (id, left, bottom, right, top) => ({ id, bbox: { left, bottom, right, top } });
const { start, end, widthMil } = fixture.guard;
const guard = box('lock', start.x - widthMil / 2, start.y - widthMil / 2, end.x + widthMil / 2, end.y + widthMil / 2);
const problems = fixture.nets.map(target => {
  const pads = fixture.nets.filter(other => other !== target).flatMap(other => [other.start, other.end].map(({x,y}, i) => {
    const r = fixture.padDiameterMil / 2;
    return box(other.net + i, x-r, y-r, x+r, y+r);
  }));
  return { metadata: { net: target.net, layer, bounds: fixture.bounds, sourceRevision: 'source', gridMil: 10,
    ruleSources: { width: 'fixture', spacing: 'fixture' }, endpointIds: [target.net + '1',target.net + '2'], widthMil: 10, clearanceMil: 6 },
    trace: { ...target, bounds: fixture.bounds, gridMil: fixture.gridMil, widthMil: 10, clearanceMil: 6, obstacles: [guard, ...pads] } };
});
const options = { session, boardId, layer, bounds: fixture.bounds, nets: fixture.nets.map(t => t.net),
  invoke: vi.fn(async () => ({ tools: ['routePathsCopy'] })) };

beforeEach(() => {
  vi.clearAllMocks();
  loadRoutingProblem.mockImplementation(async ({ net }) => problems.find(p => p.metadata.net === net));
  readSourceRevision.mockResolvedValue({ revision: 'source' });
});

describe('two or three competing ordinary nets', () => {
  it('ranks completion first, keeps each net on its own path and is invariant to input order', async () => {
    const plan = await planMultipleNets(options);
    expect(plan.status).toBe('planned');
    expect(plan.orders.map(o => o.completedNets)).toEqual([2, 1]);
    expect(plan.winner.order).toEqual(['KEY_B','LED_A']);
    expect(plan.winner.totalLengthMil).toBeCloseTo(1291.127, 3);
    expect(plan.orders[1].failures[0]).toMatchObject({ net: 'KEY_B', reason: 'no-grid-path' });
    expect(plan.orders[1].failures[0].blockerIds.some(id => id.startsWith('candidate:LED_A:'))).toBe(true);
    const reversed = await planMultipleNets({ ...options, nets: [...options.nets].reverse() });
    expect(reversed).toEqual(plan);
    expect(writeRoutingCopy).not.toHaveBeenCalled();
  });

  it('covers all six orders, with independent budgets', () => {
    const third = { metadata: { net: 'THIRD', layer }, trace: { ...problems[0].trace, start: {x:250,y:360}, end:{x:700,y:360} } };
    const orders = compareNetOrders([...problems, third], 1);
    expect(new Set(orders.map(o => JSON.stringify(o.order))).size).toBe(6);
    for (const order of orders) {
      expect(order.expandedStates).toBeLessThanOrEqual(1);
      expect(order.failures.some(f => f.status === 'budget-exhausted')).toBe(true);
    }
  });

  it('reserves the wider of two clearance rules around planned copper', () => {
    const horizontal = (net, y, gap) => ({ metadata: { net, layer },
      trace: { ...problems[0].trace, start: {x:200,y}, end:{x:400,y}, obstacles: [], clearanceMil: gap } });
    for (const order of compareNetOrders([horizontal('wide', 500, 32), horizontal('narrow', 530, 6)], 20000)) {
      expect(order.completedNets).toBe(1);
      expect(order.failures[0].reason).toBe('endpoint-obstructed');
    }
  });

  it('checks the final revision and rejects application after scope or geometry changed', async () => {
    const plan = await planMultipleNets(options);
    readSourceRevision.mockResolvedValueOnce({revision:'changed'});
    await expect(applyMultipleNets({ ...options, baselineId: plan.baselineId, requestId:'req' })).rejects.toThrow('STALE_BASELINE');
    await expect(applyMultipleNets({ ...options, session: 'other', baselineId: plan.baselineId, requestId:'req' })).rejects.toThrow('STALE_BASELINE');
    expect(writeRoutingCopy).not.toHaveBeenCalled();
  });

  it('uses exactly one grouped copy write and checks bridge capability before dispatch', async () => {
    const plan = await planMultipleNets(options), requestId = 'request';
    const approved = { ...options, baselineId: plan.baselineId, requestId };
    await expect(applyMultipleNets({ ...approved, invoke: vi.fn().mockResolvedValue({tools:['routePathCopy']}) })).rejects.toThrow('UNSUPPORTED_BRIDGE');
    await applyMultipleNets(approved);
    expect(writeRoutingCopy).toHaveBeenCalledTimes(1);
    const [invoke, id, , revision, write, batch] = writeRoutingCopy.mock.calls[0];
    expect([invoke, id, revision, batch]).toEqual([options.invoke, boardId, 'source', true]);
    expect(write).toMatchObject({ boardId, requestId, paths: [{net:'KEY_B'}, {net:'LED_A'}] });
  });

  it('retains unsupported input and prevents partial/budget-limited writes', async () => {
    loadRoutingProblem.mockResolvedValueOnce({ status:'unsupported', reason:'length-matching-constraints' });
    expect(await planMultipleNets(options)).toMatchObject({ status:'unsupported', reason:'length-matching-constraints' });
    await expect(planMultipleNets({ ...options, nets:['A','A'] })).rejects.toThrow('INVALID_INPUT');
    const low = await planMultipleNets({ ...options, maxStates:1 });
    expect(['partial','budget-exhausted']).toContain(low.status);
    expect(low).not.toHaveProperty('baselineId');
    await expect(applyMultipleNets({ ...options, maxStates:1, baselineId: 'a'.repeat(64), requestId: 'req' })).rejects.toThrow('STALE_BASELINE');
    expect(writeRoutingCopy).not.toHaveBeenCalled();
  });
});
