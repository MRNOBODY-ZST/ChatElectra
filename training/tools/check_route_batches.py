#!/usr/bin/env python3
"""Compare cold LCEDA audits from a fixed-layout, additive LINE/VIA exercise.

Pass the empty audit first, then repeat --batch AUDIT NET [NET ...] in order.
The named nets must match the additions. Every stage must have a distinct board
ID and the same pads, component summaries, pour frames, search box and net rules.
Reports are local. No evidence about hidden artwork, parentage, filing, full
copper topology, transitions, rule suitability or electrical quality is implied.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path

if __package__:
    from .analyze_audit_trace_style import number, pages, require, segment, summarize
else:
    from analyze_audit_trace_style import number, pages, require, segment, summarize


def _label(value):
    require(isinstance(value, str) and value.strip(), "missing identifier")
    return value


def _box(box):
    left, right, bottom, top = (number(box[k]) for k in ("left", "right", "bottom", "top"))
    require(left < right and bottom < top, "invalid bounds")
    return box


def _inventory(data):
    stats = summarize(data)
    items = pages(data["region"], "id")
    board = _label(data["region"][0]["boardId"])
    bounds = _box(data["region"][0]["bbox"])
    rules = deepcopy(data["rules"])
    require(rules.keys() == data["nets"].keys(), "incomplete net rules")
    for name, rule in rules.items():
        require(rule.pop("boardId") == board and rule["net"] == _label(name)
                and rule["unit"] == "mil" and rule["assignments"], "unbound rule")
    fixed, routes, components, pads = {}, {}, set(), []
    for ident, item in items.items():
        kind = item["type"]
        if kind not in ("Line", "Via", "Component", "ComponentPad", "Pour"):
            require(kind not in ("Arc", "Teardrop", "TearDrop"), "unsupported copper object")
            continue
        _box(item["bbox"])
        require(type(item["layer"]) is int and type(item["locked"]) is bool, "invalid layer or lock")
        detail = item["detail"]
        if kind in ("Line", "Via"):
            require(_label(item["net"]) in rules, "unassigned route")
            if kind == "Line":
                require(segment(detail)[1] > 0, "zero length line")
            else:
                require(detail["kind"] == "via" and number(detail["diameterMil"])
                        > number(detail["holeDiameterMil"]) > 0, "invalid via")
                for axis in ("x", "y"):
                    number(detail["center"][axis])
            routes[ident] = item
            continue
        if kind == "Component":
            components.add(ident)
        elif kind == "ComponentPad":
            _label(item["designator"])
            _label(detail["padNumber"])
            require(detail["kind"] == "pad" and detail["shape"], "missing pad details")
            pads.append(_label(item["componentId"]))
        elif kind == "Pour":
            item = deepcopy(item)
            link = item["detail"]["link"]
            require(link["state"] == "linked-fills-observed" and link["parent"] == ident
                    and link["layer"] == item["layer"], "unconfirmed pour association")
            count = link.pop("fillCount")
            require(type(count) is int and count > 0, "missing observed fill")
        fixed[ident] = item
    require(components and pads and set(pads) <= components, "missing or unbound component pads")
    require(len(routes) == stats["totals"]["line_count"] + stats["totals"]["via_count"],
            "unaccounted route objects")
    return board, (bounds, rules, fixed), routes, stats


def compare(empty, batches):
    """Each batch is a pair (audit dict, iterable of expected added net names)."""
    try:
        first, baseline, previous, stats = _inventory(empty)
        require(not previous, "initial audit has residual lines or vias")
        boards = {first}
        rows = [dict(added_nets=[], added_lines=0, added_vias=0,
                     ratlines=stats["rats"], violations=stats["drc"]["violations"])]
        for audit, expected in batches:
            require(isinstance(expected, (tuple, list, set)), "invalid net list")
            wanted = {_label(n) for n in expected}
            require(wanted and len(wanted) == len(expected), "missing or repeated expected nets")
            board, snapshot, routes, stats = _inventory(audit)
            require(board not in boards, "reused board ID")
            boards.add(board)
            require(snapshot == baseline, "fixed inventory, bounds or rules changed")
            require(all(routes.get(k) == v for k, v in previous.items()), "earlier route changed")
            added = [routes[k] for k in routes.keys() - previous.keys()]
            require({item["net"] for item in added} == wanted, "added net set differs from plan")
            before = rows[-1]
            rows.append(dict(
                added_nets=sorted(wanted), added_lines=sum(x["type"] == "Line" for x in added),
                added_vias=sum(x["type"] == "Via" for x in added),
                ratlines=stats["rats"], violations=stats["drc"]["violations"],
                ratline_delta=stats["rats"] - before["ratlines"],
                violation_delta=stats["drc"]["violations"] - before["violations"],
            ))
            previous = routes
        require(len(rows) > 1, "no batches")
        return dict(scope="Fixed reported geometry and cumulative LINE/VIA additions only",
                    stages=rows, final_counts=stats["totals"])
    except (KeyError, AttributeError, TypeError, IndexError, OverflowError) as error:
        raise ValueError(f"incomplete or invalid audit: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("empty", type=Path)
    parser.add_argument("--batch", nargs="+", action="append", required=True,
                        help="cold audit file followed by exactly its added net names")
    parser.add_argument("--output", type=Path, help="new local report, contains net names")
    args = parser.parse_args()

    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))

    try:
        result = compare(read(args.empty), ((read(path), nets) for path, *nets in args.batch))
        text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                print(text, file=output)
        else:
            print(text)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
