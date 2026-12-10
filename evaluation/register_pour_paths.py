"""Register the captured LCEDA bottom Poured paths against the same export's metric outlines.

This checks the exporter behavior observed in the BMP280 capture. It returns a
transform only after every ordered path and both arc directions agree. The G36
region precedes separate round strokes of the solid boundaries. Registration
does not establish that the filled region equals the native winding interior.
"""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
import math

from gerber_pour import parse_bottom_pour


NM_PER_MIL = 25_400


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def native_digest(native):
    encoded = json.dumps(native, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(encoded.encode("utf8")).hexdigest()


def number(value):
    require(type(value) in (int, float) and abs(value) < 1e12 and math.isfinite(value), "invalid-path-number")
    return Fraction(value)


def segments(path):
    require(isinstance(path, list) and 5 <= len(path) <= 100_000, "invalid-path")
    start = number(path[0]), number(path[1])
    i, command = 2, None
    while i < len(path):
        if isinstance(path[i], str):
            command = path[i]
            i += 1
        require(command in ("L", "ARC", "CARC"), "missing-or-unknown-command")
        sweep = None
        if command != "L":
            require(i + 2 < len(path), "incomplete-arc")
            sweep = float(number(path[i]))
            require(0 < abs(sweep) < 360, "invalid-arc-sweep")
            i += 1
            command = None
        require(i + 1 < len(path), "incomplete-endpoint")
        end = number(path[i]), number(path[i + 1])
        yield start, end, sweep
        start = end
        i += 2


def coordinate_pairs(point, measured, grid):
    # Fraction(float) keeps the literal binary64 endpoint, also at half a grid unit.
    expected = tuple(v * (10 * NM_PER_MIL) for v in point)
    residual = max(abs(x-y) for x, y in zip(expected, measured))
    require(2 * residual <= grid, "coordinate-transform-mismatch")
    return expected, float(residual)


def collect_anchor(anchors, point, nm):
    if len(anchors) == 3 or (anchors and list(nm) == anchors[0]["gerberNm"]):
        return
    if len(anchors) == 2:
        (x, y), (u, v) = (anchor["gerberNm"] for anchor in anchors)
        if (u-x)*(nm[1]-y) == (v-y)*(nm[0]-x):
            return
    anchors.append({"nativePathUnits": list(map(float, point)), "gerberNm": list(nm)})


def compare_arc(start, end, sweep, obj, grid):
    require(obj["clockwise"] == (sweep < 0) and not obj["fullCircle"], "arc-direction-mismatch")
    cx, cy = obj["centerNm"]
    ax, ay = obj["startNm"][0] - cx, obj["startNm"][1] - cy
    bx, by = obj["endNm"][0] - cx, obj["endNm"][1] - cy
    cross, dot = ax*by - ay*bx, ax*bx + ay*by
    sign = -1 if obj["clockwise"] else 1
    physical = sign * (math.degrees(math.atan2(sign*cross, dot)) % 360)
    # Compare the actual directed I/J arc (major and minor arcs have different
    # sweeps) and the independent circle center implied by the native sweep.
    dx, dy = end[0] - start[0], end[1] - start[1]
    cot = 1 / math.tan(math.radians(sweep / 2))
    expected = ((float(start[0] + end[0]) - float(dy)*cot)/2,
                (float(start[1] + end[1]) + float(dx)*cot)/2)
    center_error = max(abs(expected[0]-cx), abs(expected[1]-cy))
    require(center_error <= grid, "arc-center-mismatch")
    # Start and I/J may each round by half a grid unit per axis. Each radial
    # vector therefore moves by at most 1.5*sqrt(2)*grid, below 2.13*grid.
    radius = min(math.hypot(ax, ay), math.hypot(bx, by))
    require(radius > 2.13*grid, "arc-too-small-for-angle-registration")
    angle_error = abs(sweep - physical)
    allowed = 2 * math.degrees(math.asin(2.13*grid/radius))
    require(angle_error <= allowed, "directed-arc-sweep-mismatch")
    return physical, angle_error, center_error


def captured_fills(native):
    frames = native["frames"]
    require(all(f["layer"] == 2 for f in frames), "invalid-bottom-inventory")
    require(len({f["id"] for f in frames}) == len(frames), "duplicate-frame-id")
    nets = {f["net"] for f in frames if f["linked"] is not None}
    require(len(nets) == 1 and all(nets), "need-one-registered-pour-net")
    net = nets.pop()
    require(native.get("pourNet", net) == net, "poured-net-mismatch")
    fills, inventory = [], []
    for frame in frames:
        if frame["net"] != net:
            continue
        poured = frame["linked"]
        require(poured and frame["id"] == poured["parent"] and poured["layer"] == 2 and poured["fills"],
                "poured-registration-identity-mismatch")
        fills.extend(poured["fills"])
        inventory.append({"id": poured["id"], "parent": frame["id"], "layer": 2, "net": net,
                          "fillCount": len(poured["fills"])})
    by_id = lambda row: row["id"]
    require(len({r["id"] for r in inventory}) == len(inventory)
            and sorted(native["globalBottomPoured"], key=by_id) == sorted(inventory, key=by_id),
            "poured-inventory-mismatch")
    require(len({f["id"] for f in fills}) == len(fills), "duplicate-fill")
    return fills


def register_pour_paths(native, gerber_bytes, *, expected_native_sha256=None):
    """Check the transform or raise ValueError. Pin the semantic JSON digest to attest a particular capture."""
    native_sha = native_digest(native)
    if expected_native_sha256 is not None:
        require(native_sha == expected_native_sha256, "native-capture-digest-mismatch")
    require(isinstance(gerber_bytes, bytes), "need-original-gerber-bytes")
    try:
        recorded = native["gerber"]["bottom-copperfilled.gbl"]
        options = recorded["options"]
        require(options["unit"] == "mm" and options["digitalFormat"] == {"integerNumber": 4, "decimalNumber": 5}
                and options["layers"] == [{"layerId": 2, "isMirror": False}]
                and options["objects"] == ["CopperFilled"], "wrong-capture-export-options")
        digest = sha256(gerber_bytes).hexdigest()
        require(recorded["bytes"] == len(gerber_bytes) and recorded["sha256"] == digest,
                "gerber-capture-digest-mismatch")
        fills = captured_fills(native)
        parsed = parse_bottom_pour(gerber_bytes)
        require(parsed["status"] == "parsed", "gerber-parse-" + parsed.get("reason", "failed"))
        grid = parsed["coordinateGridNm"]
        objects = parsed["objects"]
        require(objects[0]["shape"] == "region" and all(obj["polarity"] == "dark"
                and obj["shape"] in ("region", "round-line", "round-arc") for obj in objects),
                "expected-dark-region-followed-by-round-outlines")
        outlines = [obj for obj in objects if obj["shape"] != "region"]
        solid_diameters = set()
        anchors, arc_examples, converted = [], {}, []
        stroke_widths = {}
        max_point_error = max_angle_error = max_center_error = 0
        counts = Counter()
        index = 0
        for fill in fills:
            solid = fill["fill"]
            width = number(fill["width"])
            require(type(solid) is bool and (width == 0 if solid else width > 0), "invalid-native-fill-width")
            require(fill["paths"], "missing-subpaths")
            for p, path in enumerate(fill["paths"]):
                counts["paths"] += 1
                for s, (start, end, sweep) in enumerate(segments(path)):
                    require(index < len(outlines), "missing-gerber-outline-segments")
                    obj = outlines[index]
                    index += 1
                    a, aerr = coordinate_pairs(start, obj["startNm"], grid)
                    b, berr = coordinate_pairs(end, obj["endNm"], grid)
                    max_point_error = max(max_point_error, aerr, berr)
                    collect_anchor(anchors, start, obj["startNm"])
                    collect_anchor(anchors, end, obj["endNm"])
                    if solid:
                        solid_diameters.add(obj["diameterNm"])
                        counts["solidBoundarySegments"] += 1
                    else:
                        require(width * 10 * NM_PER_MIL == obj["diameterNm"], "stroke-width-transform-mismatch")
                        if width not in stroke_widths:
                            stroke_widths[width] = {"fillId": fill["id"], "path": p, "segment": s,
                                                    "nativeWidth": float(width), "gerberDiameterNm": obj["diameterNm"]}
                        counts["nativeStrokeSegments"] += 1
                    if sweep is None:
                        require(obj["shape"] == "round-line", "line-mode-mismatch")
                        counts["lines"] += 1
                    elif obj["shape"] == "round-line":
                        sagitta = math.dist(a, b) * math.tan(math.radians(abs(sweep)/4)) / 2
                        require(abs(sweep) < 180 and sagitta <= 3*grid, "arc-substituted-by-distant-chord")
                        converted.append({"fillId": fill["id"], "path": p, "segment": s, "nativeDegrees": sweep,
                                          "nativeSagittaNm": sagitta})
                    else:
                        physical, angle_error, center_error = compare_arc(a, b, sweep, obj, grid)
                        max_angle_error = max(max_angle_error, angle_error)
                        max_center_error = max(max_center_error, center_error)
                        mode = "G02" if obj["clockwise"] else "G03"
                        counts[mode] += 1
                        if 1 < abs(180 - abs(sweep)) < 179 and mode not in arc_examples:
                            arc_examples[mode] = {"fillId": fill["id"], "path": p, "segment": s, "nativeDegrees": sweep,
                                                  "gerberDirectedDegrees": physical, "centerNm": obj["centerNm"],
                                                  "startNm": obj["startNm"], "endNm": obj["endNm"]}
        require(index == len(outlines), "unmatched-gerber-outline-segments")
        require(len(anchors) == 3 and set(arc_examples) == {"G02", "G03"} and counts["nativeStrokeSegments"] > 0
                and len(solid_diameters) == 1, "insufficient-registration-anchors")
    except (IndexError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("malformed-registration-input") from exc
    return {
        "pathFrame": "pcb-y-up", "positiveSweep": "cartesian-ccw", "milPerPathUnit": 10, "milPerWidthUnit": 10,
        "solidBoundaryStrokeMil": solid_diameters.pop()/NM_PER_MIL, "gerberSha256": digest, "nativeSemanticSha256": native_sha,
        "evidence": {
            "anchors": anchors, "arcExamples": arc_examples, "strokeWidthExamples": list(stroke_widths.values()),
            "counts": dict(counts),
            "nativeArcExportedAsChord": converted, "maxEndpointAxisResidualNm": max_point_error,
            "maxCenterAxisResidualNm": max_center_error, "maxSweepResidualDegrees": max_angle_error,
            "regionFollowedBySolidOutlines": True,
        },
    }
