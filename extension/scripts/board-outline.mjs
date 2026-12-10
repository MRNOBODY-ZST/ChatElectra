// Coordinates here come from native PCB records (mil, Y up), not SVG polygon sources.
// Use exact integer predicates for contour topology. The six-decimal precision
// limit is explicit: don't silently snap an open contour or erase a small hole.
const scale = 1_000_000;
const edgeLimit = 256;
const bbox = (a, b) => ({ left: Math.min(a.x,b.x), right: Math.max(a.x,b.x), bottom: Math.min(a.y,b.y), top: Math.max(a.y,b.y) });
const cross = (a,b,c) => (b.ix-a.ix)*(c.iy-a.iy) - (b.iy-a.iy)*(c.ix-a.ix);
const key = p => p.x + ',' + p.y;
const sign = n => n < 0n ? -1 : n > 0n ? 1 : 0;

function point(x,y) {
  if (!Number.isFinite(x) || !Number.isFinite(y)) return;
  const ix = Math.round(x*scale), iy = Math.round(y*scale);
  if (!Number.isSafeInteger(ix) || !Number.isSafeInteger(iy) || ix/scale !== x || iy/scale !== y) return;
  return {x,y,ix:BigInt(ix),iy:BigInt(iy)};
}

function overlaps(a,b) {
  return a.left <= b.right && a.right >= b.left && a.bottom <= b.top && a.top >= b.bottom;
}

// Each quarter-circle arc with equal |dx| and |dy| lies wholly in its endpoint
// box for either sweep sign. Reserve the entire box rather than route up to its chord.
function parseEdges(shape, edges) {
  const p = shape.path;
  if (!Array.isArray(p) || p.length < 5 || p.length > 4*edgeLimit+2) return false;
  let a = point(p[0],p[1]), index = 2;
  if (!a) return false;
  while (index < p.length) {
    const op = p[index++];
    if (op !== 'L' && op !== 'ARC') return false;
    const arc = op === 'ARC';
    if (arc && ![90,-90].includes(p[index++])) return false;
    do {
      const b = point(p[index++],p[index++]);
      if (!b || key(a) === key(b) || edges.length >= edgeLimit) return false;
      if (arc && (a.ix-b.ix)**2n !== (a.iy-b.iy)**2n) return false;
      edges.push({ id:shape.id, a, b, box:bbox(a,b), arc, width:shape.width });
      a = b;
    } while (!arc && typeof p[index] === 'number');
  }
  return true;
}

function simpleRing(edges) {
  const neighbors = new Map();
  for (const edge of edges) {
    for (const p of [edge.a,edge.b]) {
      const k = key(p);
      if (!neighbors.has(k)) neighbors.set(k,[]);
      neighbors.get(k).push(edge);
    }
  }
  if (edges.length < 3 || [...neighbors.values()].some(list => list.length !== 2)) return false;
  const seen = new Set(), stack = [edges[0]];
  while (stack.length) {
    const edge = stack.pop();
    if (seen.has(edge)) continue;
    seen.add(edge);
    stack.push(...neighbors.get(key(edge.a)), ...neighbors.get(key(edge.b)));
  }
  if (seen.size !== edges.length) return false; // holes, disjoint islands
  for (let i=0; i<edges.length; i++) {
    const u = edges[i];
    for (const v of edges.slice(i+1)) {
      if (!overlaps(u.box,v.box)) continue;
      const shared = [u.a,u.b].find(p => key(p) === key(v.a) || key(p) === key(v.b));
      if (u.arc || v.arc) {
        // Require a single shared endpoint even for the boxes surrounding arcs.
        if (!shared || Math.max(u.box.left,v.box.left) !== Math.min(u.box.right,v.box.right) ||
            Math.max(u.box.bottom,v.box.bottom) !== Math.min(u.box.top,v.box.top)) return false;
      } else if (shared) {
        const a = key(u.a) === key(shared) ? u.b : u.a;
        const b = key(v.a) === key(shared) ? v.b : v.a;
        if (cross(shared,a,b) === 0n && (a.ix-shared.ix)*(b.ix-shared.ix)+(a.iy-shared.iy)*(b.iy-shared.iy) >= 0n) return false;
      } else if (sign(cross(u.a,u.b,v.a))*sign(cross(u.a,u.b,v.b)) <= 0 &&
                 sign(cross(v.a,v.b,u.a))*sign(cross(v.a,v.b,u.b)) <= 0) return false;
    }
  }
  return true;
}

