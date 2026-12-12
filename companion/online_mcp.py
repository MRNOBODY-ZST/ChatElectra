"""Local MCP stdio service. Each client owns a loopback port and paired EDA windows."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from queue import Queue
import secrets
import sqlite3
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "knowledge"))
import mcp_server as kb


@dataclass
class Window:
    socket: object
    write: bool
    methods: list
    sequence: int = 0
    replies: Queue = field(default_factory=lambda: Queue(maxsize=1))


class Bridge:
    def __init__(self):
        self.server = None
        self.pending = None
        self.windows = {}
        self.lock = threading.Lock()

    def pair(self):
        if self.server is None:
            try:
                from websockets.sync.server import serve
            except ImportError as exc:
                raise ValueError('请安装 python -m pip install "websockets>=15,<18"') from exc
            self.server = serve(self.accept, "127.0.0.1", 0, max_size=16 * 1024**2,
                                close_timeout=1, open_timeout=5, compression=None)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
        key = secrets.token_hex(16)
        with self.lock:
            self.pending = (key, time.monotonic() + 120)
        return {"code": f"{self.server.socket.getsockname()[1]}:{key}", "expiresInSeconds": 120,
                "instructions": "在目标窗口的 ChatElectra 菜单选择连接本机 MCP，粘贴此一次性配对码。"}

    def accept(self, ws):
        from websockets.exceptions import ConnectionClosed
        if ws.request.path != "/chat-electra":
            return
        session = secrets.token_hex(16)
        window = None
        try:
            proof = json.loads(ws.recv(timeout=5))["proof"]
            with self.lock:
                if not self.pending:
                    return
                key, expiry = self.pending
                expected = sha256(("plugin:" + key).encode()).hexdigest()
                if time.monotonic() >= expiry or not secrets.compare_digest(expected, proof):
                    return
                self.pending = None
            ws.send(json.dumps({"proof": sha256(("server:" + key).encode()).hexdigest()}))
            hello = json.loads(ws.recv(timeout=5))
            if type(hello["write"]) is not bool or not isinstance(hello["methods"], list):
                return
            window = Window(ws, hello["write"], hello["methods"])
            with self.lock:
                self.windows[session] = window
            for message in ws:
                reply = json.loads(message)
                if not isinstance(reply, dict) or reply.get("id") != window.sequence or window.replies.full():
                    break
                window.replies.put_nowait(reply)
        except (ValueError, KeyError, TypeError, TimeoutError, EOFError, ConnectionClosed):
            return
        finally:
            with self.lock:
                self.windows.pop(session, None)
            if window and not window.replies.full():
                window.replies.put_nowait(None)

    def sessions(self):
        with self.lock:
            return {"sessions": [{"session": sid, "write": w.write, "methods": w.methods}
                                 for sid, w in self.windows.items()]}

    def call(self, session, method, args=None):
        with self.lock:
            window = self.windows.get(session)
        if not window:
            raise ValueError("会话已断开或不存在，请重新配对")
        if method not in {item["name"] for item in window.methods}:
            raise ValueError("方法未开放，请核对 online_sessions 和副本写入权限")
        if args is not None and not isinstance(args, dict):
            raise ValueError("args 必须为对象")
        window.sequence += 1
        try:
            window.socket.send(json.dumps({"id": window.sequence, "method": method, "args": args or {}}))
            reply = window.replies.get(timeout=180)
            if not reply or reply.get("id") != window.sequence:
                raise ValueError("连接中断或响应错序")
        except Exception as exc:
            window.socket.close()
            raise ValueError("连接中断或超时，结果未知。请核对工程，勿自动重试写入。") from exc
        if "error" in reply:
            raise ValueError(reply["error"])
        return reply["data"]

    def close(self):
        if self.server:
            self.server.shutdown()
            with self.lock:
                windows = list(self.windows.values())
            for window in windows:
                window.socket.close()


TOOLS = [
    {"name": "online_pair", "description": "创建本机一次性配对码，交给用户在目标 EDA 窗口输入。旧的未用码失效。",
     "inputSchema": kb.object_schema({})},
    {"name": "online_sessions", "description": "列出已配对的窗口、权限和方法参数 [名称,类型,说明,是否必填]。",
     "inputSchema": kb.object_schema({})},
    {"name": "online_call", "description": "调用配对窗口的 ChatElectra 方法。先 bridgeInfo、listProjectBoards，再 openProjectBoard、inspectBoard。写副本须明确授权、绑定板号和 requestId。",
     "inputSchema": kb.object_schema({"session": kb.string("online_sessions 返回的会话"),
                                      "method": kb.string("已开放的方法名"),
                                      "args": {"type": "object"}}, ["session", "method"])},
]


def dispatch(bridge, db, request, board_only=False):
    params = request.get("params") if isinstance(request, dict) else None
    if not isinstance(request, dict) or request.get("method") != "tools/call" or not isinstance(params, dict):
        response = kb.dispatch(db, request)
        if response and "result" in response:
            if request["method"] == "initialize":
                response["result"]["serverInfo"] = {"name": "chatelectra-online", "version": "0.9.0"}
            if request["method"] == "tools/list":
                response["result"]["tools"] = TOOLS + ([] if board_only else kb.tool_list())
        return response
    if "id" not in request:
        return None
    name = params.get("name")
    if not board_only and isinstance(name, str) and name in kb.TOOLS:
        return kb.dispatch(db, request)
    response = {"jsonrpc": "2.0", "id": request["id"]}
    try:
        if request.get("jsonrpc") != "2.0":
            raise ValueError("Invalid JSON-RPC")
        action = {"online_pair": bridge.pair, "online_sessions": bridge.sessions, "online_call": bridge.call}[name]
        arguments = params.get("arguments", {})
        data = action(**arguments)
        content = []
        if name == "online_call" and arguments["method"] == "captureBoard":
            image = data.pop("image")
            content.append({"type": "image", "mimeType": image["mimeType"], "data": image["base64"]})
        content.insert(0, {"type": "text", "text": json.dumps(data, ensure_ascii=False)})
        response["result"] = {"content": content}
    except (ValueError, KeyError, TypeError, OSError) as exc:
        response["result"] = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    return response


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--board-only"]):
        raise SystemExit("usage: online_mcp.py [--board-only]")
    bridge = Bridge()
    db = sqlite3.connect(":memory:")
    try:
        for line in sys.stdin.buffer:
            try:
                response = dispatch(bridge, db, json.loads(line), len(sys.argv) == 2)
            except (ValueError, RecursionError):
                response = kb.error(None, -32700, "Parse error")
            if response is not None:
                print(json.dumps(response), flush=True)
    finally:
        bridge.close()
        db.close()
