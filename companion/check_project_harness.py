"""Check an installed project's native Codex and Claude discovery without calling a model or EDA."""
import argparse
from contextlib import contextmanager, suppress
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "http://127.0.0.1:9"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def executable(name):
    found = shutil.which(name)
    if not found:
        raise ValueError(f"{name} CLI is not on PATH")
    launcher = Path(found)
    if name == "codex" and os.name == "nt" and launcher.suffix.lower() == ".cmd":
        # Avoid an extra npm shim process holding stdio open after the app server exits.
        binaries = list((launcher.parent / "node_modules").glob("@openai/codex/node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"))
        if len(binaries) == 1:
            launcher = binaries[0]
    return str(launcher)


def isolated_env(root, project):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("CODEX_", "CLAUDE", "OPENAI_", "ANTHROPIC_", "CHATELECTRA_"))}
    profile = root / "disposable profile"
    profile.mkdir()
    codex_dir = profile / ".codex"
    codex_dir.mkdir()
    (profile / ".claude").mkdir()
    scratch = root / "temporary files"
    scratch.mkdir()
    # Trust only the generated fixture in this throwaway Codex configuration.
    (codex_dir / "config.toml").write_text(f'[projects.{json.dumps(str(project), ensure_ascii=False)}]\n'
                                          'trust_level = "trusted"\n[analytics]\nenabled = false\n', encoding="utf8")
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env[name] = env[name.lower()] = LOOPBACK
    env.update({"HOME": str(profile), "USERPROFILE": str(profile), "CODEX_HOME": str(codex_dir),
                "CLAUDE_CONFIG_DIR": str(profile / ".claude"), "LOCALAPPDATA": str(root / "local"),
                "APPDATA": str(root / "roaming"), "TMP": str(scratch), "TEMP": str(scratch), "TMPDIR": str(scratch),
                "XDG_CACHE_HOME": str(root / "cache"), "XDG_DATA_HOME": str(root / "data"),
                "XDG_CONFIG_HOME": str(root / "config"), "CHATELECTRA_KB_LIBRARY": str(root / "notes.sqlite3"),
                "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
                "OPENAI_BASE_URL": LOOPBACK + "/v1", "ANTHROPIC_BASE_URL": LOOPBACK,
                "OPENAI_API_KEY": "offline-discovery", "ANTHROPIC_API_KEY": "offline-discovery",
                "GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "DISABLE_AUTOUPDATER": "1", "DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf8"})
    return env


@contextmanager
def protocol_client(command, project, env):
    child = subprocess.Popen(command, cwd=project, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, encoding="utf8")
    lines = queue.Queue()

    def read_stream():
        try:
            with child.stdout:
                for line in child.stdout:
                    lines.put(line)
        finally:
            lines.put(None)

    reader = threading.Thread(target=read_stream, daemon=True)
    reader.start()

    def send(request, reply=None):
        child.stdin.write(json.dumps(request) + "\n")
        child.stdin.flush()
        if reply is None:
            return
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                line = lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                raise RuntimeError("Harness exited before the discovery response")
            event = json.loads(line)
            if reply(event):
                return event
        raise TimeoutError("Harness discovery request timed out")

    try:
        yield send
    finally:
        with suppress(BrokenPipeError):
            child.stdin.close()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
        reader.join(timeout=3)


def run(command, project, env):
    completed = subprocess.run(command, cwd=project, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, encoding="utf8", timeout=30)
    require(completed.returncode == 0, f"{Path(command[0]).name} exited {completed.returncode}: {completed.stderr[-500:].strip()}")
    return completed.stdout.strip()


def check_codex(cli, project, env, expected):
    version = run([cli, "--version"], project, env)
    servers = {"lceda": ["--mcp", "stdio"],
               "chatelectra_knowledge": [str(ROOT / "knowledge/mcp_server.py")],
               "chatelectra_workbench": [str(ROOT / "companion/workbench_mcp.py")]}
    for name, args in servers.items():
        entry = json.loads(run([cli, "mcp", "get", name, "--json"], project, env))
        transport = entry["transport"]
        require(entry["name"] == name and entry["enabled"] and transport["type"] == "stdio"
                and Path(transport["command"]).resolve() == Path(sys.executable).resolve() and transport["args"] == args,
                "Unexpected Codex MCP configuration for " + name)
    with protocol_client([cli, "app-server", "--listen", "stdio://"], project, env) as send:
        init = send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "chatelectra_discovery",
                    "title": "ChatElectra", "version": "1"}, "capabilities": {"experimentalApi": True}}},
                    lambda event: event.get("id") == 1)
        require("result" in init, "Codex rejected initialize")
        send({"method": "initialized"})
        event = send({"id": 2, "method": "skills/list", "params": {"cwds": [str(project)], "forceReload": True}},
                     lambda event: event.get("id") == 2)
    pages = [page for page in event["result"]["data"] if Path(page["cwd"]).resolve() == project]
    require(len(pages) == 1 and not pages[0]["errors"], "Codex did not return a clean skills page for the fixture")
    actual = {s["name"] for s in pages[0]["skills"] if s["scope"] == "repo" and s["enabled"]
              and Path(s["path"]).resolve() == project / ".agents/skills" / s["name"] / "SKILL.md"}
    require(actual == expected, "Codex skill list differs from installed project entries")
    return {"version": version, "configuredMcp": list(servers), "projectSkills": sorted(actual)}


