"""Run a read-only Claude Code audit against the public ChatElectra knowledge catalog."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter

from kb import DATA_DIR


def ask(prompt, timeout=240):
    cli = shutil.which("claude") or shutil.which("claude.cmd")
    if not cli:
        raise RuntimeError("Claude Code CLI unavailable")
    server = "chatelectra_knowledge"
    prefix = f"mcp__{server}__"
    allowed = [prefix + name for name in ("kb_scopes", "kb_search", "kb_show")]
    answer_schema = {
        "type": "object", "required": ["answers"], "additionalProperties": False,
        "properties": {"answers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "status", "value", "unit", "sourceUrls"],
            "properties": {
                "id": {"type": "string"}, "status": {"enum": ["known", "unknown"]},
                "value": {"type": ["number", "null"]}, "unit": {"type": ["string", "null"]},
                "sourceUrls": {"type": "array", "items": {"type": "string"}},
            },
        }}},
    }
    with tempfile.TemporaryDirectory(prefix="chatelectra-claude-audit-") as directory:
        root = Path(directory)
        config = {"mcpServers": {server: {
            "type": "stdio", "command": sys.executable, "args": [str(DATA_DIR / "mcp_server.py")],
            "env": {"CHATELECTRA_KB_LIBRARY": str(root / "empty-project-library.db")},
        }}}
        config_file = root / "mcp.json"
        config_file.write_text(json.dumps(config), encoding="utf8")
        version = subprocess.check_output([cli, "--version"], encoding="utf8").strip()
        start = perf_counter()
        result = subprocess.run(
            [cli, "--print", "--verbose", "--output-format", "stream-json", "--strict-mcp-config",
             "--mcp-config", str(config_file), "--no-session-persistence",
             "--json-schema", json.dumps(answer_schema), "--tools", "", "--allowedTools", *allowed],
            input=prompt, cwd=root, capture_output=True, text=True, encoding="utf8", timeout=timeout,
            env={**os.environ, "ENABLE_TOOL_SEARCH": "false", "PYTHONIOENCODING": "utf8"},
        )
    elapsed = round(perf_counter() - start, 2)
    records = {}
    model = None
    final = None
    format_calls = set()
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event.get("type")
        if kind == "result":
            final = event
        elif kind in ("assistant", "user"):
            message = event.get("message", {})
            if kind == "assistant" and message.get("model"):
                model = message["model"]
            for part in message.get("content", []):
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use":
                    if part["name"] == "StructuredOutput":
                        format_calls.add(part["id"])
                        continue
                    if part["name"] not in allowed:
                        raise ValueError(f"Unexpected tool during Claude knowledge audit: {part['name']}")
                    records[part["id"]] = {"tool": part["name"][len(prefix):], "arguments": part["input"]}
                if part.get("type") == "tool_result":
                    if part["tool_use_id"] in format_calls:
                        continue
                    record = records[part["tool_use_id"]]
                    if part.get("is_error"):
                        raise ValueError(f"Knowledge call failed: {record['tool']}")
                    content = part["content"]
                    raw = content if isinstance(content, str) else next(p["text"] for p in content if p["type"] == "text")
                    payload = json.loads(raw)
                    record.update(status=payload.get("status", "ok"),
                                  hitIds=[hit["id"] for hit in payload.get("hits", [])])
    if result.returncode or not final or final.get("is_error"):
        reason = (final or {}).get("result", "no completed model result")
        raise RuntimeError(f"Claude Code exited {result.returncode}: {str(reason)[:350]}")
    if not records or any("status" not in record for record in records.values()):
        raise ValueError("Claude did not complete a knowledge MCP call")
    answer = final.get("structured_output", {}).get("answers")
    if answer is None:
        raw_answer = final["result"].strip()
        block = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw_answer, flags=re.IGNORECASE | re.DOTALL)
        answer = json.loads(block[1] if block else raw_answer)
        if isinstance(answer, dict):
            answer = answer["answers"]
    return {"cli": version, "reportedModel": model, "sessionSeconds": elapsed, "prompt": prompt,
            "completedTools": list(records.values()), "answer": answer}