export function boardOutline(shapes) {
  if (!Array.isArray(shapes) || !shapes.length || shapes.length > edgeLimit) return;
  const ids = new Set(), edges = [];
  for (const shape of shapes) {
    if (typeof shape?.id !== 'string' || !shape.id || ids.has(shape.id) || shape.layer !== 11 ||
        !Number.isFinite(shape.width) || shape.width < 0 || !Array.isArray(shape.path) ||
        // On 4.1.128 the project importer labels these BOARD_OUTLINE on disk
        // and getDocumentSource() labels the same records NORMAL on layer 11.
        !(shape.type === 'LINE' || (shape.type === 'POLY' && ['BOARD_OUTLINE','NORMAL'].includes(shape.kind)))) return;
    ids.add(shape.id);
    const p = shape.path;
    if (p[0] === 'R') {
      if (shape.type !== 'POLY' || shapes.length !== 1 || p.length !== 7 || !p.slice(1).every(Number.isFinite) ||
          p[5] !== 0 || p[3] <= 0 || p[4] <= 0) return;
      const right = p[1]+p[3], bottom = p[2]-p[4];
      if (!Number.isFinite(right) || !Number.isFinite(bottom) || right <= p[1] || bottom >= p[2]) return;
      // Seven-field native POLY R: left, top, width, height, rotation, radius in mil.
      // Rotated outlines and radii requiring host-specific clamping are unresolved.
      const radius = p[6];
      if (radius < 0 || radius > Math.min(p[3],p[4])/2) return;
      const result = { ids, width:shape.width, left:p[1], right, bottom, top:p[2], kind:'rectangle', edges:[] };
      if (radius === 0) return result;
      const xRanges = [[p[1],p[1]+radius],[right-radius,right]];
      const yRanges = [[bottom,bottom+radius],[p[2]-radius,p[2]]];
      if ([...xRanges,...yRanges].some(([lo,hi]) => lo >= hi)) return;
      const corners = xRanges.flatMap(([left,right]) => yRanges.map(([bottom,top]) =>
        ({ id:shape.id, width:shape.width, box:{left,right,bottom,top} })));
      return { ...result, kind:'rounded-rectangle', radius, corners };
    }
    if (!parseEdges(shape,edges)) return;
  }
  if (!simpleRing(edges)) return;
  const left = Math.min(...edges.map(e=>e.box.left)), right = Math.max(...edges.map(e=>e.box.right));
  const bottom = Math.min(...edges.map(e=>e.box.bottom)), top = Math.max(...edges.map(e=>e.box.top));
  const rectangle = edges.every(({a,b,arc}) => !arc && (a.x === b.x && [left,right].includes(a.x) ||
    a.y === b.y && [bottom,top].includes(a.y)));
  return { ids, width:Math.max(...edges.map(e=>e.width)), left,right,bottom,top,
    kind:rectangle ? 'rectangle' : 'contour-with-edge-boxes', edges:rectangle ? [] : edges };
}

export function insideOutline(p, outline) {
  if (!(p?.x > outline.left && p.x < outline.right && p.y > outline.bottom && p.y < outline.top)) return false;
  if (outline.kind === 'rounded-rectangle') {
    const r = outline.radius;
    const dx = Math.max(0, outline.left+r-p.x, p.x-(outline.right-r));
    const dy = Math.max(0, outline.bottom+r-p.y, p.y-(outline.top-r));
    return Math.hypot(dx,dy) < r;
  }
  if (!outline.edges.length) return true;
  let inside = false;
  for (const {a,b} of outline.edges) {
    if ((a.y > p.y) !== (b.y > p.y) && p.x < a.x+(p.y-a.y)*(b.x-a.x)/(b.y-a.y)) inside = !inside;
  }
  return inside;
}

export function edgeObstacles(outline, edgeMil, clearanceMil) {
  // Straight sides of an R outline use the inset board bounds. Reserve each
  // rounded corner's full square, as for an explicit quarter-circle ARC.
  return (outline.corners ?? outline.edges).map(({box,id,width},i) => {
    // planTrace already adds clearanceMil and half the proposed trace width.
    const extra = Math.max(0, edgeMil + width/2 - clearanceMil);
    return { id:'board-edge/'+id+'/'+i, bbox:{ left:box.left-extra, right:box.right+extra,
      bottom:box.bottom-extra, top:box.top+extra } };
  });
}
