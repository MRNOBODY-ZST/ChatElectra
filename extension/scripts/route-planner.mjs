// Octilinear A* for one bounded, single-layer trace. Coordinates and costs are
// in mil. Input obstacle bounds already include their native copper width.
const directions = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
const minSegment = 0.0001; // routePathCopy rejects segments at or below this length.
const maxObstacleChecks = 2_000_000;

function pointValid(p) {
  return Number.isFinite(p?.x) && Number.isFinite(p?.y);
}

function boxValid(b) {
  return b && [b.left, b.right, b.bottom, b.top].every(Number.isFinite) && b.left <= b.right && b.bottom <= b.top;
}

function inset(box, amount) {
  return { left: box.left + amount, right: box.right - amount, bottom: box.bottom + amount, top: box.top - amount };
}

function inside(p, b) {
  return p.x >= b.left && p.x <= b.right && p.y >= b.bottom && p.y <= b.top;
}

// Restrict the segment's [0,1] parameter to the X and Y slabs. Closed
// intersection conservatively rejects tangency and crossing between grid nodes.
function intersects(a, b, box) {
  let near = 0, far = 1;
  for (const [axis, low, high] of [['x', box.left, box.right], ['y', box.bottom, box.top]]) {
    const delta = b[axis] - a[axis];
    if (delta === 0) {
      if (a[axis] < low || a[axis] > high) return false;
      continue;
    }
    const t1 = (low - a[axis]) / delta, t2 = (high - a[axis]) / delta;
    near = Math.max(near, Math.min(t1, t2));
    far = Math.min(far, Math.max(t1, t2));
    if (near > far) return false;
  }
  return true;
}

// A tree over already inflated boxes prunes whole groups of irrelevant
// obstacles. Keep the leaf predicate and its closed boundary unchanged.
function obstacleTree(boxes) {
  if (boxes.length <= 8) return { boxes };
  const node = { left: Infinity, bottom: Infinity, right: -Infinity, top: -Infinity };
  for (const b of boxes) {
    node.left = Math.min(node.left, b.left);
    node.bottom = Math.min(node.bottom, b.bottom);
    node.right = Math.max(node.right, b.right);
    node.top = Math.max(node.top, b.top);
  }
  const center = node.right - node.left >= node.top - node.bottom
    ? b => b.left + b.right : b => b.bottom + b.top;
  boxes.sort((a, b) => center(a) - center(b));
  const mid = boxes.length >> 1;
  node.first = obstacleTree(boxes.slice(0, mid));
  node.second = obstacleTree(boxes.slice(mid));
  return node;
}

function octile(a, b) {
  const dx = Math.abs(a.x - b.x), dy = Math.abs(a.y - b.y);
  return Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy);
}

function direction(a, b) {
  return directions.findIndex(([x, y]) => x === Math.sign(b.x - a.x) && y === Math.sign(b.y - a.y));
}

function connectors(from, end) {
  const dx = end.x - from.x, dy = end.y - from.y;
  if (dx === 0 || dy === 0 || Math.abs(dx) === Math.abs(dy)) return [[end]];
  const diagonal = Math.min(Math.abs(dx), Math.abs(dy));
  const x = Math.sign(dx) * diagonal, y = Math.sign(dy) * diagonal;
  // Explicitly set the reached axis to its endpoint to avoid a floating-point
  // residual turning a horizontal/vertical leg into a microscopic diagonal.
  const diagonalFirst = { x: Math.abs(dx) <= Math.abs(dy) ? end.x : from.x + x,
    y: Math.abs(dy) <= Math.abs(dx) ? end.y : from.y + y };
  const diagonalLast = { x: Math.abs(dx) <= Math.abs(dy) ? from.x : end.x - x,
    y: Math.abs(dy) <= Math.abs(dx) ? from.y : end.y - y };
  return [[diagonalFirst, end], [diagonalLast, end], [{ x: end.x, y: from.y }, end], [{ x: from.x, y: end.y }, end]];
}

// Min-heap. Prefer a smaller remaining distance when f ties, then generation
// order: repeated calls with identical geometry return the same candidate.
class Frontier {
  entries = [];
  static earlier(a, b) {
    return a.f < b.f || a.f === b.f && (a.h < b.h || a.h === b.h && a.order < b.order);
  }
  push(node) {
    const entries = this.entries;
    let pos = entries.length;
    entries.push(node);
    while (pos > 0) {
      const parent = Math.floor((pos - 1) / 2);
      if (!Frontier.earlier(node, entries[parent])) break;
      entries[pos] = entries[parent];
      pos = parent;
    }
    entries[pos] = node;
  }
  pop() {
    const entries = this.entries, first = entries[0], last = entries.pop();
    if (!entries.length) return first;
    let pos = 0;
    while (2 * pos + 1 < entries.length) {
      let child = 2 * pos + 1;
      if (child + 1 < entries.length && Frontier.earlier(entries[child + 1], entries[child])) child++;
      if (!Frontier.earlier(entries[child], last)) break;
      entries[pos] = entries[child];
      pos = child;
    }
    entries[pos] = last;
    return first;
  }
}

