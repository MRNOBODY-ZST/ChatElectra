"""Bounded, octilinear alternatives for *existing* branch copper.

Use expanded obstacles for the grid search and independently recheck the full
candidate polyline with the original centreline radii before reporting it.
"""

import heapq
import itertools
import math
from dataclasses import dataclass
from functools import cached_property

from pcb_geometry import ALL, EPS, Item, number
from shapely import prepare, union_all
from shapely.geometry import LineString, Point, box
from trace_style import MM_PER_MIL

DIRECTIONS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


@dataclass(frozen=True)
class Budget:
    grid: float = 5
    margin: float = 80
    states: int = 12000
    min_saving: float = 0.5  # mm, reporting threshold only
    attachments: int = 8
    long_mm: float = 2

    def __post_init__(self):
        number(self.long_mm, positive=True)
        if number(self.grid, positive=True) < 0.1 or number(self.margin, positive=True) > 10000:
            raise ValueError("搜索步长至少 0.1 mil，边界扩展至多 10000 mil")
        if not (1 <= self.states <= 100000 and 1 <= self.attachments <= 64):
            raise ValueError("状态预算须在 1..100000，端点预算须在 1..64")
        if number(self.min_saving) < 0:
            raise ValueError("最小节省量不能为负")


def mm(mil):
    return round(mil * MM_PER_MIL, 6)


def length(points):
    return math.fsum(math.dist(a, b) for a, b in itertools.pairwise(points))


def octile(a, b):
    x, y = abs(a[0] - b[0]), abs(a[1] - b[1])
    return max(x, y) + (math.sqrt(2) - 1) * min(x, y)


def direction(a, b):
    def sign(v):
        return 0 if abs(v) < EPS else (1 if v > 0 else -1)

    return DIRECTIONS.index((sign(b[0] - a[0]), sign(b[1] - a[1])))


def compress(points):
    result = []
    for p in points:
        if result and math.dist(p, result[-1]) < EPS:
            continue
        if (
            len(result) > 1
            and math.dist(result[-2], result[-1]) + math.dist(result[-1], p) - math.dist(result[-2], p)
            < 1e-10
        ):
            result.pop()
        result.append(p)
    return result


def connectors(a, b):
    # Compare straight and diagonal fan-out at the two exact (often off-grid) endpoints.
    x, y = b[0] - a[0], b[1] - a[1]
    d = min(abs(x), abs(y))
    u, v = math.copysign(d, x), math.copysign(d, y)
    yield compress([a, (b[0] - u, b[1] - v), b])
    if d and abs(x) != abs(y):
        yield compress([a, (a[0] + u, a[1] + v), b])
        yield compress(
            [a, (a[0] + (x - u) / 2, a[1] + (y - v) / 2), (b[0] - (x - u) / 2, b[1] - (y - v) / 2), b]
        )


def path_info(points, layer, width, long_mm=2):
    clean = compress(points)
    diagonals = [
        math.dist(a, b)
        for a, b in itertools.pairwise(clean)
        if abs(a[0] - b[0]) > EPS and abs(a[1] - b[1]) > EPS
    ]
    nonstandard = sum(
        abs(a[0] - b[0]) > EPS and abs(a[1] - b[1]) > EPS and abs(abs(a[0] - b[0]) - abs(a[1] - b[1])) > EPS
        for a, b in itertools.pairwise(clean)
    )
    return {
        "layer": layer,
        "widthMil": width,
        "pointsMil": clean,
        "lengthMm": mm(length(points)),
        "bends": max(0, len(clean) - 2),
        "longestDiagonalMm": mm(max(diagonals, default=0)),
        "longCount": sum(d * MM_PER_MIL > long_mm for d in diagonals),
        "nonStandard": nonstandard,
    }


def short_corners(points, long_mm):
    """Offer a second shape where long diagonals sit between perpendicular trunks."""
    result = list(points)
    max_run = math.floor(long_mm / MM_PER_MIL / math.sqrt(2))
    if max_run < 1:
        return result
    for k in range(1, len(result) - 2):
        prev, a, b, nxt = result[k - 1 : k + 3]
        u, v = direction(prev, a), direction(b, nxt)
        if u % 2 or v % 2 or (v - u) % 8 not in (2, 6):
            continue
        dx, dy = DIRECTIONS[u]
        ex, ey = DIRECTIONS[v]
        if (dx + ex, dy + ey) != DIRECTIONS[direction(a, b)]:
            continue
        shift = abs(a[0] - b[0]) - max_run
        if shift > EPS:
            result[k] = (a[0] + dx * shift, a[1] + dy * shift)
            result[k + 1] = (b[0] - ex * shift, b[1] - ey * shift)
    return result


def wire(net, layer, width, points, label="candidate"):
    return Item(label, "line", net, layer, LineString(points), width / 2)


def bounds(points, margin):
    xs, ys = zip(*points)
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)


