"""Cross-check the A2 C2 branch against its eight frozen top Gerber strokes and drill files."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "companion"), str(ROOT / "evaluation")]
from decoupling import review
from manufacturing import drill_holes, require
from pour_contours import point_distance2

RUN = ROOT / "evaluation/claude-mcu/540eb29-1e8057ab"
TOP_SHA = "4de9bc21ff29c3b21ba34d22bca71651b5f49ee19946e6460394dac82c247e0c"
# One-based D01 records in the original artwork, ordered from U1.6 toward C2.2.
RECORDS = (270, 268, 266, 264, 262, 256, 258, 282)


def read_json(path):
    return json.loads(path.read_bytes())


def plotted_stroke(lines, record, native):
    # All eight reviewed strokes use explicit D02 immediately before the D01.
    # The digest pins the artwork's metric 4.5 absolute frame and additive polarity.
    begin, end = lines[record-2:record]
    def position(line, operation):
        m = re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D" + operation + r"\*", line)
        require(m, "Unexpected Gerber operation at record " + str(record))
        return [int(m[1])*10, int(m[2])*10]
    a, b = position(begin, "02"), position(end, "01")
    selection = next(line for line in reversed(lines[:record-2]) if line.startswith("G54D"))
    aperture = re.fullmatch(r"G54D(\d+)\*", selection)[1]
    declaration = next(line for line in lines if line.startswith("%ADD" + aperture + "C,"))
    width = round(float(re.fullmatch(r"%ADD\d+C,([\d.]+)\*%", declaration)[1])*1e6)
    def matches(p, q):
        return max(abs(x - y) for x, y in zip(p, q)) <= 5
    if not matches(a, native["fromNm"]):
        a, b = b, a
    require(matches(a, native["fromNm"]) and matches(b, native["toNm"]) and abs(native["widthNm"]-width) <= 5,
            "Gerber endpoints or diameter differ from the native line")
    return {"record": record, "lineId": native["id"], "fromNm": a, "toNm": b, "diameterNm": width}


def audit():
    digests = read_json(RUN / "sha256.json")
    for name in ("output/source-snapshot.json", "output/gerber.zip", "report.json"):
        require(sha256((RUN / name).read_bytes()).hexdigest() == digests[name], "Changed A2 input: " + name)
    snapshot, host = read_json(RUN / "output/source-snapshot.json"), read_json(RUN / "report.json")
    require(host["sourceUnchanged"] and snapshot["boardId"] == host["sourceBoardId"]
            and host["exports"]["gerber.zip"]["sha256"] == digests["output/gerber.zip"], "Board or Gerber binding differs")
    reviewed = review(snapshot, read_json(HERE.parent / "decoupling-pins.json"),
                      snapshot["boardId"], snapshot["revision"], endpoint_copper=True)
    c2 = next(cap for cap in reviewed["capacitors"] if cap["ref"] == "C2")
    lines = [step for step in c2["branches"]["supply"]["steps"] if step["kind"] == "line"]
    with ZipFile(RUN / "output/gerber.zip") as package:
        raw = package.read("Gerber_TopLayer.GTL")
        require(sha256(raw).hexdigest() == TOP_SHA, "Unreviewed top artwork")
        plot = raw.decode("ascii").splitlines()
        strokes = [plotted_stroke(plot, n, line) for n, line in zip(RECORDS, lines, strict=True)]
        require(all(a["toNm"] == b["fromNm"] for a, b in zip(strokes, strokes[1:])), "Open Gerber centreline")
        counts = Counter()
        minimum = math.inf
        for file in (name for name in package.namelist() if name.upper().endswith(".DRL")):
            kind, holes = drill_holes(package.read(file).decode("ascii"))
            counts[kind] += len(holes)
            for x, y, diameter in holes:
                center = [round(x*1e6), round(y*1e6)]
                for stroke in strokes:
                    n, d = point_distance2(center, stroke["fromNm"], stroke["toNm"])
                    radii = (round(diameter*1e6) + stroke["diameterNm"]) / 2
                    minimum = min(minimum, math.sqrt(n/d) - radii)
        require(counts == {"PTH": 32, "NPTH": 4} and minimum > 0, "Drill inventory or trace clearance differs")
    return {"sourceBoardId": snapshot["boardId"], "revision": snapshot["revision"], "routedBoardId": host["routedBoardId"],
            "sourceSnapshotSha256": digests["output/source-snapshot.json"], "objectCount": len(snapshot["objects"]),
            "vias": [{"id": o["id"], "net": o["net"], "layer": o["layer"], **o["detail"]}
                     for o in snapshot["objects"] if o["type"] == "Via"],
            "c2": c2, "gerber": {"topSha256": TOP_SHA, "strokes": strokes, "drills": dict(counts),
                                 "minDrillToStrokeGapMm": round(minimum / 1e6, 6)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare with the published numeric result")
    args = parser.parse_args()
    result = audit()
    if args.verify:
        require(read_json(HERE / "a2-review.json") == result, "A2 branch replay differs from published result")
        print("Verified C2 supply and return, eight top Gerber strokes, and 36 drill hits.")
    else:
        print(json.dumps(result, indent=2))