def check_claude(cli, project, env, expected):
    version = run([cli, "--version"], project, env)
    config = project / ".mcp.json"
    document = json.loads(config.read_bytes())
    lceda = document["mcpServers"].pop("lceda")
    require(lceda["type"] == "stdio" and Path(lceda["command"]).resolve() == Path(sys.executable).resolve()
            and lceda["args"] == ["--mcp", "stdio"], "Unexpected Claude LCEDA stdio configuration")
    required_tools = {"chatelectra_knowledge": "kb_search", "chatelectra_workbench": "inspect_route_net"}
    require(set(document["mcpServers"]) == set(required_tools), "Unexpected fixture MCP server")
    config.write_text(json.dumps(document), encoding="utf8")
    (project / ".claude/settings.local.json").write_text(json.dumps({"enabledMcpjsonServers": list(required_tools)}), encoding="utf8")
    args = [cli, "-p", "--verbose", "--input-format", "stream-json", "--output-format", "stream-json",
            "--no-session-persistence", "--setting-sources", "project,local"]
    with protocol_client(args, project, env) as send:
        def control(identifier, subtype):
            request = {"type": "control_request", "request_id": identifier, "request": {"subtype": subtype}}
            event = send(request, lambda e: e.get("type") == "control_response" and e["response"].get("request_id") == identifier)
            require(event["response"]["subtype"] == "success", "Claude rejected " + subtype)
            return event["response"]["response"]

        # initialize also reports account details. Retain only the registered project commands.
        commands = {c["name"] for c in control("init", "initialize")["commands"]}
        require(expected <= commands, "Claude did not discover all project skills")
        deadline = time.monotonic() + 25
        attempt = 0
        while True:
            attempt += 1
            states = {s["name"]: s for s in control(str(attempt), "mcp_status")["mcpServers"]}
            require(set(states) <= set(required_tools), "Claude discovered an unexpected MCP server")
            if all(states.get(name, {}).get("status") == "connected" for name in required_tools):
                break
            require(time.monotonic() < deadline, "Claude did not connect to both local MCP servers")
            time.sleep(0.25)
        tools = {name: sorted(t["name"] for t in state["tools"]) for name, state in states.items()}
        require(all(token in tools[name] for name, token in required_tools.items()), "Claude MCP tool lists differ")
    return {"version": version, "connectedMcpTools": tools, "projectSkills": sorted(expected)}


def check():
    codex, claude = executable("codex"), executable("claude")
    temp = tempfile.TemporaryDirectory(prefix="ChatElectra harness ")
    try:
        root = Path(temp.name).resolve()
        project = root / "PCB project with spaces"
        require(not project.is_relative_to(ROOT), "Use a temporary directory outside the ChatElectra checkout")
        project.mkdir()
        env = isolated_env(root, project)
        run([sys.executable, "-B", str(ROOT / "companion/project.py"), "install", str(project), "--lceda", sys.executable], project, env)
        expected = {s.parent.name for s in (ROOT / ".agents/skills").glob("*/SKILL.md")}
        require(expected, "No distributed ChatElectra skills found")
        return {"status": "passed", "codex": check_codex(codex, project, env, expected),
                "claude": check_claude(claude, project, env, expected), "modelTurns": 0, "edaStarted": False}
    finally:
        # A just-exited Windows MCP helper can briefly retain its working directory.
        deadline = time.monotonic() + 8
        while True:
            try:
                temp.cleanup()
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        print(json.dumps(check(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + "\n")
