"""Bind four archived TinyFPGA-BX pad inventories to native designators and pad placements."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path

from holdout import ROOT, digest, get_board
from tinyfpga_drc_pad_locations import STAGES, read_frozen
from tinyfpga_electrical import BOARD, read_board, read_paired_receipt
from tinyfpga_pad_geometry import extract_geometry


CASE = ROOT/"rule-regression/tinyfpga-electrical"
# The SDK exposes pad centres in tenths of a mil. Allow half of this digit
# on each axis and 1 nm for the absolute KiCad coordinate representation.
AXIS_MM = 0.05*0.0254 + 0.000001
NATIVE_SHA = "b59977294a568d1d3b28a6e2c58de781cfca6c530d10b3226bd117bbb82ae67f"


def require(ok, text):
    if not ok:
        raise ValueError(text)


def indexed(rows, key):
    result = {}
    for r in rows:
        uid = r[key]
        require(isinstance(uid,str) and uid and uid not in result, "Invalid or duplicate "+key)
        result[uid] = r
    return result


def native_xy(xy):
    require(len(xy) == 2 and all(type(x) in (float,int) and math.isfinite(x) for x in xy), "Invalid native XY")
    return [xy[0]*0.0254,-xy[1]*0.0254]


def delta(a,b):
    return max(abs(x-y) for x,y in zip(a,b,strict=True))


def mutual_unique(candidates):
    """Require a singleton in both directions; never break ties using reference labels or nets."""
    claims = Counter(choice for choices in candidates.values() for choice in choices)
    return {key:choices[0] for key,choices in candidates.items() if len(choices)==1 and claims[choices[0]]==1}


def pad_layer(row):
    if row["padType"] == "thru_hole" and "*.Cu" in row["layers"]:
        return 12
    return {("F.Cu",):1, ("B.Cu",):2}.get(tuple(row["copperLayers"]))


def angle_delta(a,b):
    return abs((a-b+180)%360-180)


def copper_dimensions(source, pad):
    shape = pad["shape"]
    name = {"rect":"RECT","oval":"OVAL","circle":"ELLIPSE"}[source["shape"]]
    if name=="RECT":
        kind_matches = len(shape)==4 and shape[3]==0 and shape[0]==name
    else:
        kind_matches = len(shape)==3 and shape[0]==name
    size = delta(source["sizeMm"],[0.0254*x for x in shape[1:3]]) if len(shape)>=3 else None
    angle = angle_delta(source["angleDeg"],pad["angle"])
    return {"primitiveShapeMatches":kind_matches,"maxSizeDeltaMm":None if size is None else round(size,9),
            "angleDeltaDeg":round(angle,9),"matches":kind_matches and size is not None and size<=AXIS_MM and angle<=1e-8}


def match_geometry(source, components):
    src = indexed(source["components"],"ref")
    pads = indexed(source["pads"],"id")
    actual = indexed(components,"id")
    parts = {}
    for uid,c in actual.items():
        require(type(c["layer"]) is int and c["layer"] in (1,2),"Invalid SDK component layer")
        xy = native_xy(c["xy"])
        parts[uid] = [ref for ref,s in src.items() if c["layer"] == {"F.Cu":1,"B.Cu":2}[s["side"]]
                      and delta(xy,s["centerMm"])<=AXIS_MM and len(c["pads"])==s["physicalPads"]]
    owners = mutual_unique(parts)
    natives = {}
    pad_candidates = {}
    for uid,c in actual.items():
        for p in c["pads"]:
            require(p["id"] not in natives,"Duplicate SDK physical pad")
            require(type(p["layer"]) is int,"Invalid SDK pad layer")
            natives[p["id"]] = (uid,p)
            xy = native_xy(p["xy"])
            pad_candidates[p["id"]] = [i for i,s in pads.items()
                if s["ref"]==owners.get(uid) and s["number"]==p["number"] and pad_layer(s)==p["layer"]
                and s["centerMm"] is not None and delta(xy,s["centerMm"])<=AXIS_MM]
    return owners, mutual_unique(pad_candidates), natives, parts, pad_candidates


def read_records(records):
    labels, components, assignments, record_ids = {}, {}, {}, set()
    for r in records:
        uid, kind = r["id"],r["type"]
        require((kind,uid) not in record_ids, "Duplicate archive record")
        record_ids.add((kind,uid))
        text = r["canonicalBody"]
        body, sha = json.loads(text),digest(text.encode())
        key = json.dumps({"id":uid,"type":kind},ensure_ascii=False,separators=(",",":"))
        item = {"key":key,"sha256":sha,"body":body}
        if kind=="COMPONENT":
            components[uid] = item
        elif kind=="ATTR" and body["key"]=="Designator":
            parent = body["parentId"]
            require(parent not in labels,"Multiple native Designator attributes for owner")
            labels[parent] = item
        elif kind=="PAD_NET":
            role, owner, number, pad = json.loads(uid)
            require(role == "PAD_NET" and all(isinstance(v,str) and v for v in (owner,number,pad)), "Invalid PAD_NET key")
            sdk_id = owner+pad
            require(sdk_id not in assignments,"Ambiguous composite native pad ID")
            assignments[sdk_id] = {**item,"owner":owner,"number":number,"localPadId":pad}
        else:
            raise ValueError("Unexpected ownership record type")
    require(set(components)==set(labels) and len(components)>0 and
            all(r["owner"] in components for r in assignments.values()), "Missing native component or attribute")
    return labels,components,assignments


def review(raw, capture, historical):
    require(capture["sourceSha256"]==BOARD["sourceSha256"]==digest(raw) and capture["upstreamRevision"]==BOARD["revision"] and capture["unit"]=="mil" and
            capture["bridge"]["boardId"]==capture["boardId"] and capture["equalGeometryReadbacks"] is True,
            "Capture/source identity mismatch")
    source = extract_geometry(raw)
    require(source["status"]=="observed","Unsupported source pad geometry")
    owners, placements, natives, part_options, pad_options = match_geometry(source,capture["components"])
    labels, components, assignments = read_records(capture["records"])
    actual = indexed(capture["components"],"id")
    require(components.keys()==actual.keys() and assignments.keys()==natives.keys(), "Native record and SDK identities differ")
    require(len(components)==len(source["components"])==capture["bridge"]["counts"]["components"],
            "Incomplete component inventory or SDK bridge count")
    label_counts = Counter(r["body"]["value"] for r in labels.values())
    for tag in STAGES:
        old = {k for k in historical[tag]["recordHashes"] if json.loads(k)["type"]=="PAD_NET"}
        require(old=={rec["key"] for rec in assignments.values()},"Historical physical pad identities differ at "+tag)
        old_components = {k for k in historical[tag]["recordHashes"] if json.loads(k)["type"]=="COMPONENT"}
        require(old_components=={rec["key"] for rec in components.values()},"Historical component identities differ at "+tag)
    src_parts = indexed(source["components"],"ref")
    src_pads = indexed(source["pads"],"id")
    _, numbered, _ = read_board(raw)
    reported = []
    for sdk_id,(uid,pad) in sorted(natives.items()):
        rec, label = assignments[sdk_id], labels[uid]
        ref = owners.get(uid)
        source_id = placements.get(sdk_id)
        native_ref = label["body"]["value"]
        require(rec["owner"]==uid and rec["number"]==pad["number"],"Native PAD_NET key differs from SDK pin")
        match_label = ref is not None and label_counts[native_ref]==1 and actual[uid]["ref"]==native_ref==ref
        label_supported = (label_counts[native_ref]==1 and actual[uid]["ref"]==native_ref and
                           (native_ref,pad["number"]) in numbered)
        src_net, coord_error, dimensions = None,None,None
        if source_id:
            s = src_pads[source_id]
            src_net, = [r["net"] for r in numbered[s["ref"],s["number"]] if r["ordinal"]==s["ordinal"]]
            coord_error = round(delta(native_xy(pad["xy"]),s["centerMm"]),9)
            dimensions = copper_dimensions(s,pad)
        old_stages = {}
        for stage in STAGES:
            hashes = historical[stage]["recordHashes"]
            old_stages[stage] = {"designator":hashes.get(label["key"])==label["sha256"],
                                 "padNet":hashes.get(rec["key"])==rec["sha256"],
                                 "component":hashes.get(components[uid]["key"])==components[uid]["sha256"]}
        reported.append({"owner":uid,"nativeDesignator":native_ref,"sdkPadId":sdk_id,"physicalPadId":rec["localPadId"],
                         "pin":pad["number"],"sourceCandidates":pad_options[sdk_id],"sourcePadId":source_id,
                         "sourceSide":src_parts[ref]["side"] if ref else None,"maxAxisDeltaMm":coord_error,
                         "freshPadShapeSizeAngle":dimensions,
                         "geometryAndDesignatorAgree":bool(source_id and match_label),
                         "unambiguousExplicitDesignator":label_supported,
                         "nativeNet":rec["body"]["padNet"],"sourceNet":src_net,
                         "netMatches":src_net is not None and src_net==rec["body"]["padNet"]==pad["net"],
                         "historicalRecords":old_stages})
    stages = {}
    for stage in STAGES:
        matched = [r for r in reported if r["geometryAndDesignatorAgree"] and r["historicalRecords"][stage]["designator"]
                   and r["historicalRecords"][stage]["padNet"]]
        owners_bound = [r for r in reported if r["unambiguousExplicitDesignator"] and
                        r["historicalRecords"][stage]["designator"] and r["historicalRecords"][stage]["padNet"]]
        stages[stage] = {"boardId":historical[stage]["boardId"],"designSha256":historical[stage]["normalizedRecordSha256"],
                         "designatorPayloadsExact":sum(historical[stage]["recordHashes"].get(r["key"])==r["sha256"] for r in labels.values()),
                         "componentPayloadsExact":sum(historical[stage]["recordHashes"].get(r["key"])==r["sha256"] for r in components.values()),
                         "padNetPayloadsExact":sum(r["historicalRecords"][stage]["padNet"] for r in reported),
                         "explicitDesignatorPhysicalPads":len(owners_bound),
                         "boundPhysicalPads":len(matched),"matchedNets":sum(r["netMatches"] for r in matched),
                         "alsoSharingEntireComponentPayload":sum(r["historicalRecords"][stage]["component"] for r in matched),
                         "unboundSourcePads":len(src_pads)-len(matched)}
    return {"schema":"chatelectra.tinyfpga-pad-owner-review/1","sourceSha256":digest(raw),"unit":"mm",
            "maxPerAxisToleranceMm":AXIS_MM,"hostVersion":capture["hostVersion"],"freshBoardId":capture["boardId"],
            "sourceCounts":source["counts"],"geometricOwnerCandidates":part_options,
            "matchingComponentAngles":sum(angle_delta(actual[uid]["angle"],src_parts[ref]["angleDeg"])<=1e-8
                                          for uid,ref in owners.items()),
            "matchingPadShapeSizeAngle":sum(bool(r["freshPadShapeSizeAngle"] and r["freshPadShapeSizeAngle"]["matches"]) for r in reported),
            "maxMatchedPadSizeErrorMm":max((r["freshPadShapeSizeAngle"]["maxSizeDeltaMm"] for r in reported
                                            if r["freshPadShapeSizeAngle"] and r["freshPadShapeSizeAngle"]["matches"]),default=None),
            "uniqueGeometricOwners":len(owners),"uniquePhysicalPadCandidates":len(placements),
            "maxMatchedPadAxisErrorMm":max((r["maxAxisDeltaMm"] for r in reported if r["maxAxisDeltaMm"] is not None),default=None),
            "stages":stages,"rows":reported}


def previous_coverage(result):
    prior = read_frozen(CASE/"native-pads-v1.json","b866f8e7c181cae96803d220500623e626d2e1a2f000a5e1ffe94fda5b1c7977")
    drc = read_frozen(CASE/"drc-pad-locations-v1.json","d5db713baac7b6cd3f5770fa1b2721348ff6ee6d064beffba3498b1799f89dfd")
    inv = prior["inventories"][prior["stages"]["source"]["inventorySha256"]]
    old = {(r["componentId"],r["padId"]):r["reference"] for r in inv["rows"] if r["status"]=="match"}
    markers = {(r["owner"],r["padId"]):r["reference"] for r in drc["rows"] if r["matchesSource"]}
    require(not old.keys() & markers.keys(),"Overlapping previous evidence categories")
    old.update(markers)
    new_ids = []
    for r in result["rows"]:
        key = r["owner"],r["physicalPadId"]
        proved = r["geometryAndDesignatorAgree"] and r["netMatches"] and all(
            all(records.values()) for records in r["historicalRecords"].values())
        if key in old:
            if proved:
                require(r["nativeDesignator"]==old[key],"New binding conflicts with previously established reference")
        elif proved:
            new_ids.append(r["sdkPadId"])
    require(old.keys()<= {(r["owner"],r["physicalPadId"]) for r in result["rows"]},"Previous physical pad absent")
    return {"priorUniquePinInventory":len(old)-len(markers),"priorDrcMarkers":len(markers),
            "newlyProved":len(new_ids),"newlyProvedSdkIds":new_ids,
            "remaining":result["sourceCounts"]["physicalPads"]-len(old)-len(new_ids)}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache",type=Path,default=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"ChatElectra/holdout-v1")
    p.add_argument("--capture",type=Path,help="an independent recapture; defaults to the frozen measurement")
    p.add_argument("--detail",action="store_true")
    p.add_argument("--verify",type=Path,help="verify the computed summary against a previously saved summary")
    args=p.parse_args()
    capture=json.loads(args.capture.read_bytes()) if args.capture else read_frozen(CASE/"native-geometry.json",NATIVE_SHA)
    result=review(get_board(BOARD,args.cache,False),capture,read_paired_receipt())
    result["previousCoverage"]=previous_coverage(result)
    summary={k:v for k,v in result.items() if k not in {"geometricOwnerCandidates","rows"}}
    if args.verify and summary!=json.loads(args.verify.read_bytes()):
        raise ValueError("Computed placement and ownership summary differs from archive")
    print(json.dumps(result if args.detail else summary,ensure_ascii=False,indent=2))
