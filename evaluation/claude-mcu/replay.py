"""Replay a public Claude MCU run, including its manufacturing files, without EDA."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from chatelectra import verify
from manufacturing import audit

FIRST = "20261211-81580d73"
QUALIFICATION = "540eb29-1e8057ab"


def replay(run=FIRST):
    work = HERE / run
    output = work / "output"
    expected = json.loads((work / "sha256.json").read_bytes())
    files = [work / name for name in ("manifest.json", "fixture.json", "report.json")]
    files.extend(output.iterdir())
    actual = {p.relative_to(work).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if actual != expected:
        different = sorted(key for key in (actual.keys() | expected.keys()) if actual.get(key) != expected.get(key))
        raise ValueError("Archived file digest differs: " + ", ".join(different))
    result = verify(work)
    host = json.loads((work / "report.json").read_bytes())
    manifest = json.loads((work / "manifest.json").read_bytes())
    release = json.loads((ROOT / "docs/evidence/qualification-v060.json").read_bytes())["release"]
    if (manifest["harness"] != "claude" or host["bridge"]["source"] != "packaged-entry"
            or host["bridge"]["version"] != release["version"] or host["bridge"]["packageSha256"] != release["eextSha256"]):
        raise ValueError("Another harness or package ran")
    if run == QUALIFICATION:
        journal = json.loads((work / "journal.json").read_bytes())
        if (manifest["gitCommit"] != "540eb29c5654f80f77a64b54da5fc5daf3456b29"
                or manifest["id"] != journal["id"] or manifest["started"] != journal["started"]
                or journal["status"] != "passed" or journal["report_hash"] != result["reportHash"]):
            raise ValueError("Controller revision or journal entry differs")
    progress = [json.loads(line) for line in (output / "progress.jsonl").read_bytes().splitlines()]
    if progress != host["timing"]["events"] or actual["report.json"] != actual["output/report.json"]:
        raise ValueError("Host report, progress events, or report duplicate differs")
    board = json.loads((output / "assembly-board.json").read_bytes())
    manufacture = audit(output, ROOT / "tests/cases/mcu-2l/bom.csv", board)
    if json.loads(json.dumps(manufacture)) != host["manufacturingReview"] or manufacture["boardId"] != host["routedBoardId"]:
        raise ValueError("Manufacturing review differs from the reopened routed board")
    return {**result, "archivedFiles": len(actual), "reportedModels": sorted({
                entry["decision"]["reportedModel"] for entry in host["modelDecisions"]}),
            "offsetsMil": [c["offsetMil"] for c in host["candidates"]], "manufacturing": manufacture}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", choices=(FIRST, QUALIFICATION), default=FIRST)
    print(json.dumps(replay(parser.parse_args().run), indent=2, ensure_ascii=False))
