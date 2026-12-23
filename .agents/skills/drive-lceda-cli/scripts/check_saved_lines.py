"""Read-only comparison of native LCEDA Pro PCB LINE records with full inspectRegion pages."""
import argparse
import json
import math
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def distinct(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def fields(net, layer, locked, x, y, u, v, width):
    require(isinstance(net, str) and type(layer) is int and type(locked) is bool, "invalid LINE attributes")
    require(all(type(z) in (float, int) and math.isfinite(z) for z in [x, y, u, v, width])
            and width > 0 and (x, y) != (u, v), "invalid LINE geometry")
    return net, layer, locked, width, (x, y), (u, v)


def same(a, b):
    # Converting the editor's internal units to mil can introduce floating-point noise.
    def close(x, y):
        return abs(x - y) <= 1e-9

    def match(p, q):
        return close(p[0], q[0]) and close(p[1], q[1])

    return (a[:3] == b[:3] and close(a[3], b[3]) and
            ((match(a[4], b[4]) and match(a[5], b[5])) or
             (match(a[4], b[5]) and match(a[5], b[4]))))


def saved(text, layers):
    """Scope object IDs by document. A final record can end at EOF without a pipe."""
    document = None
    board = None
    lines = {}
    decoder = json.JSONDecoder(object_pairs_hook=distinct)
    rows = text.split("\n")
    for num, row in enumerate(rows, 1):
        if not row.strip():
            continue
        delim = row.removesuffix("\r").endswith("|")
        require(delim or num == len(rows), f"missing record delimiter before newline at line {num}")
        record = row.removesuffix("\r")
        if delim:
            record = record[:-1]
        header, end = decoder.raw_decode(record)
        require(record[end:end+2] == "||", f"invalid header separator at line {num}")
        raw = record[end+2:]
        obj = json.loads(raw, object_pairs_hook=distinct) if raw else None
        kind = header["type"]
        if kind == "DOCHEAD":
            document = obj["docType"]
            if document == "PCB":
                require(board is None, "multiple PCB documents")
                board = obj["uuid"]
                require(isinstance(board, str) and board.strip(), "missing PCB identity")
        elif document == "PCB" and kind == "LINE":
            key = header["id"]
            require(isinstance(key, str) and key.strip(), "missing LINE identity")
            if not raw:
                lines.pop(key, None)
            else:
                require(isinstance(obj, dict) and type(obj["layerId"]) is int, "invalid LINE payload")
                if obj["layerId"] in layers:
                    lines[key] = fields(obj["netName"], obj["layerId"], obj["locked"], obj["startX"],
                                        obj["startY"], obj["endX"], obj["endY"], obj["width"])
                else:
                    lines.pop(key, None)
    require(board, "no PCB document")
    return board, lines


def compare(text, report):
    first, pages = report["initial"], report["region"]
    layers = [row["id"] for row in first["copperLayers"]]
    require(first["unit"] == "mil" and layers and all(type(n) is int for n in layers)
            and len(set(layers)) == len(layers) == first["counts"]["copperLayers"], "invalid copper layers or units")
    board, disk = saved(text, layers)
    require(board == first["boardId"] and isinstance(pages, list) and pages, "wrong board or missing pages")
    seen = set()
    live = {}
    total = pages[0]["total"]
    for i, page in enumerate(pages):
        require(page["boardId"] == board and page["unit"] == "mil" and page["total"] == total
                and page["bbox"] == pages[0]["bbox"] and page["hasMore"] is (i < len(pages)-1),
                "inconsistent or partial region pages")
        for item in page["items"]:
            key = item["id"]
            require(isinstance(key, str) and key.strip() and key not in seen, "duplicate or empty region ID")
            seen.add(key)
            if item["type"] != "Line" or item["layer"] not in layers:
                continue
            detail = item["detail"]
            require(detail["kind"] == "line", "LINE geometry missing")
            a, b = detail["start"], detail["end"]
            live[key] = fields(item["net"], item["layer"], item["locked"], a["x"], a["y"], b["x"], b["y"],
                               detail["widthMil"])
    require(len(seen) == total and len(live) == first["counts"]["tracks"], "incomplete region or unsupported tracks")
    require(live or disk, "no copper lines to compare")
    missing = sorted(disk.keys() - live.keys())
    extra = sorted(live.keys() - disk.keys())
    changed = sorted(k for k in disk.keys() & live.keys() if not same(disk[k], live[k]))
    return {"status": "different" if missing or extra or changed else "match",
            "diskLines": len(disk), "hostLines": len(live),
            "missingInHost": missing, "onlyInHost": extra, "changed": changed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("readback", type=Path)
    args = parser.parse_args()
    try:
        result = compare(args.pcb.read_text(encoding="utf-8-sig"),
                         json.loads(args.readback.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct))
    except (ValueError, TypeError, OSError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        result = {"status": "incomplete", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return {"match": 0, "different": 1, "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
