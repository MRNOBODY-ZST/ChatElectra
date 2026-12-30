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

import write_receipts

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "knowledge"))
import mcp_server as kb

COPY_METHODS = ("applyPlacementCopy", "applyEcoRouteCopy", "applyLengthTuneCopy", "routePathCopy", "routePathsCopy")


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
            if (not reply or reply.get("id") != window.sequence
                    or ("data" not in reply and "error" not in reply)):
                raise ValueError("连接中断或响应错序")
        except Exception as exc:
            # Do not allow a second call while the socket handler is still closing.
            with self.lock:
                self.windows.pop(session, None)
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
    {"name": "online_pair", "description": "本机开启回环监听并生成 120 秒内有效的一次性配对码，旧的未用码失效。请用户在目标 EDA 窗口选择只读或允许写副本并输入配对码。过期后重新配对。",
     "inputSchema": kb.object_schema({})},
    {"name": "online_sessions", "description": "只读列出本服务已配对窗口的 session、write 权限和 methods。方法参数按 [名称,类型,说明,是否必填] 给出。列表为空时先 online_pair。传 methods 只取指定签名，空数组仅列名称。省略返回全部。",
     "inputSchema": kb.object_schema({
         "session": {**kb.string("仅看此前确认的一个窗口，失效后请重新列举"), "minLength": 1},
         "methods": {"type": "array", "uniqueItems": True, "items": {"type":"string","minLength":1},
                     "description": "精确方法名。[] 仅列 availableMethods，不返回签名。"}
     })},
    {"name": "online_call", "description": "按 online_sessions 返回的方法和权限调用配对窗口。先用 bridgeInfo、listProjectBoards 核工程，用 openProjectBoard 激活目标并用 inspectBoard 核 PCB UUID。定位和带 region 的截图会改变视口。布局和 ECO 先预览，写入须明确授权、write=true、源 boardId 和独立 requestId。applyPlacementCopy、applyEcoRouteCopy、routePathCopy、routePathsCopy 会创建副本并尝试保存。失败、超时或回执不全时先核工程和已有副本，勿自动重发。完成后另查飞线和 DRC。",
     "inputSchema": kb.object_schema({"session": kb.string("online_sessions 返回的会话"),
                                      "method": kb.string("已开放的方法名"),
                                      "args": {"type": "object", "description":"按方法声明传参。PCB 坐标、范围和线宽用 mil，旋转用度。布局和 ECO 写入使用同会话的 previewId，单网用 routePathCopy，多网用 routePathsCopy 的 2–3 条不同网路径。"}}, ["session", "method"])},
]


def route_confirmed(method, args, data):
    batch = method == "routePathsCopy"
    if (("paths" in data) != batch or data.get("operation") is not None or not write_receipts.completed(data)
            or data["sourceBoardId"] != args.get("boardId") or data["requestId"] != args.get("requestId")
            or data.get("copyScope", "pcb-only") != args.get("copyScope", "pcb-only")):
        return False
    # Online path tools take ordered points directly, with no planner or net reordering.
    paths, expected = (data["paths"], args.get("paths")) if batch else ([data], [args])
    if not isinstance(expected, list) or len(expected) != len(paths):
        return False
    for path, target in zip(paths, expected):
        if not isinstance(target, dict) or any(path[k] != target.get(k) for k in ("net", "layer", "widthMil")):
            return False
        points, segments = target.get("points"), path["segments"]
        if (not isinstance(points, list) or len(points) != len(segments) + 1
                or any(s["start"] != points[i] or s["end"] != points[i+1] for i, s in enumerate(segments))):
            return False
    return True


def length_tune_confirmed(args, data):
    # The Agent binds a preview to projectId + documentId, not boardId.
    # A saved copy may still be partial if the final canvas readback failed.
    if any(not write_receipts.named(args.get(k)) or data.get(k) != args[k]
           for k in ("projectId", "documentId", "requestId", "previewId")):
        return False
    removed, created = data.get("removedIds"), data.get("createdIds")
    before, after, added = data.get("drcBefore"), data.get("drcAfter"), data.get("newViolations")
    return (write_receipts.named(data.get("copyId")) and data["copyId"] != args["documentId"]
            and data.get("saved") is True and data.get("geometryVerified") is True
            and write_receipts.distinct_ids(removed) and len(removed) in (1, 2)
            and write_receipts.distinct_ids(created) and len(created) > len(removed)
            and all(type(n) is int for n in (before, after, added))
            and 0 <= after <= before and added == 0)


