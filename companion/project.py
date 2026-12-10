"""Attach ChatElectra to a trusted PCB project with native, project-scoped Harness settings."""
import argparse
from contextlib import closing, contextmanager, suppress
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
STATE = ".chatelectra-harness.json"
CODEX = ".codex/config.toml"
CLAUDE = ".mcp.json"
SERVICES = {"lceda", "chatelectra_knowledge", "chatelectra_workbench"}
START = "# >>> ChatElectra project MCP"
END = "# <<< ChatElectra project MCP"
SKILL_FILE = re.compile(r"\.(?:agents|claude)/skills/[a-z0-9][a-z0-9-]*/SKILL\.md")
OWNED_DIR = re.compile(r"\.(?:codex|(?:agents|claude)(?:/skills(?:/[a-z0-9][a-z0-9-]*)?)?)")
BOM = b"\xef\xbb\xbf"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def server_config(lceda):
    cli = shutil.which(lceda)
    if not cli:
        raise ValueError(f"找不到 LCEDA CLI {lceda}，可用 --lceda 指定已安装的可执行文件")
    return {
        "lceda": {"command": str(Path(cli).resolve()), "args": ["--mcp", "stdio"]},
        "chatelectra_knowledge": {"command": sys.executable, "args": [str(ROOT / "knowledge/mcp_server.py")]},
        "chatelectra_workbench": {"command": sys.executable, "args": [str(ROOT / "companion/workbench_mcp.py")],
                                 "env": {"CHATELECTRA_LCEDA_CLI": str(Path(cli).resolve())}},
    }


def skills(cli):
    result = {}
    for source in sorted((ROOT / ".agents/skills").glob("*/SKILL.md")):
        front, separator, _ = source.read_text(encoding="utf8").partition("\n---\n")
        if not separator or f"\nname: {source.parent.name}\n" not in front + "\n":
            raise ValueError(f"Skill frontmatter 与目录不符 {source}")
        wrapper = (
            f"{front}\n---\n\n"
            f"从以下绝对路径读取此 Skill 的完整步骤：\n\n    {source}\n\n"
            f"ChatElectra 安装根目录为：\n\n    {ROOT}\n\n"
            "在当前 PCB 工程工作。正文中的 extension/、companion/、knowledge/、tests/、docs/、"
            ".agents/ 等仓库资源解析到上述安装根目录，正文的相对 Markdown 链接解析到原文所在目录。"
            "执行脚本时使用其绝对路径，保留当前工程作为工作目录；将用户提供的工程输入与输出解析到当前工程。"
            "若案例命令确需切换安装根，先将工程文件和输出参数转成绝对路径。"
            f"从 shell 直接运行板操作时，将 CHATELECTRA_LCEDA_CLI 环境变量设为以下路径：\n\n    {cli}\n"
        ).encode("utf8")
        for base in (".agents", ".claude"):
            key = f"{base}/skills/{source.parent.name}/SKILL.md"
            if not SKILL_FILE.fullmatch(key):
                raise ValueError(f"Skill 目录名无效 {source}")
            result[key] = wrapper
    if not result:
        raise ValueError("ChatElectra checkout 缺少 Skills")
    return result


# Keep the exact bytes of unrelated JSON members, including whitespace and ordering.
def object_members(text, start):
    decode = json.JSONDecoder().raw_decode
    skip = re.compile(r"[ \n\t\r]*").match
    member_start = start + 1
    position = skip(text, member_start).end()
    members = {}
    while text[position] != "}":
        name, key_end = decode(text, position)
        value_start = skip(text, skip(text, key_end).end() + 1).end()
        _, value_end = decode(text, value_start)
        next_token = skip(text, value_end).end()
        if name in members:
            raise ValueError(f"重复的 JSON 成员 {name}")
        members[name] = (member_start, value_start, value_end, next_token if text[next_token] == "," else value_end)
        if text[next_token] == "}":
            return members, value_end
        member_start = next_token + 1
        position = skip(text, member_start).end()
    return members, member_start


def edit_members(text, start, additions=None, remove=()):
    members, tail = object_members(text, start)
    pieces = ["\n  " + json.dumps(k) + ": " + json.dumps(v, ensure_ascii=False) for k, v in (additions or {}).items()]
    pieces.extend(text[begin:end] for key, (begin, _, _, end) in members.items() if key not in remove)
    return text[:start + 1] + ",".join(pieces) + text[tail:]


