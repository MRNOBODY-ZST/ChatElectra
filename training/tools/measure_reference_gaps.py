#!/usr/bin/env python3
"""Screen LINE centerlines over registered opposite-face copper on a two-layer board.

Supply a full LCEDA audit, inspectBoard snapshot, matching Gerber ZIP and
registration JSON. The latter names the board and reference, SHA-256 of
audit/board/cam, [x, y] export origin in mil and post-drill reference_wkt_mm
on faces "1" and "2" in the common top-view CAM frame. Establish electrical
membership and registration independently. Hashes bind files, not semantics.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import shapely as sh
from shapely.errors import GEOSException

if __package__:
    from .analyze_audit_trace_style import count, number, require, summarize
else:
    from analyze_audit_trace_style import count, number, require, summarize


def check_copper(reference):
    require(reference.geom_type in ("Polygon", "MultiPolygon") and reference.is_valid
            and not reference.is_empty and reference.area > 0 and math.isfinite(reference.area)
            and sh.get_coordinate_dimension(reference) == 2, "need valid 2D reference copper")


def measure(lines, reference):
    """Unordered LINEs in mm. Never join across a branch or a layer change."""
    check_copper(reference)
    require(lines and all(x.geom_type == "LineString" and len(x.coords) == 2 and
                          sh.get_coordinate_dimension(x) == 2 and x.is_valid and
                          0 < x.length < math.inf for x in lines), "need finite nonzero LINEs")
    # Node crossings before clipping. At a T where the stem happens to be
    # covered, merging after clipping could otherwise connect two branches.
    noded = sh.union_all(lines)
    require(math.isclose(noded.length, math.fsum(x.length for x in lines),
                         rel_tol=1e-12, abs_tol=1e-10), "overlapping LINEs")
    chains = list(sh.get_parts(sh.line_merge(noded)))
    gaps = []
    for chain in chains:
        require(not chain.is_closed, "closed centerline needs an explicit path break")
        # A single point of tangency does not interrupt a positive-length gap.
        missing = sh.line_merge(chain - reference)
        gaps.extend(piece for piece in sh.get_parts(missing) if piece.length > 0)
    gaps.sort(key=lambda g: (-g.length, g.bounds))
    return dict(chains=len(chains), line_mm=noded.length, gap_count=len(gaps),
                missing_mm=math.fsum(g.length for g in gaps),
                longest_mm=gaps[0].length if gaps else 0,
                longest_path_mm=list(gaps[0].coords) if gaps else [],
                on_boundary_mm=(noded & reference.boundary).length)


def screen(audit, board, registration, names):
    stats = summarize(audit)
    initial = board["initial"]
    require(initial["unit"] == "mil" and initial["boardId"] == registration["board_id"]
            == audit["region"][0]["boardId"], "board or unit mismatch")
    totals = initial["counts"]
    require(count(totals["copperLayers"]) == 2 and
            sorted(count(x["id"]) for x in initial["copperLayers"]) == [1, 2],
            "expected two copper faces 1 and 2")
    for field, summary in (("tracks", "line_count"), ("vias", "via_count"), ("nets", "nets")):
        require(count(totals[field]) == stats["totals"][summary], "board inventory mismatch")
    ref = registration["reference"]
    require(isinstance(ref, str) and ref.strip() and ref in audit["nets"], "unknown reference")
    require(names and len(set(names)) == len(names) and ref not in names and
            set(names) <= audit["nets"].keys(), "select distinct known signal nets")
    origin = registration["origin_mil"]
    require(isinstance(origin, list) and len(origin) == 2, "need [x,y] origin_mil")
    ox, oy = map(number, origin)
    wkt = registration["reference_wkt_mm"]
    require(isinstance(wkt, dict) and set(wkt) == {"1", "2"} and
            all(isinstance(s, str) for s in wkt.values()), "need two reference WKT strings")
    copper = {int(k): sh.from_wkt(s) for k, s in wkt.items()}
    for face in copper.values():
        check_copper(face)
    tracks = defaultdict(lambda: defaultdict(list))
    for page in audit["region"]:
        for item in page["items"]:
            if item["type"] != "Line":
                continue
            layer = item["layer"]
            require(count(layer) in (1, 2), "unexpected LINE layer")
            if item["net"] not in names:
                continue
            detail = item["detail"]
            # Normalize binary noise only, well below saved LCEDA resolution.
            points = [(round((detail[p]["x"] - ox) * .0254, 9),
                       round((detail[p]["y"] - oy) * .0254, 9)) for p in ("start", "end")]
            tracks[item["net"]][layer].append(sh.LineString(points))
    require(set(names) == set(tracks), "signal with no LINEs")
    result = {}
    for net, layers in tracks.items():
        faces = {str(k): measure(v, copper[3-k]) for k, v in sorted(layers.items())}
        result[net] = dict(faces=faces, missing_mm=sum(f["missing_mm"] for f in faces.values()),
                           longest_mm=max(f["longest_mm"] for f in faces.values()))
    return dict(scope="LINE centers only, branch and layer breaks, no SI or return-current inference",
                reference=ref, origin_mil=origin, drc=stats["drc"], rats=stats["rats"], nets=result)


def unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "duplicate JSON key")
    return value


def run(audit, board, cam, registration, names):
    raw = registration.read_bytes()
    reg = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    data = {}
    for key, path in (("audit", audit), ("board", board), ("cam", cam)):
        with path.open("rb") as source:
            if key == "cam":
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            else:
                content = source.read()
                digest = hashlib.sha256(content).hexdigest()
                data[key] = json.loads(content.decode("utf-8-sig"), object_pairs_hook=unique)
        require(digest == reg["sha256"][key], f"{key} hash mismatch")
    return dict(**screen(**data, registration=reg, names=names), sha256=reg["sha256"],
                registration_sha256=hashlib.sha256(raw).hexdigest())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("audit", "board", "cam", "registration"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--net", action="append", required=True, help="exact signal name, repeatable")
    parser.add_argument("--output", type=Path, help="new local report containing names and coordinates")
    args = parser.parse_args(argv)
    try:
        result = run(args.audit, args.board, args.cam, args.registration, args.net)
        report = json.dumps(result, indent=2, allow_nan=False, ensure_ascii=False)
        if args.output:
            with args.output.open("x", encoding="utf-8") as handle:
                print(report, file=handle)
        else:
            print(report)
    except (OSError, KeyError, TypeError, IndexError, AttributeError, ValueError,
            OverflowError, GEOSException) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
