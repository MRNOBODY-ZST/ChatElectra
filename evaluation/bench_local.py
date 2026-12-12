"""Run offline diagnostics and generate fresh review packets from archived boards."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "knowledge"))
from evaluate import evaluate
import ddr4_skew
from kb import DATA_DIR, search, show

# Each pair puts a plausible but differently scoped reference in front of a reviewer.
NEIGHBORS = {
    "esp32c3-layout": "esp32s3-layout",
    "am62x-ddr4": "am64x-am243x-ddr4",
    "realtek-ethernet-phy": "ti-ethernet-phy",
    "microchip-ksz-switch": "lan969x",
    "stm32f1-hardware": "stm32u5-hardware",
    "nordic-nrf52-rf": "cc13xx-cc26xx-rf",
    "intel-bga-breakout": "amd-bga-breakout",
    "ncp1342-flyback": "xdps2201e",
}


def skew_cases(db):
    sample = (DATA_DIR / "examples/ddr4-drs37.synthetic.json").read_bytes()
    card = show(db, "ti.ddr4-byte-skew")
    for name, expected in (("original", "outside_reported_limit"),
                           ("boundary", "within_reported_limit"),
                           ("missing", "unknown")):
        obs = json.loads(sample)
        rows = obs["timing"]["rows"]
        if name == "boundary":
            [bit] = [row for row in rows if row["net"] == "BYTE1_BIT5"]
            bit["skewPs"] = "-2.000"
        elif name == "missing":
            rows.pop()
        actual = ddr4_skew.evaluate(card, obs)
        passed = actual["status"] == expected
        if name == "original":
            passed &= actual.get("reportedPeak") == {"absoluteSkewPs": "2.001", "bits": [13]}
        if name == "missing":
            passed &= "reportedPeak" not in actual
        yield {"case": name, "expected": expected, "passed": passed, "result": actual}


def diagnostics(db):
    retrieval = evaluate(db)
    questions = (DATA_DIR / "queries.json").read_bytes()
    cases = json.loads(questions)
    cards = json.loads((DATA_DIR / "cards.json").read_bytes())
    scopes = {card["scope"] for card in cards}
    negatives = [q for q in cases if not q["expected"]]
    challenges = []
    for source, neighbor in NEIGHBORS.items():
        [case] = [q for q in negatives if q["scope"] == source]
        if neighbor not in scopes:
            raise ValueError(f"Missing comparison scope {neighbor}")
        hits = search(db, case["query"], neighbor)["hits"]
        challenges.append({"question": case["query"], "searchScope": neighbor,
                           "candidates": [h["id"] for h in hits]})
    return {
        "queriesSha256": sha256(questions).hexdigest(),
        "retrieval": retrieval,
        "syntheticDDR4": list(skew_cases(db)),
        "negativesWithoutCards": sum(q["scope"] not in scopes for q in negatives),
        "positiveByScope": Counter(q["scope"] for q in cases if q["expected"]),
        "uncoveredCards": sorted({c["id"] for c in cards} - {q["expected"] for q in cases}),
        "reviewPrompts": challenges,
    }


def main(output):
    output.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(":memory:")) as db:
        report = diagnostics(db)
    run = subprocess.run(["node", HERE / "microtasks.mjs"], cwd=ROOT,
                         stdout=subprocess.PIPE, encoding="utf8")
    if not run.stdout:
        run.check_returncode()
    report["geometry"] = json.loads(run.stdout)
    report["boards"] = "Archived screenshots only. No new EDA or model execution."
    for board in ("mcu-2l", "eco-4l"):
        subprocess.run([sys.executable, HERE / "blind-review/make_kit.py",
                        "--case", board, output / board], check=True)
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(output / "report.json")
    run.check_returncode()
    if not all(case["passed"] for case in report["syntheticDDR4"]):
        raise SystemExit("DDR4 regression failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for one run")
    main(parser.parse_args().output.resolve())