function materialize(goal) {
  const path = [];
  for (let node = goal.node; node; node = node.parent) path.push(node.p);
  path.reverse();
  path.push(...goal.tail);
  const points = [];
  let lastDirection = -1;
  for (const p of path) {
    const previous = points.at(-1);
    if (previous && p.x === previous.x && p.y === previous.y) continue;
    const nextDirection = previous ? direction(previous, p) : -1;
    if (previous && nextDirection === lastDirection) points.pop();
    points.push({ x: p.x, y: p.y });
    lastDirection = nextDirection;
  }
  let lengthMil = 0;
  for (let i = 1; i < points.length; i++) lengthMil += Math.hypot(points[i].x - points[i-1].x, points[i].y - points[i-1].y);
  return { points, lengthMil, bendCount: points.length - 2 };
}

export function planTrace(input) {
  const { start, end, bounds, widthMil, clearanceMil, obstacles, gridMil = 10, maxStates = 20000 } = input ?? {};
  let expandedStates = 0, checks = 0;
  const blockers = new Set();
  const result = (status, reason) => ({ status, reason, gridMil, expandedStates, obstacleChecks: checks,
    blockerIds: [...blockers].sort().slice(0, 32) });
  if (!pointValid(start) || !pointValid(end) || !boxValid(bounds) || !Number.isFinite(widthMil) || widthMil <= 0 ||
      !Number.isFinite(clearanceMil) || clearanceMil < 0 || !Number.isFinite(gridMil) || gridMil <= minSegment ||
      !Number.isSafeInteger(maxStates) || maxStates < 1 || maxStates > 100000 || !Array.isArray(obstacles)) {
    return result('unsupported', 'invalid-geometry');
  }
  if (obstacles.length > 4096) return result('unsupported', 'obstacle-count-limit');
  if (obstacles.some(o => typeof o?.id !== 'string' || !o.id.trim() || !boxValid(o.bbox))) {
    return result('unsupported', 'invalid-obstacle');
  }
  // Keep numerical uncertainty smaller than the editor's minimum segment.
  const maxCoord = Math.max(Math.abs(bounds.left), Math.abs(bounds.right), Math.abs(bounds.bottom), Math.abs(bounds.top));
  if (maxCoord * Number.EPSILON * 16 >= Math.min(minSegment, gridMil)) return result('unsupported', 'coordinate-precision');
  const inner = inset(bounds, widthMil / 2);
  if (!inside(start, inner) || !inside(end, inner)) return result('blocked', 'endpoint-outside-writable-area');
  if (Math.hypot(end.x - start.x, end.y - start.y) <= minSegment) return result('unsupported', 'coincident-endpoints');
  const padding = widthMil / 2 + clearanceMil;
  const boxes = obstacles.map(o => ({ id: o.id, ...inset(o.bbox, -padding) }))
    .filter(b => b.left <= inner.right && b.right >= inner.left && b.bottom <= inner.top && b.top >= inner.bottom);
  for (const box of boxes) {
    if (inside(start, box) || inside(end, box)) blockers.add(box.id);
  }
  if (blockers.size) return result('blocked', 'endpoint-obstructed');
  // A single inflated rectangle spanning the write region separates pads
  // on opposite sides at every grid resolution. No need to exhaust A*.
  for (const box of boxes) {
    const separatesX = box.bottom <= inner.bottom && box.top >= inner.top &&
      Math.min(start.x, end.x) < box.left && Math.max(start.x, end.x) > box.right;
    const separatesY = box.left <= inner.left && box.right >= inner.right &&
      Math.min(start.y, end.y) < box.bottom && Math.max(start.y, end.y) > box.top;
    if (separatesX || separatesY) {
      blockers.add(box.id);
      return result('blocked', 'obstacle-spans-writable-area');
    }
  }

  // Leave small requests and the single-segment repair on the linear path.
  // Each internal and leaf segment-box test consumes the same collision budget.
  const tree = boxes.length < 32 || input.directOnly ? { boxes } : obstacleTree(boxes);
  function clear(a, b, node = tree) {
    if (!node.boxes) {
      if (checks >= maxObstacleChecks) return false;
      checks++;
      if (!intersects(a, b, node)) return true;
      return clear(a, b, node.first) && clear(a, b, node.second);
    }
    for (const box of node.boxes) {
      if (checks >= maxObstacleChecks) return false;
      checks++;
      if (intersects(a, b, box)) {
        blockers.add(box.id);
        return false;
      }
    }
    return true;
  }
  // A local repair authorizes one straight connection between two existing
  // trace ends. Its object scan covers that corridor only. Never launch A*
  // or emit an alternate detour using that narrower scan.
  if (input.directOnly) {
    const dx=Math.abs(start.x-end.x), dy=Math.abs(start.y-end.y);
    if (dx !== 0 && dy !== 0 && dx !== dy) return result('unsupported','trace-gap-not-octilinear');
    if (!clear(start,end)) return result('blocked','trace-gap-obstructed');
    return {...result('planned','direct-trace-gap'),points:[{...start},{...end}],lengthMil:Math.hypot(dx,dy),bendCount:0};
  }
  // The combination of distance and bend penalty uses the incoming direction
  // in the state key. The octile-only heuristic is a lower bound on this cost.
  const bendPenalty = gridMil * 0.5;
  const turn = (a, b) => a < 0 || b < 0 || a === b ? 0 : bendPenalty;
  const frontier = new Frontier(), costs = new Map();
  const blockedTails = new Map();
  let order = 0, goal;
  function enqueue(x, y, d, p, g, parent) {
    const key = x + ',' + y + ',' + d;
    if (g >= (costs.get(key) ?? Infinity)) return;
    // (x,y,d) fixes the previous grid position. A blocked incoming edge
    // stays blocked regardless of the path leading up to its predecessor.
    if (parent && !clear(parent.p, p)) {
      costs.set(key, -Infinity);
      return;
    }
    costs.set(key, g);
    const h = octile(p, end);
    frontier.push({ key, x, y, d, p, g, h, f: g + h, parent, order: order++ });
  }
  enqueue(0, 0, -1, start, 0, null);
  while (frontier.entries.length && expandedStates < maxStates && checks < maxObstacleChecks) {
    const node = frontier.pop();
    if (node.g !== costs.get(node.key)) continue;
    if (goal && node.f >= goal.cost) break;
    expandedStates++;
    // The lattice is anchored at the exact start. Each node can finish using
    // a continuously checked octilinear connector to the exact off-grid end.
    const key = node.x + ',' + node.y;
    // At the same grid point the four possible tails are independent
    // of heading. Cache geometry failures only, never a turn-cost cutoff.
    let failed = blockedTails.get(key) ?? 0;
    for (const [i, tail] of connectors(node.p, end).entries()) {
      const bit = 1 << i;
      if (failed & bit) continue;
      let prev = node.p, d = node.d, cost = node.g, valid = true;
      for (const p of tail) {
        const len = Math.hypot(p.x - prev.x, p.y - prev.y);
        if (len === 0) continue;
        const nextDirection = direction(prev, p);
        cost += len + turn(d, nextDirection);
        if (goal && cost >= goal.cost) { valid = false; break; }
        if (len <= minSegment || !inside(p, inner) || !clear(prev, p)) {
          valid = false;
          failed |= bit;
          blockedTails.set(key, failed);
          break;
        }
        d = nextDirection;
        prev = p;
      }
      if (valid && (!goal || cost < goal.cost)) goal = { node, tail, cost };
    }
    if (goal && goal.cost <= node.f) break;
    for (let d = 0; d < directions.length; d++) {
      if (node.d >= 0 && (node.d + 4) % 8 === d) continue;
      const [dx, dy] = directions[d], x = node.x + dx, y = node.y + dy;
      const p = { x: start.x + x * gridMil, y: start.y + y * gridMil };
      if (!inside(p, inner)) continue;
      const g = node.g + Math.hypot(dx, dy) * gridMil + turn(node.d, d);
      if (goal && g + octile(p, end) >= goal.cost) continue;
      enqueue(x, y, d, p, g, node);
    }
  }
  if (goal) {
    const path = materialize(goal);
    if (path.points.length > 129) return result('unsupported', 'path-segment-limit');
    return { ...result('planned', 'candidate'), ...path };
  }
  if (checks >= maxObstacleChecks) return result('budget-exhausted', 'collision-budget-exhausted');
  if (frontier.entries.length && expandedStates >= maxStates) return result('budget-exhausted', 'state-budget-exhausted');
  return result('blocked', 'no-grid-path');
}
