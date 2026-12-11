"""Read model-reported token counters from a qualified Codex A/B/C evidence ZIP."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile


FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
          "output_tokens", "reasoning_output_tokens")


def checked_json(archive, name, expected):
    data = archive.read(name)
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {name}")
    return json.loads(data)


def decisions(archive, prefix, fixture, report):
    if fixture == "mcu-2l":
        return [entry["decision"] for entry in report["modelDecisions"]]
    if fixture == "blocked-channel":
        return [report["model"]]
    if fixture == "eco-4l-bank":
        name = "output/bank-report.json"
        bank = checked_json(archive, prefix + name, report["files"][name])
        return [entry["modelDecision"] for entry in bank["variants"]]
    raise ValueError(f"Unsupported case: {fixture}")


def extract(path, qualification):
    reference = json.loads(qualification.read_bytes())
    rows = []
    with ZipFile(path) as archive:
        if (reference.get("status") != "passed" or json.loads(archive.read("qualification.json")) != reference
                or len(archive.namelist()) != len(set(archive.namelist()))):
            raise ValueError("Expected uniquely named members and the published qualification receipt")
        for attempt in reference["attempts"]:
            run = attempt["runId"]
            row = {"fixture": attempt["fixture"], "runId": run, "journalStatus": attempt["journalStatus"]}
            rows.append(row)
            if attempt.get("verification") != "passed":
                row.update(coverage="unmeasured-attempt")
                continue
            prefix = f"runs/{run}/"
            report = checked_json(archive, prefix + "report.json", attempt["reportSha256"])
            items = decisions(archive, prefix, attempt["fixture"], report)
            row["decisions"] = []
            for item in items:
                counts = item.get("usage") or {}
                counters = {field: counts.get(field) for field in FIELDS}
                if any(v is not None and (type(v) is not int or v < 0) for v in counters.values()):
                    raise ValueError(f"Invalid token counter in {run}")
                row["decisions"].append({"configuredModel": item.get("configuredModel"), "usage": counters,
                                         "precedingRejections": len(item.get("rejected", []))})
            row["coverage"] = ("recorded-decisions" if items and all(not d["precedingRejections"]
                               and all(v is not None for v in d["usage"].values()) for d in row["decisions"])
                               else "partial")
            row["reportedTotals"] = {}
            for field in FIELDS:
                values = [d["usage"][field] for d in row["decisions"]]
                row["reportedTotals"][field] = sum(values) if values and None not in values else None
    return {"release": reference["release"], "runs": rows, "billingAmount": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_zip", type=Path)
    parser.add_argument("qualification", type=Path, help="Corresponding qualification JSON from docs/evidence")
    args = parser.parse_args()
    print(json.dumps(extract(args.evidence_zip, args.qualification), indent=2))
