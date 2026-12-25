"""Measure chosen passive terminals in an inspect-placement-group snapshot.

Coordinates in the input are absolute, right/up mil. Distances in the
report are mm. No threshold classifies a layout or grants write permission.
"""
import argparse
import json
import math
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    require(isinstance(value, str) and value.strip(), "missing identifier")
    return value


def unique(pairs):
    obj = {}
    for key, val in pairs:
        require(key not in obj, "duplicate JSON key")
        obj[key] = val
    return obj


def coordinate(p):
    xy = [p["x"], p["y"]]
    require(all(type(x) in (float, int) and abs(x) <= 1e7 and math.isfinite(x)
                for x in xy), "invalid mil coordinates")
    return tuple(x * .0254 for x in xy)


def index(snapshot):
    require(snapshot["unit"] == "mil" and
            snapshot["axes"] == {"positiveX": "right", "positiveY": "up"},
            "expected mil and right/up axes")
    parts = {}
    ids = set()
    for component in snapshot["components"]:
        ref, uid = text(component["ref"]), text(component["id"])
        require(ref not in parts and uid not in ids, "ambiguous component")
        ids.add(uid)
        terminals = {}
        for pin in component["pins"]:
            key = text(pin["number"])
            require(key not in terminals, "ambiguous pad number")
            terminals[key] = pin
        parts[ref] = terminals
    return parts


def rounded(x):
    return round(x, 6) or 0.0


def row(parts, spec):
    axis = spec["axis"]
    require(axis in ("x", "y"), "row axis must be x or y")
    i = 0 if axis == "x" else 1
    j = 1 - i
    pairs = spec["pairs"]
    require(isinstance(pairs, list) and len(pairs) >= 2, "need at least two pairs")
    used, targets = set(), set()
    cells = []
    for item in pairs:
        require(isinstance(item, list) and len(item) == 5, "expected five fields per pair")
        ref, pad, target, pin, net = map(text, item)
        require(ref not in used and ref != target and (target, pin) not in targets,
                "duplicate member or destination")
        used.add(ref)
        targets.add((target, pin))
        pads = parts[ref]
        require(len(pads) == 2, "expected a two-pad passive")
        controlled, load = pads[pad], parts[target][pin]
        other = next(p for number, p in pads.items() if number != pad)
        require(controlled["net"] == net == load["net"] and text(other["net"]) != net,
                "check the named net and both terminals")
        a, b, c = map(coordinate, (controlled, load, other))
        require(a != c and a != b, "coincident pad centres")
        lead = math.dist(a, b)
        far = math.dist(c, b)
        cells.append((b[i], a[i], a[j], c[j], {
            "pair": item,
            "alongOffset": rounded(a[i] - b[i]),
            "normalOffset": rounded(a[j] - b[j]),
            "centreDistance": rounded(lead),
            "oppositeMinusControlled": rounded(far - lead),
            "terminalVector": [rounded(c[k] - a[k]) for k in (i, j)],
        }))
    # Use the target order even when the passive pads have crossed.
    cells.sort(key=lambda q: q[0])
    steps = []
    for a, b in zip(cells, cells[1:]):
        tp, pp = b[0] - a[0], b[1] - a[1]
        require(tp > 0, "targets tie on the chosen axis")
        steps.append({"targetPitch": rounded(tp), "controlledPitch": rounded(pp),
                      "pitchDifference": rounded(pp - tp)})
    def span(k):
        values = [p[k] for p in cells]
        return rounded(max(values) - min(values))

    return {"name": text(spec["name"]), "axis": axis, "members": [p[-1] for p in cells],
            "steps": steps, "controlledNormalSpan": span(2),
            "oppositeNormalSpan": span(3),
            "maxAbsAlongOffset": rounded(max(abs(p[1] - p[0]) for p in cells))}


def measure(snapshot, plan):
    require(text(snapshot["boardId"]) == text(plan["boardId"]), "wrong board")
    parts = index(snapshot)
    require(isinstance(plan["rows"], list) and plan["rows"], "empty plan")
    rows = [row(parts, group) for group in plan["rows"]]
    require(len({g["name"] for g in rows}) == len(rows), "duplicate row name")
    return {"status": "measured", "unit": "mm", "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        data = [json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
                for p in (args.snapshot, args.plan)]
        result = measure(*data)
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError,
            IndexError, RecursionError, OverflowError):
        print('{"status":"blocked","reason":"check input format, files and named pads"}')
        return 2
    except ValueError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 2
    print(json.dumps(result, allow_nan=False, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
