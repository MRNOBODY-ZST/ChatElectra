"""Optional two-net reroutes and explicit two-pin placement hypotheses, in memory only."""

from dataclasses import dataclass, replace

from pcb_geometry import ALL, EPS, number
from route_search import Space, bounds, find_path, short_corners, wire
from shapely import affinity
from shapely.geometry import LineString, Point, box


@dataclass(frozen=True)
class Pose:
    ref: str
    dx: float
    dy: float
    angle: int

    @classmethod
    def parse(cls, text):
        ref, dx, dy, angle = text.split(",")
        pose = cls(ref, number(float(dx)), number(float(dy)), int(angle))
        if not ref or pose.angle not in (0, 90, 180, 270) or not (pose.dx or pose.dy or pose.angle):
            raise ValueError("--try-pose 使用 位号,水平位移mil,垂直位移mil,逆时针增量角度(0/90/180/270)")
        return pose

    def apply(self, geom, centre):
        return affinity.translate(affinity.rotate(geom, self.angle, origin=centre), self.dx, self.dy)


def move_pads(board, jobs, pose, removed):
    """Only tip-connected SMD pairs. No assumptions about body or polarity."""
    x, y, locked = board.origins[pose.ref]
    pads = [i for i in board.items if i.id.startswith(pose.ref + ".")]
    if (
        locked
        or len(pads) != 2
        or {p.net for p in pads} != {net.net for net, _ in jobs}
        or any(p.kind != "pad" or p.locked or p.layer != 1 for p in pads)
    ):
        return None, "unsupported-or-locked-component"
    new_pads = []
    new_ends = {}
    removed.update(p.id for p in pads)
    for net, span in jobs:
        pad = next(p for p in pads if p.net == net.net)
        on_pad = [p for p in span.ends if pad.at(p)]
        if len(on_pad) != 1 or not net.links[pad.id] <= set(span.ids) or span.layer != 1:
            return None, "not-sole-terminal"
        new_ends[net.net] = tuple(
            pose.apply(Point(p), (x, y)).coords[0] if p == on_pad[0] else p for p in span.ends
        )
        moved = replace(pad, id="@moved/" + pad.id, geom=pose.apply(pad.geom, (x, y)))
        if (
            not board.outline.covers(moved.geom)
            or board.outline.boundary.distance(moved.geom) < board.rules.edge + moved.radius - EPS
        ):
            return None, "moved-pad-outside-board"
        for item in board.nearby(moved.geom, moved.radius + board.rules.gap("hole")):
            if item.id in removed or item.layer not in (1, ALL):
                continue
            gap = board.rules.gap("hole") if item.kind == "hole" else board.rules.other
            if moved.geom.distance(item.geom) < gap + item.radius + moved.radius - EPS:
                return None, "moved-pad-conflict/" + item.id
        new_pads.append(moved)
    return (new_pads, new_ends), None


def solve_order(jobs, budget, removed, pads, ends, shaped=None):
    added = list(pads)
    routes = {}
    for net, span in jobs:
        a, b = ends[net.net]
        window = bounds([*span.points, a, b], budget.margin)
        space = Space(net.board, net.net, span.layer, span.width, window, removed, (a, b), added)
        if shaped is not None:
            path = shaped[net.net]
            if not LineString(path).is_simple or space.blockers(path):
                return None, "short-corners-conflict"
        else:
            path, mode, _ = find_path(space, a, b, budget)
            if not path:
                return None, mode
        added.append(wire(net.net, span.layer, span.width, path, "@route/" + net.net))
        routes[net.net] = path
    # The second search has seen all of the first path. Recheck both complete
    # networks, including any relocated pads, against their own retained copper.
    if not all(net.reconnected(removed, added) for net, _ in jobs):
        return None, "connectivity-rejected"
    return routes, "candidate"


def comparisons(net, pair, helpers, poses, budget):
    """Release only one eligible neighbour branch, and try both routing orders."""
    region = box(*bounds(pair.points, budget.margin))
    for other in helpers:
        if other.net == net.net:
            continue
        for branch in other.branches:
            if branch.layer != pair.layer or not region.intersects(LineString(branch.points)):
                continue
            if branch.protection() or not other.cuts(branch, 1):
                continue
            jobs = [(net, pair), (other, branch)]
            for pose in (None, *poses):
                removed = set(pair.ids + branch.ids)
                ends = {n.net: s.ends for n, s in jobs}
                pads = []
                info = {"neighbor": other.net, "neighborIds": branch.ids}
                if pose:
                    info["pose"] = vars(pose)
                    change, reason = move_pads(net.board, jobs, pose, removed)
                    if not change:
                        yield dict(info, status=reason), None
                        continue
                    pads, ends = change
                for order in (jobs, jobs[::-1]):
                    routes, reason = solve_order(order, budget, removed, pads, ends)
                    trial = dict(info, order=[n.net for n, _ in order], status=reason)
                    yield trial, (jobs, routes) if routes else None
                    if routes:
                        shaped = {key: short_corners(pts, budget.long_mm) for key, pts in routes.items()}
                        if shaped != routes:
                            result, status = solve_order(order, budget, removed, pads, ends, shaped)
                            alternate = dict(
                                info, order=trial["order"], style="short-corners", status=status
                            )
                            yield alternate, (jobs, result) if result else None
