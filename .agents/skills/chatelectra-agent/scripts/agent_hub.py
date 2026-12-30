"""Share one authenticated EDA listener among independent stdio clients."""
import hmac
import json
import secrets
import subprocess
import sys
import threading


HOST = '127.0.0.1'
PATH = '/mcp/v1'
LIMIT = 16 * 1024**2
OPTIONS = dict(close_timeout=1, open_timeout=3, compression=None)


def proof(key, role, challenge):
    # Use a distinct domain from both the EDA handshake and its signed calls.
    return hmac.digest(key, b'ChatElectra/mcp/v1/' + role + challenge, 'sha256')


class Channel:
    """One request in flight per stdio connection. Bind replies to that stream."""
    def __init__(self, ws, key, client):
        self.ws = ws
        self.seq = 0
        local = secrets.token_bytes(32)
        ws.send(local)
        remote = ws.recv(timeout=3)
        if not isinstance(remote, bytes) or len(remote) != 32:
            raise ValueError('无效的共享服务握手')
        nonce = remote + local if client else local + remote
        me, peer = (b'client', b'hub') if client else (b'hub', b'client')
        ws.send(proof(key, me, nonce))
        tag = ws.recv(timeout=3)
        if not isinstance(tag, bytes) or not hmac.compare_digest(tag, proof(key, peer, nonce)):
            raise ValueError('共享服务身份验证失败')
        self.key = proof(key, b'stream', nonce)

    def tag(self, body):
        self.seq += 1
        return hmac.digest(self.key, self.seq.to_bytes(8, 'big') + body, 'sha256')

    def send(self, value):
        body = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
        self.ws.send(self.tag(body) + body)

    def receive(self, timeout=None):
        frame = self.ws.recv(timeout=timeout)
        if not isinstance(frame, bytes) or not hmac.compare_digest(frame[:32], self.tag(frame[32:])):
            raise ValueError('无效的共享服务消息')
        return json.loads(frame[32:])


def serve(bridge, port, key_file):
    """The listener lifetime follows authenticated clients, not the first parent."""
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.server import serve as listen

    key = key_file.read_bytes()
    if len(key) != 64:
        return
    change = threading.Condition()
    members = set()
    started = stopping = False

    def accept(ws):
        nonlocal started
        if ws.request.path != PATH:
            return bridge.accept(ws)
        if 'Origin' in ws.request.headers:
            return
        try:
            channel = Channel(ws, key, client=False)
            with change:
                if stopping:
                    return
                members.add(ws)
                started = True
                change.notify()
            while True:
                request = channel.receive()
                if not isinstance(request, dict) or key_file.read_bytes() != key:
                    return
                try:
                    if request.get('op') == 'call':
                        result = bridge.call(request['session'], request['method'], request.get('args'), caller=ws)
                    elif request.get('op') == 'sessions':
                        result = bridge.sessions()
                    elif request.get('op') == 'pair':
                        result = bridge.pair()
                    else:
                        return
                    channel.send({'data': result})
                except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
                    channel.send({'error': str(exc)})
        except (ConnectionClosed, OSError, ValueError, RecursionError):
            return
        finally:
            with change:
                members.discard(ws)
                change.notify()

    try:
        bridge.server = listen(accept, HOST, port, max_size=LIMIT + 32, **OPTIONS,
                               origins=['https://pro.lceda.cn', 'https://client', None])
    except OSError:
        # Simultaneous launches may have elected a listener already. The
        # parent still has to authenticate it before sending a request.
        print(port, flush=True)
        return
    threading.Thread(target=bridge.server.serve_forever, daemon=True).start()
    print(bridge.server.socket.getsockname()[1], flush=True)
    with change:
        change.wait_for(lambda: started, timeout=10)
        change.wait_for(lambda: not members)
        stopping = True
    bridge.close()


class Client:
    def __init__(self, script, port, key_file, version):
        self.script, self.port = script, port
        self.key_file, self.version = key_file, version
        self.channel = None

    def _launch(self):
        # No inherited MCP pipes or console. An unsuccessful contender exits.
        process = subprocess.Popen(
            [sys.executable, '-B', str(self.script), '--hub', str(self.port)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), start_new_session=True)
        threading.Thread(target=process.wait, daemon=True).start()
        with process.stdout:
            ready = process.stdout.readline()
        if not ready.strip().isdigit() or not int(ready):
            raise ValueError('本机共享服务启动失败，请检查 Python 环境与本机密钥')
        self.port = int(ready)

    def _connect(self, key):
        from websockets.sync.client import connect

        def dial():
            return connect(f'ws://{HOST}:{self.port}{PATH}', proxy=None, **OPTIONS, max_size=LIMIT + 32)

        if self.port == 0:
            self._launch()
        try:
            ws = dial()
        except ConnectionRefusedError:
            self._launch()
            ws = dial()
        try:
            self.channel = Channel(ws, key, client=True)
        except Exception:
            ws.close()
            raise

    def _request(self, op, **args):
        try:
            from websockets.exceptions import WebSocketException
        except ImportError as exc:
            raise ValueError('需要 python -m pip install "websockets>=15,<18"') from exc
        if not self.key_file.is_file():
            self.close()
            if op == 'call':
                raise ValueError('未配置本机 Agent 密钥')
            info = dict(port=self.port, configured=False, autoConnect=True,
                        serverVersion=self.version, multiAgent=True)
            return dict(info, sessions=[]) if op == 'sessions' else info
        if self.channel is None or self.channel.ws.close_code is not None:
            try:
                self._connect(self.key_file.read_bytes())
            except (WebSocketException, OSError, EOFError, ValueError) as exc:
                raise ValueError(f'本机端口 {self.port} 无法建立共享连接，本次未下发。'
                                 '请重新加载持有端口的旧版 MCP，并核对本机密钥。') from exc
        try:
            self.channel.send(dict(op=op, **args))
            response = self.channel.receive(timeout=190)
        except (WebSocketException, OSError, EOFError, ValueError, RecursionError) as exc:
            self.close()
            # Reconnect only on a future, explicit call. A write may have run.
            raise ValueError('共享连接中断或超时，结果未知。请核对工程，勿自动重发写入。') from exc
        if 'error' in response:
            raise ValueError(response['error'])
        return response['data']

    def pair(self):
        return self._request('pair')

    def sessions(self):
        return self._request('sessions')

    def call(self, session, method, args=None):
        return self._request('call', session=session, method=method, args=args)

    def close(self):
        if self.channel:
            self.channel.ws.close()
            self.channel = None
