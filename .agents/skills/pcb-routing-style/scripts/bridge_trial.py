"""Optional two-via shortcut for a long branch. Never recommended as an automatic fix."""

from dataclasses import dataclass
from itertools import product
from math import dist, isqrt

from pcb_geometry import ALL, EPS, Item, number
from route_search import Space, bounds, connectors, length, mm, octile, path_info, wire
from shapely import contains_xy
from shapely.geometry import LineString, Point


@dataclass(frozen=True)
class ViaSize:
    drill: float
    outer: float

    def __post_init__(self):
        if number(self.drill, positive=True) >= number(self.outer, positive=True):
            raise ValueError("过孔孔径应小于外径，单位 mil")

    @classmethod
    def parse(cls, text):
        drill, outer = map(float, text.split(","))
        return cls(drill, outer)


def fanouts(a, b, grid, radius, cap, holes, tracks, limit):
    """Prioritize via sites with short, clear top-side fan-outs."""
    steps = range(-radius, radius + 1)
    sites = [
        (round(a[0] + i * grid, 9), round(a[1] + j * grid, 9))
        for i, j in product(steps, repeat=2)
        if (i or j) and i * i + j * j <= radius * radius
    ]
    if not sites:
        return [], True
    xs, ys = zip(*sites)
    clear = contains_xy(holes.free, xs, ys)
    ranked = sorted((octile(a, p) + octile(p, b), octile(a, p), p) for p, ok in zip(sites, clear) if ok)
    choices = []
    for estimate, _, p in ranked:
        if estimate > limit + EPS:
            break
        if len(choices) >= cap:
            return choices, True
        for path in connectors(a, p):
            if tracks.free.covers(LineString(path)):
                choices.append(path)
                break
    return choices, False


def bridge_between(net, branch, a, b, size, budget, limit):
    """Bound the two landing grids and their Cartesian product by the trial budget."""
    region = bounds([*branch.points, a, b], budget.margin)
    side = branch.layer
    front = Space(net.board, net.net, side, branch.width, region, branch.ids, (a, b))
    back = Space(net.board, net.net, 3 - side, branch.width, region, branch.ids)
    drill = Space(net.board, net.net, ALL, size.outer, region, branch.ids)
    cells = int(budget.margin / budget.grid)
    radius = min(cells, (isqrt(budget.states // 4 + 1) - 1) // 2)
    cap = isqrt(budget.states // 2)
    left, trim1 = fanouts(a, b, budget.grid, radius, cap, drill, front, limit)
    right, trim2 = fanouts(b, a, budget.grid, radius, cap, drill, front, limit)
    clipped = radius < cells or trim1 or trim2
    trial = {
        "endsMil": [a, b],
        "radiusMil": radius * budget.grid,
        "landings": [len(left), len(right)],
        "clipped": clipped,
        "pairsTried": 0,
    }
    ranked = []
    for l, r in product(left, right):
        first, last = l[-1], r[-1]
        if dist(first, last) < size.outer + net.board.rules.other - EPS:
            continue
        total = length(l) + length(r) + octile(first, last)
        if total <= limit + EPS and total < branch.span - EPS:
            ranked.append((total, len(l) + len(r), l, r))
    for total, _, l, r in sorted(ranked):
        trial["pairsTried"] += 1
        p, q = l[-1], r[-1]
        middle = next((path for path in connectors(p, q) if back.free.covers(LineString(path))), None)
        if not middle:
            continue
        # New same-net fan-outs must not reconnect before the vias or clip
        # the opposite via. Otherwise this would introduce a loop or a stub.
        if LineString(l).distance(LineString(r)) <= branch.width + EPS:
            continue
        gap = (size.outer + branch.width) / 2 + net.board.rules.other
        if min(Point(p).distance(LineString(r)), Point(q).distance(LineString(l))) < gap - EPS:
            continue
        if (
            drill.blockers([p])
            or drill.blockers([q])
            or front.blockers(l)
            or front.blockers(r)
            or back.blockers(middle)
        ):
            continue
        routes = [(side, l), (3 - side, middle), (side, r[::-1])]
        added = [
            wire(net.net, layer, branch.width, path, f"@wire/{k}") for k, (layer, path) in enumerate(routes)
        ]
        added.extend(
            Item(f"@via/{k}", "via", net.net, ALL, Point(site), size.outer / 2, drill=size.drill)
            for k, site in enumerate([p, q])
        )
        if not net.reconnected(branch.ids, added):
            continue
        bottom = sum(length(path) for layer, path in routes if layer == 2)
        old_bottom = branch.span if side == 2 else 0
        return trial, {
            "viaDelta": 2,
            "viaCentersMil": [p, q],
            "lengthMm": mm(total),
            "savedMm": mm(branch.span - total),
            "netAfterMm": mm(net.total - branch.span + total),
            "bottomDeltaMm": mm(bottom - old_bottom),
            "topology": "same-ends" if (a, b) == branch.ends else "other-tap",
            "anchors": [sorted(net.terminals[side, x]) for x in (a, b)],
            "routes": [path_info(path, layer, branch.width, budget.long_mm) for layer, path in routes],
        }
    return trial, None


def bridge_trial(net, branch, pairs, size, budget, limit):
    best = None
    trials = []
    for a, b in pairs:
        if octile(a, b) > limit + EPS:
            continue
        trial, proposal = bridge_between(net, branch, a, b, size, budget, limit)
        trials.append(trial)
        if proposal and (not best or proposal["savedMm"] > best["savedMm"]):
            best = proposal
    result = {"trials": trials}
    if best:
        return dict(result, status="two-via-candidate", candidate=best)
    if any(t["clipped"] for t in trials):
        return dict(result, status="budget-exhausted")
    return dict(result, status="no-bridge-found" if trials else "below-threshold")