def check_entries(existing, expected, label):
    if not isinstance(existing, dict):
        raise ValueError(f"{label} 的 MCP 服务表不是对象")
    for name, value in expected.items():
        if existing.get(name) != value:
            raise ValueError(f"{label} 中受管理的服务 {name} 已被修改；请核对后重试")


def plan_settings(kind, data, previous, services):
    original = (data or b"").decode("utf-8-sig")
    stripped = original
    if data is None:
        previous = {}
    old = previous.get("entries", {})
    if not isinstance(old, dict) or old.keys() - SERVICES:
        raise ValueError("接入记录中的服务名称无效")
    created = previous.get("fileCreated", data is None)
    if kind == CODEX:
        existing = tomllib.loads(original).get("mcp_servers", {})
        check_entries(existing, old, kind)
        if old:
            block = previous["block"]
            pattern = r"\r?\n".join(re.escape(line) for line in block.split("\n"))
            matches = list(re.finditer(pattern, original))
            if (not block.lstrip("\r\n").startswith(START + "\n") or not block.endswith(END + "\n")
                    or len(matches) != 1 or tomllib.loads(block) != {"mcp_servers": old}):
                raise ValueError(f"{kind} 中受管理的配置块有变化；请核对后重试")
            match = matches[0]
            left, right = original[:match.start()], original[match.end():]
            boundary = "\r\n" if match[0].startswith("\r\n") else "\n"
            separator = boundary if left and right and not left.endswith("\n") and not right.startswith(("\r", "\n")) else ""
            stripped = left + separator + right
        existing = tomllib.loads(stripped).get("mcp_servers", {})
        desired = dict(services)
        for name, timeout in (("lceda", 120), ("chatelectra_workbench", 250)):
            if name in desired:
                desired[name] = {**desired[name], "tool_timeout_sec": timeout}
    else:
        if data is not None and not original.strip():
            raise ValueError(f"{kind} 需要合法的 JSON 对象")
        text = original or "{}"
        tree = json.loads(text)
        if not isinstance(tree, dict):
            raise ValueError(f"{kind} 需要 JSON 对象")
        root = len(text) - len(text.lstrip())
        top, _ = object_members(text, root)
        group_created = previous.get("groupCreated", "mcpServers" not in tree)
        existing = tree.get("mcpServers", {})
        check_entries(existing, old, kind)
        if old:
            text = edit_members(text, top["mcpServers"][1], remove=old)
            if group_created and not json.loads(text)["mcpServers"]:
                text = edit_members(text, root, remove={"mcpServers"})
        stripped = text
        existing = json.loads(text).get("mcpServers", {})
        desired = {name: {"type": "stdio", **item} for name, item in services.items()}

    for name in desired.keys() & existing.keys():
        # An equivalent user-owned entry stays user-owned throughout removal and upgrades.
        if desired[name] != existing[name]:
            raise ValueError(f"{kind} 已配置同名服务 {name}；请核对该工程配置")
    owned = {k: v for k, v in desired.items() if k not in existing}
    meta = {"fileCreated": created, "entries": owned}
    if kind == CODEX and owned:
        lines = [START]
        for name, entry in owned.items():
            lines.append(f"[mcp_servers.{name}]")
            for k, v in entry.items():
                if k == "env":
                    lines.extend(f"env.{env_key} = {json.dumps(env_val, ensure_ascii=False)}"
                                 for env_key, env_val in v.items())
                else:
                    lines.append(f"{k} = {json.dumps(v, ensure_ascii=False)}")
        block = ("\n" if stripped else "") + "\n".join([*lines, END, ""])
        meta["block"] = block
        first_newline = re.search(r"\r?\n", original)
        stripped += block.replace("\n", first_newline[0]) if first_newline else block
        tomllib.loads(stripped)
    if kind == CLAUDE:
        meta["groupCreated"] = group_created
        if owned:
            top, _ = object_members(stripped, root)
            if "mcpServers" in top:
                stripped = edit_members(stripped, top["mcpServers"][1], owned)
            else:
                stripped = edit_members(stripped, root, {"mcpServers": owned})
        json.loads(stripped)
    empty = not stripped if kind == CODEX else json.loads(stripped) == {}
    if created and not owned and empty:
        return None, meta
    prefix = BOM if data and data.startswith(BOM) else b""
    return prefix + stripped.encode("utf8"), meta


def project_path(project, key):
    path = project / PurePosixPath(key)
    if path.resolve() != path or any(os.path.islink(p) for p in [path, *path.parents] if p.is_relative_to(project)):
        raise ValueError(f"工程接入路径含重定向 {key}")
    return path


