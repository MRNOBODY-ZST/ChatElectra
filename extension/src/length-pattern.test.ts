import { describe, expect, it } from 'vitest';
import { lengthPattern, type XY } from './length-pattern';
import { segmentDistance } from './region';

const settings = { side: 'left' as const, addMil: 37.1817, maxHeightMil: 60, spacingMil: 8, lobes: 3 };
const line = (start: XY, end: XY, width = 4) => ({ start, end, width });
const straight = line([0, 0], [400, 0]);
const segments = (path: XY[]) => path.slice(1).map(([x, y], i) => ({
  start: { x: path[i][0], y: path[i][1] }, end: { x, y }
}));
const length = (path: XY[]) => segments(path).reduce((sum, s) =>
  sum + Math.hypot(s.end.x - s.start.x, s.end.y - s.start.y), 0);

describe('lengthPattern', () => {
  it('preserves endpoints and straight tails, with a 45 degree slope on each flank', () => {
    const { paths: [path], addedMil, heightMil } = lengthPattern([straight], settings);
    expect(path).toHaveLength(4 * settings.lobes + 2);
    expect(path[0]).toEqual(straight.start);
    expect(path.at(-1)).toEqual(straight.end);
    expect(addedMil[0]).toBeCloseTo(settings.addMil, 10);
    expect(length(path) - 400).toBeCloseTo(settings.addMil, 10);
    expect(heightMil).toBeLessThanOrEqual(settings.maxHeightMil);
    for (const [i, { start, end }] of segments(path).entries()) {
      expect(end.x).toBeGreaterThan(start.x);
      const dy = [0, heightMil, 0, -heightMil][i % 4];
      expect(end.y - start.y).toBeCloseTo(dy, 10);
      if (dy) expect(end.x - start.x).toBeCloseTo(heightMil, 10);
    }
  });

  it('mirrors a single pattern on the requested side relative to travel', () => {
    const left = lengthPattern([straight], settings).paths[0];
    const right = lengthPattern([straight], { ...settings, side: 'right' }).paths[0];
    const reverse = lengthPattern([line(straight.end, straight.start)], settings).paths[0].reverse();
    left.forEach(([x, y], i) => {
      expect(right[i][0]).toBeCloseTo(x, 10);
      expect(right[i][1]).toBeCloseTo(-y, 10);
      expect(reverse[i][0]).toBeCloseTo(x, 10);
      expect(reverse[i][1]).toBeCloseTo(-y, 10);
    });
  });

  it.each([[400, 0], [0, -400], [-300, 300], [300, 300], [-120, -350]])(
    'preserves pair gap on both sides of direction (%i,%i), including bends', (dx, dy) => {
      const span = Math.hypot(dx, dy);
      const a = line([-234.5, 45.5], [-234.5 + dx, 45.5 + dy]);
      const shift = ([x, y]: XY): XY => [x - 11 * dy / span, y + 11 * dx / span];
      const b = line(shift(a.start), shift(a.end), 6);
      for (const side of ['left', 'right'] as const) {
        const { paths, addedMil } = lengthPattern([a, b], { ...settings, side });
        const swapped = lengthPattern([b, a], { ...settings, side });
        for (const [i, l] of [a, b].entries()) {
          expect(paths[i][0]).toEqual(l.start);
          expect(paths[i].at(-1)).toEqual(l.end);
          expect(length(paths[i]) - span).toBeCloseTo(settings.addMil, 9);
          expect(addedMil[i]).toBeCloseTo(settings.addMil, 9);
          paths[i].forEach(([x, y], j) => {
            expect(swapped.paths[1 - i][j][0]).toBeCloseTo(x, 9);
            expect(swapped.paths[1 - i][j][1]).toBeCloseTo(y, 9);
          });
        }
        // The original copper gap is 6 mil, smaller than the 8 mil fold spacing.
        const [p, n] = paths.map(segments);
        for (const [i, { start, end }] of p.entries()) {
          const ux = end.x - start.x, uy = end.y - start.y;
          const offset = (ux * (n[i].start.y - start.y) - uy * (n[i].start.x - start.x)) / Math.hypot(ux, uy);
          expect(offset).toBeCloseTo(11, 9);
          expect(Math.min(...n.map(s => segmentDistance(s, p[i])))).toBeGreaterThanOrEqual(11 - 1e-9);
        }
      }
    }
  );

  it('reserves enough space at both crests and valleys for the inside rail', () => {
    const k = Math.SQRT2 - 1;
    const opts = { ...settings, addMil: 4 * k * 10, lobes: 2, maxHeightMil: 10 };
    const minimumSpan = 40 + 3 * (4 + opts.spacingMil) + 4 * 12 * k;
    const pair = (x: number) => [line([0, 0], [x, 0]), line([0, 12], [x, 12])];
    expect(() => lengthPattern(pair(minimumSpan), opts)).toThrow(/空间不足/);
    const { paths, heightMil } = lengthPattern(pair(minimumSpan + 0.01), opts);
    expect(heightMil).toBeCloseTo(10, 10);
    for (const path of paths) {
      const arms = segments(path).filter((_, i) => i % 2 === 1);
      for (let i = 1; i < arms.length; i++) {
        expect(segmentDistance(arms[i - 1], arms[i]) - 4).toBeGreaterThanOrEqual(opts.spacingMil);
      }
    }
    expect(() => lengthPattern(pair(400), { ...opts, maxHeightMil: 9.999 })).toThrow(/振幅/);
  });

  it('keeps long paths accurate at the supported lobe limit', () => {
    const { paths: [path], addedMil } = lengthPattern([line([-5000, 6500], [-5000, 9500])],
      { ...settings, addMil: 515.193, lobes: 31 });
    expect(path).toHaveLength(126);
    expect(length(path) - 3000).toBeCloseTo(515.193, 8);
    expect(addedMil[0]).toBeCloseTo(515.193, 8);
  });

  it('rejects bad geometry, staggered or reversed pairs, and touching copper', () => {
    for (const bad of [
      [], [straight, straight, straight], [line([0, 0], [0, 0])], [line([NaN, 0], [400, 0])],
      [line([0, 0], [400, Infinity])], [line([0, 0], [400, 0], 0)],
      [straight, line([0, 4], [400, 4])], [straight, line([0, 12], [400, 13])],
      [straight, line([1, 12], [401, 12])], [straight, line([0, 12], [399, 12])],
      [straight, line([400, 12], [0, 12])]
    ]) expect(() => lengthPattern(bad, settings)).toThrow();
  });

  it('rejects invalid, degenerate or oversized tuning requests', () => {
    for (const overrides of [
      { side: 'up' }, { addMil: NaN }, { addMil: 0 }, { addMil: -1 }, { addMil: 1e-12 },
      { spacingMil: -1 }, { spacingMil: Infinity }, { maxHeightMil: 0 }, { maxHeightMil: NaN },
      { lobes: 32 }, { lobes: 0 }, { lobes: 1.1 }, { lobes: Infinity }
    ]) expect(() => lengthPattern([straight], { ...settings, ...overrides } as typeof settings)).toThrow();
    expect(() => lengthPattern([line([0, 0], [50, 0])], settings)).toThrow(/空间不足/);
  });
});
