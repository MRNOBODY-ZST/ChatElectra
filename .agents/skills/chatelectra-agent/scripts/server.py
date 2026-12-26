"""Stdio entry point owned by the MCP client. No CLI or desktop process."""
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'companion'))
import online_mcp as mcp

PORT = 18766
KEY = Path.home() / '.chatelectra' / 'agent.key'


def sign(key, data):
    return hmac.digest(key, data.encode(), 'sha256').hex()


class SignedSocket:
    def __init__(self, ws, key, challenge):
        self.ws, self.key, self.challenge = ws, key, challenge

    def send(self, payload):
        self.ws.send(json.dumps({'payload': payload, 'proof': sign(self.key, self.challenge + payload)}))

    def close(self):
        self.ws.close()


class AgentBridge(mcp.Bridge):
    def pair(self):
        if self.server is None:
            try:
                from websockets.sync.server import serve
            except ImportError as exc:
                raise ValueError('需要 python -m pip install "websockets>=15,<18"') from exc
            try:
                self.server = serve(self.accept, '127.0.0.1', PORT, max_size=16 * 1024**2,
                                    close_timeout=1, open_timeout=5, compression=None,
                                    origins=['https://pro.lceda.cn', 'https://client', None])
            except OSError as exc:
                raise ValueError('18766 已占用，请使用持有连接的 Agent 会话，勿重复启动') from exc
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return {'port': PORT, 'configured': KEY.is_file(), 'autoConnect': True}

    def sessions(self):
        return {**self.pair(), **super().sessions()}

    def accept(self, ws):
        from websockets.exceptions import ConnectionClosed
        if ws.request.path != '/agent' or not KEY.is_file():
            return
        session = secrets.token_hex(16)
        window = None
        try:
            key = KEY.read_bytes()
            if len(key) != 64:
                return
            nonce = secrets.token_hex(32)
            ws.send(json.dumps({'nonce': nonce}))
            hello = json.loads(ws.recv(timeout=5))
            write = hello['write']
            if type(write) is not bool or len(hello['salt']) != 32:
                return
            challenge = nonce + hello['salt'] + str(int(write))
            if not secrets.compare_digest(hello['proof'], sign(key, 'client' + challenge)):
                return
            window = mcp.Window(SignedSocket(ws, key, challenge), write, hello['methods'])
            ws.send(json.dumps({'proof': sign(key, 'server' + challenge)}))
            with self.lock:
                self.windows[session] = window
            for message in ws:
                reply = json.loads(message)
                if reply == {'ping': True}:
                    ws.send('{"pong":true}')
                    continue
                if not isinstance(reply, dict) or reply.get('id') != window.sequence or window.replies.full():
                    break
                window.replies.put_nowait(reply)
        except (ValueError, KeyError, TypeError, TimeoutError, EOFError, ConnectionClosed, OSError):
            return
        finally:
            with self.lock:
                self.windows.pop(session, None)
            if window and not window.replies.full():
                window.replies.put_nowait(None)


def main():
    descriptions = {
        'online_pair': '检查本机 Agent 监听状态。服务自动启动，插件自动连接。',
        'online_sessions': '列出自动连接的 EDA 窗口、权限及方法。写入需目标窗口选择允许本次连接操作工程。',
        'online_call': '按会话调用方法。apiSearch 的 args 为 {query,offset}。apiCall 的 args 为 '
                       '{path,args:[位置参数],requestId,projectId,documentId}。只调用查询结果中可用的路径。'
                       '写操作须有任务授权且 write=true，先核工程及文档 UUID。建在线工程用 '
                       'dmt_Project.createProject，核对 verified 和 projectId。未确认先查工程，禁止盲重试。',
    }
    for tool in mcp.TOOLS:
        tool['description'] = descriptions[tool['name']]
        if tool['name'] == 'online_call':
            tool['inputSchema']['properties']['args']['description'] = '按对应方法签名传入对象'
    bridge = AgentBridge()
    db = sqlite3.connect(':memory:')
    try:
        try:
            bridge.pair()
        except ValueError as exc:
            print(exc, file=sys.stderr)
        for line in sys.stdin.buffer:
            try:
                response = mcp.dispatch(bridge, db, json.loads(line), True)
            except (ValueError, RecursionError):
                response = mcp.kb.error(None, -32700, 'Parse error')
            if response is not None:
                info = response.get('result', {}).get('serverInfo')
                if info:
                    info.update(name='chatelectra-online', version='0.11.0')
                print(json.dumps(response), flush=True)
    finally:
        bridge.close()
        db.close()


if __name__ == '__main__':
    main()
