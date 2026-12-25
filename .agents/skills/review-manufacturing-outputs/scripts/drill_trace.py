"""Read-only screen for a whole round-ended straight stroke inside one through drill."""
import argparse
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys

# Only use the shared geometry modules shipped with this repository or offline kit.
EVAL_DIR = Path(__file__).resolve().parents[4] / "evaluation"
try:
    if not all((EVAL_DIR / name).is_file() for name in ("drill_match.py", "pour_contours.py")):
        raise ImportError("missing drill_match.py or pour_contours.py")
    sys.path.insert(0, str(EVAL_DIR))
    try:
        from drill_match import number, parse, point
        from pour_contours import Budget, point_distance2
    finally:
        sys.path.pop(0)
except ImportError:
    if __name__ != "__main__":
        raise
    print(json.dumps({"status": "unavailable", "reason": "require repository evaluation/drill_match.py and pour_contours.py in the same checkout"}))
    sys.exit(2)

GRID = 10**12  # integer ticks per mm; refuse rounding
UNIT = {"mm": GRID, "mil": 254 * GRID // 10_000}
MAX_BYTES = 8 * 1024**2
MAX_ROWS = 50_000
MAX_PAIRS_REPORTED = 10_000


def fields(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError(f"expected exactly {required}, optional {optional}")


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or not value.isprintable():
        raise ValueError("expected a nonblank printable string of up to 160 characters")
    return value


def ticks(value, unit=GRID):
    value = number(value)
    digits = value.as_tuple()
    if len(digits.digits) > 32 or abs(digits.exponent) > 64:
        raise ValueError("unsupported numeric precision or exponent")
    n, d = value.as_integer_ratio()
    result, remainder = divmod(n * unit, d)
    if remainder or abs(result) > 1_000_000 * GRID:
        raise ValueError("dimension off the 1e-12 mm grid or outside +/-1e6 mm")
    return result


def xy(pair, unit=GRID):
    return tuple(ticks(x, unit) for x in point(pair))


def net(row):
    return None if row.get("net") is None else label(row["net"])


def traces(rows, unit):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("expected 1..50000 traces")
    seen = set()
    for i, row in enumerate(rows):
        try:
            fields(row, ("id", "layer", "start", "end", "width"), ("net",))
            uid, layer = label(row["id"]), row["layer"]
            width = ticks(row["width"], unit)
            if uid in seen or layer not in ("top", "bottom") or width <= 0:
                raise ValueError("duplicate ID, unsupported layer or nonpositive width")
            seen.add(uid)
            yield uid, layer, xy(row["start"], unit), xy(row["end"], unit), width, net(row)
        except ValueError as exc:
            raise ValueError(f"trace row {i}: {exc}") from exc


def holes(rows, unknown):
    if not isinstance(unknown, list) or len(unknown) > MAX_ROWS:
        raise ValueError("expected an array of up to 50000 unknownHoleIds")
    if len(set(map(label, unknown))) != len(unknown):
        raise ValueError("duplicate unknown hole ID")
    if rows is None:
        return []
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("expected throughHolesMm to be null or up to 50000 holes")
    parsed = parse(rows, "throughHolesMm")
    if parsed.keys() & set(unknown):
        raise ValueError("hole ID listed as both known and unknown")
    result = []
    for i, row in enumerate(rows):
        try:
            fields(row, ("id", "pointMm", "diameterMm", "plating"), ("endMm", "net", "tool"))
            if "tool" in row and (type(row["tool"]) is not int or row["tool"] <= 0):
                raise ValueError("expected a positive integer drill tool")
            hole = parsed[label(row["id"])]
            c, d = xy(hole.ends[0]), xy(hole.ends[-1])
            result.append((hole.uid, c, d, ticks(hole.diameter), hole.plating, net(row)))
        except ValueError as exc:
            raise ValueError(f"throughHolesMm row {i}: {exc}") from exc
    return result


def classify(a, b, width, c, d, diameter, tolerance):
    # Both swept disks fit iff the two endpoint disks do (convex hull).
    # Squared distances are exact fractions. Check signs before squaring.
    delta = diameter - width
    outer = delta + 2 * tolerance
    if outer < 0:
        return None
    n, q = point_distance2(a, c, d)
    if 4 * n > q * outer**2:
        return None
    m, r = point_distance2(b, c, d)
    if m * q > n * r:
        n, q = m, r
    if 4 * n > q * outer**2:
        return None
    inner = delta - 2 * tolerance
    is_strict = inner > 0 and 4 * n < q * inner**2
    # This display value never decides the classification.
    with localcontext() as ctx:
        ctx.prec = 100
        margin = (Decimal(delta) / 2 - (Decimal(n) / q).sqrt()) / GRID
    return ("candidates" if is_strict else "boundary"), float(margin)


def analyze(data):
    """Raise ValueError on malformed or unsupported geometry; never infer a pass."""
    fields(data, ("traceUnit", "toleranceMm", "traces", "throughHolesMm"), ("unknownHoleIds",))
    unit = data["traceUnit"]
    if not isinstance(unit, str) or unit not in UNIT:
        raise ValueError("traceUnit must be mm or mil")
    tol = ticks(data["toleranceMm"])
    if tol < 0:
        raise ValueError("toleranceMm must be nonnegative")
    unknown = data.get("unknownHoleIds", [])
    drills = holes(data["throughHolesMm"], unknown)
    lines = list(traces(data["traces"], UNIT[unit]))
    Budget().charge(len(lines) * len(drills))
    absent = data["throughHolesMm"] is None
    out = {"status": "incomplete" if absent or unknown else "analyzed", "readOnly": True,
           "traceCount": len(lines), "knownHoleCount": len(drills), "inventoryUnknown": absent,
           "unknownHoleIds": unknown, "toleranceMm": float(Decimal(tol) / GRID),
           "candidates": [], "boundary": []}
    for tid, layer, a, b, width, trace_net in lines:
        for hid, c, d, diameter, plating, hole_net in drills:
            hit = classify(a, b, width, c, d, diameter, tol)
            if hit is None:
                continue
            if len(out["candidates"]) + len(out["boundary"]) >= MAX_PAIRS_REPORTED:
                raise ValueError("report exceeds 10000 pairs")
            kind, margin = hit
            relation = "unknown"
            if trace_net is not None and hole_net is not None:
                relation = "same" if trace_net == hole_net else "different"
            out[kind].append({"traceId": tid, "holeId": hid, "layer": layer, "plating": plating,
                              "netRelation": relation, "zeroLength": a == b, "marginMmEstimate": margin})
    out["candidateTraceCount"] = len({v["traceId"] for v in out["candidates"]})
    out["boundaryTraceCount"] = len({v["traceId"] for v in out["boundary"]})
    return out


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="registered geometry JSON (see references/drill-trace.md)")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("input exceeds 8 MiB")
        data = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal, parse_constant=number,
                          object_pairs_hook=unique_object)
        report = analyze(data)
    except (OSError, ValueError, RecursionError, ArithmeticError) as exc:
        print(json.dumps({"status": "invalid-input", "reason": str(exc)}))
        return 2
    print(json.dumps(report, allow_nan=False))
    return 3 if report["status"] == "incomplete" else int(bool(report["candidates"] or report["boundary"]))


if __name__ == "__main__":
    sys.exit(main())
