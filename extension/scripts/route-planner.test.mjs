import { describe, expect, it } from 'vitest';
import { planTrace } from './route-planner.mjs';

const p = (x, y) => ({ x, y });
const box = (left, bottom, right, top) => ({ left, bottom, right, top });
const obs = (id, left, bottom, right, top) => ({ id, bbox: box(left, bottom, right, top) });
const base = { start: p(10, 30), end: p(110, 30), bounds: box(0, 0, 120, 65),
  widthMil: 4, clearanceMil: 2, gridMil: 5, obstacles: [] };

// Independent segment/box SAT check against every permitted output edge.
function disjoint(a, b, r, pad) {
  const left = r.left - pad, right = r.right + pad, bottom = r.bottom - pad, top = r.top + pad;
  if (Math.max(a.x, b.x) < left || Math.min(a.x, b.x) > right ||
      Math.max(a.y, b.y) < bottom || Math.min(a.y, b.y) > top) return true;
  const projections = [p(left, bottom), p(left, top), p(right, bottom), p(right, top)]
    .map(c => (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x));
  return Math.min(...projections) > 0 || Math.max(...projections) < 0;
}

function verify(input, route) {
  expect(route.status).toBe('planned');
  expect(route.points[0]).toEqual(input.start);
  expect(route.points.at(-1)).toEqual(input.end);
  let length = 0;
  const half = input.widthMil / 2, { left, right, top, bottom } = input.bounds;
  for (let i = 1; i < route.points.length; i++) {
    const a = route.points[i - 1], b = route.points[i];
    const dx = Math.abs(b.x - a.x), dy = Math.abs(b.y - a.y);
    expect(dx === 0 || dy === 0 || Math.abs(dx - dy) < 1e-8).toBe(true);
    expect(Math.hypot(dx, dy)).toBeGreaterThan(0.0001);
    expect(Math.min(a.x, b.x)).toBeGreaterThanOrEqual(left + half);
    expect(Math.max(a.x, b.x)).toBeLessThanOrEqual(right - half);
    expect(Math.min(a.y, b.y)).toBeGreaterThanOrEqual(bottom + half);
    expect(Math.max(a.y, b.y)).toBeLessThanOrEqual(top - half);
    for (const o of input.obstacles) expect(disjoint(a, b, o.bbox, half + input.clearanceMil)).toBe(true);
    length += Math.hypot(dx, dy);
  }
  expect(route.lengthMil).toBeCloseTo(length);
  expect(route.bendCount).toBe(route.points.length - 2);
}

