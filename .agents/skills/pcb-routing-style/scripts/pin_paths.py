"""Measure ordered pad pairs and local bypass paths on saved two-layer JLCEDA boards."""

import argparse
import heapq
import json
import math
from collections import defaultdict
from itertools import count, pairwise
from pathlib import Path
from zipfile import BadZipFile

from pcb_geometry import ALL, read_layout
from plane_projection import projection, read_plane
from shapely import unary_union
from shapely.geometry import LineString
from shapely.ops import nearest_points
from trace_style import MM_PER_MIL


def mm(value):
    return round(value * MM_PER_MIL, 6)


class Centerlines:
    """Separate layers. Join at real line intersections, pads and through-vias."""

    def __init__(self, board, net):
        self.links = defaultdict(list)
        self.vias = {p.id for p in board.by_net[net] if p.kind == "via"}
        self.contacts = {}
        for line in board.by_net[net]:
            if line.kind != "line":
                continue
            layer, segment = line.layer, line.geom
            taps = set(segment.coords)
            for obj in board.nearby(segment, line.radius):
                if obj.net != net or obj.layer not in (layer, ALL) or obj.id == line.id:
                    continue
                if obj.kind == "line":
                    # Split actual centreline crossings and unsplit T junctions.
                    taps.update(segment.intersection(obj.geom).coords)
                elif obj.kind in ("pad", "via") and line.touches(obj):
                    center = obj.geom.centroid
                    q = segment.interpolate(segment.project(center))
                    mode = "center-projection"
                    if not obj.at(q.coords[0]):
                        # The orthogonal projection can miss a rectangular pad even
                        # when a 45-degree segment clips its corner.
                        clip = segment.intersection(obj.geom)
                        if clip.is_empty:
                            if obj.geom.distance(q) > line.radius + obj.radius:
                                q = nearest_points(segment, obj.geom)[0]
                            mode = "copper-edge"
                        else:
                            q = nearest_points(clip, center)[0]
                            mode = "corner"
                    xy = q.coords[0]
                    taps.add(xy)
                    self.edge(obj.id, (layer, *xy), center.distance(q))
                    self.contacts[obj.id, (layer, *xy)] = mode
            for p, q in pairwise(sorted(taps)):
                self.edge((layer, *p), (layer, *q), math.dist(p, q), layer)

    def edge(self, p, q, distance, layer=0):
        self.links[p].append((q, distance, layer))
        self.links[q].append((p, distance, layer))

    def path(self, start, targets):
        """Prefer direct taps, then the shortest path including terminal offsets."""
        sequence = count()
        queue = [((0, 0, 0), next(sequence), start)]
        best = {start: (0, 0, 0)}
        parent = {}
        while queue:
            cost, _, u = heapq.heappop(queue)
            if cost > best[u]:
                continue
            if u in targets:
                result = []
                while u != start:
                    p, d, layer = parent[u]
                    result.append((p, u, d, layer))
                    u = p
                return result[::-1]
            for v, d, layer in self.links[u]:
                # A second segment grazing the same pad must not cut off its
                # straight lead. Keep that tap if it is the only route.
                contact = self.contacts.get((u, v)) or self.contacts.get((v, u))
                penalty = {"corner": 1, "copper-edge": 2}.get(contact, 0)
                candidate = (cost[0] + penalty, round(cost[1] + d, 8), cost[2] + (0 if layer else d))
                if candidate < best.get(v, (math.inf, math.inf, math.inf)):
                    best[v] = candidate
                    parent[v] = u, d, layer
                    heapq.heappush(queue, (candidate, next(sequence), v))
        return []


