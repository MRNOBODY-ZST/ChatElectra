"""Extract G5 timings from the published 0.6.0 evidence ZIP. Writes JSON to stdout."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile


EVIDENCE = Path(__file__).resolve().parents[1] / "docs/evidence"
ZIP_SHA256 = "97f02c3d48ec09ca3c2261a0ae0bc01502cf40de93ce2cb0075b8c8acbba5bd7"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def extract(archive):
    # The published asset digest binds all members, including progress.jsonl.
    with archive.open("rb") as file:
        check(sha256(file.read()).hexdigest() == ZIP_SHA256, "0.6.0 release ZIP SHA-256 mismatch")
        file.seek(0)
        with ZipFile(file) as z:
            qualification = json.loads(z.read("qualification.json"))
            check(qualification == json.loads((EVIDENCE/"qualification-v060.json").read_bytes()),
                  "release and checkout qualification receipts differ")
            runs = qualification["attempts"]
            check(len(runs) == len({r["runId"] for r in runs}) == 3 and qualification["journalCounts"] == {"passed": 3},
                  "unexpected release run inventory")
            a, = [r for r in runs if r["fixture"] == "mcu-2l"]
            prefix = "runs/" + a["runId"] + "/"
            raw = z.read(prefix + "report.json")
            check(sha256(raw).hexdigest() == a["reportSha256"], "A report SHA-256 mismatch")
            report = json.loads(raw)
            events = [json.loads(line) for line in z.read(prefix + "output/progress.jsonl").splitlines()]
    timing = report["timing"]
    check(events == timing["events"] and [e["atMs"] for e in events] == sorted(e["atMs"] for e in events),
          "A event streams disagree")
    def at(stage):
        event, = [e for e in events if e["stage"] == stage]
        return event["atMs"]
    durations = {
        "coldSessionStartupMs": at("session-ready") - at("start"),
        "readyToFirstBoardSummaryMs": at("board-confirmed") - at("session-ready"),
        "readyToReopenAndDrcMs": at("routed-board-checked") - at("session-ready"),
        "totalIncludingStartupAndExportsMs": at("exports-and-source-checked") - at("start"),
    }
    check(all(timing[k] == v for k, v in durations.items()), "A phase durations disagree with event boundaries")
    finished, = [e for e in events if e["stage"] == "route-finished"]
    durations.update(coldStartToFirstBoardSummaryMs=at("board-confirmed") - at("start"),
                     routeCallToTerminalMs=finished["elapsedMs"], userWaitMs=timing["userWaitMs"])
    # The earlier profiler saved summary statistics only. These are warm local
    # SQLite queries on one snapshot, distinct from the three release runs.
    profile = json.loads((EVIDENCE/"mcu-index-latency.json").read_bytes())
    return {
        "release": qualification["release"]["version"], "revision": qualification["release"]["revision"],
        "releaseZipSha256": ZIP_SHA256,
        "wallSecondsIncludingInput": [{"fixture": r["fixture"], "runId": r["runId"], "independentRuns": 1,
                                       "seconds": r["elapsedSecondsIncludingInput"]} for r in runs],
        "mcuPhases": {"runId": a["runId"], "reportSha256": a["reportSha256"], "independentRuns": 1, **durations},
        "earlierWarmQueryProfile": {
            "source": "docs/evidence/mcu-index-latency.json", "pcbRevision": profile["pcbRevision"],
            "boardCount": 1, "timedBatches": 1, "observedObjects": profile["observedObjects"], "seed": profile["seed"],
            "uniqueSelectedIds": profile["uniqueSelectedIds"], "storage": profile["storage"],
            "p50Method": "sample median", "p95Method": "nearest rank (114th of 120 ordered timings)",
            "identity": profile["identity"], "bbox": profile["bbox"],
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_zip", type=Path, help="ChatElectra-0.6.0-native-evidence.zip")
    try:
        print(json.dumps(extract(parser.parse_args().release_zip), indent=2))
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(str(error))
