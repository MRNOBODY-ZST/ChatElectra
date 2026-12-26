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
sys.path.insert(0, str(ROOT / "knowledge"))
import kb
import local_library


def check(key, *, sync=False):
    if not re.fullmatch(r"[0-9]{8}t[0-9]{6}z-[a-z0-9][a-z0-9-]*", key) or len(key) > 64:
        raise ValueError(f"无效的复盘文档 ID {key!r}")
    path = LESSONS / f"{key}.md"
    if path.resolve().parent != LESSONS.resolve() or path.is_symlink():
        raise ValueError("只处理案例目录内的普通 Markdown 文件")
    document = local_library.read_document(path)
    result = {"scope": SCOPE, "document": key, "sha256": document.digest}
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
        if sync else f"核对文件后用 --sync {key} 同步"
    )
    raise ValueError(f"{key} 未在 {SCOPE} 命中当前文件版本，{action}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="只导入指定的脱敏案例，然后回查")
    parser.add_argument("ids", nargs="*", help="小写时间戳和批次短码，不带扩展名")
    args = parser.parse_args()
    if args.sync and not args.ids:
        parser.error("--sync 需明确列出要入库的文档 ID")
    keys = args.ids or sorted(p.stem for p in LESSONS.glob("*.md"))
    if not keys:
        parser.error("尚无可验证的复盘案例")
    for key in keys:
        try:
            print(json.dumps(check(key, sync=args.sync), ensure_ascii=False))
        except (OSError, ValueError, sqlite3.Error) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
