"""Generate read-only rigid translations from actual right/up mil pad coordinates.

The input boxes already account for side, rotation, manufacturing clearance and
any keep-away. This screen does not know the board rules or prove routability.
"""
import argparse
from decimal import Decimal
import heapq
import json
import math
from pathlib import Path

from passive_rows import index, require, text, unique


def number(x):
    require(type(x) in (float, int) and abs(x) <= 10_000_000 and math.isfinite(x),
            "expected finite mil coordinate or angle")
    return Decimal(str(x))


def box(values):
    require(isinstance(values, list) and len(values) == 4, "expected left, bottom, right, top")
    left, bottom, right, top = map(number, values)
    require(left < right and bottom < top, "empty or reversed rectangle")
    return left, bottom, right, top


def covers(outer, inner):
    return all(outer[i] <= inner[i] and outer[i+2] >= inner[i+2] for i in range(2))


def overlaps(a, b):
    # Touching clearance-expanded boundaries is allowed. Do not add an epsilon.
    return all(a[i] < b[i+2] and a[i+2] > b[i] for i in range(2))


def axis(spec):
    require(isinstance(spec, list) and len(spec) == 3, "expected min, max and positive step")
    start, stop, step = map(number, spec)
    require(start <= stop and step > 0, "invalid translation range")
    require((stop - start) / step < 100_000, "grid too large, narrow the search or increase step")
    return start, step, int((stop - start) // step) + 1


def xy(item):
    return number(item["x"]), number(item["y"])


def candidates(snapshot, plan):
    require(set(plan) == {"boardId", "moving", "bounds", "obstacles", "dx", "dy", "pairs"},
            "unexpected or missing plan fields")
    require(text(plan["boardId"]) == snapshot["boardId"], "wrong PCB")
    pins = index(snapshot)
    parts = {part["ref"]: part for part in snapshot["components"]}
    bounds = box(plan["bounds"])
    require(isinstance(plan["obstacles"], list), "explicit obstacle list required")
    fixed = [box(b) for b in plan["obstacles"]]
    moves = plan["moving"]
    require(isinstance(moves, dict) and moves, "expected moving reference to box mapping")
    envelopes, origins = [], []
    for ref, values in moves.items():
        part = parts[ref]
        require(part["locked"] is False, f"{ref} is locked or lock unknown")
        number(part["rotation"])
        envelope = box(values)
        require(pins[ref], "missing physical terminals")
        for pin in pins[ref].values():
            pos = xy(pin)
            require(covers(envelope, pos + pos), f"{ref} pad outside source envelope")
        require(not any(overlaps(envelope, other) for other in envelopes), "moving envelopes overlap")
        envelopes.append(envelope)
        origins.append((part, *xy(part)))
    # Inputs contain only the selected same-side group. Fixed pads must
    # still lie within the supplied keep-aways in this exact readback.
    for ref in pins.keys() - moves.keys():
        for pad in pins[ref].values():
            pos = xy(pad)
            require(any(covers(obstacle, pos+pos) for obstacle in fixed),
                    f"fixed pad outside current obstacle coverage: {ref}")
    pairs = plan["pairs"]
    require(isinstance(pairs, list) and pairs, "select physical pin pairs")
    vectors, seen = [], set()
    for pair in pairs:
        require(isinstance(pair, list) and len(pair) == 5, "expected five fields per pair")
        ref, pin, anchor, end, net = map(text, pair)
        require(ref in moves and anchor not in moves and tuple(pair) not in seen,
                "expected distinct moving-to-fixed pairs")
        seen.add(tuple(pair))
        a, b = pins[ref][pin], pins[anchor][end]
        require(a["net"] == b["net"] == net, "physical pin nets do not match")
        x, y = xy(a)
        u, v = xy(b)
        vectors.append((x-u, y-v))
    x0, sx, nx = axis(plan["dx"])
    y0, sy, ny = axis(plan["dy"])
    require(nx * ny * (len(envelopes) * (len(fixed)+1) + len(pairs)) <= 2_000_000,
            "search budget exceeded, narrow the window or increase step")

    def distances(dx, dy):
        return [math.hypot(float(x+dx), float(y+dy)) for x, y in vectors]

    def rejection(dx, dy):
        for left, bottom, right, top in envelopes:
            rect = left+dx, bottom+dy, right+dx, top+dy
            if not covers(bounds, rect):
                return "outside"
            if any(overlaps(rect, obstacle) for obstacle in fixed):
                return "blocked"
        return "eligible"

    counts = dict(outside=0, blocked=0, eligible=0)

    def scored():
        for i in range(nx):
            for j in range(ny):
                dx, dy = x0+i*sx, y0+j*sy
                key = rejection(dx, dy)
                counts[key] += 1
                if key == "eligible":
                    lengths = distances(dx, dy)
                    yield max(lengths), math.fsum(lengths), dx*dx+dy*dy, dx, dy

    best = []
    for _, _, _, dx, dy in heapq.nsmallest(5, scored()):
        best.append({"deltaMil": [float(dx), float(dy)], "straightMil": distances(dx, dy),
                     "moves": [{"id": p["id"], "x": float(x+dx), "y": float(y+dy),
                                "rotation": p["rotation"]} for p, x, y in origins]})
    return {"status": "candidates" if best else "no-grid-candidate", "boardId": snapshot["boardId"],
            "unit": "mil", "pairs": pairs, "baseline": {"screen": rejection(0, 0), "straightMil": distances(0, 0)},
            "grid": counts, "best": best, "requires": ["previewPlacement", "routing", "DRC", "reopen"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        result = candidates(*(json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
                              for p in (args.snapshot, args.plan)))
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        print(json.dumps({"status": "invalid", "reason": str(exc)}))
        raise SystemExit(2)
    print(json.dumps(result, allow_nan=False))
    raise SystemExit(0 if result["best"] else 1)
