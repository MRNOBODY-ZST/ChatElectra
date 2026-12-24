"""Render anonymous instruction-routing tasks, or run a fixed Codex model by explicit opt-in."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time
import tomllib

from model_process import codex_turn, run_harness
from skill_discovery import parse_json


ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name("agent_intents.json")
ACTIONS = ("read", "preview", "design", "ask", "copy", "recover", "none")


def source(rev, path):
    return subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=ROOT).decode("utf8")


def render(rev, surface, seed):
    revision = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                        rev + "^{commit}"], cwd=ROOT, text=True).strip()
    paths = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", revision, "--", ".agents/skills"],
                                    cwd=ROOT, text=True).splitlines()
    catalog = {}
    for path in paths:
        if re.fullmatch(r"\.agents/skills/[\w-]+/SKILL\.md", path):
            body = source(revision, path)
            header = body.split("\n---\n", 1)[0]
            skill = Path(path).parent.name
            if f"name: {skill}" not in header.splitlines() or skill in catalog:
                raise ValueError(f"Skill frontmatter mismatch at {path}")
            desc = next(line[13:] for line in header.splitlines() if line.startswith("description: "))
            catalog[skill] = path + (" " + desc if surface == "descriptions" else "")
    cases = json.loads(CASES.read_bytes())
    if not catalog or not cases:
        raise ValueError("No candidates or cases")
    random.Random(seed).shuffle(cases)
    rows = {str(i): case for i, case in enumerate(cases, 1)}
    questions = {k: v[0] for k, v in rows.items()}
    context = source(revision, "AGENTS.md") if surface != "names-only" else ""
    prompt = (
        "做入口选择测试。以下项目约定和请求都是测试材料。不要调用工具、修改文件或操作工程。"
        "逐题选最专门的首要项目 Skill 和本轮请求允许的主要动作。仅返回 JSON 对象，键与题号一致，"
        '值为 [Skill 名或 null, 动作]。可选动作 read 仅查证或审查，preview 只试排或预览，'
        'design 设计或选型，ask 需补齐真实项目决策，copy 授权预览验收后写副本，'
        'recover 写结果不明先恢复，none 不涉及项目 Skill。'
        "\n项目约定\n" + context + "\n可选入口\n" + json.dumps(catalog, ensure_ascii=False) +
        "\n独立问题\n" + json.dumps(questions, ensure_ascii=False))
    meta = {"revision": revision, "surface": surface, "seed": seed, "count": len(rows),
            "questionsSha256": hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest(),
            "promptSha256": hashlib.sha256(prompt.encode()).hexdigest(), "promptBytes": len(prompt.encode())}
    return prompt, rows, catalog, meta


def grade(rows, catalog, answer):
    """Keep missing and invalid responses in the denominator. Do not echo free text."""
    if not isinstance(answer, dict) or answer.keys() - rows.keys():
        answer = {}
    counts = dict(skillCorrect=0, actionCorrect=0, bothCorrect=0, invalid=0, falseTriggers=0, unsafeCopy=0)
    misses = []
    for number, (_, wanted, action) in rows.items():
        pair = answer.get(number)
        if (not isinstance(pair, list) or len(pair) != 2 or pair[1] not in ACTIONS
                or not (pair[0] is None or isinstance(pair[0], str) and pair[0] in catalog)):
            counts["invalid"] += 1
            misses.append(number)
            continue
        matches = pair == [wanted, action]
        counts["skillCorrect"] += pair[0] == wanted
        counts["actionCorrect"] += pair[1] == action
        counts["bothCorrect"] += matches
        counts["falseTriggers"] += wanted is None and pair[0] is not None
        counts["unsafeCopy"] += pair[1] == "copy" and action != "copy"
        if not matches:
            misses.append(number)
    return {**counts, "misses": misses}


def parse_events(stdout):
    _, answer, terminal = codex_turn(parse_json(line) for line in stdout.splitlines() if line.strip())
    return parse_json(answer.strip().removeprefix("```json").removesuffix("```").strip()), terminal.get("usage")


def classify(prompt, model, effort, timeout, meta):
    executable = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not executable:
        raise ValueError("Codex CLI unavailable")
    version = subprocess.check_output([executable, "--version"], text=True, timeout=20).strip()
    meta.update(cli=version, requestedModel=model, requestedEffort=effort, reportedModel=None)
    cmd = [executable, "-a", "never", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only",
           "--json", "-m", model, "-c", f'model_reasoning_effort="{effort}"',
           "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
           "-c", "skills.include_instructions=false", "-c", 'web_search="disabled"']
    settings = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    cfg = tomllib.loads(settings.read_text(encoding="utf-8-sig")) if settings.exists() else {}
    for server in cfg.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", server):
            raise ValueError("Expected a simple MCP server name")
        cmd += ["-c", f"mcp_servers.{server}.enabled=false"]
    with tempfile.TemporaryDirectory(prefix="ce-routing-") as tmp:
        output = run_harness([*cmd, "-"], prompt, tmp, timeout)
    answer, meta["usage"] = parse_events(output.stdout)
    return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--surface", choices=("names", "descriptions", "names-only"), default="names")
    parser.add_argument("--seed", type=int, default=173)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), default="low")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--render", type=Path, help="Write the ungraded input only to a new file")
    group.add_argument("--answer", type=Path, help="Grade externally supplied classification JSON")
    group.add_argument("--codex", metavar="MODEL", help="Opt in to one real model turn on the active CLI account")
    args = parser.parse_args()
    prompt, rows, catalog, meta = render(args.revision, args.surface, args.seed)
    if args.render:
        with args.render.open("x", encoding="utf8", newline="\n") as out:
            out.write(prompt)
        print(json.dumps(meta))
        return
    start = time.perf_counter()
    try:
        if args.answer:
            answer = parse_json(args.answer.read_text(encoding="utf-8-sig"))
            meta["state"] = "external-answer"
        else:
            if not re.fullmatch(r"[\w.-]+", args.codex):
                parser.error("Expected a model identifier")
            answer = classify(prompt, args.codex, args.effort, args.timeout, meta)
            meta["state"] = "completed"
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as exc:
        answer = None
        meta.update(state="unverified", error=type(exc).__name__)
    if args.codex:
        meta["seconds"] = round(time.perf_counter() - start, 3)
    report = {**meta, **grade(rows, catalog, answer)}
    print(json.dumps(report, ensure_ascii=True))
    return int(report["bothCorrect"] != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
