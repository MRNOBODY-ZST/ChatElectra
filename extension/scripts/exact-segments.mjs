// Decode the exact finite binary64 values onto one common integer grid.
// No coordinate or near-coincident vertex is snapped to a tolerance.
export function exactGrid(numbers) {
  const bits = new DataView(new ArrayBuffer(8));
  const parts = new Map();
  let least = Infinity;
  for (const value of numbers) {
    if (value === 0 || parts.has(value)) continue;
    bits.setFloat64(0, Math.abs(value));
    const word = bits.getBigUint64(0);
    const exponentBits = Number(word >> 52n);
    const exponent = Math.max(1, exponentBits) - 1075;
    let mantissa = word & ((1n << 52n) - 1n);
    if (exponentBits) mantissa += 1n << 52n;
    parts.set(value, [value < 0 ? -mantissa : mantissa, exponent]);
    least = Math.min(least, exponent);
  }
  const scaled = new Map([[0, 0n]]);
  for (const [value, [mantissa, exponent]] of parts) scaled.set(value, mantissa << BigInt(exponent - least));
  return value => scaled.get(value);
}

export const cross = (a,b,c) => (b.x-a.x)*(c.y-a.y) - (b.y-a.y)*(c.x-a.x);
export const dot = (ax,ay,bx,by) => ax*bx + ay*by;
const between = (n,a,b) => (a <= n && n <= b) || (b <= n && n <= a);

export function intersects(a,b,c,d) {
  const abC = cross(a,b,c), abD = cross(a,b,d), cdA = cross(c,d,a), cdB = cross(c,d,b);
  const on = (p,q,r) => between(r.x,p.x,q.x) && between(r.y,p.y,q.y);
  return (abC === 0n && on(a,b,c)) || (abD === 0n && on(a,b,d)) ||
    (cdA === 0n && on(c,d,a)) || (cdB === 0n && on(c,d,b)) ||
    (((abC < 0n && abD > 0n) || (abC > 0n && abD < 0n)) &&
     ((cdA < 0n && cdB > 0n) || (cdA > 0n && cdB < 0n)));
}

// Strict disk/capsule separation, including when the nearest point is an end cap.
// Compare squared distances with exact integers, keeping diameters undivided.
export function pointClearsSegment(p, a, b, diameter) {
  const dx = b.x-a.x, dy = b.y-a.y, px = p.x-a.x, py = p.y-a.y;
  const norm = dot(dx,dy,dx,dy), t = dot(dx,dy,px,py);
  if (t <= 0n) return 4n*dot(px,py,px,py) > diameter*diameter;
  if (t >= norm) {
    const qx=p.x-b.x, qy=p.y-b.y;
    return 4n*dot(qx,qy,qx,qy) > diameter*diameter;
  }
  const area = cross(a,b,p);
  return 4n*area*area > diameter*diameter*norm;
}

// Only the direct, fixed candidate is certified. Verify that the SDK line
// agrees with its queried copper envelope before replacing a bounding box.
export function straightGapClearsLine(gap, widthMil, clearanceMil, line, bbox) {
  if (line?.kind !== 'line' || ![widthMil, line.widthMil].every(n => Number.isFinite(n) && n > 0) ||
      !Number.isFinite(clearanceMil) || clearanceMil < 0) return false;
  const points = [gap.start, gap.end, line.start, line.end];
  const coordinates = points.flatMap(p => [p?.x, p?.y]);
  if (!coordinates.every(Number.isFinite) ||
      line.start.x === line.end.x && line.start.y === line.end.y) return false;
  const half = line.widthMil / 2;
  const expected = {
    left: Math.min(line.start.x,line.end.x)-half, right: Math.max(line.start.x,line.end.x)+half,
    bottom: Math.min(line.start.y,line.end.y)-half, top: Math.max(line.start.y,line.end.y)+half
  };
  const allowance = 16*Number.EPSILON*Math.max(1,widthMil,line.widthMil,...coordinates.map(Math.abs));
  if (!Object.entries(expected).every(([k,v]) => Number.isFinite(bbox?.[k]) &&
      Math.abs(bbox[k]-v) <= allowance)) return false;

  const scale = exactGrid([...coordinates, widthMil, line.widthMil, clearanceMil, allowance]);
  const [a,b,c,d] = points.map(p => ({x:scale(p.x), y:scale(p.y)}));
  if (intersects(a,b,c,d)) return false;
  // For disjoint closed 2D segments, the minimum distance is attained by
  // at least one endpoint. Reserve extra distance for the observed SDK envelope tolerance.
  const diameter = scale(widthMil) + scale(line.widthMil) + 2n*scale(clearanceMil) + 4n*scale(allowance);
  return pointClearsSegment(a,c,d,diameter) && pointClearsSegment(b,c,d,diameter) &&
         pointClearsSegment(c,a,b,diameter) && pointClearsSegment(d,a,b,diameter);
}
