"""Trace the four registered B ground pins from saved native PCB records to their shared L2 fill."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import dist
from pathlib import Path
import sys
import zipfile

from qualify_release import require


def documents(raw):
    sections = {}
    for line in raw.decode("utf-8-sig").split("\n"):
        if not line.strip():
            continue
        head, payload = line.rstrip().removesuffix("|").split("||", 1)
        header = json.loads(head)
        data = json.loads(payload) if payload else None
        if header["type"] == "DOCHEAD":
            key = (data["docType"], data["uuid"])
            require(key not in sections, "duplicate document")
            records = sections[key] = defaultdict(dict)
        else:
            entries = records[header["type"]]
            key = header["id"]
            require(key not in entries, "duplicate native record")
            entries[key] = data
    return sections


def pin_rectangle(footprint, pad_id, number, component):
    pad = footprint["PAD"][pad_id]
    require(pad["num"] == number and component["layerId"] == pad["layerId"] == 1
            and pad["hole"] is None and not pad["specialPad"] and pad["padAngle"] == 0
            and pad["padOffsetX"] == pad["padOffsetY"] == 0, "unsupported ground pad")
    canvas = footprint["CANVAS"]["CANVAS"]
    require(canvas["originX"] == canvas["originY"] == 0 and component["angle"] == 90,
            "unsupported ground footprint transform")
    shape = pad["defaultPad"]
    path = shape["path"]
    require(shape["padType"] == "POLYGON" and len(path) == 11 and path[2] == "L",
            "expected four straight footprint edges")
    coords = path[:2] + path[3:]
    # LCEDA uses board Cartesian axes. These two top-side connectors are rotated +90°.
    points = [(component["x"] - y, component["y"] + x) for x, y in zip(coords[::2], coords[1::2])]
    xs, ys = zip(*points)
    require(points[0] == points[-1] and len(set(points)) == 4 and len(set(xs)) == len(set(ys)) == 2
            and all((a[0] == b[0]) != (a[1] == b[1]) for a, b in zip(points, points[1:])),
            "ground pad polygon is not one solid rectangle")
    return min(xs), min(ys), max(xs), max(ys)


def inset(point, rect):
    x, y = point
    return min(x - rect[0], y - rect[1], rect[2] - x, rect[3] - y)


def check_footprints(sections, pcb, attributes):
    names = {attributes[owner, "Footprint"] for owner in pcb["COMPONENT"]}
    for name in names:
        rows = sections["FOOTPRINT", name]
        require(not (rows.keys() - {"POLY", "LAYER", "ELE_PLACEHOLDER", "FILL", "PAD", "ATTR",
                                    "META", "ACTIVE_LAYER", "CANVAS"}), "unmodeled footprint records")
        require(all(p["hole"] is None and p["layerId"] == 1 and not p["specialPad"] for p in rows["PAD"].values())
                and all(p["layerId"] in {3, 48} and p["polyType"] == "NORMAL" for p in rows["POLY"].values())
                and all(f["layerId"] in {7, 49, 50} for f in rows["FILL"].values()),
                "footprint contains a drill, cutout or unmodeled copper")


def branch(line, via, plane_rect, pad_rect):
    require(line["layerId"] == 1 and line["width"] > 0 and line["locked"] and via["locked"],
            "ground line or via differs from the protected top escape")
    require(via["viaType"] == "NORMAL" and not via["unusedInnerLayers"]
            and 0 < via["holeDiameter"] < via["viaDiameter"], "L2 through-via annulus not established")
    center = (via["centerX"], via["centerY"])
    ends = [(line["startX"], line["startY"]), (line["endX"], line["endY"])]
    if center not in ends:
        return None
    pad_end = ends[1 - ends.index(center)]
    pad_inset = inset(pad_end, pad_rect)
    if pad_inset <= 0:
        return None
    radius = via["viaDiameter"] / 2
    plane_margin = inset(center, plane_rect) - radius
    # A track ending at the bore center must actually traverse the annulus.
    require(dist(pad_end, center) > radius and plane_margin > 0, "track or fill misses via annulus")
    return {"padTraceContactMil": list(pad_end), "padInteriorMarginMil": round(pad_inset, 6),
            "viaCenterMil": list(center), "holeMil": via["holeDiameter"], "viaDiameterMil": via["viaDiameter"],
            "annulusMil": (via["viaDiameter"] - via["holeDiameter"]) / 2,
            "viaToFillEdgeMarginMil": round(plane_margin, 6), "traceLengthMil": dist(pad_end, center)}


def check_board(sections, board_id, expected):
    pcb = sections["PCB", board_id]
    supported = {"META", "POLY", "PRIMITIVE", "NET", "PAD_NET", "COMPONENT", "ATTR", "LAYER",
                 "STRING", "LINE", "VIA", "FILL", "RULE_SELECTOR"}
    require(not (pcb.keys() - supported), "additional board records require physical review")
    for layer, kind in [(1, "TOP"), (15, "SIGNAL")]:
        schema = pcb["LAYER"][json.dumps(["LAYER", layer], separators=(",", ":"))]
        require(schema["use"] and schema["layerType"] == kind, "required copper layer disabled or unknown")
    require(pcb["NET"].get('["NET","GND"]') is not None, "ground net not registered")
    fills = pcb["FILL"]
    require(len(fills) == 1, "expected a single shared fill")
    fill_id, fill = next(iter(fills.items()))
    require(fill["layerId"] == 15 and fill["netName"] == "GND" and fill["fillStyle"] == "SOLID"
            and fill["locked"] and not fill["isBridgingCopper"] and len(fill["path"]) == 1,
            "ground fill differs from the registered single solid copper region")
    cmd, x, y, width, height, corner, angle = fill["path"][0]
    require(cmd == "R" and width > 0 and height > 0 and corner == angle == 0, "unsupported plane outline")
    plane_rect = (x, y-height, x+width, y)
    [outline] = pcb["POLY"].values()
    require(outline["layerId"] == 11 and outline["polyType"] == "BOARD_OUTLINE",
            "expected one outer board outline")
    cmd, bx, by, bw, bh, corner, angle = outline["path"]
    require(cmd == "R" and corner == angle == 0 and bx < x and y < by
            and x + width < bx + bw and y - height > by - bh,
            "shared fill is not strictly inside the single board outline")
    # The native file retains an empty payload for each of the four removed UART traces.
    lines = {k: v for k, v in pcb["LINE"].items() if v is not None and v["netName"] == "GND"}
    vias = pcb["VIA"]
    require(len(lines) == len(vias) == 4 and all(v["netName"] == "GND" for v in vias.values()),
            "expected four ground escapes and four through vias")
    attributes = {}
    for row in pcb["ATTR"].values():
        if row["key"] in {"Designator", "Footprint"}:
            key = (row["parentId"], row["key"])
            require(key not in attributes, "duplicate component attribute")
            attributes[key] = row["value"]
    check_footprints(sections, pcb, attributes)
    connections = []
    for key, net in pcb["PAD_NET"].items():
        if net["padNet"] != "GND":
            continue
        _, owner, number, pad_id = json.loads(key)
        component = pcb["COMPONENT"][owner]
        ref = attributes[owner, "Designator"]
        footprint = sections["FOOTPRINT", attributes[owner, "Footprint"]]
        pad_rect = pin_rectangle(footprint, pad_id, number, component)
        matches = []
        for line_id, line in lines.items():
            for via_id, via in vias.items():
                contact = branch(line, via, plane_rect, pad_rect)
                if contact:
                    matches.append({"ref": ref, "pin": number, "uid": component["attrs"]["Unique ID"],
                                    "lineId": line_id, "viaId": via_id, **contact})
        require(len(matches) == 1, f"{ref}.{number} has {len(matches)} proven ground paths")
        connections.extend(matches)
    require(sorted((p["ref"], p["pin"], p["uid"]) for p in connections) == expected,
            "PCB ground pin set differs from schematic")
    require({p["viaId"] for p in connections} == set(vias) and {p["lineId"] for p in connections} == set(lines),
            "unaccounted ground copper")
    protected = json.dumps({"lines": lines, "vias": vias, "fill": fills}, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode()
    return {"protectedGroundCopperSha256": sha256(protected).hexdigest(),
            "planeId": fill_id, "planeLayer": 15, "planeBoundsMil": plane_rect,
            "pins": sorted(connections, key=lambda p: (p["ref"], p["pin"]))}


def review(run):
    bank = json.loads((run/"output"/"bank-report.json").read_bytes())
    schematic = (run/"output"/"schematic-readback.json").read_bytes()
    pins = sorted((part["ref"], pin, part["uid"]) for part in json.loads(schematic)["sch"]
                  for pin, net in part["pins"] if net == "GND")
    require([(ref, pin) for ref, pin, _ in pins] == [(ref, pin) for ref in ["J23","J24"] for pin in ["1","2"]],
            "registered schematic ground terminals changed")
    board_ids = [bank["sourceBoardId"], *(v["replacement"]["copyId"] for v in bank["variants"])]
    require(len(set(board_ids)) == len(board_ids) == 3 and
            [r["layerId"] for r in bank["layers"] if r["kind"] == "copper"] == [1,15,16,2],
            "expected source and two ECO copies with the four registered copper layers")
    boards = {}
    for file in (run/"reopened"/"pcb").iterdir():
        if not file.name.endswith(".epcb2"):
            continue
        raw = file.read_bytes()
        sections = documents(raw)
        [board_id] = [uid for kind, uid in sections if kind == "PCB"]
        if board_id in board_ids:
            require(board_id not in boards, "duplicate board identity")
            boards[board_id] = {"pcbSha256": sha256(raw).hexdigest(), **check_board(sections, board_id, pins)}
    require(set(boards) == set(board_ids), "missing reopened source or result")
    source = boards[board_ids[0]]
    for board in boards.values():
        require(all(board[key] == source[key] for key in ["pins", "protectedGroundCopperSha256"]),
                "ECO changed a ground escape or the shared fill")
    return {"status": "verified", "scope": "Case B native design geometry, four registered GND pins to the same solid L2 fill",
            "schematicReadbackSha256": sha256(schematic).hexdigest(), "bridge": bank["bridge"],
            "sourceBoardId": board_ids[0], "resultBoardIds": board_ids[1:], "boards": boards}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="extracted B run directory, or release evidence ZIP")
    parser.add_argument("--run-id", help="B run ID inside the ZIP")
    args = parser.parse_args()
    try:
        if args.run_id:
            with zipfile.ZipFile(args.input) as bundle:
                report = review(zipfile.Path(bundle)/"runs"/args.run_id)
        else:
            report = review(args.input)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        sys.exit(f"Ground path not verified: {error}")