class Review:
    def __init__(self, board, plane=None, ground="GND"):
        self.board, self.plane, self.ground = board, plane, ground
        self.graphs = {}

    def pad(self, name):
        p = self.board.by_id.get(name)
        if not p or p.kind != "pad" or not p.net:
            raise ValueError(f"找不到有网名的焊盘 {name}")
        return p

    def graph(self, net):
        if net not in self.graphs:
            self.graphs[net] = Centerlines(self.board, net)
        return self.graphs[net]

    def pair(self, start, end, project=False):
        a, b = self.pad(start), self.pad(end)
        if start == end or a.net != b.net:
            raise ValueError(f"需要不同的同网焊盘 {start}、{end}")
        info = {
            "pins": [start, end],
            "net": a.net,
            "centersMm": mm(a.geom.centroid.distance(b.geom.centroid)),
            "edgeGapXYMm": mm(max(0, a.geom.distance(b.geom) - a.radius - b.radius)),
        }
        graph = self.graph(a.net)
        steps = graph.path(start, {end})
        if not steps:
            return dict(info, status="no-explicit-centerline")
        tracks = [(p, q, d, layer) for p, q, d, layer in steps if layer and d > 0]
        layers = [z for *_, z in tracks]
        contacts = {}
        for p, q, _, layer in steps:
            if not layer:
                key = (p, q) if isinstance(p, str) else (q, p)
                if graph.contacts[key] != "center-projection":
                    contacts[key[0]] = graph.contacts[key]
        info.update(
            status="measured",
            lineMm=mm(sum(t[2] for t in tracks)),
            terminalOffsetsMm=mm(sum(d for _, _, d, layer in steps if not layer)),
            contactReview=contacts,
            vias=[node for _, node, _, _ in steps if node in graph.vias],
            layerChanges=sum(x != y for x, y in pairwise(layers)),
        )
        if project:
            if set(layers) != {1} or self.plane is None:
                raise ValueError(f"投影需要顶层导线和底层实填铜 {start}、{end}")
            # A uniform envelope at the largest width is conservative at neck-downs.
            width = max(x.radius * 2 for x in self.board.by_net[a.net] if x.layer == 1 and x.kind == "line")
            segments = [LineString([p[1:], q[1:]]) for p, q, _, _ in tracks]
            info["projection"] = dict(
                projection(self.plane, unary_union(segments).buffer(width / 2)),
                widthMil=width,
            )
        return info

    def drop(self, pad):
        g = self.graph(self.ground)
        path = g.path(pad.id, g.vias)
        if not path:
            return {"pad": pad.id, "status": "no-explicit-via"}
        return {"pad": pad.id, "via": path[-1][1], "lineMm": mm(sum(d for _, _, d, z in path if z))}

    def bypass(self, source, power, return_pin, ground_pin):
        a, b, c, d = map(self.pad, (source, power, return_pin, ground_pin))
        if any(p.layer != 1 for p in [a, b, c, d]) or c.id == d.id:
            raise ValueError("去耦检查需要四个不同的顶层焊盘")
        if c.net != self.ground or d.net != self.ground or a.net == self.ground:
            raise ValueError("请复核地网和去耦电容的两端")

        def ref(p):
            return p.id.rpartition(".")[0]

        if not ref(a) or not ref(b) or ref(a) != ref(d) or ref(b) != ref(c) or ref(a) == ref(b):
            raise ValueError("供电脚和回流脚应属于同一芯片，两个电容焊盘应属于同一器件")
        power_path = self.pair(source, power)
        drops = [self.drop(c), self.drop(d)]
        result = {
            "supply": power_path,
            "powerEndNearer": a.geom.centroid.distance(b.geom.centroid)
            < a.geom.centroid.distance(c.geom.centroid),
            "returns": drops,
        }
        if all("via" in t for t in drops):
            u, v = (self.board.by_id[t["via"]].geom for t in drops)
            chord = u if u.equals(v) else LineString([u, v])
            result["returnProjection"] = dict(
                projection(self.plane, chord),
                viaSpanMm=mm(u.distance(v)),
                sharedVia=u.equals(v),
            )
        else:
            result["returnProjection"] = {"status": "needs-pour-review"}
        return result


def audit(file, pairs=(), projects=(), bypasses=(), ground="GND", pcb=None):
    board = read_layout(file, pcb)
    if board.issues:
        raise ValueError("不完整的铜模型 " + ", ".join(board.issues[:5]))
    plane = read_plane(file, board, ground) if projects or bypasses else None
    review = Review(board, plane, ground)
    return {
        "board": board.summary(),
        "reference": {"net": ground, "layer": 2} if plane is not None else None,
        "pairs": [review.pair(*p) for p in pairs],
        "projectedPairs": [review.pair(*p, project=True) for p in projects],
        "bypasses": [review.bypass(*b) for b in bypasses],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--pcb", help="压缩包内的 .epcb 成员名")
    p.add_argument("--ground", default="GND")
    p.add_argument("--pair", action="append", nargs=2, default=[], metavar=("FROM", "TO"))
    p.add_argument("--project", action="append", nargs=2, default=[], metavar=("TOP_FROM", "TOP_TO"))
    p.add_argument(
        "--bypass", action="append", nargs=4, default=[], metavar=("IC_PWR", "CAP_PWR", "CAP_GND", "IC_GND")
    )
    args = p.parse_args()
    if not (args.pair or args.project or args.bypass):
        p.error("至少指定一组 --pair、--project 或 --bypass")
    try:
        out = audit(args.file, args.pair, args.project, args.bypass, args.ground, args.pcb)
    except (OSError, BadZipFile, ValueError, IndexError, TypeError) as e:
        p.error(str(e))
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