def copy_confirmed(method, args, data):
    if not isinstance(data, dict) or not isinstance(args, dict) or data.get("error") or data.get("state") != "completed":
        return False
    if method in ("routePathCopy", "routePathsCopy"):
        return route_confirmed(method, args, data)
    if method == "applyLengthTuneCopy":
        return length_tune_confirmed(args, data)
    if any(not write_receipts.named(args.get(k)) or data.get(k) != args[k]
           for k in ("requestId", "boardId", "previewId")):
        return False
    copy_id = data.get("copyBoardId" if method == "applyPlacementCopy" else "copyId")
    if not write_receipts.named(copy_id) or copy_id == args["boardId"]:
        return False
    if method == "applyPlacementCopy":
        # Placement sets verified after save and has no saved or geometryVerified fields.
        moves, confirmed = data.get("moves"), data.get("confirmedIds")
        return (data.get("verified") is True and data.get("saved", True) is True
                and write_receipts.distinct_ids(confirmed) and isinstance(moves, list)
                and all(isinstance(m, dict) for m in moves) and [m.get("id") for m in moves] == confirmed)
    return (method == "applyEcoRouteCopy" and data.get("saved") is True
            and data.get("geometryVerified") is True and data.get("protectedRecordsVerified") is True
            and write_receipts.distinct_ids(data.get("removedIds")))


def session_view(bridge, options):
    """Filter locally, including with an already running legacy hub. Never persist a window ID."""
    if options.keys() - {"methods", "session"}:
        raise ValueError("online_sessions 仅接受 session 和 methods")
    if "session" in options and not write_receipts.named(options["session"]):
        raise ValueError("session 须为非空窗口标识")
    names = options.get("methods")
    if "methods" in options and (not isinstance(names, list) or not all(map(write_receipts.named, names))
                                 or len(set(names)) != len(names)):
        raise ValueError("methods 须为不重复的方法名数组")
    listing = bridge.sessions()
    if not options:
        return listing
    windows = []
    for window in listing["sessions"]:
        if "session" in options and window["session"] != options["session"]:
            continue
        if names is None:
            windows.append(window)
            continue
        available = [item["name"] for item in window["methods"]]
        windows.append({**window, "availableMethods": available,
                        "methods": [item for item in window["methods"] if item["name"] in names],
                        "unavailableMethods": [name for name in names if name not in available]})
    if "session" in options and len(windows) != 1:
        raise ValueError("目标窗口失效或不唯一，重新调用 online_sessions({methods:[]}) 核对")
    return {**listing, "sessions": windows}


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
        arguments = params.get("arguments", {})
        if not isinstance(arguments, dict):
            raise ValueError("arguments 须为对象")
        if name == "online_sessions":
            data = session_view(bridge, arguments)
        elif name == "online_pair" and not arguments:
            data = bridge.pair()
        elif name == "online_call":
            if (arguments.keys() - {"session", "method", "args"}
                    or not all(write_receipts.named(arguments.get(k)) for k in ("session", "method"))
                    or not isinstance(arguments.get("args", {}), dict)):
                raise ValueError("需要 session、method 和可选对象 args，先按方法名查询 online_sessions")
            data = bridge.call(**arguments)
        else:
            raise ValueError("工具名或参数不匹配，请核对 tools/list")
        content = []
        method = arguments["method"] if name == "online_call" else None
        if method in ("captureBoard", "captureCanvas"):
            image = data["image"]
            data = {k:v for k,v in data.items() if k != "image"}
            content.append({"type": "image", "mimeType": image["mimeType"], "data": image["base64"]})
        content.insert(0, {"type": "text", "text": json.dumps(data, ensure_ascii=False, separators=(",", ":"))})
        response["result"] = {"content": content}
        if method in COPY_METHODS and not copy_confirmed(method, arguments.get("args"), data):
            response["result"]["isError"] = True
            content.append({"type":"text", "text":"未确认副本写入完成。请核对工程、已有副本和本次 requestId，勿自动重发。"})
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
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
