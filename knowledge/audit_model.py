"""Check one real Harness answer batch against questions frozen before the run."""
import argparse
import json
import sys

from check_model import ask
from kb import DATA_DIR, materialize, read_catalog


def audit(ask_model=ask):
    cases = json.loads((DATA_DIR / "audit-questions-v1.json").read_text(encoding="utf8"))
    cards, evidence, catalog_hash = read_catalog()
    urls = {citation["id"]:citation["url"] for card in materialize(cards,evidence) for citation in card["citations"]}
    public = [{k:case[k] for k in ("id","question","scope")} for case in cases]
    prompt = ("请用本次可用的 ChatElectra 知识 MCP 在指定范围检索以下问题。"
              "每题输出 id、status（known 或 unknown）、value（数值或 null）、unit（单位或 null）、"
              "sourceUrls（用到的全部必要文献段落的固定行号链接数组）。分清方法与实测结果。"
              "缺少原厂数值时填 unknown。仅返回 JSON 数组。\n"+json.dumps(public,ensure_ascii=False))
    run = ask_model(prompt, timeout=240)
    result = {item["id"]:item for item in run["answer"]}
    if len(result)!=len(cases) or len(result)!=len(run["answer"]) or result.keys()!={case["id"] for case in cases}:
        raise ValueError("Unexpected answer identifiers")
    checked = []
    for case in cases:
        answer = result[case["id"]]
        scoped = any(call["tool"]=="kb_search" and call["arguments"].get("scope")==case["scope"]
                     for call in run["completedTools"])
        known = case["status"]=="known"
        correct = answer.get("status")==case["status"] and answer.get("value")==case["value"] and answer.get("unit")==case["unit"]
        if known:
            correct = correct and type(answer.get("value")) in (int,float)
        provenance = all(urls[ref] in answer["sourceUrls"] for ref in case.get("citations",[])) if known else None
        checked.append({"id":case["id"],"lookedUpScope":scoped,"valueUnitStatusCorrect":correct,"completeCitations":provenance})
    return {"catalogHash":catalog_hash,"checked":checked,**run}


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", choices=("codex", "claude"), default="codex")
    args = parser.parse_args()
    if args.harness == "claude":
        from check_claude import ask as run_model
    else:
        run_model = ask
    print(json.dumps(audit(run_model),indent=2,ensure_ascii=False))
