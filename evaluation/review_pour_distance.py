"""Review a bound local LCEDA capture of one straight bottom trace against a named, foreign bottom pour."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from gerber_pour import check, Unsupported
from gerber_pour_distance import find_plotted_track, measure, pour_geometry, read_exports


MAX_NATIVE_BYTES = 16 * 1024 * 1024
MATCH_TOLERANCE_NM = 5


def identifier(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def capture_identity(native):
    board = native["boardId"]
    session = native["sessionId"]
    revision = native["normalizedRecordSha256"]
    check(identifier(board) and identifier(session) and isinstance(revision,str)
          and re.fullmatch("[0-9a-f]{64}", revision), "invalid-capture-identity")
    inventory = native["observedFillInventorySha256"]
    check(isinstance(inventory, str) and re.fullmatch("[0-9a-f]{64}", inventory),
          "invalid-observed-fill-inventory-digest")
    for label in ("captureStart","captureEnd"):
        witness = native[label]
        check(witness["boardId"] == board and witness["designSha256"] == revision
              and witness.get("sessionId", session) == session, "capture-board-session-or-design-changed")
        check(witness["fillInventorySha256"] == inventory, "trace-or-bottom-fill-inventory-changed")
    return board, session, revision, inventory


def inventory_digest(frames, trace):
    """Replay the collector's JS number serialization, stable key order and fill multiset exactly."""
    program = """
        import { readFileSync } from 'node:fs';
        import { copperInventorySha256 } from './copper-inventory.mjs';
        const { frames, trace } = JSON.parse(readFileSync(0, 'utf8'));
        process.stdout.write(copperInventorySha256(frames, trace));
    """
    data = json.dumps({"frames": frames, "trace": trace}, allow_nan=False, separators=(",", ":")).encode("ascii")
    try:
        result = subprocess.run(["node", "--input-type=module", "-e", program], cwd=Path(__file__).resolve().parent,
                                input=data, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise Unsupported("cannot-run-node-fill-inventory-verifier") from error
    check(result.returncode == 0 and re.fullmatch(rb"[0-9a-f]{64}", result.stdout),
          "cannot-recompute-native-fill-inventory")
    return result.stdout.decode("ascii")


def bound_frames(native, pour_nets):
    """Correlate every bottom Poured with its owning Pour; the capture API verifies full inventory in the editor."""
    frames, inventory = native["frames"], native["globalBottomPoured"]
    check(isinstance(frames,list) and isinstance(inventory,list) and inventory, "no-observed-bottom-fill")
    seen = set()
    expected = {}
    for frame in frames:
        parent = frame["id"]
        check(identifier(parent) and parent not in seen and frame["layer"] == 2
              and isinstance(frame["net"],str), "ambiguous-or-wrong-layer-pour-frame")
        seen.add(parent)
        linked = frame["linked"]
        if linked is None:
            check(frame["net"] not in pour_nets, "reference-pour-without-linked-fill")
            continue
        check(frame["net"] in pour_nets, "multiple-or-unknown-bottom-fill-nets")
        check(identifier(linked["id"]) and linked["parent"] == parent and linked["layer"] == 2,
              "linked-pour-parent-or-layer-mismatch")
        fills = linked["fills"]
        check(isinstance(fills,list) and fills, "missing-linked-subregions")
        ids = []
        for fill in fills:
            ids.append(fill["id"])
            check(identifier(fill["id"]) and type(fill["fill"]) is bool and type(fill["width"]) in (int,float)
                  and 0 <= fill["width"] < float("inf") and isinstance(fill["paths"],list) and fill["paths"],
                  "incomplete-native-subregion")
        check(len(set(ids)) == len(ids), "duplicate-native-subregion-id")
        expected[(parent,linked["id"])] = (frame["net"],len(fills))
    actual = {}
    for record in inventory:
        key = (record["parent"],record["id"])
        check(record["layer"] == 2 and record["net"] in pour_nets and key not in actual
              and type(record["fillCount"]) is int and record["fillCount"] > 0, "ambiguous-global-bottom-fill")
        actual[key] = (record["net"],record["fillCount"])
    check(actual == expected and actual, "global-fill-inventory-does-not-match-linked-frames")
    check({net for net,_ in actual.values()}==pour_nets,"requested-bottom-pour-net-missing")
    return [{"parent": parent, "pouredId": derived, "fillCount": count, **({"net":net} if len(pour_nets)>1 else {})}
            for (parent,derived),(net,count) in sorted(actual.items())]


def native_trace(native, trace_id, trace_net, *, layer_id=2):
    trace = native["trace"]
    check(native["unit"] == "mil" and trace.get("unit", "mil") == "mil" and trace["layer"] == layer_id
          and trace["id"] == trace_id and trace["net"] == trace_net, "trace-identity-layer-or-unit-mismatch")
    def nm(value):
        check(type(value) in (int,float) and abs(value) <= 100_000_000, "invalid-native-trace-coordinate")
        return Fraction(Decimal(str(value))) * 25_400
    endpoints = []
    for key in ("a","b"):
        point = trace[key]
        check(isinstance(point,list) and len(point) == 2, "invalid-native-trace-endpoints")
        endpoints.append(tuple(nm(v) for v in point))
    width = nm(trace["widthMil"])
    check(width > 0 and endpoints[0] != endpoints[1], "degenerate-native-trace")
    return endpoints[0], endpoints[1], width


def review_capture(capture_dir, *, trace_id, trace_net, pour_net, additional_pour_nets=()):
    """Replay one capture. An unsupported or inconsistent input returns no distance."""
    try:
        names=[pour_net,*additional_pour_nets]
        check(all(identifier(s) for s in (trace_id,trace_net,*names)), "missing-query-identity")
        check(len(set(names))==len(names) and trace_net not in names, "trace-and-reference-net-must-differ")
        directory = Path(capture_dir)
        with (directory/"native.json").open("rb") as source:
            raw = source.read(MAX_NATIVE_BYTES+1)
        check(0 < len(raw) <= MAX_NATIVE_BYTES, "empty-or-oversized-native-capture")
        native = json.loads(raw)
        board, session, design, inventory = capture_identity(native)
        check(native["pourNet"] == pour_net and native.get("traceNet",trace_net) == trace_net and
              sorted(native.get("additionalPourNets",[]))==sorted(additional_pour_nets), "capture-net-scope-mismatch")
        frames = bound_frames(native,set(names))
        a,b,width = native_trace(native,trace_id,trace_net)
        check(inventory_digest(native["frames"], native["trace"]) == inventory, "saved-trace-or-fill-inventory-differs")
        exports = read_exports(directory,native)
        geometry, full = pour_geometry(exports)
        check(all(obj["net"] is None or obj["net"] in names for obj in geometry["objects"]),
              "plotted-net-attribute-disagrees-with-capture")
        plotted = find_plotted_track(full,a,b,width,MATCH_TOLERANCE_NM,expected_net=trace_net)
        # Use the actual manufacturing line and diameter from the full Gerber for measurement.
        # The half-coordinate-grid identification allowance never shrinks the plotted copper.
        bounds = measure(geometry,plotted["startNm"],plotted["endNm"],plotted["diameterNm"],refine_arc_upper=True)
        return {"status":"bounded", "boardId":board, "sessionId":session, "designSha256":design,
                "fillInventorySha256":inventory,
                "trace":native["trace"], **({"pourNets":names} if additional_pour_nets else {"pourNet":pour_net}), "pourFrames":frames, "plottedTrace":plotted,
                "registrationTolerancePerCoordinateAndDiameterNm":MATCH_TOLERANCE_NM,
                "sourceUnit":geometry["sourceUnit"], "coordinateGridNm":geometry["coordinateGridNm"],
                "nativeSha256":sha256(raw).hexdigest(), "gerberSha256":{key:sha256(v).hexdigest() for key,v in exports.items()},
                "objectCounts":dict(Counter(obj["shape"] for obj in geometry["objects"])), **bounds}
    except KeyError as exc:
        return {"status":"unknown", "reason":"missing-capture-field:" + str(exc.args[0])}
    except (IndexError,TypeError,ValueError,OSError,OverflowError,RecursionError) as exc:
        return {"status":"unknown", "reason":str(exc)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_dir",type=Path)
    parser.add_argument("--trace-id",required=True)
    parser.add_argument("--trace-net",required=True)
    parser.add_argument("--pour-net",required=True)
    parser.add_argument("--additional-pour-net",action="append",default=[],help="Include this named bottom pour net in the measured union")
    args=parser.parse_args()
    result=review_capture(args.capture_dir,trace_id=args.trace_id,trace_net=args.trace_net,pour_net=args.pour_net,additional_pour_nets=args.additional_pour_net)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    raise SystemExit(int(result["status"]!="bounded"))