def contents(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def plan(project, remove, lceda):
    if not project.is_dir() or project == ROOT:
        raise ValueError("请选择已存在的外部工程根目录")
    state_path = project_path(project, STATE)
    state_bytes = contents(state_path)
    state = json.loads(state_bytes) if state_bytes is not None else {}
    if state_bytes is not None and (not isinstance(state, dict) or state.get("format") != "chatelectra-harness-v1"):
        raise ValueError(f"同名接入记录冲突 {STATE}")
    if remove and state_bytes is None:
        return {}, []
    desired = {} if remove else server_config(lceda)
    wrappers = {} if remove else skills(desired["lceda"]["command"])
    old_files = state.get("skills", {})
    changes, settings = {}, {}
    for key in (CODEX, CLAUDE):
        before = contents(project_path(project, key))
        after, settings[key] = plan_settings(key, before, state.get("settings", {}).get(key, {}), desired)
        changes[key] = (before, after)
    for key in sorted(old_files.keys() | wrappers.keys()):
        if not SKILL_FILE.fullmatch(key):
            raise ValueError(f"接入记录中 Skill 路径无效 {key}")
        before = contents(project_path(project, key))
        if key in old_files:
            if before is not None and digest(before) != old_files[key]:
                raise ValueError(f"Skill 入口已被修改 {key}")
        elif before is not None:
            raise ValueError(f"工程中已有同名 Skill {key}")
        changes[key] = (before, wrappers.get(key))

    owned_dirs = set(state.get("createdDirectories", []))
    possible_dirs = set()
    for key in changes:
        for parent in PurePosixPath(key).parents:
            if str(parent) != ".":
                possible_dirs.add(str(parent))
    if any(not OWNED_DIR.fullmatch(key) for key in owned_dirs):
        raise ValueError("接入记录中的工程目录无效")
    for directory in possible_dirs:
        if not project_path(project, directory).exists():
            owned_dirs.add(directory)
    updated = {"format": "chatelectra-harness-v1", "settings": settings,
               "skills": {key: digest(value) for key, value in wrappers.items()},
               "createdDirectories": sorted(owned_dirs)}
    after_state = None if remove else (json.dumps(updated, ensure_ascii=False, indent=2) + "\n").encode("utf8")
    changes[STATE] = (state_bytes, after_state)
    return {key: (a, b) for key, (a, b) in changes.items() if a != b}, sorted(owned_dirs, key=len, reverse=True)


def replace(path, data):
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
        try:
            tmp.write(data)
        except BaseException:
            tmp.close()
            Path(name).unlink()
            raise
    try:
        if path.exists():
            shutil.copymode(path, name)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


@contextmanager
def transaction(project):
    # Snapshot only while applying, outside the PCB project. An exclusive SQLite lock
    # survives commits and is released by the OS if this process is interrupted.
    temp = Path(tempfile.gettempdir())
    if os.name != "nt":
        temp = temp / f"chatelectra-harness-{os.getuid()}"
        temp.mkdir(mode=0o700, exist_ok=True)
        if temp.is_symlink() or temp.stat().st_uid != os.getuid() or temp.stat().st_mode & 0o077:
            raise ValueError("安装事务需要当前用户专有的临时目录")
    key = digest(os.fsencode(os.path.normcase(str(project))))
    with closing(sqlite3.connect(temp / f"chatelectra-project-{key}.sqlite", timeout=3)) as db:
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN EXCLUSIVE")
        db.execute("CREATE TABLE IF NOT EXISTS undo (path TEXT PRIMARY KEY, original BLOB, after_sha TEXT)")
        if "installed" not in {r[1] for r in db.execute("PRAGMA table_info(undo)")}:
            db.execute("ALTER TABLE undo ADD installed BLOB")
        db.execute("CREATE TABLE IF NOT EXISTS new_dirs (path TEXT PRIMARY KEY)")
        db.commit()
        restore(project, db)
        yield db


def restore_settings(key, before, current, previous, installed):
    # Only names owned by this transaction may change. The editor may have added unrelated
    # servers/comments, or the process may have stopped before touching this file.
    def entries(data):
        if data is None:
            return {}
        text = data.decode("utf-8-sig")
        return (tomllib.loads(text).get("mcp_servers", {}) if key == CODEX
                else json.loads(text).get("mcpServers", {}))

    old = previous.get("settings", {}).get(key, {})
    new = installed.get("settings", {}).get(key, {})
    names = old.get("entries", {}).keys() | new.get("entries", {}).keys()
    if not names:
        raise ValueError(f"恢复记录缺少 {key} 的服务归属")
    baseline, observed = entries(before), entries(current)
    if all(baseline.get(name) == observed.get(name) for name in names):
        return current
    old_services = {name: {k: v for k, v in entry.items() if k not in ("type", "tool_timeout_sec")}
                    for name, entry in old.get("entries", {}).items() if name in baseline}
    restored, _ = plan_settings(key, current, new, old_services)
    return restored


def restore(project, db):
    rows = list(db.execute("SELECT path, original, after_sha, installed FROM undo ORDER BY rowid DESC"))
    previous, installed = {}, {}
    for key, before, _, after in rows:
        if key == STATE:
            previous = json.loads(before) if before is not None else {}
            installed = json.loads(after) if after is not None else {}
            break
    else:
        if rows:
            state = contents(project_path(project, STATE))
            previous = installed = json.loads(state) if state is not None else {}
    resolved = {}
    for key, before, after_sha, _ in rows:
        if key not in (CODEX, CLAUDE, STATE) and not SKILL_FILE.fullmatch(key):
            raise ValueError("临时安装事务中的路径无效")
        path = project_path(project, key)
        current = contents(path)
        if current != before and (digest(current) if current is not None else None) != after_sha:
            if key not in (CODEX, CLAUDE):
                raise ValueError(f"中断事务中 {key} 已另行修改，已保留恢复记录")
            try:
                before = restore_settings(key, before, current, previous, installed)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"中断事务中 {key} 出现冲突，已保留文件和恢复记录。{exc}") from exc
        if current != before:
            resolved[key] = (current, before)
    # Remember the merged originals before replacing anything, so recovery itself is retryable.
    with db:
        db.executemany("UPDATE undo SET original=?, after_sha=? WHERE path=?",
                       [(before, digest(current) if current is not None else None, key)
                        for key, (current, before) in resolved.items()])
    for key, (current, before) in resolved.items():
        path = project_path(project, key)
        if contents(path) != current:
            raise ValueError(f"恢复期间 {key} 已变化，已保留恢复记录")
        replace(path, before)
    for (key,) in db.execute("SELECT path FROM new_dirs ORDER BY length(path) DESC"):
        if not OWNED_DIR.fullmatch(key):
            raise ValueError("临时安装事务中的目录无效")
        with suppress(OSError):
            project_path(project, key).rmdir()
    with db:
        db.execute("DELETE FROM undo")
        db.execute("DELETE FROM new_dirs")


