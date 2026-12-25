#!/usr/bin/env python3
"""Compare cold LCEDA audits from a fixed-layout, additive LINE/VIA exercise.

Pass the empty audit first, then repeat --batch AUDIT NET [NET ...] in order.
The named nets must match the additions. Every stage must have a distinct board
ID and the same pads, component summaries, pour frames, search box and net rules.
With --allow-interim-unfilled, only an explicit no-linked-region on a
non-final stage may precede a confirmed fill. Missing fills stay in the report.
Reports are local. No evidence about hidden artwork, parentage, full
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


def _inventory(data, *, allow_unfilled=False):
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
    observed = {}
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
            link = item["detail"].pop("link")
            if allow_unfilled and link == {"state": "no-linked-region"}:
                observed[ident] = None
            else:
                require(link["state"] == "linked-fills-observed" and link["parent"] == ident
                        and type(link["layer"]) is int and link["layer"] == item["layer"],
                        "unconfirmed pour association")
                if "id" in link:
                    _label(link["id"])
                count = link.pop("fillCount")
                require(type(count) is int and count > 0, "missing observed fill")
                observed[ident] = link
        fixed[ident] = item
    require(components and pads and set(pads) <= components, "missing or unbound component pads")
    require(len(routes) == stats["totals"]["line_count"] + stats["totals"]["via_count"],
            "unaccounted route objects")
    return board, (bounds, rules, fixed), routes, stats, observed


def _missing(observed):
    return sorted(k for k, link in observed.items() if link is None)


def compare(empty, batches, *, allow_interim_unfilled=False):
    """Each batch is a pair (audit dict, iterable of expected added net names)."""
    try:
        require(type(allow_interim_unfilled) is bool, "invalid interim policy")
        first, baseline, previous, stats, observed = _inventory(
            empty, allow_unfilled=allow_interim_unfilled)
        require(not previous, "initial audit has residual lines or vias")
        boards = {first}
        rows = [dict(added_nets=[], added_lines=0, added_vias=0,
                     ratlines=stats["rats"], violations=stats["drc"]["violations"])]
        if allow_interim_unfilled:
            rows[0]["unfilled_pours"] = _missing(observed)
        for audit, expected in batches:
            require(isinstance(expected, (tuple, list, set)), "invalid net list")
            wanted = {_label(n) for n in expected}
            require(wanted and len(wanted) == len(expected), "missing or repeated expected nets")
            board, snapshot, routes, stats, current = _inventory(
                audit, allow_unfilled=allow_interim_unfilled)
            require(board not in boards, "reused board ID")
            boards.add(board)
            require(snapshot == baseline, "fixed inventory, bounds or rules changed")
            require(all(current[k] == link for k, link in observed.items() if link is not None),
                    "previously observed pour association changed or lost its fills")
            observed = current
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
            if allow_interim_unfilled:
                rows[-1]["unfilled_pours"] = _missing(observed)
            previous = routes
        require(len(rows) > 1, "no batches")
        require(not _missing(observed), "final audit has unfilled pours")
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
    parser.add_argument("--allow-interim-unfilled", action="store_true",
                        help="report empty initial pours until first observed, require fills at the end")
    args = parser.parse_args()

    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))

    try:
        result = compare(read(args.empty), ((read(path), nets) for path, *nets in args.batch),
                         allow_interim_unfilled=args.allow_interim_unfilled)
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
