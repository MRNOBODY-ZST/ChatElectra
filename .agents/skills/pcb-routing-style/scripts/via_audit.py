"""Via necessity screening for unbranched two-layer excursions, without changing the PCB."""

from collections import defaultdict
from dataclasses import dataclass

from local_reroute import comparisons
from route_search import Space, bounds, find_path, length, mm, path_info, wire
from route_topology import Branch


@dataclass(frozen=True)
class Pair:
    vias: tuple
    left: Branch  # routes towards first via
    middle: Branch
    right: Branch  # routes away from second via

    @property
    def ids(self):
        return self.left.ids + self.middle.ids + self.right.ids + list(self.vias)

    @property
    def points(self):
        return self.left.points + self.middle.points[1:] + self.right.points[1:]

    @property
    def ends(self):
        return self.left.ends[0], self.right.ends[1]

    @property
    def layer(self):
        return self.left.layer

    @property
    def width(self):
        return self.left.width

    def guard(self, net):
        if any(net.items[v].locked for v in self.vias):
            return "locked"
        branches = (self.left, self.middle, self.right)
        for b in branches:
            if b.protection():
                return b.protection()
        if len({b.width for b in branches}) != 1:
            return "mixed-width"
        if self.left.ends[-1] != self.middle.ends[0] or self.middle.ends[-1] != self.right.ends[0]:
            return "offset-via-contact"
        if not net.cuts(self, 1):
            return "ambiguous-cut"
        return None


def pairs(net):
    """Disallow fan-out, a third transition and side contacts on either hole."""
    adjacent = defaultdict(list)
    for b in net.branches:
        for p in b.ends:
            for via in net.terminals[b.layer, p] & net.vias:
                adjacent[via].append((b, p))
    for middle in net.branches:
        sides = []
        for end in middle.ends:
            hits = net.terminals[middle.layer, end] & net.vias
            if len(hits) != 1:
                break
            via = next(iter(hits))
            other = [(b, p) for b, p in adjacent[via] if b.layer != middle.layer]
            if len(adjacent[via]) != 2 or len(other) != 1:
                break
            leg, p = other[0]
            leg = leg.oriented(p)
            if net.terminals[leg.layer, leg.ends[1]] & net.vias:
                break
            if not net.links[via] <= set(leg.ids + middle.ids):
                break
            sides.append((via, leg))
        if len(sides) == 2 and sides[0][0] != sides[1][0]:
            (v1, left), (v2, right) = sides
            yield Pair((v1, v2), left.oriented(left.ends[1]), middle, right)


def replacement(net, ids, points, layer, width, budget):
    old = [net.items[key] for key in ids if net.items[key].kind == "line"]
    removed = sum(item.geom.length for item in old)
    old_bottom = sum(item.geom.length for item in old if item.layer == 2)
    added = length(points)
    return {
        "net": net.net,
        "removeIds": list(ids),
        "beforeMm": mm(removed),
        "route": path_info(points, layer, width, budget.long_mm),
        "deltaMm": mm(added - removed),
        "bottomDeltaMm": mm((added if layer == 2 else 0) - old_bottom),
    }


def option(kind, changes):
    return {
        "kind": kind,
        "changes": changes,
        "viaDelta": -2,
        "deltaMm": round(sum(x["deltaMm"] for x in changes), 6),
        "bottomDeltaMm": round(sum(x["bottomDeltaMm"] for x in changes), 6),
    }


def review_pair(net, pair, budget, helpers, poses):
    mid = pair.middle
    data = {
        "viaIds": list(pair.vias),
        "targetLayer": pair.layer,
        "endsMil": pair.ends,
        "excursion": path_info(mid.points, mid.layer, mid.width, budget.long_mm),
        "spanMm": mm(length(pair.points)),
        "alternatives": [],
    }
    reason = pair.guard(net)
    if reason:
        return dict(data, status=reason)

    # First try the literal projection. The two outer legs stay in place.
    lifted = mid.ids + list(pair.vias)
    region = bounds(pair.points, budget.margin)
    space = Space(net.board, net.net, pair.layer, pair.width, region, lifted, mid.ends)
    hits = space.blockers(mid.points)
    projected = wire(net.net, pair.layer, pair.width, mid.points)
    ok = not hits and projected.geom.is_simple and net.reconnected(lifted, [projected])
    data["projection"] = {"blockers": hits, "connectedAndClear": ok}
    if ok:
        change = replacement(net, lifted, mid.points, pair.layer, pair.width, budget)
        data["alternatives"].append(option("project", [change]))

    # Then free the complete run between its *outer* anchors. A blocked
    # projection does not imply that the two vias are unavoidable.
    space = Space(net.board, net.net, pair.layer, pair.width, region, pair.ids, pair.ends)
    path, mode, count = find_path(space, *pair.ends, budget)
    if path and not net.reconnected(pair.ids, [wire(net.net, pair.layer, pair.width, path)]):
        path, mode = None, "connectivity-rejected"
    data["search"] = {"mode": mode, "expanded": count}
    if path and (not ok or length(path) < length(pair.points) - 1e-7):
        change = replacement(net, pair.ids, path, pair.layer, pair.width, budget)
        data["alternatives"].append(option("reroute", [change]))
    data["status"] = (
        "single-layer-candidate"
        if data["alternatives"]
        else "budget-exhausted"
        if mode == "budget-exhausted"
        else "no-single-layer-found"
    )
    if helpers:
        data["localTrials"] = []
        for trial, solution in comparisons(net, pair, helpers, poses, budget):
            data["localTrials"].append(trial)
            if not solution:
                continue
            jobs, routes = solution
            changes = [
                replacement(n, span.ids, routes[n.net], span.layer, span.width, budget) for n, span in jobs
            ]
            candidate = option("with-placement" if "pose" in trial else "with-neighbor", changes)
            if "pose" in trial:
                candidate["pose"] = trial["pose"]
            if candidate not in data["alternatives"]:
                data["alternatives"].append(candidate)
            trial["optionIndex"] = data["alternatives"].index(candidate)
            if data["status"] != "single-layer-candidate":
                data["status"] = "conditional-candidate"
    return data


def review_vias(net, budget, guard, helpers=(), poses=()):
    rows = {}
    for key in sorted(net.vias):
        v = net.items[key]
        attached = [net.items[k] for k in net.links[key]]
        rows[key] = {
            "id": key,
            "atMil": list(v.geom.coords[0]),
            "drillMil": v.drill,
            "outerMil": 2 * v.radius,
            "locked": v.locked,
            "contactIds": sorted(t.id for t in attached),
            "layers": sorted({t.layer for t in attached if t.layer}),
            "status": guard or ("locked" if v.locked else "unpaired-or-branched"),
        }
    reviews = []
    if rows and not guard:
        for pair in pairs(net):
            report = review_pair(net, pair, budget, helpers, poses)
            for via in pair.vias:
                rows[via].update(pairIndex=len(reviews), status=report["status"])
            reviews.append(report)
    return list(rows.values()), reviews
