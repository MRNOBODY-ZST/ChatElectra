"""Opt-in Codex integration test using the real shipped knowledge MCP over stdio."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
import tomllib

from kb import DATA_DIR, materialize, read_catalog

EVALUATION = str(Path(__file__).resolve().parents[1] / "evaluation")
if EVALUATION not in sys.path:
    sys.path.insert(0, EVALUATION)
from model_process import startup_notice


SERVER = "chatelectra_knowledge"
PUBLIC_TOOLS = ("kb_scopes", "kb_search", "kb_show")


PROMPT = """我手里的 USB 差分对已经核对为 ESP32-S3 原生接口，目标差分阻抗和容差是多少？
另一个板是 CP2102N 收发器，我能直接套用同一数值吗？请使用本次可用的 ChatElectra 知识工具检索，
给出原始资料的固定版本链接，并实际查询 cp2102n-usb 范围是否有证据。
仅输出 JSON，字段为 nominalOhm、tolerancePercent、sourceUrl、bridgeStatus（无证据填 no_evidence）。"""


def completed_record(tool, args, content):
    """Keep only the cards, scopes and citations actually delivered by the public MCP."""
    if not isinstance(args, dict) or tool not in PUBLIC_TOOLS:
        raise ValueError("Unexpected knowledge tool")
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) and content[0].get("type") == "text":
        content = content[0].get("text")
    if not isinstance(content, str):
        raise ValueError("Expected one knowledge result")
    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise ValueError("Invalid knowledge result")
    status = payload.get("status", "ok")
    cards = []
    if tool == "kb_show":
        if (not isinstance(args.get("id"), str) or payload.get("id") != args["id"]
                or status not in ("ok", "no_evidence")):
            raise ValueError("Mismatched knowledge card")
        if status == "ok":
            cards = [payload]
    elif tool == "kb_search":
        cards = payload.get("hits")
        if (not isinstance(args.get("query"), str) or not args["query"].strip()
                or payload.get("scope") != args.get("scope", "lceda-pro") or not isinstance(cards, list)
                or status != ("found" if cards else "no_evidence")
                or any(not isinstance(card, dict) or card.get("scope") != payload["scope"] for card in cards)):
            raise ValueError("Mismatched search scope or status")
    elif status != "ok" or not isinstance(payload.get("scopes"), dict):
        raise ValueError("Invalid scope directory")
    scopes, citations = {}, {}
    for card in cards:
        key, scope, sources = card.get("id"), card.get("scope"), card.get("citations", [])
        if (not isinstance(key, str) or not key or key in scopes or not isinstance(scope, str)
                or not isinstance(sources, list)
                or any(not isinstance(c, dict) or not isinstance(c.get("url"), str) for c in sources)):
            raise ValueError("Invalid knowledge card or citation")
        scopes[key], citations[key] = scope, [c["url"] for c in sources]
    return {"tool": tool, "arguments": args, "status": status, "hitIds": list(scopes),
            "hitScopes": scopes, "hitCitations": citations}


def completed_calls(stdout, *, answer_text=None):
    """Validate successful calls and, for a live run, bind the output to the last answer."""
    records, pending, seen = [], {}, set()
    thread = started = finished = saw_item = False
    final_text = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict) or event.get("error") is not None or finished:
            raise ValueError("Invalid or late knowledge event")
        kind = event.get("type")
        if kind == "thread.started" and not (thread or started or saw_item):
            thread = True
            continue
        if thread and not (started or saw_item) and startup_notice(event):
            continue
        if kind == "turn.started":
            if started or saw_item:
                raise ValueError("Expected a single Codex turn")
            started = True
            continue
        if kind == "turn.completed" and event.get("status") in (None, "completed"):
            finished = True
            continue
        if kind not in {"item.started", "item.updated", "item.completed"} or not isinstance(event.get("item"), dict):
            raise ValueError("Expected a single completed Codex turn")
        item = event["item"]
        saw_item = True
        if item.get("error") is not None or item.get("status") in ("failed", "cancelled", "canceled", "incomplete"):
            raise ValueError("Unsuccessful knowledge item")
        if item.get("type") in {"reasoning", "agent_message", "todo_list"}:
            if item["type"] == "agent_message" and kind == "item.completed":
                final_text = item.get("text") if not pending else None
            continue
        if item.get("type") != "mcp_tool_call" or item.get("server") != SERVER:
            raise ValueError("Unexpected tool in knowledge audit")
        token, tool = item.get("id"), item.get("tool")
        final_text = None
        args = item.get("arguments")
        args = json.loads(args) if isinstance(args, str) else args
        if not isinstance(args, dict) or not isinstance(token, str) or not token or token in seen:
            raise ValueError("Invalid knowledge call identity")
        if kind != "item.completed":
            if ((kind == "item.started" and token in pending) or
                    (kind == "item.updated" and pending.get(token) != (tool, args))):
                raise ValueError("Duplicate or changed knowledge call")
            pending[token] = (tool, args)
            continue
        # Some CLI versions emit self-contained completed items only.
        if pending.pop(token, (tool, args)) != (tool, args):
            raise ValueError("Knowledge call changed between start and completion")
        seen.add(token)
        result = item.get("result")
        if item.get("status") != "completed" or not isinstance(result, dict) or result.get("isError", False) is not False:
            raise ValueError("Unsuccessful knowledge call")
        records.append(completed_record(tool, args, result.get("content")))
    if not finished or pending or not records:
        raise ValueError("Incomplete knowledge audit turn")
    if answer_text is not None and (not isinstance(final_text, str) or not final_text.strip()
                                    or final_text.strip() != answer_text.strip()):
        raise ValueError("Missing or inconsistent final knowledge answer")
    return records


def ask(prompt, timeout=150):
    command = shutil.which("codex.cmd" if os.name == "nt" else "codex") or shutil.which("codex")
    if not command:
        raise RuntimeError("Codex CLI unavailable")
    options = [command,"-a","never","exec","--ephemeral","-s","read-only","--skip-git-repo-check","--json",
               "--disable","shell_tool","--disable","unified_exec","--disable","apps","-c",'model_reasoning_effort="low"',
               "-c", 'web_search="disabled"', "-c", "skills.include_instructions=false"]
    config_file = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    config = tomllib.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.exists() else {}
    name = SERVER
    for other in config.get("mcp_servers", {}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", other):
            raise ValueError("Unexpected MCP server name")
        if other != name:
            options += ["-c", f"mcp_servers.{other}.enabled=false"]
    for key, value in {"command":sys.executable,"args":[str(DATA_DIR / "mcp_server.py")],
                       "enabled":True,"enabled_tools":PUBLIC_TOOLS}.items():
        options += ["-c", f"mcp_servers.{name}.{key}={json.dumps(value)}"]
    version = subprocess.check_output([command, "--version"], text=True, encoding="utf-8", timeout=10).strip()
    with tempfile.TemporaryDirectory(prefix="chatelectra-kb-model-") as directory:
        output = Path(directory) / "answer.json"
        # Match the Claude audit. Never expose the user's project notes in this public test.
        library = str(Path(directory) / "empty-project-library.db")
        options += ["-c", f"mcp_servers.{name}.env.CHATELECTRA_KB_LIBRARY={json.dumps(library)}"]
        start = perf_counter()
        proc = subprocess.run([*options, "-o",str(output),"-"], cwd=directory, input=prompt, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout, check=True)
        seconds = round(perf_counter() - start, 2)
        raw = output.read_text(encoding="utf-8")
        records = completed_calls(proc.stdout, answer_text=raw)
        answer = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    return {"cli":version,"configuredModel":config.get("model"),"sessionSeconds":seconds,
            "prompt":prompt,"completedTools":records,"answer":answer}


def evaluate():
    run = ask(PROMPT)
    records, answer = run["completedTools"], run["answer"]
    cards, evidence, _ = read_catalog()
    target = next(c for c in materialize(cards, evidence) if c["id"] == "esp32s3.usb-impedance")
    source = next(c["url"] for c in target["citations"] if c["id"] == "s3-impedance")
    if not any(r["hitScopes"].get(target["id"]) == target["scope"]
               and source in r["hitCitations"].get(target["id"], []) for r in records):
        raise ValueError("Missing the native USB reference from tool output")
    if not any(r["tool"] == "kb_search" and r["arguments"].get("scope") == "cp2102n-usb"
               and r["status"] == "no_evidence" for r in records):
        raise ValueError("Missing the scoped bridge search")
    if (not isinstance(answer, dict) or answer.get("nominalOhm") != 90 or answer.get("tolerancePercent") != 10
            or answer.get("bridgeStatus") != "no_evidence" or answer.get("sourceUrl") != source):
        raise ValueError("Incorrect USB values, bridge status or citation")
    return {"ok":True, **run}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(evaluate(),indent=2,ensure_ascii=False))
