"""Capture and measure a selected bottom-layer LINE and poured net on the active LCEDA PCB."""
import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile


PLOTS = {"bottom-full", "bottom-copperfilled"}
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_GBL = 8 * 1024 * 1024


def write_copper_capture(directory, capture, **metadata):
    """Write both original GBL byte streams and their manifest into an empty staging directory."""
    plots = capture["plots"]
    if len(plots) != 2 or {p["name"] for p in plots} != PLOTS:
        raise ValueError("expected two distinct bottom exports")
    gerber = {}
    for plot in plots:
        name = plot["name"]
        encoded = plot["archiveBase64"]
        if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_ARCHIVE+2)//3):
            raise ValueError("Gerber archive exceeds size budget")
        archive = base64.b64decode(encoded, validate=True)
        if len(archive) > MAX_ARCHIVE:
            raise ValueError("Gerber archive exceeds size budget")
        with ZipFile(BytesIO(archive)) as zipped:
            members = [i for i in zipped.infolist() if not i.is_dir() and i.filename.lower().endswith(".gbl")]
            if len(members) != 1 or not 0 < members[0].file_size <= MAX_GBL:
                raise ValueError("expected one bounded bottom copper Gerber")
            member = members[0]
            raw = zipped.read(member)
        filename = name + ".gbl"
        with (directory / filename).open("xb") as out:
            out.write(raw)
        gerber[filename] = {"options": plot["options"], "archiveMember": member.filename,
                            "archiveSha256": sha256(archive).hexdigest(), "bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    manifest = {k: v for k, v in capture.items() if k != "plots"}
    manifest.update(metadata, gerber=gerber)
    with (directory / "native.json").open("x", encoding="utf8", newline="\n") as out:
        json.dump(manifest, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        out.write("\n")


def read_active(request, script="capture-pour-clearance.mjs"):
    entry = Path(__file__).with_name(script)
    result = subprocess.run(["node", str(entry)], input=json.dumps(request), capture_output=True,
                            encoding="utf8", errors="strict", timeout=330)
    if result.returncode:
        raise ValueError(result.stderr.strip()[:2000] or "official MCP capture failed")
    return json.loads(result.stdout)


def capture_and_review(directory, *, session, board_id, trace_id, trace_net, pour_net, additional_pour_nets=()):
    from review_pour_distance import review_capture

    target = Path(directory).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"capture directory already exists: {target}")
    extra=list(additional_pour_nets)
    capture = read_active({"session": session, "boardId": board_id, "traceId": trace_id,
                           "traceNet": trace_net, "pourNet": pour_net, **({"additionalPourNets":extra} if extra else {})})
    start, end = capture["captureStart"], capture["captureEnd"]
    design, inventory = start["designSha256"], start["fillInventorySha256"]
    trace = capture["trace"]
    if (start != end or start["boardId"] != board_id or design != capture["normalizedRecordSha256"]
            or inventory != capture["observedFillInventorySha256"]
            or not all(re.fullmatch("[0-9a-f]{64}", digest) for digest in (design, inventory)) or capture["boardId"] != board_id
            or capture["sessionId"] != session or (trace["id"], trace["net"], trace["layer"]) != (trace_id, trace_net, 2)
            or capture["pourNet"] != pour_net or capture.get("additionalPourNets",[])!=extra):
        raise ValueError("capture identity changed before publication")
    publish_capture(target, capture)
    return {**review_capture(target, trace_id=trace_id, trace_net=trace_net, pour_net=pour_net,additional_pour_nets=extra),
            "captureDir": str(target)}


def publish_capture(target, capture):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ce-pour-", dir=target.parent) as work:
        stage = Path(work) / "evidence"
        stage.mkdir()
        write_copper_capture(stage, capture)
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"capture directory already exists: {target}")
        stage.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_dir", type=Path, help="New directory for native.json and both original bottom GBLs")
    parser.add_argument("--session", required=True)
    parser.add_argument("--board-id", required=True)
    parser.add_argument("--trace-id", required=True)
    parser.add_argument("--trace-net", required=True)
    parser.add_argument("--pour-net", required=True)
    parser.add_argument("--additional-pour-net", action="append",default=[],help="Measure against the union of this and the other explicitly named bottom pour nets")
    args = parser.parse_args()
    try:
        result = capture_and_review(args.capture_dir, session=args.session, board_id=args.board_id,
                                    trace_id=args.trace_id, trace_net=args.trace_net, pour_net=args.pour_net, additional_pour_nets=args.additional_pour_net)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, BadZipFile, subprocess.SubprocessError) as exc:
        result = {"status": "unknown", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return int(result["status"] != "bounded")


if __name__ == "__main__":
    raise SystemExit(main())
