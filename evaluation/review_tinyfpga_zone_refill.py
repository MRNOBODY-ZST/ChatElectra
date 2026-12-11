"""Recompute native solid-fill areas, ratlines and DRC after the In2.Cu-only TinyFPGA refill."""
from collections import Counter
import gzip
import json
from math import dist, fsum, radians, sin
from zipfile import ZipFile

from holdout import digest
from probe_tinyfpga_native_pair import RESULT
from register_pour_paths import require, segments


PAIR = RESULT / "zone-paired"
RAW = RESULT / "zone-refill/visible.json.gz"


def signed_area(path):
    edges = list(segments(path))
    require(edges and edges[0][0] == edges[-1][1], "Open saved fill contour")
    terms = []
    for a,b,sweep in edges:
        terms.append(float(a[0]*b[1] - a[1]*b[0])/2)
        if sweep is not None:
            theta = radians(sweep)
            radius = dist(a,b)/(2*sin(theta/2))
            terms.append(radius**2*(theta-sin(theta))/2)
    # Signed shoelace area plus the directed circular segment, converted from
    # 10-mil drawing units. Oppositely oriented cutouts subtract from a solid.
    return fsum(terms)*0.254**2


def inventory(lines, live):
    frames, copper = {}, {}
    for record in lines:
        h,d = record.split("||",1)
        head,body = json.loads(h),json.loads(d.removesuffix("|"))
        if head["type"] == "POUR":
            require(head["id"] not in frames, "Duplicate pour")
            frames[head["id"]] = body
        else:
            kind,k = json.loads(head["id"])
            require(kind == head["type"] == "POURED" and k not in copper, "Invalid native copper identity")
            copper[k] = body["pourFill"]
    require(frames.keys() == copper.keys() and set(frames) == {r["id"] for r in live}, "Incomplete saved copper")
    summary = {}
    for host in live:
        key = host["id"]
        frame, fills = frames[key], copper[key]
        require(host["net"] == frame["netName"] and host["layer"] == frame["layerId"] and
                host["linked"] == {"id":key,"parent":key,"count":len(fills)}, "SDK vs saved pour mismatch")
        fill, = fills
        require(fill["fill"] is True and fill["strokeWidth"] == 0 and fill["path"], "Unsupported stroked or empty fill")
        areas = [signed_area(p) for p in fill["path"]]
        require(areas[0] < 0 and all(area > 0 for area in areas[1:]), "Unexpected outer or hole winding")
        summary[host["net"]] = {"layer":host["layer"], "contours":len(areas), "areaMm2":round(-fsum(areas),6),
                                "arcCount":sum(row.count("ARC") for row in fill["path"])}
    return frames,copper,summary


def canonical(obj):
    return json.dumps(obj,separators=(",",":"),sort_keys=True)


def review():
    raw = RAW.read_bytes()
    rec = json.loads(gzip.decompress(raw))
    meta = json.loads((PAIR/"report.json").read_bytes())
    archive = PAIR/meta["archive"]["file"]
    require(rec["archive"] == meta["archive"]["sha256"] == digest(archive.read_bytes()), "Different input ZIP")
    with ZipFile(archive) as z:
        pcb = z.read(rec["member"])
    require(rec["initial"]["pcbSha256"] == digest(pcb), "Different initial board")
    source_copper = []
    target = False
    for line in pcb.decode().splitlines():
        h,b = line.split("||",1)
        head = json.loads(h)
        if head["type"] == "DOCHEAD":
            d = json.loads(b.removesuffix("|"))
            target = d["docType"] == "PCB" and d["uuid"] == rec["hot"]["board"]
        if target and head["type"] in ("POUR","POURED"):
            source_copper.append(line)
    require(rec["initial"]["lines"] == source_copper, "Initial copper records disagree with paired archive")
    hot,cold = rec["hot"],rec["cold"]
    require(hot["mode"] == cold["mode"] == "visible" and hot["session"] != cold["session"] and
            all(hot[k] == cold[k] for k in ("board","project","host","plugin","counts")) and
            hot["board"] == meta["creation"]["tree"]["boards"][0]["pcb"], "Wrong reopened project")
    require(hot["rebuilt"]["saved"] is True and {(r["parent"],r["layer"]) for r in hot["rebuilt"]["regions"]}
            == {("ie1191",16),("ie1192",16)}, "Expected both In2 zones to rebuild")
    before, after = hot["before"],hot["after"]
    require(after == cold["before"] and rec["saved"] == rec["closed"] and
            before["ratlineCalculation"] == after["ratlineCalculation"] == "active", "Cold read differs")
    original = json.loads(gzip.decompress((PAIR/"portable.json.gz").read_bytes()))["native"]
    require(before["drc"] == original["drc"] and before["rats"] == original["rats"] == [], "Wrong initial electrical state")
    frm0,fill0,a0 = inventory(source_copper,before["pours"])
    frm1,fill1,a1 = inventory(rec["saved"]["lines"],after["pours"])
    require(frm0 == frm1 and [k for k in sorted(fill0) if fill0[k] != fill1[k]] == ["ie1191","ie1192"],
            "Rebuild changed other mothers or fill payloads")
    rat, = after["rats"]
    require((rat["net"],rat["startId"],rat["endId"]) == ("+3V3","ie0ie33","ie0ie35"), "Unexpected reopened ratline")
    old,new = [Counter(map(canonical,data["drc"])) for data in (before,after)]
    added = [json.loads(r) for r in (new-old).elements()]
    require(sum(old.values()) == 16 and sum(new.values()) == 18 and not old-new and
            len(added) == 2 and all(r["kind"] == "No Connection" and r["layers"] == [1] and
                                    len(r["objects"]) == 1 and r["objects"][0][0] == "SMD Pad" for r in added)
            and {r["objects"][0][1] for r in added} == {rat["startId"],rat["endId"]}, "Unexpected DRC delta")
    return {"receiptSha256":digest(raw),"archiveSha256":rec["archive"],"host":hot["host"],"installed":hot["plugin"],
            "board":hot["board"],"coldCounts":cold["counts"],"before":a0,"after":a1,"ratline":rat,
            "drcCounts":[sum(old.values()),sum(new.values())],"addedDrc":added}


if __name__ == "__main__":
    print(json.dumps(review(),indent=2))
