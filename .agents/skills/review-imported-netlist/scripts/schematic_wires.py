"""Read LCEDA Pro .esch2 page wires and report geometric contacts, never infer electrical joins."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path

from shapely import LineString, STRtree


def pages(raw):
    current, result = None, {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        header, body = map(json.loads, line.removesuffix(b"|").split(b"||", 1))
        if header["type"] == "DOCHEAD":
            current = None
            if body["docType"] == "SCH_PAGE":
                page = body["uuid"]
                if not isinstance(page, str) or not page.strip() or page in result:
                    raise ValueError("missing or ambiguous SCH_PAGE UUID")
                current = result[page] = []
        elif current is not None:
            current.append((header, body))
    if not result:
        raise ValueError("no SCH_PAGE in input")
    return result


def screen(records, limit):
    wires, names, lines, ids = set(), defaultdict(set), [], set()
    for h, b in records:
        if h["type"] == "ATTR" and b.get("key") == "NET" and b.get("value"):
            names[b["parentId"]].add(str(b["value"]))
        elif h["type"] in ("WIRE", "LINE"):
            uid = h["id"]
            if not isinstance(uid, str) or not uid or uid in ids:
                raise ValueError("missing or duplicate line/wire ID")
            ids.add(uid)
            if h["type"] == "WIRE":
                wires.add(uid)
            else:
                lines.append((uid, b))

    segments, records_by_index, zero, represented = [], [], [], set()
    for uid, b in lines:
        group = b.get("lineGroup")
        if group not in wires:
            continue  # Drawing graphics are not wire centerlines.
        represented.add(group)
        if b.get("yAxisDirection", "up") != "up":
            raise ValueError("unsupported axis direction")
        x, y, u, v = coords = [b[k] for k in ("startX", "startY", "endX", "endY")]
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in coords):
            raise ValueError("expected finite native coordinates")
        if (x, y) == (u, v):
            zero.append(uid)
            continue
        segments.append(LineString([(x, y), (u, v)]))
        records_by_index.append((uid, group))

    zero_only = represented - {group for _, group in records_by_index}
    counts, samples = Counter(), []
    tree = STRtree(segments)
    for i, a in enumerate(segments):
        for j in sorted(tree.query(a, predicate="intersects")):
            if j <= i:
                continue
            b = segments[j]
            first, second = records_by_index[i], records_by_index[j]
            g, h = first[1], second[1]
            hit = a.intersection(b)
            if hit.geom_type == "LineString":
                shape = "overlap"
            elif a.crosses(b):
                shape = "cross"
            elif hit.within(a) or hit.within(b):
                shape = "tee"
            elif g != h:
                shape = "ends"
            else:
                continue  # Ordinary series bend of a single multi-segment wire.
            relation = ("same-wire" if g == h else "unknown" if len(names[g]) != 1 or len(names[h]) != 1
                        else "same-label" if names[g] == names[h] else "different-label")
            counts[shape + "/" + relation] += 1
            if len(samples) < limit:
                samples.append({"shape": shape, "relation": relation, "lineIds": [first[0], second[0]],
                                "wireIds": [g, h], "coordinates": list(hit.coords)})
    return {"wires": len(wires), "segments": len(segments), "zeroLengthCount": len(zero),
            "zeroLengthIds": zero[:limit], "nonWireLines": len(lines)-len(segments)-len(zero),
            "zeroOnlyWires": sorted(zero_only), "unrepresentedWires": sorted(wires-represented), "contacts": dict(sorted(counts.items())),
            "samples": samples, "omittedSamples": sum(counts.values())-len(samples)}


def audit(raw, limit=50):
    if type(limit) is not int or not 0 <= limit <= 1000:
        raise ValueError("limit must be 0 through 1000")
    return {"sha256": sha256(raw).hexdigest(), "status": "geometry-only", "unit": "native",
            "pages": {uid: screen(rows, limit) for uid, rows in pages(raw).items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.source.read_bytes(), args.limit), allow_nan=False))
    except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))
