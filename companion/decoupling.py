"""Trace a same-layer power or return branch from a named IC pin to a capacitor pad."""

import argparse
from collections import defaultdict
from heapq import heappop, heappush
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
    center = point(detail["center"])
    return [
        vertex
        for vertex in vertices
        if 4 * sum((a - b) ** 2 for a, b in zip(center, vertex)) < diameter**2
    ]


def branch(objects, net, source, destination):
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
            graph[a].append((b, length, item["id"]))
            graph[b].append((a, length, item["id"]))
    targets = set(contact(destination, graph))
    distances, previous, queue = {}, {}, []
    for vertex in contact(source, graph):
        distances[vertex] = 0
        heappush(queue, (0, vertex))
    while queue:
        travelled, vertex = heappop(queue)
        if travelled != distances[vertex]:
            continue
        if vertex in targets:
            ids = []
            while vertex in previous:
                vertex, line_id = previous[vertex]
                ids.append(line_id)
            return {
                **evidence,
                "status": "observed",
                "layer": source["layer"],
                "traceCenterlineMil": round(travelled / 25400, 4),
                "lineIds": list(reversed(ids)),
            }
        for other, length, line_id in graph[vertex]:
            candidate = travelled + length
            if candidate < distances.get(other, math.inf):
                distances[other] = candidate
                previous[other] = vertex, line_id
                heappush(queue, (candidate, other))
    return {
        **evidence,
        "status": "unknown",
        "reason": "no-contiguous-line-chain-with-pad-interior-contacts",
    }


def review(snapshot, specification, board_id, revision):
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
                branch(snapshot["objects"], net, source, destination)
                if source["layer"] in copper and destination["layer"] in copper
                else {"status": "unknown", "reason": "unsupported-pad-layer"}
            )
        observations.append(result)
    return {
        "boardId": board_id,
        "revision": revision,
        "ic": specification["ic"],
        "capacitors": observations,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("--board", required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        result = review(
            json.loads(args.snapshot.read_bytes()),
            json.loads(args.pins.read_bytes()),
            args.board,
            args.revision,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