describe('single-layer ordinary trace planner', () => {
  it('returns one native segment for a clear exact span', () => {
    const route = planTrace(base);
    verify(base, route);
    expect(route.points).toEqual([base.start, base.end]);
  });

  it.each([
    [p(-7.375, 2.1), p(100.86, 36.525)],
    [p(81.439, 1.88), p(-8.719, -13.33)],
    [p(13.338, 61.325), p(11.753, -38.87)],
  ])('connects off-lattice pad centers without snapping or microsegments', (start, end) => {
    const input = { ...base, bounds: box(-50, -50, 150, 100), start, end };
    verify(input, planTrace(input));
  });

  it.each([false, true])('routes around a protected trace using actual extents and mirrors the available passage (%s)', mirror => {
    const wall = mirror ? obs('locked-line', 52, 23, 54, 65) : obs('locked-line', 52, 0, 54, 37);
    const input = { ...base, obstacles: [wall] };
    const route = planTrace(input);
    verify(input, route);
    expect(planTrace(input)).toEqual(route);
    expect(route.blockerIds).toContain(wall.id);
    expect(route.points.some(c => mirror ? c.y < 19 : c.y > 41)).toBe(true);
    expect(route.points.length).toBeLessThanOrEqual(5);
  });

  it('checks between grid samples, including a diagonal crossing a sub-grid island', () => {
    const input = { ...base, start: p(10, 10), end: p(110, 110), gridMil: 20, bounds: box(0, 0, 130, 130),
      widthMil: 1, clearanceMil: 0.2, obstacles: [obs('island', 19.9, 19.9, 20.1, 20.1)] };
    const route = planTrace(input);
    verify(input, route);
    expect(route.lengthMil).toBeGreaterThan(Math.SQRT2 * 100);
  });

  it('recognizes a closed channel including obstacle inflation and protects trace width at the boundary', () => {
    const input = { ...base, obstacles: [obs('wall', 54, 5, 60, 60)] };
    expect(planTrace(input)).toMatchObject({ status: 'blocked', reason: 'obstacle-spans-writable-area', blockerIds: ['wall'] });
    expect(planTrace({ ...base, start: p(1.9, 30) })).toMatchObject({ status: 'blocked', reason: 'endpoint-outside-writable-area' });
  });

  it('reports no sampled path for a multi-object wall and exposes objects encountered', () => {
    const input = { ...base, obstacles: [obs('half-A', 52, 0, 54, 30), obs('half-B', 52, 30, 54, 65)] };
    expect(planTrace(input)).toMatchObject({ status: 'blocked', reason: 'no-grid-path', blockerIds: ['half-A', 'half-B'] });
  });

  it('distinguishes state-budget exhaustion from a proof of a closed passage', () => {
    const input = { ...base, obstacles: [obs('short', 52, 15, 54, 35)], maxStates: 1 };
    const result = planTrace(input);
    expect(result).toMatchObject({ status: 'budget-exhausted', reason: 'state-budget-exhausted', expandedStates: 1 });
    expect(result.points).toBeUndefined();
    verify(input, planTrace({ ...input, maxStates: 1000 }));
  });

  it('rejects endpoints covered by expanded copper and malformed geometry', () => {
    expect(planTrace({ ...base, obstacles: [obs('via', 8, 33, 12, 35)] })).toMatchObject({ status: 'blocked', blockerIds: ['via'] });
    for (const fields of [{ widthMil: 0 }, { clearanceMil: -1 }, { gridMil: 0 }, { maxStates: Infinity },
      { bounds: box(0, 1, -1, 10) }, { start: p(NaN, 1) }, { end: base.start }, { obstacles: [null] }, { obstacles: null }]) {
      expect(planTrace({ ...base, ...fields }).status).toBe('unsupported');
    }
  });
});

describe('bounded obstacle index', () => {
  it('finds a verified detour on a dense board within the original budgets', () => {
    const obstacles = [obs('wall', 398, 0, 402, 390)];
    for (let y = 10; y < 210; y += 20) {
      for (let x = 12; x < 795; x += 16) obstacles.push(obs(x + '-' + y, x - 2, y - 2, x + 2, y + 2));
    }
    const input = { start: p(25, 300), end: p(775, 300), bounds: box(0, 0, 800, 600),
      widthMil: 6, clearanceMil: 4, gridMil: 10, maxStates: 20000, obstacles };
    const route = planTrace(input);
    verify(input, route);
    expect(route.expandedStates).toBeLessThanOrEqual(input.maxStates);
    expect(route.obstacleChecks).toBeLessThan(2_000_000);
    expect(route.blockerIds).toContain('wall');
    expect(route.bendCount).toBe(2);
    expect(planTrace({ ...input, obstacles: obstacles.toReversed() }).points).toEqual(route.points);
    expect(planTrace({ ...input, directOnly: true }).reason).toBe('trace-gap-obstructed');
  });

  it('keeps tangencies closed and sub-grid corners visible across tree partitions', () => {
    const distant = Array.from({ length: 80 }, (_, i) => obs('pad-' + i, i, 0, i + 1, 1));
    for (const wall of [obs('touch', 54, 34, 55, 38), obs('thin', 33.99, 29.99, 34, 30)]) {
      const original = planTrace({ ...base, obstacles: [wall] });
      const input = { ...base, obstacles: [...distant, wall] };
      const route = planTrace(input);
      verify(input, route);
      expect(route.points).toEqual(original.points);
      expect(route.blockerIds).toContain(wall.id);
    }
  });
});
