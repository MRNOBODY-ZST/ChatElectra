"""Verify frozen source bytes and citation lines; optionally inspect checkout drift."""
import argparse
import hashlib
import json
import subprocess
import sys
from urllib.request import Request, urlopen

from kb import DATA_DIR, read_catalog, materialize


def normalized(data):
    return data.decode("utf-8").replace("\r\n", "\n")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify_pdf(data, source_id, source, passages):
    fingerprint = hashlib.sha256(data).hexdigest()
    if fingerprint != source["sha256"] or not data.startswith(b"%PDF-"):
        return {"status":"mismatch", "sha256":fingerprint}
    pages, mismatches = {}, []
    for key, passage in passages.items():
        if passage["source"] != source_id:
            continue
        number = str(passage["page"])
        if number not in pages:
            command = ["pdftotext","-layout","-enc","UTF-8","-f",number,"-l",number,"-","-"]
            result = subprocess.run(command,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
            pages[number] = " ".join(result.stdout.decode("utf8").split())
        if " ".join(passage["excerpt"].split()) not in pages[number]:
            mismatches.append(key)
    return {"sha256":fingerprint,"mismatchedPassages":mismatches,"status":"mismatch" if mismatches else "verified"}


def inspect(fetch=False, worktree=False):
    cards, evidence, _ = read_catalog()
    records = list(materialize(cards, evidence))
    results = []
    for key, source in evidence["sources"].items():
        uses = [c["id"] for c in records if any(p["source"] == key for p in c["citations"])]
        result = {"source": key, "affectedCards": uses}
        if "path" in source:
            result["target"] = "pinned-git-object"
            # A shallow checkout may not yet include the cited historical revision.
            proc = subprocess.run(["git", "show", source["revision"] + ":" + source["path"]],
                                  cwd=DATA_DIR.parent, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if proc.returncode:
                result["target"] = "checkout-file"
                data = (DATA_DIR.parent / source["path"]).read_bytes()
            else:
                data = proc.stdout
            if worktree:
                path = DATA_DIR.parent / source["path"]
                result["worktreeChanged"] = not path.exists() or digest(normalized(path.read_bytes())) != source["sha256"]
        elif fetch:
            result["target"] = "pinned-upstream"
            media_type = "application/pdf" if source.get("format")=="pdf" else "application/vnd.github.raw+json"
            request = Request(source["upstream"], headers={"Accept": media_type})
            with urlopen(request, timeout=30) as response:
                data = response.read()
        else:
            results.append({**result, "status": "remote_not_checked"})
            continue
        if source.get("format")=="pdf":
            results.append({**result,**verify_pdf(data,key,source,evidence["passages"])})
            continue
        text = normalized(data)
        mismatches = []
        lines = text.splitlines()
        for passage, p in evidence["passages"].items():
            if p["source"] == key:
                first, last = p["lines"]
                if "\n".join(lines[first - 1:last]) != p["excerpt"]:
                    mismatches.append(passage)
        result.update({"sha256": digest(text), "mismatchedPassages": mismatches,
                       "status": "verified" if digest(text) == source["sha256"] and not mismatches else "mismatch"})
        results.append(result)
    return results


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="同时下载清单中固定修订的厂商来源并核验")
    parser.add_argument("--worktree", action="store_true", help="另列当前工作树与冻结修订的差异及受影响卡片")
    args = parser.parse_args()
    results = inspect(args.fetch, args.worktree)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(r["status"] == "mismatch" for r in results)))
