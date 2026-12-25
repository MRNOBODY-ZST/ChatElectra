#!/usr/bin/env python3
"""Measure a complete LCEDA audit (regional pages + aggregated net inspections).

Input must have native mil LINE endpoints. Unsupported trace classes, partial
or inconsistent pages and unknown DRC state are errors. No path, switching,
return-current or manufacturing inference is made from whole-net totals.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

TOLERANCE_MIL = 0.0001  # one stored coordinate digit, not a routing allowance


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value):
    require(type(value) in (float, int) and math.isfinite(value), "invalid coordinate or length")
    return value


def count(value):
    require(type(value) is int and value >= 0, "invalid count")
    return value


def pages(rows, key):
    """Validate region/rats pages or a single fully collected geometry/ratlines block."""
    require(isinstance(rows, list) and rows, "missing pages")
    total = count(rows[0]["total"])
    result = {}
    for i, page in enumerate(rows):
        more = i + 1 < len(rows)
        require(count(page["total"]) == total and page["hasMore"] is more, "incomplete pagination")
        require(isinstance(page["items"], list) and (page["items"] or total == 0), "empty page")
        for item in page["items"]:
            ident = item[key]
            require(isinstance(ident, str) and ident and ident not in result, "invalid or repeated ID")
            result[ident] = item
        if key == "id" and more:
            require(page["nextCursor"] == page["items"][-1][key], "region cursor mismatch")
        if not more:
            require(not page.get("nextCursor"), "unfinished cursor")
    require(len(result) == total, "missing geometry or ratlines")
    return result


def segment(detail):
    require(detail["kind"] == "line" and number(detail["widthMil"]) > 0, "invalid LINE")
    dx, dy = (
        abs(number(detail["end"][axis]) - number(detail["start"][axis])) for axis in "xy"
    )
    length = number(math.hypot(dx, dy))
    # Subtracting saved endpoints can put an exact one-digit difference
    # a few binary ulps above 0.0001 (for example 521.4174 - 505.4724).
    eps = TOLERANCE_MIL + sum(math.ulp(detail[end][a]) for a in "xy" for end in ("start", "end"))
    if length == 0:
        direction = "zero"
    elif min(dx, dy) <= eps and max(dx, dy) > eps:
        direction = "vertical" if dx < dy else "horizontal"
    elif abs(dx - dy) <= eps and min(dx, dy) > 0:
        direction = "diagonal45"
    else:
        direction = "other"
    return direction, length


def summarize(data):
    region, nets, drc = data["region"], data["nets"], data["drc"]
    items = pages(region, "id")
    rats = pages(data["rats"], "primitiveId")
    board = region[0]["boardId"]
    require(isinstance(board, str) and board and isinstance(nets, dict) and nets, "missing board or nets")
    for page in [*region, drc]:
        require(page["boardId"] == board and page["unit"] == "mil", "board or unit mismatch")
    require(all(p["bbox"] == region[0]["bbox"] for p in region), "region bounds changed")
    require(drc["truncated"] is False and drc["groupsTruncated"] is False
            and count(drc["offset"]) == 0 and count(drc["pages"]) > 0, "truncated DRC")
    violations = count(drc["totalCount"])
    require(count(drc["availableCount"]) == violations == len(drc["violations"])
            == len({v["globalIndex"] for v in drc["violations"]}), "incomplete DRC")
    require(drc["state"] == ("failed" if violations else "passed")
            and count(drc["failedItems"]) == 0, "inconclusive DRC")
    by_net = defaultdict(set)
    unassigned_vias = 0
    for ident, item in items.items():
        name = item["net"]
        require(isinstance(name, str), "invalid net name")
        if not name and item["type"] == "Line":
            raise ValueError("unassigned LINE requires separate review")
        if item["type"] == "Via" and not name:
            unassigned_vias += 1
        if name:
            by_net[name].add(ident)
    require(set(by_net) == set(nets), "incomplete net coverage")
    result, rat_ids = [], set()
    for name in sorted(nets):
        net = nets[name]
        require(net["net"] == name and net["boardId"] == board and net["unit"] == "mil",
                "wrong net, board or unit")
        require(net["ratlineCalculation"] == "active", "inactive ratline calculation")
        geometry = pages([net["geometry"]], "primitiveId")
        require(geometry.keys() == by_net[name], "region and net inventory differ")
        net_rats = pages([net["ratlines"]], "primitiveId")
        for ident, rat in net_rats.items():
            require(rat["net"] == name and rat == rats.get(ident), "ratline mismatch")
            rat_ids.add(ident)
        directions, layers, lengths, vias = Counter(), Counter(), Counter(), 0
        for ident, obj in geometry.items():
            raw = items[ident]
            require(obj["net"] == name and obj["type"] == raw["type"]
                    and obj["layerId"] == raw["layer"], "geometry mismatch")
            if obj["type"] == "Via":
                vias += 1
            if obj["type"] == "Line":
                direction, length = segment(raw["detail"])
                directions[direction] += 1
                lengths[direction] += length
                layers[str(raw["layer"])] += 1
        lines = sum(directions.values())
        stats = net["traces"]
        require(count(stats["arcs"]) == count(stats["polylines"]) == 0, "unsupported routed geometry")
        require(count(stats["lines"]) == lines and count(stats["vias"]) == vias, "trace count mismatch")
        native = number(net["nativeLength"])
        measured = sum(lengths.values())
        require(native >= 0 and abs(measured - native) <= max(1, lines) * TOLERANCE_MIL,
                "native length disagrees with LINE endpoints")
        result.append(dict(net=name, line_count=lines, via_count=vias, line_layers=dict(layers),
                           direction_counts=dict(directions), direction_mil=dict(lengths),
                           native_length_mil=native, line_length_mm=measured * 0.0254,
                           ratline_count=len(net_rats)))
    require(rat_ids == rats.keys(), "unaccounted board ratlines")
    totals = {k: sum(row[k] for row in result) for k in ("line_count", "via_count", "ratline_count")}
    totals["via_count"] += unassigned_vias
    totals["unassigned_vias"] = unassigned_vias
    return dict(schema=2, unit="mil", tolerance_mil=TOLERANCE_MIL,
                scope="Whole-net LINE records. Vias are not layer transitions. Zero-length lines kept.",
                totals=dict(nets=len(result), **totals), nets=result,
                drc=dict(state=drc["state"], violations=violations), rats=len(rats))


def analyze(source: Path) -> dict:
    try:
        return summarize(json.loads(source.read_text(encoding="utf-8-sig")))
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError) as err:
        raise ValueError(f"invalid audit data: {err}") from err


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, help="new local file, contains net names")
    args = parser.parse_args()
    try:
        encoded = json.dumps(analyze(args.source), ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            with args.output.open("x", encoding="utf-8") as handle:
                print(encoded, file=handle)
        else:
            print(encoded)
    except (OSError, ValueError) as err:
        parser.error(str(err))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
