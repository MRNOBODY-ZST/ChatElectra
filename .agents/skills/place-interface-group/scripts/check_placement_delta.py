"""Read-only LCEDA Pro 4.1 PCB canvas comparison. Units are mil and degrees.

The independent preview must come from the original session. This checks
canvas changes only. It cannot approve saving, routing, or manufacturing.
"""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

XY_TOL = 0.002
ANGLE_TOL = 0.001


class Mismatch(ValueError):
    """Only fixed messages are safe to print."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '{"status":"blocked","reason":"invalid arguments"}\n')


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def unique(items):
    obj = {}
    for key, value in items:
        require(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def ident(value):
    require(isinstance(value, str) and value.strip(), "missing identifier")
    return value


def number(value):
    require(type(value) in (float, int) and abs(value) <= 1e7 and math.isfinite(value),
            "unsupported coordinate or angle")
    return value


def canvas(text, board):
    """Accept one getDocumentSource() canvas, never a multi-document project."""
    result = {}
    head = None
    seen = set()
    canvases = 0
    for raw in text.splitlines():
        if not raw.strip():
            continue
        left, sep, right = raw.partition("||")
        require(sep, "bad record delimiter")
        h, payload = parse(left), parse(right.removesuffix("|"))
        require(isinstance(h, dict) and isinstance(payload, dict), "bad record shape")
        canonical(h)
        canonical(payload)
        require(type(h.get("ticket", 0)) is int, "invalid ticket")
        kind = ident(h.get("type"))
        if kind == "DOCHEAD":
            require(not result and head is None and payload.get("docType") == "PCB" and
                    payload.get("uuid") == board, "unexpected PCB header")
            head = canonical(({k: v for k, v in h.items() if k != "ticket"},
                              {k: v for k, v in payload.items() if k not in
                               ("uuid", "client", "updateTime", "version")}))
            continue
        identity = kind, ident(h.get("id"))
        require(identity not in seen, "duplicate record identity")
        seen.add(identity)
        if kind == "CANVAS":
            canvases += 1
            require(payload.get("unit") == "mil", "unsupported canvas unit")
        h.pop("ticket", None)
        key = canonical(h)
        require(key not in result, "duplicate record")
        result[key] = (h, payload)
    require(head is not None and canvases == 1 and result, "incomplete canvas")
    return result, head


def angle_matches(actual, wanted):
    return abs(math.remainder(number(actual) - number(wanted), 360)) <= ANGLE_TOL + 1e-9


def verify_pose(payload, pose):
    require(isinstance(pose, dict) and set(pose) == {"x", "y", "rotation"}, "bad preview pose")
    for key in ("x", "y"):
        require(abs(number(payload.get(key)) - number(pose[key])) <= XY_TOL + 1e-9, "component position")
    require(angle_matches(payload.get("angle"), pose["rotation"]), "component rotation")


def verify_attr(a, b, move, side):
    require(a.get("layerId") == side + 2 and a.get("mirror") is False and
            a.get("locked") is False, "unsupported attached label")
    origin, target = move["from"], move["to"]
    turn = target["rotation"] - origin["rotation"]
    # The anchor follows the board coordinate frame on both sides. The
    # bottom silkscreen glyph angle is expressed from the opposite face.
    change = turn if side == 1 else -turn
    require(angle_matches(b.get("angle"), number(a.get("angle")) + change), "label rotation")
    if "x" in a and "y" in a and a["x"] is None and a["y"] is None:
        require("x" in b and "y" in b and b["x"] is None and b["y"] is None and
                a.get("keyVisible") is False and a.get("valueVisible") is False,
                "hidden label anchor")
        return
    dx, dy = number(a.get("x")) - origin["x"], number(a.get("y")) - origin["y"]
    t = math.radians(turn)
    x = target["x"] + dx * math.cos(t) - dy * math.sin(t)
    y = target["y"] + dx * math.sin(t) + dy * math.cos(t)
    require(abs(number(b.get("x")) - x) <= XY_TOL + 1e-9 and
            abs(number(b.get("y")) - y) <= XY_TOL + 1e-9, "label anchor")


def protected(payload):
    return canonical({k: v for k, v in payload.items() if k not in ("x", "y", "angle")})


def compare(source, copy, preview, copy_id, source_sha256):
    require(hashlib.sha256(source).hexdigest() == source_sha256, "source digest mismatch")
    require(isinstance(preview, dict) and set(preview) == {"boardId", "previewId", "moves"},
            "original preview required")
    source_id = ident(preview.get("boardId"))
    require(source_id != ident(copy_id), "source equals copy")
    ident(preview.get("previewId"))
    changes = preview.get("moves")
    require(isinstance(changes, list) and 1 <= len(changes) <= 100, "bad move count")
    moves = {}
    for move in changes:
        require(isinstance(move, dict) and set(move) == {"id", "from", "to"}, "bad move")
        key = ident(move["id"])
        require(key not in moves, "duplicate move")
        moves[key] = move
    before, head = canvas(source.decode("utf-8-sig"), source_id)
    after, other = canvas(copy.decode("utf-8-sig"), copy_id)
    require(head == other, "unexpected header changes")
    require(before.keys() == after.keys(), "record identity set changed")
    sides = {}
    for h, p in before.values():
        if h["type"] != "COMPONENT":
            continue
        key = h["id"]
        require(key not in sides, "duplicate component")
        sides[key] = p.get("layerId")
        if key in moves:
            require(p.get("locked") is False and type(sides[key]) is int and
                    sides[key] in (1, 2), "locked or unsupported component")
            verify_pose(p, moves[key]["from"])
    require(moves.keys() <= sides.keys(), "unknown component")
    labels = Counter()
    changed = Counter()
    for k, (h, a) in before.items():
        b = after[k][1]
        kind = h["type"]
        if canonical(a) != canonical(b):
            changed[kind] += 1
        if kind == "COMPONENT" and h["id"] in moves:
            require(protected(a) == protected(b), "component properties")
            verify_pose(b, moves[h["id"]]["to"])
        elif kind == "ATTR" and a.get("parentId") in moves:
            key = a["parentId"]
            require(protected(a) == protected(b), "label properties")
            verify_attr(a, b, moves[key], sides[key])
            labels[sides[key]] += 1
        else:
            require(canonical(a) == canonical(b), "unplanned record change")
    require(changed["COMPONENT"] == len(moves), "no observable change for a requested move")
    return {"status": "pose_only", "records": len(before), "moves": len(moves),
            "changed_components": changed["COMPONENT"], "changed_labels": changed["ATTR"],
            "top_labels": labels[1], "bottom_labels": labels[2]}


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    for name in ("source", "copy", "preview"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--copy-id", required=True)
    parser.add_argument("--source-sha256", required=True, help="digest recorded at source capture")
    args = parser.parse_args()
    try:
        result = compare(args.source.read_bytes(), args.copy.read_bytes(),
                         parse(args.preview.read_text(encoding="utf-8-sig")), args.copy_id,
                         args.source_sha256)
    except Mismatch as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 1
    except (ValueError, TypeError, OSError, OverflowError, RecursionError, AttributeError):
        # Do not emit input records or private file names on invalid input.
        print(json.dumps({"status": "blocked", "reason": "invalid input or unexpected change"}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
