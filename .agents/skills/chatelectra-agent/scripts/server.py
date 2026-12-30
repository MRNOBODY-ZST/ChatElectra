"""Per-client stdio MCP front end and the shared, loopback-only EDA listener."""
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'companion'))
import online_mcp as mcp
import native_copy
import agent_hub

PORT = 18766
VERSION = '0.16.0'
KEY = Path.home() / '.chatelectra' / 'agent.key'


def sign(key, data):
    return hmac.digest(key, data.encode(), 'sha256').hex()


class SignedSocket:
    def __init__(self, ws, key, challenge):
        self.ws, self.key, self.challenge = ws, key, challenge
        self.turn = threading.Lock()

    def send(self, payload):
        self.ws.send(json.dumps({'payload': payload, 'proof': sign(self.key, self.challenge + payload)}))

    def close(self):
        self.ws.close()


class AgentBridge(mcp.Bridge):
    def call(self, session, method, args=None, *, caller):
        with self.lock:
            window = self.windows.get(session)
        if not window:
            raise ValueError('会话已断开或不存在，请重新查询 online_sessions')
        # A plugin has one sequence and one reply slot. Never hold the windows
        # registry lock while waiting for another client, or for the editor.
        if not window.socket.turn.acquire(timeout=5):
            raise ValueError('目标窗口仍在执行其他请求，本次未下发')
        try:
            with self.lock:
                if self.windows.get(session) is not window or caller.close_code is not None:
                    raise ValueError('调用者或窗口已断开，本次未下发')
            return self._invoke(session, method, args)
        finally:
            window.socket.turn.release()

    def _invoke(self, session, method, args):
        if method in ('nativePrepare', 'nativeCompare'):
            if not isinstance(args, dict):
                raise ValueError('需要 source、sourceId、projectId、documentId')
            target = {k: args[k] for k in ('projectId', 'documentId')}
            snapshot = super().call(session, 'nativeSnapshot', target)
            if any(snapshot[k] != v for k,v in target.items()):
                raise ValueError('快照目标不符')
            prepared = native_copy.prepare(args['source'], snapshot, args['sourceId'])
            if method == 'nativeCompare':
                return {**target, 'sha256': snapshot['sha256'],
                        **native_copy.compare(prepared['source'], snapshot['source'])}
            return prepared
        return super().call(session, method, args)

    def pair(self):
        return {'port': self.server.socket.getsockname()[1], 'configured': True,
                'autoConnect': True, 'serverVersion': VERSION, 'multiAgent': True}

    def sessions(self):
        result = {**self.pair(), **super().sessions()}
        for session in result['sessions']:
            if any(m['name'] == 'nativeSnapshot' for m in session['methods']):
                session['methods'] = [*session['methods'], *(
                    {'name': name, 'description': description,
                     'params': [[key, 'string', label, True] for key, label in (
                         ('source', '源文件全文'), ('sourceId', '源文档 UUID'),
                         ('projectId', '目标工程 UUID'), ('documentId', '目标文档 UUID'))]}
                    for name, description in (
                        ('nativePrepare', '只读生成保留目标身份的单文档画布'),
                        ('nativeCompare', '只读对比画布记录，不包含库和元数据')))]
        return result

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
            if (type(write) is not bool or len(hello['salt']) != 32
                    or not isinstance(hello['methods'], list)
                    or not all(isinstance(m, dict) and isinstance(m.get('name'), str)
                               for m in hello['methods'])):
                return
            challenge = nonce + hello['salt'] + str(int(write))
            if not secrets.compare_digest(hello['proof'], sign(key, 'client' + challenge)):
                return
            window = mcp.Window(SignedSocket(ws, key, challenge), write, hello['methods'])
            ws.send(json.dumps({'proof': sign(key, 'server' + challenge), 'canvasImages': True}))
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
        'online_pair': '检查共享本机 Agent 服务。服务自动启动，插件自动连接。',
        'online_sessions': '按窗口查权限和可用方法。传 methods:[] 只列名称，传方法名数组取对应签名，可用 session 限定窗口。'
                           '省略参数返回全部。空列表先查插件连接，切换工程后重新核对。',
        'online_call': '只调用目标窗口已公布的方法。按 online_sessions 签名传 args。看图用 captureCanvas，查 SDK 用 apiSearch。'
                       '切页核目标，runEditorCommand 另传唯一 requestId，编辑操作核 confirm 和派发后的实际效果。'
                       '布局、改线、调长先预览，写前核任务授权、write=true、工程、文档和 requestId。'
                       '回执不全或超时先查工程及副本，勿自动重发。保存后独立重开核查连通与 DRC。',
    }
    for tool in mcp.TOOLS:
        tool['description'] = descriptions[tool['name']]
        if tool['name'] == 'online_call':
            tool['inputSchema']['properties']['args']['description'] = '按方法签名传对象。PCB 坐标用 mil、旋转用度。apiCall 先查路径和权限，args.args 为位置参数数组。'
    bridge = agent_hub.Client(Path(__file__).resolve(), PORT, KEY, VERSION)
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
                    info.update(name='chatelectra-online', version=VERSION)
                print(json.dumps(response), flush=True)
    finally:
        bridge.close()
        db.close()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--hub':
        agent_hub.serve(AgentBridge(), int(sys.argv[2]), KEY)
    else:
        main()