class Space:
    """A fixed search window with an explicit set of hypothetically lifted objects."""

    def __init__(self, board, net, layer, width, window, removed, anchors=(), extra=()):
        self.board, self.net, self.layer, self.width = board, net, layer, width
        self.radius = width / 2
        self.window = window
        self.obstacles = []
        nearby = board.nearby(box(*window), self.radius + board.rules.gap("hole"))
        for item in [*nearby, *extra]:
            if item.id in removed or (layer != ALL and item.layer not in (layer, ALL)):
                continue
            if item.kind == "hole":
                gap = board.rules.gap(item.kind)
            elif layer == ALL:
                # A new through via must avoid pads and holes on both sides,
                # including same-net pads. No via-in-pad assumptions.
                gap = board.rules.other
            elif item.net == net:
                # Keep other branches intact. Do not let a new wire short-cut
                # through an unrelated same-net terminal along the way.
                if any(item.at(p) for p in anchors):
                    continue
                gap = 0.001
            else:
                gap = board.rules.gap(item.kind)
            self.obstacles.append((item, gap))

    def blockers(self, points):
        shape = LineString(points) if len(points) > 1 else Point(points[0])
        hits = []
        outline = self.board.outline
        distance = shape.distance(outline.boundary) - self.radius
        if not outline.covers(shape) or distance < self.board.rules.edge - EPS:
            hits.append({"id": "board-outline", "kind": "outline", "requiredMil": self.board.rules.edge})
        for item, gap in self.obstacles:
            actual = shape.distance(item.geom) - self.radius - item.radius
            if actual < gap - EPS:
                hits.append(
                    {
                        "id": item.id,
                        "net": item.net,
                        "kind": item.kind,
                        "gapMil": round(actual, 6),
                        "requiredMil": gap,
                    }
                )
        return hits

    @cached_property
    def free(self):
        # Circumscribed buffers avoid missing space consumed by rounded caps.
        factor = 1 / math.cos(math.pi / 64)
        inner = self.board.outline.buffer(-(self.radius + self.board.rules.edge) * factor, quad_segs=16)
        shapes = [
            item.geom.buffer((self.radius + item.radius + gap) * factor, quad_segs=16)
            for item, gap in self.obstacles
        ]
        free = inner.intersection(box(*self.window)).difference(union_all(shapes))
        prepare(free)
        return free


def acceptable_turn(prev, new):
    return prev < 0 or (prev - new) % 8 in (0, 1, 7)


def find_path(space, start, end, budget, max_length=math.inf):
    """A* with incoming direction and a finite grid. A miss is never proof of necessity."""
    if math.dist(start, end) < EPS or octile(start, end) > max_length + EPS:
        return None, "lower-bound", 0
    for path in connectors(start, end):
        if not space.blockers(path):
            return path, "direct", 0
    if space.blockers([start]) or space.blockers([end]):
        return None, "obstructed-endpoint", 0

    step = budget.grid
    bend = step / 2
    distances, parents, edges = {}, {}, {}
    heap = []
    left, bottom, right, top = space.window

    def offer(p, d, travel, cost, parent):
        h = octile(p, end)
        state = (p, d)
        if travel + h <= max_length + EPS and cost < distances.get(state, math.inf) - EPS:
            distances[state] = cost
            parents[state] = parent
            heapq.heappush(heap, (cost + h, h, cost, travel, p, d))

    def clear(a, b):
        key = (a, b) if a < b else (b, a)
        if key not in edges:
            edges[key] = space.free.covers(LineString(key))
        return edges[key]

    offer(start, -1, 0, 0, None)
    expanded = 0
    while heap and expanded < budget.states:
        _, h, cost, travel, p, d = heapq.heappop(heap)
        if cost != distances[p, d]:
            continue
        expanded += 1
        # Land on the actual endpoint without snapping the pad to a grid.
        if h <= step * 3:
            for tail in connectors(p, end):
                if len(tail) > 1 and not acceptable_turn(d, direction(p, tail[1])):
                    continue
                if any(not clear(a, b) for a, b in itertools.pairwise(tail)):
                    continue
                rev, node = [], (p, d)
                while node:
                    rev.append(node[0])
                    node = parents[node]
                path = compress(rev[::-1] + tail[1:])
                if (
                    length(path) <= max_length + EPS
                    and LineString(path).is_simple
                    and not space.blockers(path)
                ):
                    return path, "grid", expanded
        for k, (dx, dy) in enumerate(DIRECTIONS):
            if not acceptable_turn(d, k):
                continue
            q = (round(p[0] + dx * step, 9), round(p[1] + dy * step, 9))
            if not (left <= q[0] <= right and bottom <= q[1] <= top):
                continue
            dist = math.dist(p, q)
            next_cost = cost + dist + (bend if d >= 0 and d != k else 0)
            if (
                next_cost >= distances.get((q, k), math.inf) - EPS
                or travel + dist + octile(q, end) > max_length + EPS
            ):
                continue
            if clear(p, q):
                offer(q, k, travel + dist, next_cost, (p, d))
    return None, "budget-exhausted" if heap else "no-grid-path", expanded
