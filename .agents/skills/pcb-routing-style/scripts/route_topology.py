"""Split traced copper at electrical anchors, then check the islands of each proposed cut."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import product

from pcb_geometry import ALL, Board, Item
from route_search import length, octile
from shapely.geometry import Point


@dataclass(frozen=True)
class Branch:
    layer: int
    points: tuple
    traces: tuple[Item, ...]

    @property
    def ids(self):
        return [t.id for t in self.traces]

    @property
    def width(self):
        return 2 * self.traces[0].radius

    @property
    def span(self):
        return length(self.points)

    @property
    def ends(self):
        return self.points[0], self.points[-1]

    def oriented(self, start):
        if self.points[0] == start:
            return self
        if self.points[-1] != start:
            raise ValueError("端点与支路不匹配")
        return Branch(self.layer, self.points[::-1], self.traces[::-1])

    def protection(self):
        if self.ends[0] == self.ends[1]:
            return "closed-loop"
        if any(t.locked for t in self.traces):
            return "locked"
        if len({t.radius for t in self.traces}) != 1:
            return "mixed-width"
        return None


def groups(links, ids):
    remaining = set(ids)
    result = []
    while remaining:
        root = min(remaining)
        seen = set()
        stack = [root]
        while stack:
            current = stack.pop()
            if current not in remaining:
                continue
            remaining.remove(current)
            seen.add(current)
            stack.extend(links[current] & remaining)
        result.append(seen)
    return result


class Network:
    def __init__(self, board: Board, net: str):
        self.board, self.net = board, net
        self.items = {i.id: i for i in board.by_net[net]}
        self.links = defaultdict(set)
        self.at_node = defaultdict(list)
        self.terminals = defaultdict(set)
        self.pads = set()
        self.vias = set()
        self.lines = []
        # Electrical contacts use copper extents. A degree-two polyline is only
        # merged through a true unanchored endpoint, never through a pad or via.
        for i in self.items.values():
            if i.kind == "via":
                self.vias.add(i.id)
            if i.kind == "pad":
                self.pads.add(i.id)
            if i.kind == "line":
                self.lines.append(i)
                for p in i.geom.coords:
                    self.at_node[i.layer, p].append(i)
            for j in board.nearby(i.geom, i.radius):
                if i.id >= j.id or j.net != net or not i.touches(j):
                    continue
                self.links[i.id].add(j.id)
                self.links[j.id].add(i.id)
        for (layer, p), lines in self.at_node.items():
            for line in lines:
                for key in self.links[line.id]:
                    item = self.items[key]
                    if item.kind in ("via", "pad") and item.at(p):
                        self.terminals[layer, p].add(key)
                    if item.kind == "line" and item not in lines and item.at(p):
                        self.terminals[layer, p].add(key)
        # A short final leg may lie entirely inside a pad or via. Keep it with
        # its feeder, measuring up to the real end instead of a pad-edge kink.
        for (layer, p), lines in self.at_node.items():
            if len(lines) != 1:
                continue
            a, b = lines[0].geom.coords
            q = b if p == a else a
            if len(self.at_node[layer, q]) == 2:
                self.terminals[layer, q].difference_update(self.terminals[layer, p])
        self.connected = len(groups(self.links, self.items)) == 1
        self.branches = self.split()
        self.total = sum(t.geom.length for t in self.lines)

    def split(self):
        def stop(node):
            return len(self.at_node[node]) != 2 or bool(self.terminals[node])

        used = set()
        paths = []
        for key in sorted(self.at_node, key=lambda k: (not stop(k), k)):
            layer, p = key
            for first in self.at_node[key]:
                if first.id in used:
                    continue
                line = first
                pts = [p]
                wires = []
                while line.id not in used:
                    used.add(line.id)
                    wires.append(line)
                    a, b = line.geom.coords
                    pts.append(b if pts[-1] == a else a)
                    nxt = (layer, pts[-1])
                    if stop(nxt):
                        break
                    line = next(t for t in self.at_node[nxt] if t.id != line.id)
                paths.append(Branch(layer, tuple(pts), tuple(wires)))
        return paths

    def reason(self):
        if self.board.issues:
            return "incomplete-model"
        if self.net in self.board.pours:
            return "pour-connected"
        if len(self.pads) < 2:
            return "missing-pad-pair"
        if not self.connected:
            return "disconnected-explicit-copper"
        return None

    def reconnected(self, removed, added):
        """Recompute contacts to *all* retained pads, tracks and vias, not just two pins."""
        kept = set(self.items) - set(removed)
        added = [i for i in added if i.net == self.net]
        ids = {i.id for i in added}
        if not kept or not ids or ids & kept or len(ids) != len(added):
            return False
        links = {k: self.links[k] & kept for k in kept}
        for i in added:
            links[i.id] = set()
        for i in added:
            for j in [*self.board.nearby(i.geom, i.radius), *added]:
                if (j.id in kept or j.id in ids) and i.id != j.id and j.net == self.net and i.touches(j):
                    links[i.id].add(j.id)
                    links[j.id].add(i.id)
        return len(groups(links, links)) == 1

    def cuts(self, branch, limit):
        """Other existing pad vertices on either retained island can host a new tap."""
        remaining = set(self.items) - set(branch.ids)
        islands = groups(self.links, remaining)
        if len(islands) != 2 or any(not (part & self.pads) for part in islands):
            return []
        starts = []
        for p in branch.ends:
            attached = {
                j.id
                for j in self.board.nearby(Point(p), 0)
                if j.id in remaining and j.layer in (ALL, branch.layer) and j.at(p)
            }
            found = [part for part in islands if attached & part]
            if len(found) != 1:
                return []
            starts.append(found[0])
        if starts[0] is starts[1]:
            return []
        choices = []
        for p, side in zip(branch.ends, starts):
            choices.append({p})
            # Never abandon an exposed track end or via to make a shorter branch.
            if not (self.terminals[branch.layer, p] & self.pads):
                continue
            for (layer, q), refs in self.terminals.items():
                if layer == branch.layer and refs & side & self.pads:
                    choices[-1].add(q)
        pairs = sorted(product(*choices), key=lambda pair: (octile(*pair), pair))
        return [branch.ends] + [pair for pair in pairs if pair != branch.ends][: limit - 1]
