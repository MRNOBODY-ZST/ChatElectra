"""Decode actual offline review submissions against one organizer's codebook."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


DIMENSIONS = ("flow", "group", "marks")


def collect(key_path, answers):
    key = json.loads(key_path.read_bytes())
    sources = key["sourceSha256"]
    rated = {name for name in sources if name not in key.get("contextImages", [])}
    forms = key["forms"]
    for form in forms.values():
        content = (key_path.parent / form["file"]).read_bytes()
        if sha256(content).hexdigest() != form["sha256"]:
            raise ValueError(f"Review form digest mismatch: {form['file']}")
        codes = form["mapping"]
        if len(codes) != len(rated) or set(codes.values()) != rated:
            raise ValueError(f"Incomplete codebook: {form['file']}")

    reviewers = []
    seen_packets = set()
    seen_reviewers = set()
    images = {name: {dim: [] for dim in DIMENSIONS} for name in sources if name in rated}
    for path in answers:
        content = path.read_bytes()
        data = json.loads(content)
        packet = data["packet"]
        if packet not in forms or packet in seen_packets:
            raise ValueError(f"Unknown or repeated packet in {path.name}")
        reviewer = data["reviewer"].strip()
        if not reviewer or reviewer.casefold() in seen_reviewers:
            raise ValueError(f"Missing or repeated reviewer in {path.name}")
        if data["prior"] not in ("没有", "看过", "不确定"):
            raise ValueError(f"Missing prior-exposure declaration in {path.name}")
        seen_packets.add(packet)
        seen_reviewers.add(reviewer.casefold())
        reviewers.append({"reviewer": reviewer, "packet": packet, "prior": data["prior"],
                          "comments": data["comments"], "responseSha256": sha256(content).hexdigest()})
        codes = forms[packet]["mapping"]
        if set(data["scores"]) != set(codes):
            raise ValueError(f"Unexpected or missing sample in {path.name}")
        for code, name in codes.items():
            scores = data["scores"][code]
            if set(scores) != set(DIMENSIONS):
                raise ValueError(f"Unexpected or missing dimension for {code} in {path.name}")
            for dim in DIMENSIONS:
                item = scores[dim]
                value = item["score"]
                if value is not None and (type(value) is not int or not 1 <= value <= 5):
                    raise ValueError(f"Invalid score for {code}/{dim} in {path.name}")
                note = item["note"].strip()
                if value in (None, 1, 2) and not note:
                    raise ValueError(f"Missing observation for {code}/{dim} in {path.name}")
                images[name][dim].append({"reviewer": reviewer, "score": value, "note": note})
    return {"expected": len(forms), "received": len(reviewers),
            "pendingForms": [form["file"] for p, form in forms.items() if p not in seen_packets],
            "reviewers": reviewers, "sourceSha256": sources, "scoresByImage": images}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", type=Path)
    parser.add_argument("answers", type=Path, nargs="*")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf8")
    try:
        print(json.dumps(collect(args.key, args.answers), ensure_ascii=False, indent=2))
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
