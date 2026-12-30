"""Check OSHWHub case notes against the local project index. Only --sync writes."""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LESSONS = ROOT / "training" / "oshwhub-study" / "lessons"
SCOPE = "project:oshwhub-routing"
LEGACY = "fdc2d073ef4822b3d357f98c6c40e39ce5f42229"
sys.path.insert(0, str(ROOT / "knowledge"))
sys.path.insert(0, str(ROOT / "training"))
import kb
import local_library
from skill_transfer import PRIVATE, blob, check_transfer, git, normalize, prose, require, worktree
del sys.path[:2]


def case_document(key):
    if not re.fullmatch(r"[0-9]{8}t[0-9]{6}z-[a-z0-9][a-z0-9-]*", key) or len(key) > 64:
        raise ValueError(f"无效的复盘文档 ID {key!r}")
    path = LESSONS / f"{key}.md"
    if path.resolve().parent != LESSONS.resolve() or path.is_symlink():
        raise ValueError("只处理案例目录内的普通 Markdown 文件")
    source = path.relative_to(ROOT).as_posix()
    text = worktree(ROOT, source)
    document = local_library.read_document(path)
    require(text == document.text, "案例内容发生变化或编码不一致")
    return source, document


def draft(key, base):
    source, document = case_document(key)
    require(re.fullmatch("[a-f0-9]{40}", base), "开题时的完整提交号")
    git(ROOT, "merge-base", "--is-ancestor", base, "HEAD")
    require(blob(ROOT, base, source, optional=True) != document.text, "基线必须早于本次案例修订")
    return {"repo_commit": base, "source_sha256": document.digest,
            "transfer": [{"path": "", "mode": "", "quote": "", "reason": ""}]}


def review(key, *, current=False):
    source, document = case_document(key)
    text = document.text
    proof = f"training/oshwhub-study/transfers/{key}.json"
    head = git(ROOT, "rev-parse", "HEAD").strip()
    # Only byte-equivalent pre-gate notes may be restored without a receipt.
    if not (ROOT / proof).exists():
        require(not current, "当前结项缺少同名凭据，历史案例只能用于恢复")
        # A range alone can include an earlier import on a parallel main.
        # Check only descendants of the frozen snapshot, including reverted edits.
        git(ROOT, "merge-base", "--is-ancestor", LEGACY, head)
        require(blob(ROOT, LEGACY, source, optional=True) == text
                and blob(ROOT, head, source, optional=True) == text
                and not git(ROOT, "log", "-1", "--ancestry-path", "--full-history",
                            "--format=%H", f"{LEGACY}..{head}", "--", source, proof),
                "新增或修订案例缺少 " + proof)
        return document, {"legacy": LEGACY}
    require(normalize(prose(text)) and not PRIVATE.search(text), "案例正文或敏感字段")
    raw = worktree(ROOT, proof)
    receipt = json.loads(raw)
    require(isinstance(receipt, dict) and receipt.keys() == {"repo_commit", "source_sha256", "transfer"}
            and receipt["source_sha256"] == document.digest, "主 Skill 凭据字段或案例摘要")
    issued = git(ROOT, "log", "-1", "--format=%H", head, "--", proof).strip()
    require(issued and blob(ROOT, issued, proof) == raw and blob(ROOT, issued, source) == text
            and blob(ROOT, head, source) == text, "案例与主 Skill 凭据应先一起提交")
    # Re-indexing old cases must still work after a method is narrowed or retired.
    base = receipt["repo_commit"]
    check_transfer(ROOT, base, receipt["transfer"], revision=issued, current=(issued == head))
    require(blob(ROOT, base, source, optional=True) != text, "基线必须早于本次案例修订")
    if any(row["mode"] in {"change", "remove"} for row in receipt["transfer"]):
        prior = git(ROOT, "log", "-1", "--format=%H", issued + "^", "--",
                    "training/oshwhub-study/transfers").strip()
        if prior:
            git(ROOT, "merge-base", "--is-ancestor", prior, base)
    result = {"verified_commit": issued, "methods": len(receipt["transfer"])}
    if current:
        if issued != head:
            check_transfer(ROOT, base, receipt["transfer"], revision=head)
        require(git(ROOT, "rev-parse", "HEAD").strip() == head, "复核中 HEAD 已变化，重新核验")
        result["current_commit"] = head
    return document, result


def check(key, *, sync=False, transfer_only=False, current=False):
    document, transfer = review(key, current=current)
    path = LESSONS / f"{key}.md"
    result = {"scope": SCOPE, "document": key, "sha256": document.digest}
    result.update(transfer)
    if transfer_only:
        return result
    if sync:
        title = next((s[2:].strip() for s in document.text.splitlines() if s.startswith("# ")), key)
        receipt = local_library.import_file(path, SCOPE, key, title)
        result["changed"] = receipt["changed"]

    # Project search opens the current local library itself. Don't build the vendor index.
    for hit in kb.search(None, key, SCOPE, limit=20)["hits"]:
        citation = hit["citations"][0]
        if citation["source"] != key or citation["sha256"] != document.digest:
            continue
        card = kb.show(None, hit["id"])
        if card.get("scope") == SCOPE and card["citations"][0] == citation:
            return {**result, "card": hit["id"], "locator": citation["locator"]}
    action = (
        "同步后仍未命中，请核对工作树、CHATELECTRA_KB_LIBRARY 和索引"
        if sync else f"核对文件后用 --sync {'--current ' if current else ''}{key} 同步"
    )
    raise ValueError(f"{key} 未在 {SCOPE} 命中当前文件版本，{action}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--sync", action="store_true", help="核准主 Skill 后导入指定的脱敏案例并回查")
    action.add_argument("--verify-transfer", action="store_true", help="只查生产方法与案例凭据，不读写知识库")
    action.add_argument("--draft-transfer", metavar="BASE", help="用开题 Git SHA 和本轮案例摘要输出凭据模板")
    parser.add_argument("--current", action="store_true",
                        help="本轮结项必用。另核当前 HEAD 及工作树，拒绝无凭据的历史案例")
    parser.add_argument("ids", nargs="*", help="小写时间戳和批次短码，不带扩展名")
    args = parser.parse_args()
    if args.current and (len(args.ids) != 1 or args.draft_transfer is not None):
        parser.error("--current 仅核一份已提交的结项案例")
    if args.sync and not args.ids:
        parser.error("--sync 需明确列出要入库的文档 ID")
    if args.draft_transfer is not None and len(args.ids) != 1:
        parser.error("--draft-transfer 需明确列出单份案例 ID")
    keys = args.ids or sorted(p.stem for p in LESSONS.glob("*.md"))
    if not keys:
        parser.error("尚无可验证的复盘案例")
    for key in keys:
        try:
            if args.draft_transfer is not None:
                print(json.dumps(draft(key, args.draft_transfer), indent=2))
            else:
                result = check(key, sync=args.sync, transfer_only=args.verify_transfer, current=args.current)
                print(json.dumps(result, ensure_ascii=False))
        except (OSError, ValueError, sqlite3.Error) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
