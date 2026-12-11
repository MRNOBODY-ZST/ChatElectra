"""Compare captured ESP32-PoE trace-width DRC and region bounds to the native target ratline."""
import argparse
import json
import math
from pathlib import Path


def review(data):
    if data["host"] != "4.1.128" or data["net"] != "/ESP_EN" or {l["id"] for l in data["layers"]} != {1, 2}:
        raise ValueError("Unexpected board, net or layers")
    lines = {row["id"]:row for row in data["lines"]}
    if len(lines) != 28 or len(lines) != len(data["lines"]):
        raise ValueError("Expected all 28 distinct target lines")
    rat = data["rat"]
    anchor_ids = [rat["startId"], rat["endId"]]
    anchors = [lines[k] for k in anchor_ids]
    points = [rat["start"], rat["end"]]
    if len(set(anchor_ids)) != 2 or any(row["layer"] != 2 or abs(row["widthMil"]-6) > 1e-6 for row in anchors):
        raise ValueError("Expected two 6-mil bottom copper anchors")
    for point, stub in zip(points, anchors):
        if not any(math.dist(end, [point["x"],point["y"]]) < 1e-6 for end in (stub["a"],stub["b"])):
            raise ValueError("Ratline endpoint does not match its copper anchor")
    r = max(a["widthMil"] for a in anchors) / 2
    candidate = {"left": min(p["x"] for p in points) - r, "right": max(p["x"] for p in points) + r,
                 "bottom": min(p["y"] for p in points) - r, "top": max(p["y"] for p in points) + r}
    distances = []
    for region in data["regions"]:
        box = region["bbox"]
        if not all(math.isfinite(v) for v in box.values()) or box["right"] < box["left"] or box["top"] < box["bottom"]:
            raise ValueError("Invalid native region bounds")
        dx = max(0, box["left"] - candidate["right"], candidate["left"] - box["right"])
        dy = max(0, box["bottom"] - candidate["top"], candidate["bottom"] - box["top"])
        # Distance between enclosing AABBs is a lower bound for the actual
        # copper-to-region separation. Round the published bound down.
        distance = math.floor(math.hypot(dx,dy) * 1000) / 1000
        distances.append({"id":region["id"],"layer":region["layer"],"types":region["types"],
                          "bbox":box,"gapLowerBoundMil":distance})
    samples = []
    for sample in data["samples"]:
        if sample["failedItems"] or sample["state"] not in ("passed","failed"):
            raise ValueError("Incomplete DRC sample")
        rows = sample["read"]["data"]
        requested = sample["requested"]
        requested_match = rows.keys() == requested.keys() and all(
            math.isclose(rows[k].get(field,math.nan), row[field], rel_tol=1e-8,abs_tol=1e-9)
            for k,row in requested.items() for field in ("minValue","defaultValue","maxValue"))
        expected, observed = set(), set()
        for k, row in lines.items():
            rule = rows.get(str(row["layer"]),rows["1"])
            width_mm = row["widthMil"] * 0.0254
            if width_mm < rule["minValue"] - 1e-7 or width_mm > rule["maxValue"] + 1e-7:
                expected.add(k)
        for problem in sample["target"]:
            if problem["kind"] == "Track Error":
                observed.update(k for k in (problem["obj1"],problem.get("obj2")) if k in lines)
        samples.append({"name":sample["name"],"requestedBoundsReadBack":requested_match,
                        "actualRowsMm":rows,"totalViolations":sample["totalCount"],
                        "trackErrorsByLayer": {str(layer):sum(lines[k]["layer"] == layer for k in observed) for layer in (1,2)},
                        "anchorTrackErrors": sorted(observed.intersection(anchor_ids)),
                        "missingPredicted":sorted(expected-observed),"unexpected":sorted(observed-expected)})
    known = {r["id"] for r in data["regions"]}
    return {"board":data["board"],"maskedSha256":data["maskedSha256"],"unit":"mil",
            "anchorIds":anchor_ids,"candidateCopperBbox":candidate,"regions":distances,
            "nearestBottomWireKeepout":min((v for v in distances if v["layer"] == 2 and 5 in v["types"]),
                                          key=lambda v:v["gapLowerBoundMil"]),
            "otherRegionSummaries":[s for s in data["regionSummaries"] if s["primitiveId"] not in known],
            "samples":samples}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    args = p.parse_args()
    report = review(json.loads(args.input.read_text(encoding="utf8")))
    print(json.dumps(report,ensure_ascii=True,indent=2))
