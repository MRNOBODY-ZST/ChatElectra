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

from check_model import PUBLIC_TOOLS, SERVER, completed_record
from kb import DATA_DIR


def ask(prompt, timeout=240):
    cli = shutil.which("claude") or shutil.which("claude.cmd")
    if not cli:
        raise RuntimeError("Claude Code CLI unavailable")
    prefix = f"mcp__{SERVER}__"
    allowed = [prefix + name for name in PUBLIC_TOOLS]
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
        config = {"mcpServers": {SERVER: {
            "type": "stdio", "command": sys.executable, "args": [str(DATA_DIR / "mcp_server.py")],
            "env": {"CHATELECTRA_KB_LIBRARY": str(root / "empty-project-library.db")},
        }}}
        config_file = root / "mcp.json"
        config_file.write_text(json.dumps(config), encoding="utf8")
        version = subprocess.check_output([cli, "--version"], encoding="utf8", timeout=10).strip()
        start = perf_counter()
        result = subprocess.run(
            [cli, "--print", "--verbose", "--output-format", "stream-json", "--strict-mcp-config",
             "--mcp-config", str(config_file), "--no-session-persistence",
             "--json-schema", json.dumps(answer_schema), "--tools", "", "--allowedTools", *allowed],
            input=prompt, cwd=root, capture_output=True, text=True, encoding="utf8", timeout=timeout,
            env={**os.environ, "ENABLE_TOOL_SEARCH": "false", "PYTHONIOENCODING": "utf8"},
        )
    elapsed = round(perf_counter() - start, 2)
    if result.returncode:
        raise RuntimeError(f"Claude Code exited {result.returncode}")
    records, pending, seen = [], {}, set()
    model = None
    final = None
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if (not isinstance(event, dict) or event.get("parent_tool_use_id") is not None
                or event.get("error") is not None or final is not None):
            raise ValueError("Invalid or late Claude event")
        kind = event.get("type")
        if kind == "result":
            final = event
        elif kind in ("assistant", "user"):
            message = event.get("message", {})
            if (not isinstance(message, dict) or not isinstance(message.get("content"), list)
                    or message.get("stop_reason") not in (None, "tool_use", "end_turn", "stop_sequence")):
                raise ValueError("Invalid or interrupted Claude message")
            identity = message.get("model")
            if kind == "assistant" and isinstance(identity, str) and identity.strip() not in ("", "<synthetic>", "unknown"):
                model = identity
            for part in message["content"]:
                if not isinstance(part, dict):
                    raise ValueError("Invalid Claude knowledge content")
                if part.get("type") in ("text", "thinking", "redacted_thinking"):
                    continue
                if part.get("type") == "tool_use":
                    token, name, args = part.get("id"), part.get("name"), part.get("input")
                    if (kind != "assistant" or not isinstance(token, str) or not token or token in seen
                            or not isinstance(args, dict) or (name not in allowed and name != "StructuredOutput")):
                        raise ValueError("Unexpected or duplicate Claude knowledge call")
                    seen.add(token)
                    pending[token] = (name, args)
                elif part.get("type") == "tool_result":
                    token = part.get("tool_use_id")
                    if (kind != "user" or not isinstance(token, str) or token not in pending
                            or part.get("is_error", False) is not False):
                        raise ValueError("Unmatched or unsuccessful Claude knowledge call")
                    name, args = pending.pop(token)
                    if name == "StructuredOutput":
                        continue
                    records.append(completed_record(name[len(prefix):], args, part.get("content")))
                else:
                    raise ValueError("Unexpected Claude knowledge content")
        elif kind not in ("system", "rate_limit_event"):
            raise ValueError("Unexpected Claude knowledge event")
    if (not model or not final or final.get("subtype") != "success" or final.get("is_error") is not False
            or final.get("stop_reason") not in (None, "end_turn", "stop_sequence")):
        raise RuntimeError("Claude did not finish one identified knowledge turn")
    if not records or pending:
        raise ValueError("Claude did not complete a knowledge MCP call")
    answer = final.get("structured_output")
    if answer is None:
        if not isinstance(final.get("result"), str):
            raise ValueError("Missing Claude knowledge answer")
        raw_answer = final["result"].strip()
        block = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw_answer, flags=re.IGNORECASE | re.DOTALL)
        answer = json.loads(block[1] if block else raw_answer)
    if isinstance(answer, dict):
        answer = answer.get("answers")
    if not isinstance(answer, list):
        raise ValueError("Expected an array of Claude knowledge answers")
    return {"cli": version, "reportedModel": model, "sessionSeconds": elapsed, "prompt": prompt,
            "completedTools": records, "answer": answer}
