"""Replay the frozen Claude verified-enclosure decision using the normal case verifier."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "companion"))
from chatelectra import verify


if __name__ == "__main__":
    expected = {
        "fixture.json": "db861e7f7f21c192b8a8215095dce7161f6c6d6bd676c03fca011cda9df3d90e",
        "manifest.json": "c24e18f215f79e4563c3031dd8f85848b5e47ac4db8650dcebcb43e7f2968661",
        "report.json": "e475776a7f6e26953b204fd82843b136817a1d5b3df6e0afc13bab8da5d70460",
    }
    for name, digest in expected.items():
        if sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Archived input differs: " + name)
    print(json.dumps(verify(HERE), indent=2))
