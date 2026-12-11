"""Replay the independent Claude MCU run from its public files, without EDA."""
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from chatelectra import verify
from manufacturing import audit


def replay():
    work = HERE / "20261211-81580d73"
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
    print(json.dumps(replay(), indent=2, ensure_ascii=False))
