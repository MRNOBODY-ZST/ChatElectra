"""Check one public question batch against returned cards and the frozen answer key.

New Codex and Claude receipts record the citations in each delivered card.
Older receipts only expose hit IDs, so catalog reconstruction cannot establish delivery.
"""
import argparse
import json
import sys

from check_model import ask
from kb import DATA_DIR, materialize, read_catalog


def scope_evidence(calls, catalog, scope):
    """Collect links only from a matching successful result in this scope."""
    queried = False
    links = set()
    for call in calls:
        args, status = call.get("arguments", {}), call.get("status")
        ids = call.get("hitIds", [])
        if call["tool"] == "kb_search" and args.get("scope") == scope:
            if not isinstance(args.get("query"), str) or not args["query"].strip():
                continue
            if status == "no_evidence" and not ids:
                queried = True
                continue
            if status != "found":
                continue
        elif call["tool"] != "kb_show" or status != "ok" or ids != [args.get("id")]:
            continue
        for card_id in ids:
            card = catalog.get(card_id)
            if not card or card["scope"] != scope:
                continue
            if "hitScopes" in call and call["hitScopes"].get(card_id) != scope:
                continue
            queried = True
            urls = {c["url"] for c in card["citations"]}
            if "hitCitations" in call:
                urls.intersection_update(call["hitCitations"].get(card_id, []))
            links.update(urls)
    return queried, links


def audit(ask_model=ask):
    cases = json.loads((DATA_DIR / "audit-questions-v1.json").read_text(encoding="utf8"))
    cards, evidence, catalog_hash = read_catalog()
    catalog = {card["id"]: card for card in materialize(cards, evidence)}
    urls = {citation["id"]: citation["url"] for card in catalog.values() for citation in card["citations"]}
    public = [{k:case[k] for k in ("id","question","scope")} for case in cases]
    prompt = ("请用本次可用的 ChatElectra 知识 MCP 在指定范围检索以下问题。"
              "每题输出 id、status（known 或 unknown）、value（数值或 null）、unit（单位或 null）、"
              "sourceUrls（用到的全部必要文献段落的固定行号链接数组）。分清方法与实测结果。"
              "缺少原厂数值时填 unknown。仅返回 JSON 数组。\n"+json.dumps(public,ensure_ascii=False))
    run = ask_model(prompt, timeout=240)
    if (not isinstance(run.get("answer"), list)
            or not all(isinstance(item, dict) and isinstance(item.get("id"), str) for item in run["answer"])):
        raise ValueError("Expected an array of identified answers")
    result = {item["id"]:item for item in run["answer"]}
    if len(result)!=len(cases) or len(result)!=len(run["answer"]) or result.keys()!={case["id"] for case in cases}:
        raise ValueError("Unexpected answer identifiers")
    checked = []
    for case in cases:
        answer = result[case["id"]]
        queried, links = scope_evidence(run["completedTools"], catalog, case["scope"])
        known = case["status"]=="known"
        sources = answer.get("sourceUrls")
        valid_sources = isinstance(sources, list) and all(isinstance(s, str) and s in links for s in sources)
        correct = ({"value", "unit", "sourceUrls"} <= answer.keys() and answer.get("status") == case["status"]
                   and answer["value"] == case["value"] and answer["unit"] == case["unit"]
                   and (type(answer["value"]) in (int, float) if known else valid_sources))
        required = {urls[ref] for ref in case.get("citations", [])}
        scoped = queried and required <= links
        provenance = (valid_sources and required.issubset(sources)) if known else None
        checked.append({"id": case["id"], "lookedUpScope": scoped, "valueUnitStatusCorrect": correct,
                        "completeCitations": provenance})
    return {**run, "catalogHash": catalog_hash, "checked": checked, "graderVersion": 2,
            "citationBasis": "tool-and-catalog" if all("hitCitations" in c for c in run["completedTools"])
                             else "catalog-from-hit-ids"}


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
