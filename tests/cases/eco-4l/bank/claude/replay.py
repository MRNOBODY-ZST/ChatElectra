"""Verify the archived two-direction Claude ECO and four native ground branches."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "evaluation"))
from check_bank_ground import review
from chatelectra import ensure, verify_bank_reports


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay():
    receipt = HERE / "run-receipt.json"
    ensure(digest(receipt) == "104fb6e7d576d0d1dd135cb8d8ee9eba50b04aafe58c4c0c1b3dda1e4d1d55bc",
           "full run receipt changed")
    manifest = HERE / "manifest.json"
    ensure(digest(manifest) == "601993af1915e44026365a7f2571c2a849f6c93071e7d7dc046c7b485e79c09b",
           "run manifest changed")
    public = "output/bank-report.json"
    ensure(digest(HERE / public) == "cf6811d8a52340b19b1a4f6b5ed212b8eeb61eeef021f5c122d9dc7072d7f843",
           "public host report changed")
    original = json.loads(receipt.read_bytes())["files"]
    for folder in ("output", "reopened"):
        for file in (HERE / folder).rglob("*"):
            name = file.relative_to(HERE).as_posix()
            if file.is_file() and name != public:
                ensure(original.get(name) == digest(file), "original evidence bytes differ: " + name)
    contract = HERE.parent / "contract.json"
    fingerprint = hashlib.sha256(contract.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    ensure(fingerprint == json.loads(manifest.read_bytes())["fixtureSha256"], "ECO contract changed")
    verify_bank_reports(HERE, json.loads(contract.read_bytes()), True, "claude")
    ground = json.loads(json.dumps(review(HERE)))
    ensure(ground == json.loads((HERE / "ground-paths.json").read_bytes()), "native ground paths changed")
    result = json.loads((HERE / public).read_bytes())
    return {"status": "passed", "sourceBoardId": result["sourceBoardId"],
            "decisions": [{"direction": v["alternate"]["name"], "model": v["modelDecision"]["reportedModel"],
                           "copyBoardId": v["replacement"]["copyId"]} for v in result["variants"]],
            "groundBranchesPerBoard": {k: len(v["pins"]) for k, v in ground["boards"].items()}}


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
