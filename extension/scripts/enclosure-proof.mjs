// A sufficient certificate for routes whose XY projection is continuous,
// including layer changes through vertical vias. The caller supplies the full
// list of enabled routing copper layers and disks containing the two terminals.
const MAX_INPUT_LINES = 50_000;
const MAX_GUARD_LINES = 4096;
const MAX_RING_SIDES = 256;
const MAX_PAIR_CHECKS = 250_000;
const unknown = reason => ({ status: 'unknown', reason });
const named = value => typeof value === 'string' && value.length <= 1024 && value.trim().length > 0;
const physicalCopper = id => id === 1 || id === 2 || (Number.isInteger(id) && id >= 15 && id <= 44);
const xy = p => Array.isArray(p) && p.length === 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]);
const positive = n => Number.isFinite(n) && n > 0;

// Decode the exact finite binary64 values onto one common integer grid.
// No coordinate or near-coincident vertex is snapped to a tolerance.
function exactGrid(numbers) {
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

const cross = (a,b,c) => (b.x-a.x)*(c.y-a.y) - (b.y-a.y)*(c.x-a.x);
const dot = (ax,ay,bx,by) => ax*bx + ay*by;
const cmp = (a,b) => a < b ? -1 : a > b ? 1 : 0;
const comparePoint = (a,b) => cmp(a.x,b.x) || cmp(a.y,b.y);
const between = (n,a,b) => (a <= n && n <= b) || (b <= n && n <= a);

function intersects(a,b,c,d) {
  const abC = cross(a,b,c), abD = cross(a,b,d), cdA = cross(c,d,a), cdB = cross(c,d,b);
  const on = (p,q,r) => between(r.x,p.x,q.x) && between(r.y,p.y,q.y);
  return (abC === 0n && on(a,b,c)) || (abD === 0n && on(a,b,d)) ||
    (cdA === 0n && on(c,d,a)) || (cdB === 0n && on(c,d,b)) ||
    (((abC < 0n && abD > 0n) || (abC > 0n && abD < 0n)) &&
     ((cdA < 0n && cdB > 0n) || (cdA > 0n && cdB < 0n)));
}

function canonical(vertices) {
  const corners = [];
  for (let i=0; i<vertices.length; i++) {
    const a = vertices[(i+vertices.length-1)%vertices.length], b = vertices[i], c = vertices[(i+1)%vertices.length];
    if (cross(a,b,c) !== 0n) corners.push(b);
    else if (dot(b.x-a.x,b.y-a.y,c.x-b.x,c.y-b.y) <= 0n) return; // reversal or repeated vertex
  }
  if (corners.length < 3) return;
  let first = 0;
  for (let i=1; i<corners.length; i++) if (comparePoint(corners[i], corners[first]) < 0) first = i;
  const n = corners.length;
  const dir = comparePoint(corners[(first+1)%n],corners[(first+n-1)%n]) < 0 ? 1 : -1;
  return corners.map((_,i) => corners[(first+n+dir*i)%n]);
}

function ringsOnLayer(edges) {
  const adjacent = new Map();
  for (const edge of edges) {
    for (const p of [edge.a,edge.b]) {
      if (!adjacent.has(p)) adjacent.set(p,new Set());
      adjacent.get(p).add(edge);
    }
  }
  // Discard dead ends. A component with multiple connected cycles may have
  // other usable cycles; this bounded verifier leaves that component unknown.
  const leaves = [...adjacent.keys()].filter(p => adjacent.get(p).size === 1);
  while (leaves.length) {
    const p = leaves.pop();
    for (const e of adjacent.get(p)) {
      const next = e.a === p ? e.b : e.a;
      adjacent.get(next).delete(e);
      if (adjacent.get(next).size === 1) leaves.push(next);
    }
    adjacent.get(p).clear();
  }
  const rings = new Map(), seen = new Set();
  let overBudget = false;
  for (const start of adjacent.keys()) {
    if (seen.has(start) || !adjacent.get(start).size) continue;
    const stack = [start], component = [];
    seen.add(start);
    while (stack.length) {
      const p = stack.pop();
      component.push(p);
      for (const edge of adjacent.get(p)) {
        const next = edge.a === p ? edge.b : edge.a;
        if (!seen.has(next)) { seen.add(next); stack.push(next); }
      }
    }
    if (component.length > MAX_RING_SIDES) { overBudget = true; continue; }
    if (component.length < 3 || component.some(p => adjacent.get(p).size !== 2)) continue;
    const vertices = [], ordered = [];
    let p = start, previous;
    do {
      vertices.push(p);
      const [a,b] = adjacent.get(p);
      const step = a === previous ? b : a;
      ordered.push(step);
      p = step.a === p ? step.b : step.a;
      previous = step;
    } while (p !== start);
    const polygon = canonical(vertices);
    if (polygon) rings.set(polygon.map(v => v.key).join(';'), {polygon, edges:ordered});
  }
  return {rings, overBudget};
}

function simpleRing(polygon) {
  const n = polygon.length;
  for (let i=0; i<n; i++) {
    for (let j=i+2; j<n; j++) {
      if (i===0 && j===n-1) continue;
      if (intersects(polygon[i],polygon[(i+1)%n],polygon[j],polygon[(j+1)%n])) return false;
    }
  }
  return true;
}

function inside(p, polygon) {
  let winding = 0;
  for (let i=0; i<polygon.length; i++) {
    const a = polygon[i], b = polygon[(i+1)%polygon.length];
    if (a.y <= p.y && p.y < b.y && cross(a,b,p) > 0n) winding++;
    if (b.y <= p.y && p.y < a.y && cross(a,b,p) < 0n) winding--;
  }
  return winding !== 0;
}

// Strict disk/capsule separation, including when the nearest point is an end cap.
// Compare squared distances with exact integers, keeping diameters undivided.
function clears(p, edge) {
  const {a,b} = edge;
  const dx = b.x-a.x, dy = b.y-a.y, px = p.x-a.x, py = p.y-a.y;
  const norm = dot(dx,dy,dx,dy), t = dot(dx,dy,px,py);
  const diameter = 2n*p.radius + edge.width;
  if (t <= 0n) return 4n*dot(px,py,px,py) > diameter*diameter;
  if (t >= norm) {
    const qx=p.x-b.x, qy=p.y-b.y;
    return 4n*dot(qx,qy,qx,qy) > diameter*diameter;
  }
  const area = cross(a,b,p);
  return 4n*area*area > diameter*diameter*norm;
}

function rectangle(polygon) {
  if (polygon.length !== 4 || polygon.some((a,i) => {
    const b = polygon[(i+1)%4];
    return a.x!==b.x && a.y!==b.y;
  })) return;
  const xs = polygon.map(p => p.xy[0]), ys = polygon.map(p => p.xy[1]);
  return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
}

function verify(input, rectangleOnly) {
  if (!input || typeof input !== 'object') return unknown('invalid-or-unsupported-input');
  const {target,guard,pads,lines,layers} = input;
  if (!named(guard) || !named(target) || guard===target || !Array.isArray(layers) || !layers.length ||
      layers.length > 32 || ![...layers].every(physicalCopper) || new Set(layers).size !== layers.length ||
      !Array.isArray(pads) || pads.length!==2 || ![...pads].every(p => p && named(p.id) && p.net===target &&
        layers.includes(p.layer) && xy(p.center) && positive(p.radius)) || pads[0].id===pads[1].id ||
      !Array.isArray(lines)) return unknown('invalid-or-unsupported-input');
  if (lines.length > MAX_INPUT_LINES) return unknown('barrier-proof-input-budget');
  const lineIds = new Set(pads.map(p=>p.id)), candidates = [];
  for (const line of lines) {
    if (!line || !named(line.id) || lineIds.has(line.id)) return unknown('missing-or-duplicate-primitive-id');
    lineIds.add(line.id);
    if (physicalCopper(line.layer) && !layers.includes(line.layer)) return unknown('incomplete-routing-layer-list');
    if (line.net!==guard) continue;
    if (!Number.isInteger(line.layer) || typeof line.locked !== 'boolean') return unknown('unknown-guard-layer-or-lock');
    if (!layers.includes(line.layer) || !line.locked) continue;
    if (line.type !== undefined && line.type !== 'Line' && line.type !== 'LINE') return unknown('unsupported-guard-primitive');
    if (!positive(line.width) || !xy(line.a) || !xy(line.b) || (line.a[0]===line.b[0] && line.a[1]===line.b[1])) {
      return unknown('invalid-locked-guard-geometry');
    }
    candidates.push(line);
  }
  if (candidates.length > MAX_GUARD_LINES) return unknown('barrier-proof-input-budget');
  const scale = exactGrid([...candidates.flatMap(l => [...l.a,...l.b,l.width]), ...pads.flatMap(p=>[...p.center,p.radius])]);
  const byLayer = new Map(layers.map(l => [l,[]])), points = new Map();
  function vertex(xy) {
    const key = xy.join(',');
    if (!points.has(key)) points.set(key,{key,xy:[...xy],x:scale(xy[0]),y:scale(xy[1])});
    return points.get(key);
  }
  for (const l of candidates) byLayer.get(l.layer).push({id:l.id, a:vertex(l.a), b:vertex(l.b), width:scale(l.width)});
  const disks = pads.map(p => ({...vertex(p.center), radius:scale(p.radius)}));
  const perLayer = [];
  const skippedLayers = [];
  for (const [layer,edges] of byLayer) {
    if (rectangleOnly && edges.length!==4) return unknown('four-locked-sides-required');
    const {rings,overBudget} = ringsOnLayer(edges);
    if (overBudget) skippedLayers.push(layer);
    if (!rings.size) return {...unknown(overBudget ? 'closed-ring-size-budget' : 'no-supported-closed-locked-ring-on-layer'), layer};
    perLayer.push(rings);
  }
  let budget = MAX_PAIR_CHECKS, aligned = false;
  for (const key of [...perLayer[0].keys()].sort()) {
    if (!perLayer.every(rings => rings.has(key))) continue;
    aligned = true;
    const matched = perLayer.map(rings => rings.get(key));
    const polygon = matched[0].polygon, box = rectangle(polygon);
    if (rectangleOnly && !box) continue;
    budget -= polygon.length*polygon.length;
    if (budget < 0) return unknown('barrier-proof-intersection-budget');
    if (!simpleRing(polygon)) continue;
    const sides = disks.map(p => inside(p, polygon) ? 'inside' : 'outside');
    if (sides[0] === sides[1] || disks.some(p => matched.some(ring => !ring.edges.every(e => clears(p,e))))) continue;
    return {status:'unreachable',reason: box ? 'closed-rectangular-barrier-on-every-layer' : 'closed-polygonal-barrier-on-every-layer',
      ...(box ? {rectangle:box} : {}), polygon:polygon.map(p=>p.xy),
      terminals:pads.map((p,i)=>({id:p.id,side:sides[i]})),
      witnesses:matched.map((r,i)=>({layer:layers[i],blockerIds:r.edges.map(e=>e.id).sort(),
        orderedBlockerIds:r.edges.map(e=>e.id)})),
      transitionModel:'vertical vias preserve XY'};
  }
  if (skippedLayers.length) return {...unknown('closed-ring-size-budget'), layers:skippedLayers};
  return unknown(aligned ? 'no-simple-ring-strictly-separates-terminal-disks' : 'layer-rings-not-aligned');
}

export function proveLockedBarrier(input) { return verify(input, false); }
export function proveRectangularBarrier(input) { return verify(input, true); }
