"""Replay the three saved TinyFPGA zone imports, including every cached fill vertex."""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

from drill_source_kicad import children, field
from holdout import digest
from kicad_outline_fidelity import board_tree
from probe_tinyfpga_native_pair import CASE, PCB_NAME, RESULT
from tinyfpga_electrical import HASHES


STUDY = RESULT / "zone-import"
LABELS = ("original", "distinct-timestamps", "power-first")
NET_LAYERS = {"GND": 15, "+3V3": 16, "+1V2": 16}
# The native saved POURED path uses 10 mil drawing units with Y up.
MM_PER_UNIT = Decimal("0.254")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def variant_inputs(raw):
    rows = raw.splitlines(keepends=True)
    starts = [i for i,r in enumerate(rows) if r.startswith(b"  (zone ")]
    require(len(starts) == 3, "Expected three legacy zones")
    blocks = []
    for i in starts:
        close = next(j for j in range(i+1,len(rows)) if rows[j].rstrip(b"\r\n") == b"  )")
        blocks.append(b"".join(rows[i:close+1]))
    require(b"".join(blocks) in raw, "Zone blocks must be adjacent in the fixed board")
    stamped = rows[:]
    for n, start in enumerate(starts, 1):
        require(rows[start].count(b"(tstamp 0)") == 1, "Unexpected zone timestamp")
        stamped[start] = rows[start].replace(b"(tstamp 0)", f"(tstamp {n})".encode())
    return dict(zip(LABELS, (raw, b"".join(stamped), raw.replace(b"".join(blocks), b"".join(blocks[1:]+blocks[:1]), 1))))


def source_contours(raw):
    require(digest(raw) == HASHES[PCB_NAME], "Source PCB digest mismatch")
    contours = {}
    for zone in children(board_tree(raw), "zone"):
        name, = field(zone,"net_name")
        layer, = field(zone,"layer")
        require({"GND":"In1.Cu","+1V2":"In2.Cu","+3V3":"In2.Cu"}.get(name) == layer
                and name not in contours, "Unexpected source zone layer or key")
        filled, = children(zone, "filled_polygon")
        def points(poly):
            pts = field(poly, "pts")
            require(all(row[0] == "xy" and len(row) == 3 for row in pts), "Unsupported source geometry")
            return [(Decimal(x),Decimal(y)) for _,x,y in pts]
        contours[name] = {"fill":points(filled), "outlines":[points(p) for p in children(zone,"polygon")]}
    require(set(contours) == set(NET_LAYERS), "Source zone missing")
    return contours


def path_vertices(path, mm_per_unit):
    require(path[2:3] == ["L"] and len(path) > 7, "Unsupported path format")
    coords = path[:2]+path[3:]
    require(all(type(n) in (int, Decimal) for n in coords), "Unexpected fill command or ordinate")
    vertices = [(x*mm_per_unit,-y*mm_per_unit) for x,y in zip(coords[::2],coords[1::2],strict=True)]
    require(vertices[-1] == vertices[0], "Unclosed native fill")
    return vertices[:-1]


def verify_contour(path, source):
    vertices = path_vertices(path, MM_PER_UNIT)
    require(len(vertices) == len(source), "Wrong fill vertex count")
    delta = max(abs(x-y) for p,q in zip(vertices,source,strict=True) for x,y in zip(p,q,strict=True))
    # Five fractional digits in the 10-mil drawing coordinate (half LSB = 1.27 nm).
    require(delta <= Decimal("0.00000127"), "Native fill departs from source vertex")
    return {"vertices":len(source), "maxAxisErrorNm":float(delta*1_000_000)}


