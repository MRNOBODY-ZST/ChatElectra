export type XY = [number, number];

type Line = { start: XY; end: XY; width: number };
type Settings = {
  addMil: number;
  side: 'left' | 'right';
  maxHeightMil: number;
  // Minimum copper edge gap between neighboring folds, not the intra-pair gap.
  spacingMil: number;
  lobes: number;
};

const k = Math.SQRT2 - 1;
const epsilon = 1e-7;
const minSegment = 0.0001; // Same minimum as route-path.
const positive = (n: number) => Number.isFinite(n) && n > 0;
const point = (p: XY) => Array.isArray(p) && p.length === 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]);
const delta = (a: XY, b: XY): XY => [b[0] - a[0], b[1] - a[1]];

// Coordinates are in mil. Both inputs must already have the same station range
// and direction. No obstacle search or automatic choice of side or lobe count.
export function lengthPattern(lines: Line[], params: Settings): { paths: XY[][]; addedMil: number[]; heightMil: number } {
  if (!Array.isArray(lines) || (lines.length !== 1 && lines.length !== 2)) throw Error('补长需要一条或两条直线');
  for (const line of lines) {
    if (!line || !point(line.start) || !point(line.end) || !positive(line.width)) throw Error('补长直线的端点或线宽无效');
  }
  if (!params || !positive(params.addMil) || !positive(params.maxHeightMil) || !positive(params.spacingMil) ||
      (params.side !== 'left' && params.side !== 'right')) throw Error('补长增量、振幅和折返间距须为有限正数，方向须为 left 或 right');
  const { addMil, lobes, side, maxHeightMil, spacingMil } = params;
  if (!Number.isInteger(lobes) || lobes < 1 || lobes > 31) throw Error('折数须为 1 至 31 的整数');

  const [a, b] = lines;
  const [dx, dy] = delta(a.start, a.end);
  const length = Math.hypot(dx, dy);
  if (!positive(length)) throw Error('直线长度无效');
  const ux = dx / length, uy = dy / length;
  const nx = side === 'left' ? -uy : uy, ny = side === 'left' ? ux : -ux;
  let separation = 0;
  if (b) {
    const [bx, by] = delta(b.start, b.end);
    const [sx, sy] = delta(a.start, b.start);
    separation = sx * nx + sy * ny;
    if (!(Math.hypot(bx - dx, by - dy) <= epsilon && Math.abs(sx * ux + sy * uy) <= epsilon)) {
      throw Error('双线须平行同向、等长且首尾对齐');
    }
    if (!Number.isFinite(separation) || Math.abs(separation) <= (a.width + b.width) / 2) throw Error('双线铜边相交或重叠');
  }
  // Each lobe replaces 2h of straight track by two diagonals of length sqrt(2)h.
  const heightMil = addMil / (2 * k * lobes);
  if (heightMil > maxHeightMil) throw Error('所需振幅超过 maxHeightMil');
  // Offset each rail from the pair midpoint. The intersection of a parallel
  // diagonal with its flat shifts by q*tan(22.5°), opposite on the two slopes.
  const shifts = lines.map((_, i) => (i === 0 ? -1 : 1) * separation * k / 2);
  const crest = Math.max(...lines.map((l, i) => l.width + spacingMil - 2 * shifts[i]));
  const valley = Math.max(...lines.map((l, i) => l.width + spacingMil + 2 * shifts[i]));
  const tail = Math.max(...shifts);
  const needed = lobes * (2 * heightMil + crest) + (lobes - 1) * valley + 2 * tail;
  const extra = (length - needed) / (2 * lobes + 1);
  if (!(extra > minSegment)) throw Error('直段空间不足，无法同时保留两端直线、振幅和折返铜边距');

  const paths = lines.map(({ start, end }, i) => {
    const at = (x: number, y: number): XY => [start[0] + x * ux + y * nx, start[1] + x * uy + y * ny];
    const path: XY[] = [[...start]];
    for (let j = 0; j < lobes; j++) {
      const base = tail + extra + j * (2 * heightMil + crest + valley + 2 * extra);
      const rise = base - shifts[i], fall = base + 2 * heightMil + crest + extra + shifts[i];
      path.push(at(rise, 0), at(rise + heightMil, heightMil), at(fall - heightMil, heightMil), at(fall, 0));
    }
    path.push([...end]);
    return path;
  });
  const addedMil = paths.map((path, i) => {
    let total = 0;
    for (let j = 1; j < path.length; j++) {
      const segment = Math.hypot(...delta(path[j - 1], path[j]));
      if (!(segment > minSegment)) throw Error('补长段过短或坐标无效');
      total += segment;
    }
    const added = total - Math.hypot(...delta(lines[i].start, lines[i].end));
    if (!Number.isFinite(added) || Math.abs(added - addMil) > epsilon) throw Error('坐标精度不足，补长增量未通过复算');
    return added;
  });
  return { paths, addedMil, heightMil };
}
