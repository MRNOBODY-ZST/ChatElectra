"""Run an evaluation harness and check its single-turn Codex evidence."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys


def startup_notice(event):
    """Codex CLI 0.180 reports host startup warnings as completed error items."""
    item = event.get("item")
    return (event.get("type") == "item.completed" and isinstance(item, dict)
            and set(item) <= {"type", "severity", "id", "message"}
            and item.get("type") == "error" and item.get("severity") == "warning"
            and isinstance(item.get("message"), str)
            and item["message"].startswith("clamping Interrupt hook timeout to "))


def codex_turn(events, allowed=(), *, output=None, allow_failed=False):
    """Validate a CLI JSONL turn before grading. Return MCP calls, final text and terminal event.

    Some CLI versions report completed items without a start. If a start is
    present, its tool and arguments must match. A grader may opt in to examining
    a failed call (e.g. an explicit approval denial), never a failed turn.
    """
    pending, finished, calls = {}, set(), []
    started = thread = saw_item = False
    terminal = text = None
    for event in events:
        if not isinstance(event, dict) or terminal is not None or event.get("error") is not None:
            raise ValueError("Invalid or trailing Codex event")
        kind = event.get("type")
        if kind == "thread.started" and not (thread or started or saw_item):
            thread = True
            continue
        if thread and not (started or saw_item) and startup_notice(event):
            continue
        if kind == "turn.started" and not (started or saw_item):
            started = True
            continue
        if kind == "turn.completed" and event.get("status") in (None, "completed"):
            terminal = event
            continue
        item = event.get("item")
        if kind not in ("item.started", "item.updated", "item.completed") or not isinstance(item, dict):
            raise ValueError("Failed or unexpected Codex event")
        saw_item = True
        if item.get("type") in ("agent_message", "reasoning", "todo_list"):
            if item.get("error") is not None or item.get("status") in ("failed", "cancelled", "canceled", "incomplete"):
                raise ValueError("Failed Codex item")
            if item["type"] == "agent_message" and kind == "item.completed":
                text = item.get("text") if not pending else None
            continue
        name = (item.get("server"), item.get("tool"))
        if item.get("type") != "mcp_tool_call" or not all(isinstance(s, str) for s in name) or name not in allowed:
            raise ValueError("Unexpected action in Codex turn")
        token, args = item.get("id"), item.get("arguments")
        if isinstance(args, str):
            args = json.loads(args)
        if not isinstance(token, str) or not token.strip() or token in finished or not isinstance(args, dict):
            raise ValueError("Invalid or duplicate MCP call")
        identity = (name, json.dumps(args, sort_keys=True, allow_nan=False))
        text = None  # The final answer must follow the last tool result.
        if kind == "item.completed":
            if pending.pop(token, identity) != identity:
                raise ValueError("Changed MCP call")
            result = item.get("result")
            if not allow_failed and (item.get("status") != "completed" or item.get("error") is not None
                                     or not isinstance(result, dict) or result.get("isError", False) is not False):
                raise ValueError("Unsuccessful MCP call")
            finished.add(token)
            calls.append(item)
        elif item.get("error") is not None or item.get("status") not in (None, "in_progress"):
            raise ValueError("Unexpected MCP call status")
        elif kind == "item.started" and token not in pending:
            pending[token] = identity
        elif kind != "item.updated" or pending.get(token) != identity:
            raise ValueError("Unmatched MCP call")
    if terminal is None or pending or not isinstance(text, str) or not text.strip():
        raise ValueError("Incomplete Codex turn, tool call or final message")
    if output is not None and text.strip() != output.read_text(encoding="utf-8").strip():
        raise ValueError("Final message and output file differ")
    return calls, text, terminal


def windows_job(process):
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("working_set_min", ctypes.c_size_t), ("working_set_max", ctypes.c_size_t),
                    ("process_limit", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                    ("memory_limits_and_peaks", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    set_info = kernel.SetInformationJobObject
    set_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    assign = kernel.AssignProcessToJobObject
    assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    job = create(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    # JobObjectExtendedLimitInformation / JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
    limits = ExtendedLimits()
    limits.basic.flags = 0x2000
    if not set_info(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)) or not assign(job, int(process._handle)):
        error = ctypes.WinError(ctypes.get_last_error())
        close(job)
        raise error
    return lambda: close(job)


def run_harness(command, prompt, cwd, timeout):
    windows = os.name == "nt"
    # The Windows worker waits for stdin before spawning any descendants. Attach
    # it to the private job before releasing that gate, including for .cmd files.
    args = [sys.executable, str(Path(__file__).resolve()), *command] if windows else command
    with subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf8", errors="replace", start_new_session=not windows,
                          creationflags=subprocess.CREATE_NO_WINDOW if windows else 0) as process:
        close = None
        try:
            if windows:
                try:
                    close = windows_job(process)
                except OSError:
                    process.kill()
                    raise
            out, err = process.communicate(prompt, timeout=timeout)
        except BaseException:
            if windows and close:
                close()
                close = None
            elif not windows:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.communicate()
            raise
        finally:
            if close:
                close()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command, output=out, stderr=err)
        return subprocess.CompletedProcess(command, process.returncode, out, err)


if __name__ == "__main__":
    data = sys.stdin.buffer.read()
    if not data:
        raise SystemExit("Missing evaluation prompt")
    raise SystemExit(subprocess.run(sys.argv[1:], input=data).returncode)
