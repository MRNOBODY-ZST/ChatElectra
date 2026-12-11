"""Trace a same-layer power or return branch from a named IC pin to a capacitor pad."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import product
import json
import math
from pathlib import Path

from eir import nm


def point(position):
    return nm(position["x"]), nm(position["y"])


def terminal(objects, ref, number, net):
    pads = [
        item
        for item in objects
        if item["type"] == "ComponentPad"
        and item.get("designator") == ref
        and item["net"] == net
        and item["detail"].get("padNumber") == number
    ]
    if len(pads) != 1:
        raise ValueError(f"Expected one {ref}.{number} pad on {net}; found {len(pads)}")
    return pads[0]


def contact(pad, vertices):
    detail = pad["detail"]
    shape = detail.get("shape")
    if (
        detail.get("hole")
        or not isinstance(shape, list)
        or len(shape) < 3
        or shape[0] not in {"RECT", "OVAL", "ELLIPSE"}
    ):
        return []
    # This disc is inside the observed SMD pad at every rotation.
    diameter = min(nm(shape[1]), nm(shape[2]))
    if diameter <= 0:
        return []
    center = point(detail["center"])
    return [
        vertex
        for vertex in vertices
        if 4 * sum((a - b) ** 2 for a, b in zip(center, vertex)) < diameter**2
    ]


@dataclass(frozen=True)
class Centerline:
    id: str
    a: tuple
    b: tuple
    width: int

    def interior(self, p):
        """Strict interior of the finite straight strip, independent of cap style."""
        dx, dy = self.b[0] - self.a[0], self.b[1] - self.a[1]
        px, py = p[0] - self.a[0], p[1] - self.a[1]
        squared = dx * dx + dy * dy
        return (0 < px * dx + py * dy < squared and
                4 * (px * dy - py * dx) ** 2 < self.width ** 2 * squared)


def endpoint_contacts(lines):
    """Near endpoints only. An entering endpoint must be inside the other conductor."""
    cell = max((segment.width for segment in lines), default=0) // 2 + 1
    buckets = defaultdict(list)
    for incoming in lines:
        for b in (incoming.a, incoming.b):
            x, y = b[0] // cell, b[1] // cell
            for dx, dy in product((-1, 0, 1), repeat=2):
                for a, support in buckets.get((x + dx, y + dy), ()):
                    if support.id == incoming.id:
                        continue
                    squared = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
                    if not 0 < 4 * squared < min(support.width, incoming.width) ** 2:
                        continue
                    if support.interior(b):
                        yield a, b, support, incoming
                    elif incoming.interior(a):
                        yield b, a, incoming, support
            buckets[x, y].append((b, incoming))


def branch(objects, net, source, destination, endpoint_copper=False):
    start, end = (
        point(source["detail"]["center"]),
        point(destination["detail"]["center"]),
    )
    evidence = {
        "net": net,
        "sourcePadId": source["id"],
        "capacitorPadId": destination["id"],
        "centerDistanceMil": round(math.dist(start, end) / 25400, 4),
    }
    if source["layer"] != destination["layer"]:
        return {**evidence, "status": "unknown", "reason": "different-pad-layers"}
    graph = defaultdict(list)
    lines = []
    for item in objects:
        if (
            item["type"] != "Line"
            or item["net"] != net
            or item["layer"] != source["layer"]
        ):
            continue
        line = item["detail"]
        if line.get("kind") != "line" or nm(line["widthMil"]) <= 0:
            continue
        a, b = point(line["start"]), point(line["end"])
        length = math.dist(a, b)
        if length:
            segment = Centerline(item["id"], a, b, nm(line["widthMil"]))
            lines.append(segment)
            graph[a].append((b, length, segment, None))
            graph[b].append((a, length, segment, None))
    if endpoint_copper:
        for a, b, support, incoming in endpoint_contacts(lines):
            # From a (end of support) to b (inside support) the entire connector
            # lies in that convex strip. The incoming line has positive width.
            evidence_join = {"supportLineId": support.id, "incomingLineId": incoming.id,
                             "supportEndpointNm": list(a), "enteringEndpointNm": list(b),
                             "supportWidthNm": support.width, "incomingWidthNm": incoming.width}
            gap = math.dist(a, b)
            graph[a].append((b, gap, None, evidence_join))
            graph[b].append((a, gap, None, evidence_join))
    targets = set(contact(destination, graph))
    distances, previous, queue = {}, {}, []
    for vertex in contact(source, graph):
        distances[vertex] = (0, 0.0, 0.0)
        heappush(queue, (distances[vertex], vertex))
    while queue:
        score, vertex = heappop(queue)
        if score != distances[vertex]:
            continue
        if vertex in targets:
            ids, steps = [], []
            while vertex in previous:
                prior, length, segment, join = previous[vertex]
                if segment is not None:
                    ids.append(segment.id)
                if endpoint_copper:
                    step = ({"kind": "line", "id": segment.id, "widthNm": segment.width} if segment is not None
                            else {"kind": "endpoint-contact", **join})
                    steps.append({**step, "fromNm": list(prior), "toNm": list(vertex), "lengthNm": round(length, 4)})
                vertex = prior
            observed = {
                **evidence,
                "status": "observed",
                "layer": source["layer"],
                "traceCenterlineMil": round(score[2] / 25400, 4),
                "lineIds": list(reversed(ids)),
            }
            if endpoint_copper:
                observed.update(steps=list(reversed(steps)), contactDistanceNm=round(score[1], 4),
                                noncoincidentContacts=score[0])
            return observed
        for other, length, segment, join in graph[vertex]:
            # Prefer fewer non-coincident joins, then less off-centre travel,
            # then the shortest measured sum of complete line centrelines.
            candidate = ((score[0] + 1, score[1] + length, score[2]) if join is not None
                         else (score[0], score[1], score[2] + length))
            if candidate < distances.get(other, (math.inf, math.inf, math.inf)):
                distances[other] = candidate
                previous[other] = vertex, length, segment, join
                heappush(queue, (candidate, other))
    return {
        **evidence,
        "status": "unknown",
        "reason": "no-contiguous-line-chain-with-pad-interior-contacts",
    }


def review(snapshot, specification, board_id, revision, *, endpoint_copper=False):
    if (
        snapshot.get("schema") != "chatelectra.region/1"
        or snapshot.get("unit") != "mil"
        or snapshot.get("coordinateFrame") != "native-board"
    ):
        raise ValueError("Expected a native-board region snapshot in mil.")
    if (
        not board_id
        or not revision
        or snapshot["boardId"] != board_id
        or snapshot["revision"] != revision
    ):
        raise ValueError("Board identity or source revision differs.")
    observations = []
    seen = set()
    copper = {
        layer["id"]
        for layer in snapshot["layers"]
        if layer["type"] in {"SIGNAL", "PLANE"}
    }
    for pair in specification["capacitors"]:
        if pair["ref"] == specification["ic"] or pair["ref"] in seen:
            raise ValueError("Expected distinct capacitor and IC designators.")
        seen.add(pair["ref"])
        if (
            pair.get("supply")
            and pair.get("return")
            and pair["supply"]["net"] == pair["return"]["net"]
        ):
            raise ValueError("Supply and return must use different nets.")
        result = {"ref": pair["ref"], "branches": {}}
        for role in ("supply", "return"):
            pins = pair.get(role)
            if pins is None:
                result["branches"][role] = {
                    "status": "unknown",
                    "reason": "pin-pair-not-specified",
                }
                continue
            net = pins["net"]
            source = terminal(
                snapshot["objects"], specification["ic"], pins["icPin"], net
            )
            destination = terminal(
                snapshot["objects"], pair["ref"], pins["capacitorPin"], net
            )
            result["branches"][role] = (
                branch(snapshot["objects"], net, source, destination, endpoint_copper)
                if source["layer"] in copper and destination["layer"] in copper
                else {"status": "unknown", "reason": "unsupported-pad-layer"}
            )
        observations.append(result)
    report = {
        "boardId": board_id,
        "revision": revision,
        "ic": specification["ic"],
        "capacitors": observations,
    }
    if endpoint_copper:
        report["contactModel"] = "same-layer-finite-width-near-endpoints-v1"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("--board", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--endpoint-copper", action="store_true",
                        help="also prove near-endpoint contact inside finite-width same-net straight tracks")
    args = parser.parse_args()
    try:
        result = review(
            json.loads(args.snapshot.read_bytes()),
            json.loads(args.pins.read_bytes()),
            args.board,
            args.revision,
            endpoint_copper=args.endpoint_copper,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
