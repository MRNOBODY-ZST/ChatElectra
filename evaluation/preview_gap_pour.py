"""Capture or replay a projected bottom-layer track across one current, equal-width trace gap."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil, isqrt
from pathlib import Path
import subprocess
from zipfile import BadZipFile

from capture_pour_clearance import publish_capture, read_active
from gap_pour_rules import review_rule_matrices
from review_gap_pour import KIND, review_gap_capture
from review_pour_distance import MAX_NATIVE_BYTES


def native_candidate_bounds(result):
    """Bound the exact mil capsule against the same current plot, including anchor rounding."""
    gap, plotted = result["gap"], result["projectedCandidate"]
    squared = []
    for point, projected in (("start","startNm"),("end","endNm")):
        squared.append(sum((Fraction(str(v))*25_400 - integer)**2
                           for v,integer in zip(gap[point],plotted[projected],strict=True)))
    # A straight centerline is a convex combination of its ends. The maximum
    # endpoint displacement, plus the change of radius, bounds the whole capsule.
    max_sq = max(squared)
    displacement = isqrt(max_sq.numerator // max_sq.denominator)
    if displacement**2 < max_sq:
        displacement += 1
    radius_error = abs(Fraction(str(gap["widthMil"]))*25_400 - plotted["diameterNm"])/2
    error = displacement + ceil(radius_error)
    return {"source":"native-mil-endpoints-and-width-to-current-pour-plot",
            "maxEndpointDisplacementUpperNm":displacement, "radiusDifferenceUpperNm":ceil(radius_error),
            "lowerNm":float(max(0,Fraction(str(result["lowerNm"]))-error)),
            "upperNm":float(Fraction(str(result["upperNm"]))+error)}


def preview_gap(directory, *, session=None, board_id, net, start_id, end_id, pour_net,
                design_sha256=None, additional_pour_nets=()):
    target = Path(directory).absolute()
    try:
        if session is not None:
            if target.exists() or target.is_symlink():
                raise FileExistsError("capture directory already exists")
            request = {"session":session, "boardId":board_id, "net":net, "startId":start_id, "endId":end_id,
                       "pourNet":pour_net, "additionalPourNets":list(additional_pour_nets)}
            if design_sha256 is not None:
                request["designSha256"] = design_sha256
            observed = read_active(request, "capture-gap-pour.mjs")
            before, after = observed["captureStart"], observed["captureEnd"]
            gap = observed["gap"]
            if (observed["kind"] != KIND or observed["sessionId"] != session or observed["boardId"] != board_id
                    or (gap["net"],gap["startId"],gap["endId"]) != (net,start_id,end_id)
                    or before != after or before["boardId"] != board_id or before["projectId"] != observed["projectId"]
                    or before["designSha256"] != observed["normalizedRecordSha256"]
                    or before["fillInventorySha256"] != observed["observedFillInventorySha256"]
                    or (design_sha256 is not None and before["designSha256"] != design_sha256)
                    or (observed["pourNet"],observed.get("additionalPourNets",[])) != (pour_net,list(additional_pour_nets))):
                raise ValueError("capture identity changed before publication")
            design_sha256 = before["designSha256"]
            publish_capture(target, observed)
        elif design_sha256 is None:
            raise ValueError("offline replay requires the source design SHA-256")
        result = review_gap_capture(target, board_id=board_id, design_sha256=design_sha256, net=net,
                                    start_id=start_id, end_id=end_id, pour_net=pour_net,
                                    additional_pour_nets=additional_pour_nets)
        if result["status"] == "bounded":
            with (target/"native.json").open("rb") as stream:
                raw = stream.read(MAX_NATIVE_BYTES+1)
            if len(raw) > MAX_NATIVE_BYTES or sha256(raw).hexdigest() != result["nativeSha256"]:
                raise ValueError("capture-changed-between-geometry-and-matrix-review")
            clearance = result["nativeCandidateClearance"] = native_candidate_bounds(result)
            result["nominalRuleReview"] = review_rule_matrices(json.loads(raw),clearance["lowerNm"],clearance["upperNm"])
        return result
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, BadZipFile, subprocess.SubprocessError) as error:
        return {"status":"unknown", "reason":str(error)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--session", help="Capture the currently focused PCB to a new directory. Omit to replay.")
    parser.add_argument("--board-id", required=True)
    parser.add_argument("--design-sha256", help="Expected source revision. Required for replay.")
    parser.add_argument("--net", required=True)
    parser.add_argument("--start-id", required=True)
    parser.add_argument("--end-id", required=True)
    parser.add_argument("--pour-net", required=True)
    parser.add_argument("--additional-pour-net", dest="additional_pour_nets", action="append", default=[])
    result = preview_gap(**vars(parser.parse_args()))
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(result["status"] != "bounded")
