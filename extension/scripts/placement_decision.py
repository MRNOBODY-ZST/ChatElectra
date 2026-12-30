"""Prompt receipts and single-turn evidence for the two placement fixtures."""
import hashlib
import json
from pathlib import Path
import sys

EVALUATION = str(Path(__file__).resolve().parents[2] / "evaluation")
if EVALUATION not in sys.path:
    sys.path.insert(0, EVALUATION)
from model_process import startup_notice


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def prompt_receipt(stdin):
    """Measure only the UTF-8 bytes passed to the CLI, before provider-side context."""
    return {"promptBytes": len(stdin), "promptSha256": hashlib.sha256(stdin).hexdigest()}


def codex_turn(events, read_tool=None):
    """Allow one completed turn and exactly the requested MCP read, if any."""
    started = thread = saw_item = False
    pending = read = final = None
    for event in events:
        if not isinstance(event, dict) or event.get("error") is not None:
            raise ValueError("Invalid Codex event")
        kind = event.get("type")
        if final is not None or kind in ("turn.failed", "error"):
            raise ValueError("Expected one completed Codex turn")
        if kind == "thread.started" and not (thread or started or saw_item):
            thread = True
            continue
        if thread and not (started or saw_item) and startup_notice(event):
            continue
        if kind == "turn.started" and not (started or saw_item):
            started = True
            continue
        if kind == "turn.completed" and event.get("status") in (None, "completed"):
            final = event
            continue
        if kind not in ("item.started", "item.updated", "item.completed") or not isinstance(event.get("item"), dict):
            raise ValueError("Unexpected Codex event")
        saw_item = True
        item = event["item"]
        if item.get("error") is not None or item.get("status") in ("failed", "cancelled", "canceled", "incomplete"):
            raise ValueError("Unsuccessful placement item")
        if item.get("type") in ("agent_message", "reasoning", "todo_list"):
            continue
        if (read_tool is None or item.get("type") != "mcp_tool_call"
                or (item.get("server"), item.get("tool")) != read_tool or read is not None):
            raise ValueError("Model used a tool outside the placement decision")
        token, args = item.get("id"), item.get("arguments")
        if isinstance(args, str):
            args = json.loads(args)
        if not isinstance(token, str) or not token or not isinstance(args, dict) or item.get("error") is not None:
            raise ValueError("Invalid Codex placement call")
        if kind == "item.started" and pending is None:
            pending = (token, args)
            continue
        result = item.get("result")
        # Some CLI versions emit only a completed item. Both workbench journal rows
        # are still required independently, and a reported start must match.
        if (kind != "item.completed" or pending not in (None, (token, args)) or item.get("status") != "completed"
                or not isinstance(result, dict) or result.get("isError", False) is not False):
            raise ValueError("Unmatched or unsuccessful Codex placement call")
        read = (args, result.get("content"))
        pending = None
    if final is None or pending or (read_tool and read is None):
        raise ValueError("Incomplete Codex placement decision")
    return final, read


def claude_turn(events, read_tool=None):
    """Pair the optional live read and any StructuredOutput call before the result."""
    pending = read = model = final = None
    seen = set()
    formatted = False
    for event in events:
        if not isinstance(event, dict) or event.get("error") is not None:
            raise ValueError("Invalid Claude event")
        kind = event.get("type")
        if event.get("parent_tool_use_id") is not None or final is not None or kind == "error":
            raise ValueError("Expected one completed top-level Claude turn")
        if kind == "result":
            final = event
            continue
        if kind in ("system", "rate_limit_event"):
            continue
        message = event.get("message")
        if kind not in ("assistant", "user") or not isinstance(message, dict):
            raise ValueError("Unexpected Claude event")
        identity = message.get("model")
        if kind == "assistant" and isinstance(identity, str) and identity.strip() not in ("", "<synthetic>", "unknown"):
            model = identity
        if message.get("stop_reason") not in (None, "tool_use", "end_turn", "stop_sequence"):
            raise ValueError("Unsuccessful Claude message")
        parts = message.get("content", [])
        if not isinstance(parts, list):
            raise ValueError("Malformed Claude message")
        for part in parts:
            tag = part.get("type") if isinstance(part, dict) else None
            if tag in ("text", "thinking", "redacted_thinking"):
                continue
            if kind == "assistant" and tag == "tool_use":
                name, token = part.get("name"), part.get("id")
                if name != "StructuredOutput" and (not read_tool or name != read_tool):
                    raise ValueError("Model used a tool outside the placement decision")
                if (pending or formatted or not isinstance(token, str) or not token or token in seen
                        or not isinstance(part.get("input"), dict)):
                    raise ValueError("Invalid Claude placement call")
                if name == "StructuredOutput":
                    if read_tool and read is None:
                        raise ValueError("Output preceded the placement read")
                    formatted = True
                elif read is not None:
                    raise ValueError("Repeated Claude placement read")
                seen.add(token)
                pending = (token, name, part["input"])
            elif kind == "user" and tag == "tool_result":
                if not pending or part.get("tool_use_id") != pending[0] or part.get("is_error", False) is not False:
                    raise ValueError("Unmatched or unsuccessful Claude tool response")
                if pending[1] == read_tool:
                    read = (pending[2], part.get("content"))
                pending = None
            else:
                raise ValueError("Unexpected Claude placement content")
    if (not model or pending or (read_tool and read is None) or final is None
            or final.get("subtype") != "success" or final.get("is_error") is not False
            or final.get("stop_reason") not in (None, "end_turn", "stop_sequence")):
        raise ValueError("Claude did not complete an identified placement decision")
    return final, read, model