def apply(project, changes, dirs, db):
    with db:
        db.executemany("INSERT INTO undo (path, original, after_sha, installed) VALUES (?, ?, ?, ?)", [
            (key, before, digest(after) if after is not None else None, after if key == STATE else None)
            for key, (before, after) in changes.items()
        ])
        db.executemany("INSERT INTO new_dirs VALUES (?)",
                       [(key,) for key in dirs if not project_path(project, key).exists()])
    try:
        for key, (before, after) in changes.items():
            path = project_path(project, key)
            if contents(path) != before:
                raise ValueError(f"预览后文件已变化 {key}")
            replace(path, after)
        with db:
            db.execute("DELETE FROM undo")
            db.execute("DELETE FROM new_dirs")
    except BaseException:
        restore(project, db)
        raise
    finally:
        for key in dirs:
            with suppress(OSError):
                project_path(project, key).rmdir()


def main():
    parser = argparse.ArgumentParser(description="在自己的可信工程中接入 ChatElectra")
    parser.add_argument("action", choices=["plan", "install", "remove"])
    parser.add_argument("project", type=Path, help="现有 PCB 工程目录")
    parser.add_argument("--lceda", default="lceda-pro", help="官方 LCEDA CLI 路径或 PATH 中的命令")
    args = parser.parse_args()
    project = args.project.resolve()
    try:
        if args.action == "plan":
            changes, _ = plan(project, False, args.lceda)
        else:
            with transaction(project) as db:
                changes, dirs = plan(project, args.action == "remove", args.lceda)
                if changes:
                    apply(project, changes, dirs, db)
        report = {"action": args.action, "project": str(project), "checkout": str(ROOT),
                  "files": {k: "create" if a is None else "remove" if b is None else "update"
                            for k, (a, b) in changes.items()}}
        if args.action == "plan":
            report["mcpServers"] = server_config(args.lceda)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (ValueError, OSError, TypeError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