def summarize_arm(records, disk, cold, contours):
    pours, outlines, fillings = {}, {}, {}
    for row in records:
        header, data = row.split("||",1)
        h, body = json.loads(header), json.loads(data.removesuffix("|"),parse_float=Decimal)
        if h["type"] == "POUR":
            key = h["id"]
            require(key not in pours and body["path"], "Duplicate or empty pour")
            pours[key] = {"id":key, "net":body["netName"], "layer":body["layerId"], "paths":len(body["path"])}
            outlines[key] = [path_vertices(p, Decimal("0.0254")) for p in body["path"]]
        else:
            kind,key = json.loads(h["id"])
            require(kind == h["type"] == "POURED" and key not in fillings, "Unexpected fill ownership")
            fillings[key] = body["pourFill"]
    require(set(pours) == set(fillings), "Unmatched native fill parent")
    require(list(pours.values()) == disk["pours"] and [{"id":json.dumps(["POURED",k],separators=(",",":")),
            "count":len(v)} for k,v in fillings.items()] == disk["filled"], "Disk summary differs from archived records")
    require(cold["boardId"] == disk["pcbId"] and cold["pours"] == [{k:r[k] for k in ("id","net","layer")}
            for r in pours.values()], "Independent reopened inventory differs from disk")
    observations = {}
    for key,pour in pours.items():
        net = pour["net"]
        require(net not in observations and pour["layer"] == NET_LAYERS[net], "Wrong net/layer")
        fill, = fillings[key]
        path, = fill["path"]
        require(fill["fill"] is True and fill["strokeWidth"] == 0,"Unfilled or stroked path")
        saved = outlines[key]
        expected = contours[net]["outlines"]
        require(len(saved) == 1 and saved[0] == expected[-1] and len(expected) == (2 if net=="+3V3" else 1),
                "Mother-zone polygon correspondence changed")
        observations[net] = {**verify_contour(path,contours[net]["fill"]),
            "sourceMotherVertexCounts":[len(poly) for poly in expected],
            "nativeMotherVertexCounts":[len(poly) for poly in saved],
            "sourceMotherIndicesPresent":[len(expected)]}
    return observations


def verify(folder=STUDY):
    with ZipFile(CASE/"project-input.zip") as z:
        raw = z.read(PCB_NAME)
    inputs, contours = variant_inputs(raw), source_contours(raw)
    report_bytes = (folder/"report.json").read_bytes().replace(b"\r\n", b"\n")
    report = json.loads(report_bytes)
    cold = json.loads((folder/"report.json.cold.json").read_bytes())
    require(cold["reportSha256"] == digest(report_bytes) and report["sourceHash"] == digest(raw), "Report hash mismatch")
    evidence = report["copperRecords"]
    copper = (folder/"report.json.copper.json.gz").read_bytes()
    require(evidence["file"] == "report.json.copper.json.gz" and digest(copper) == evidence["sha256"], "Raw copper digest mismatch")
    records = json.loads(gzip.decompress(copper))
    require(tuple(records) == LABELS and tuple(x["label"] for x in cold["observations"]) == LABELS
            and tuple(x["label"] for x in report["results"]) == LABELS
            and len({r["sdk"]["projectId"] for r in report["results"]}) == 3, "Incomplete import arms")
    original = json.loads(gzip.decompress((RESULT/"led-route/original.json.gz").read_bytes()))["host"]
    require(original["ratlineCalculation"] == "active", "Unavailable paired original ratsnest")
    expected_rats = Counter((r["net"],r["startId"],r["endId"]) for r in original["rats"])
    require(expected_rats == Counter([("+3V3","ie0ie33","ie0ie35"),("+3V3","ie0ie80","ie0ie35")]),
            "Paired original power-ratline identities differ")
    result = {}
    for row, stage in zip(report["results"],cold["observations"],strict=True):
        label = row["label"]
        require(digest(inputs[label]) == row["sha256"] and stage["status"] == "observed", "Changed input or missing cold read")
        host = stage["cold"]
        require(host["host"] == report["origin"]["host"] == "4.1.128" and host["plugin"] == "0.6.1" and
                host["counts"] == {"components":45,"copperLayers":4,"nets":70,"tracks":803,"vias":77}, "Cold read board counts or host changed")
        observed = summarize_arm(records[label], row["disk"], host, contours)
        distinct = label == "distinct-timestamps"
        rats = Counter((r["net"],r["startId"],r["endId"]) for r in host["rats"])
        require(set(observed) == (set(NET_LAYERS) if distinct else {"GND"})
                and rats == (Counter() if distinct else expected_rats), "Unexpected fills or ratline differences")
        result[label] = {"fills":observed, "rats":sum(rats.values())}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=STUDY)
    print(json.dumps(verify(parser.parse_args().folder),indent=2))
