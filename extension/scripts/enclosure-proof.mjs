// Sufficient continuous-geometry certificate for the supported two-pad case.
// The projection of any route, including vertical vias, is continuous in XY.
export function proveRectangularBarrier({ pads, lines, target, guard, layers }) {
  const unknown = reason => ({ status: 'unknown', reason });
  const point = p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite);
  if (typeof guard !== 'string' || !guard || !target || target === guard ||
      !Array.isArray(layers) || !layers.length || new Set(layers).size !== layers.length ||
      !Array.isArray(lines) || !Array.isArray(pads) || pads.length !== 2 ||
      !pads.every(p => p.net === target && layers.includes(p.layer) && point(p.center) &&
        Number.isFinite(p.radius) && p.radius > 0)) return unknown('invalid-or-unsupported-input');
  const witnesses = [];
  let reference;
  for (const layer of layers) {
    const ring = lines.filter(l => l.layer === layer && l.net === guard && l.locked &&
      l.width > 0 && Number.isFinite(l.width) && point(l.a) && point(l.b));
    if (ring.length !== 4) return unknown('four-locked-sides-required');
    const xs = [...new Set(ring.flatMap(l => [l.a[0], l.b[0]]))].sort((a,b) => a-b);
    const ys = [...new Set(ring.flatMap(l => [l.a[1], l.b[1]]))].sort((a,b) => a-b);
    if (xs.length !== 2 || ys.length !== 2) return unknown('nonrectangular-or-open-sides');
    const edges = new Set();
    for (const {a,b} of ring) {
      const horizontal = a[1] === b[1], vertical = a[0] === b[0];
      if (horizontal === vertical) return unknown('degenerate-or-diagonal-side');
      edges.add(horizontal ? 'y'+a[1] : 'x'+a[0]);
    }
    if (edges.size !== 4) return unknown('missing-or-duplicated-side');
    const box = [xs[0],ys[0],xs[1],ys[1]];
    if (reference && !box.every((v,i) => v === reference[i])) return unknown('layer-rings-not-aligned');
    reference = box;
    witnesses.push({ layer, blockerIds: ring.map(l => l.id).sort() });
  }
  const [left,bottom,right,top] = reference;
  function classify(pad) {
    const [x,y] = pad.center, r = pad.radius;
    if (x-r>left && x+r<right && y-r>bottom && y+r<top) return 'inside';
    if (x+r<left || x-r>right || y+r<bottom || y-r>top) return 'outside';
    return 'touching';
  }
  const sides = pads.map(classify);
  if (!sides.includes('inside') || !sides.includes('outside')) return unknown('pads-not-strictly-separated');
  return { status:'unreachable', reason:'closed-rectangular-barrier-on-every-layer', rectangle:reference,
    terminals:pads.map((p,i) => ({id:p.id,side:sides[i]})), witnesses, transitionModel:'vertical vias preserve XY' };
}
