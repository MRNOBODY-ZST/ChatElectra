"""Audit tracked worktree instructions without model or EDA calls.

The local-link audit covers inline Markdown links in this project's entry,
Skill and audit documents. Source signals are candidates for human review.
--catalogs executes the checkout's three Python MCP servers, only to list tools.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
ENTRY = re.compile(r"^\.(agents|claude)/skills/([a-z0-9-]+)/SKILL\.md$")
INSTRUCTIONS = {"AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "PROMPT.md", "Prompts.md"}
TEXT = {".md", ".txt", ".py", ".toml", ".yaml", ".yml", ".json", ".jsonl", ".mjs", ".js", ".ts",
        ".tsx", ".cjs", ".csv", ".sh", ".ps1", ".html", ".srt"}
LINK = re.compile(r'\[[^\]\n]*\]\(([^)\n]+)\)')
LAUNCHER = "extension/scripts/start-mcp.mjs"
SERVERS = {"chatelectra_knowledge": ["knowledge/mcp_server.py"],
           "chatelectra_online": [".agents/skills/chatelectra-agent/scripts/server.py"],
           "chatelectra_workbench": ["companion/workbench_mcp.py"]}
SIGNALS = re.compile(r"prompt|system_message|developer_instructions|reasoning_effort|agent_message|"
                     r"model_reasoning|mcp_servers|mcpServers|SKILL\.md|AGENTS\.md|CLAUDE\.md|"
                     r"kb_search|--json-schema|--output-schema|tool_description|tools/list|"
                     r"checkpoints?|pending_write|modelTurns", re.I)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def markdown_lines(text):
    """Skip fenced code examples, which do not define headings or links."""
    fence = None
    for line in text.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
        elif match := re.match(r" {0,3}(~{3,}|`{3,})", line):
            fence = match[1]
        else:
            yield line


def heading_ids(text):
    result = set()
    for line in markdown_lines(text):
        match = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*$", line)
        if not match:
            continue
        heading = re.sub(r"\s+#+$", "", match[1])
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        slug = "".join(c for c in heading.lower() if c in "-_ " or unicodedata.category(c)[0] in "LMN")
        base = slug.replace(" ", "-")
        tag, i = base, 0
        while tag in result:
            i += 1
            tag = f"{base}-{i}"
        result.add(tag)
    return result


def link_targets(root, rel, body):
    for url in LINK.findall("\n".join(markdown_lines(body))):
        dest = urlsplit(url.strip().strip("<>"))
        if dest.scheme in ("http", "https", "mailto"):
            continue
        check(not dest.scheme and not dest.netloc, f"Unexpected link in {rel}")
        target = (root / rel).parent / unquote(dest.path) if dest.path else root / rel
        target = target.resolve()
        check(target.is_relative_to(root), f"Outside checkout in {rel}")
        yield url, target.relative_to(root).as_posix(), unquote(dest.fragment)


def local_links(root, rel, body, targets, anchors):
    count, headings = 0, 0
    for url, path, fragment in link_targets(root, rel, body):
        check(path in targets, f"Untracked or missing link {rel} -> {url}")
        count += 1
        if fragment and path.lower().endswith(".md"):
            if path not in anchors:
                anchors[path] = heading_ids((root / path).read_text(encoding="utf-8-sig"))
            check(fragment in anchors[path], f"Unknown anchor {rel} -> {url}")
            headings += 1
    return count, headings


def frontmatter(body, name):
    head, sep, text = body.partition("\n---\n")
    check(sep and head.startswith("---\n") and text.strip(), f"Incomplete skill {name}")
    fields = {}
    for line in head.splitlines()[1:]:
        key, sep, value = line.partition(": ")
        check(sep and key not in fields and value.strip(), f"Malformed skill header {name}")
        fields[key] = value
    check(fields.get("name") == name and fields.get("description"), f"Incorrect skill metadata {name}")
    return fields, text


def parse_catalog(stdout, server):
    events = [json.loads(x) for x in stdout.splitlines() if x.strip()]
    check(len(events) == 2 and all(
        isinstance(r, dict) and r.get("jsonrpc") == "2.0" and type(r.get("id")) is int
        and r["id"] == i and "error" not in r and isinstance(r.get("result"), dict)
        for i, r in enumerate(events, 1)), f"Invalid MCP transcript for {server}")
    hello, listing = (e["result"] for e in events)
    check(hello.get("protocolVersion") == "2025-06-18"
          and isinstance(hello.get("serverInfo"), dict) and hello["serverInfo"].get("name") == server.replace("_", "-")
          and isinstance(hello.get("capabilities"), dict) and isinstance(hello["capabilities"].get("tools"), dict),
          f"Invalid handshake for {server}")
    check(listing.get("nextCursor") is None, "Paginated tool catalog needs further review")
    tools = listing.get("tools")
    check(isinstance(tools, list) and tools, "Empty tool list")
    names = set()
    for tool in tools:
        check(isinstance(tool, dict), "Invalid tool record")
        name = tool.get("name")
        check(isinstance(name, str) and name.strip() and name not in names, "Missing or duplicate tool name")
        names.add(name)
        s = tool.get("inputSchema")
        check(isinstance(tool.get("description"), str) and tool["description"].strip()
              and isinstance(s, dict) and s.get("type") == "object" and isinstance(s.get("properties"), dict)
              and s.get("additionalProperties") is False, f"Incomplete {name}")
        required = s.get("required", [])
        check(isinstance(required, list) and all(isinstance(k, str) and k in s["properties"] for k in required)
              and len(set(required)) == len(required), f"Invalid required fields in {name}")
    return tools


def stdio_tools(root, args):
    check(args in SERVERS.values(), "Unexpected local service")
    requests = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
                 "capabilities": {}, "clientInfo": {"name": "instruction-audit", "version": "1"}}},
                {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}}]
    payload = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("CHATELECTRA_")}
        # The shared online server checks the home directory for an agent key
        # at startup. An empty profile keeps this audit off the live hub.
        env.update(HOME=tmp, USERPROFILE=tmp, CHATELECTRA_KB_LIBRARY=str(Path(tmp) / "empty.sqlite3"),
                   LOCALAPPDATA=tmp, XDG_CACHE_HOME=tmp, PYTHONUTF8="1")
        result = subprocess.run([sys.executable, "-B", *args], cwd=root, input=payload.encode(),
                                capture_output=True, timeout=20, check=True, env=env)
    server = next(name for name, command in SERVERS.items() if args == command)
    return parse_catalog(result.stdout, server)


def inventory(root, catalogs=False, verbose=False):
    root = root.resolve()
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode("utf8").rstrip("\0").split("\0")
    check(paths[0] and len(set(paths)) == len(paths), "Empty or unmerged Git index")
    required = {"AGENTS.md", "CLAUDE.md", ".codex/config.toml", ".mcp.json", "extension/src/index.ts",
                LAUNCHER, "extension/scripts/official-mcp.mjs"}
    required.update(args[0] for args in SERVERS.values())
    check(required.issubset(paths), "Missing tracked entry, MCP launcher or bridge")
    targets = set(paths)
    for path in paths:
        targets.update(parent.as_posix() for parent in Path(path).parents)
    result = {"tracked": len(paths), "entryFiles": [], "skillPaths": [], "skillLinks": 0, "anchors": 0,
              "extraLinks": 0, "extraAnchors": 0}
    fronts, sizes, refs, signals, anchors, hashes, candidates = {}, Counter(), {}, Counter(), {}, {}, []
    for rel in sorted(paths):
        path = root / rel
        check(path.is_file() and path.resolve().is_relative_to(root), f"Missing or external path {rel}")
        entry = path.name in INSTRUCTIONS
        if entry:
            result["entryFiles"].append(rel)
        primary = rel.startswith((".agents/skills/", ".claude/skills/"))
        match = ENTRY.fullmatch(rel)
        if primary and path.name.lower() == "skill.md":
            check(match, f"Unexpected Skill entry {rel}")
        if path.suffix.lower() not in TEXT:
            continue
        # Some historical PCB exports are in a local encoding.
        body = path.read_bytes().decode("utf-8-sig", errors="replace" if path.suffix == ".csv" else "strict")
        body = body.replace("\r\n", "\n")
        if SIGNALS.search(body):
            signals[path.suffix] += 1
            candidates.append(rel)
        if primary or entry or rel in required or rel.startswith("docs/agent/"):
            hashes[rel] = hashlib.sha256(body.encode()).hexdigest()
            category = rel
            if primary:
                category = rel.split("/")[0][1:] + "-" + ("SKILL.md" if match else path.parent.name)
            sizes[category] += len(body.encode())
            if path.suffix == ".md":
                links, count = local_links(root, rel, body, targets, anchors)
                if primary or rel in {"AGENTS.md", "CLAUDE.md", "training/PROMPT.md"}:
                    result["skillLinks"] += links
                    result["anchors"] += count
                else:
                    result["extraLinks"] += links
                    result["extraAnchors"] += count
        if match:
            harness, name = match.groups()
            metadata, content = frontmatter(body, name)
            fronts.setdefault(harness, {})[name] = metadata
            targets_in_body = {path for _, path, _ in link_targets(root, rel, content)}
            if harness == "agents":
                result["skillPaths"].append(rel)
                refs[name] = sorted({m[2] for path in targets_in_body if (m := ENTRY.fullmatch(path))
                                     and m[1] == "agents"} - {name})
            else:
                check(f".agents/skills/{name}/SKILL.md" in targets_in_body, f"Wrong wrapper {rel}")
    check(fronts.get("agents") and fronts["agents"] == fronts.get("claude"), "Skill catalogs differ")
    check((root / "CLAUDE.md").read_text(encoding="utf8").strip() == "@AGENTS.md", "Check root forwarding")
    cfg = tomllib.loads((root / ".codex/config.toml").read_text(encoding="utf8"))["mcp_servers"]
    other = json.loads((root / ".mcp.json").read_bytes())["mcpServers"]
    check(cfg.keys() == other.keys() == SERVERS.keys() | {"lceda"}, "Project MCP registrations differ")
    for name, record in cfg.items():
        check(all(record.get(key) == other[name].get(key) for key in ("args", "command"))
              and record.get("enabled", True) is True and other[name].get("type") == "stdio",
              f"Config mismatch {name}")
        # Keep direct Python services compatible with project-specific venv PATHs.
        expected = (("node", [LAUNCHER, *SERVERS.get(name, ["--mcp", "stdio"])])
                    if name in {"lceda", "chatelectra_workbench"} else ("python", SERVERS[name]))
        check((record.get("command"), record.get("args")) == expected, f"Check launcher {name}")
    index = (root / "extension/src/index.ts").read_text(encoding="utf8")
    methods = re.findall(r"""^\s*register\(\s*['"](\w+)['"]\s*,\s*['"][^\s'"]""", index, re.M)
    check(methods and len(methods) == len(set(methods)) == len(re.findall(r"^\s*register\(", index, re.M)),
          "Duplicate, incomplete or unrecognized bridge registrations")
    result.update(skills=len(fronts["agents"]), signalFiles=dict(signals), bytesLF=dict(sizes),
                  crossSkillEdges=sum(map(len, refs.values())), registrations=sorted(cfg),
                  bridge=methods, catalogDigest=hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest())
    if catalogs:
        result["tools"] = {}
        result["toolBytes"], result["toolSha256"] = {}, {}
        names = set()
        for server, args in SERVERS.items():
            tools = stdio_tools(root, args)
            incoming = {t["name"] for t in tools}
            check(not names & incoming, f"Duplicate tool name {server}")
            names |= incoming
            result["tools"][server] = sorted(incoming)
            data = json.dumps(tools, ensure_ascii=False, separators=(",", ":")).encode()
            result["toolBytes"][server] = len(data)
            result["toolSha256"][server] = hashlib.sha256(data).hexdigest()
    if verbose:
        result.update(sha256LF=hashes, references=refs, candidatePaths=candidates)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=ROOT, type=Path, help="Trusted Git checkout")
    parser.add_argument("--catalogs", action="store_true", help="Also start local Python MCP servers to list tools")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    print(json.dumps(inventory(args.root, args.catalogs, args.verbose), ensure_ascii=True, indent=2))
