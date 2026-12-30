"""Exercise independent stdio clients against simulated private EDA windows."""
import hmac
import json
import os
from pathlib import Path
import queue
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

try:
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect
    from websockets.sync.server import serve
except ImportError:
    connect = None


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/chatelectra-agent/scripts"
START = "import sys, server; server.PORT = int(sys.argv[1]); server.main()"
KEY = b"ab" * 32


def sign(message):
    return hmac.digest(KEY, message.encode(), "sha256").hex()


class Agent:
    def __init__(self, test, port=0, key=KEY):
        test.assertNotEqual(port, 18766)
        home = test.enterContext(tempfile.TemporaryDirectory())
        config = Path(home) / ".chatelectra"
        config.mkdir()
        (config / "agent.key").write_bytes(key)
        self.proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "-c", START, str(port)], cwd=SCRIPTS,
            env=dict(os.environ, HOME=home, USERPROFILE=home, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        test.addCleanup(self.close)
        self.lines = queue.Queue()
        threading.Thread(target=self.read_lines, daemon=True).start()

    def read_lines(self):
        with self.proc.stdout as stream:
            for line in stream:
                self.lines.put(line)
        self.lines.put(None)

    def close(self):
        if self.proc.stdin.closed:
            return
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise
        if self.proc.returncode:
            raise AssertionError(f"stdio exited with {self.proc.returncode}")

    def kill(self):
        self.proc.kill()
        self.proc.wait(timeout=5)
        self.proc.stdin.close()

    def send(self, name, **arguments):
        # Reusing the same JSON-RPC ID across processes must never mix replies.
        request = {"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                   "params": {"name": name, "arguments": arguments}}
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()

    def result(self, error=False):
        line = self.lines.get(timeout=10)
        if not line:
            raise AssertionError("stdio closed before replying")
        reply = json.loads(line)
        if reply["id"] != 1 or reply["result"].get("isError", False) != error:
            raise AssertionError(line[:500])
        return reply["result"]["content"]

    def data(self):
        return json.loads(self.result()[0]["text"])

    def sessions(self):
        self.send("online_sessions")
        return self.data()


@unittest.skipUnless(connect, "requires websockets>=15,<18")
class AgentSharingTests(unittest.TestCase):
    def start(self, port=0):
        self.first = Agent(self, port)
        status = self.first.sessions()
        self.assertEqual(status["serverVersion"], "0.16.0")
        self.assertTrue(status["multiAgent"])
        self.assertTrue(status["configured"])
        self.assertEqual(status["sessions"], [])
        self.port = status["port"]
        self.assertGreater(self.port, 0)
        self.assertNotEqual(self.port, 18766)
        self.challenges = {}

    def window(self, write=False):
        ws = self.enterContext(connect(f"ws://127.0.0.1:{self.port}/agent", origin="https://client",
                                       proxy=None, compression=None, open_timeout=3, close_timeout=1))
        salt = secrets.token_hex(16)
        challenge = json.loads(ws.recv(timeout=3))["nonce"] + salt + str(int(write))
        names = ["bridgeInfo", "captureCanvas"] + (["createProjectBoard"] if write else [])
        ws.send(json.dumps({"salt": salt, "write": write, "proof": sign("client" + challenge),
                            "methods": [{"name": name} for name in names]}))
        ready = json.loads(ws.recv(timeout=3))
        self.assertEqual(ready["proof"], sign("server" + challenge))
        self.assertTrue(ready["canvasImages"])
        self.challenges[ws] = challenge
        # The handshake reply can precede registration. A pong follows it.
        ws.send('{"ping":true}')
        self.assertEqual(json.loads(ws.recv(timeout=3)), {"pong": True})
        return ws

    def expect(self, ws, sequence, method, **args):
        message = json.loads(ws.recv(timeout=3))
        self.assertEqual(message["proof"], sign(self.challenges[ws] + message["payload"]))
        self.assertEqual(json.loads(message["payload"]), {"id": sequence, "method": method, "args": args})

    def test_simultaneous_start_shares_one_read_only_window(self):
        with socket.create_server(("127.0.0.1", 0)) as probe:
            port = probe.getsockname()[1]
        # Launch all three before waiting for any startup response.
        second, third = Agent(self, port), Agent(self, port)
        self.start(port)
        self.assertEqual(self.port, port)
        ws = self.window()
        status = self.first.sessions()
        self.assertEqual(second.sessions(), status)
        self.assertEqual(third.sessions(), status)
        window, = status["sessions"]
        self.assertFalse(window["write"])
        second.send("online_call", session=window["session"], method="createProjectBoard")
        second.result(error=True)
        third.send("online_call", session=window["session"], method="bridgeInfo")
        self.expect(ws, 1, "bridgeInfo")
        ws.send('{"id":1,"data":"read"}')
        self.assertEqual(third.data(), "read")

    def test_window_order_parallelism_and_owner_exit(self):
        self.start()
        left, right = self.window(), self.window(write=True)
        status = self.first.sessions()
        second, third = Agent(self, self.port), Agent(self, self.port)
        self.assertEqual(second.sessions(), status)
        self.assertEqual(third.sessions(), status)
        sessions = {s["write"]: s["session"] for s in status["sessions"]}
        self.first.send("online_call", session=sessions[False], method="bridgeInfo")
        self.expect(left, 1, "bridgeInfo")
        second.send("online_call", session=sessions[False], method="bridgeInfo")
        third.send("online_call", session=sessions[True], method="bridgeInfo")
        self.expect(right, 1, "bridgeInfo")
        right.send('{"id":1,"data":"third"}')
        self.assertEqual(third.data(), "third")
        with self.assertRaises(TimeoutError):
            left.recv(timeout=0.2)
        left.send('{"id":1,"data":"first"}')
        self.expect(left, 2, "bridgeInfo")
        left.send('{"id":2,"data":"second"}')
        self.assertEqual(self.first.data(), "first")
        self.assertEqual(second.data(), "second")

        self.first.close()
        third.close()
        self.assertEqual(second.sessions(), status)
        second.send("online_call", session=sessions[False], method="captureCanvas")
        self.expect(left, 3, "captureCanvas")
        image = "AAAA" * 300_000  # Beyond the default 1 MiB WebSocket frame limit.
        left.send(json.dumps({"id": 3, "data": {"image": {"mimeType": "image/png", "base64": image}}}))
        text, picture = second.result()
        self.assertEqual(json.loads(text["text"]), {})
        self.assertEqual(picture, {"type": "image", "mimeType": "image/png", "data": image})

        second.close()
        deadline = time.monotonic() + 5
        while True:
            try:
                socket.create_server(("127.0.0.1", self.port)).close()
                break
            except OSError:
                if time.monotonic() >= deadline:
                    self.fail("Hub still listening five seconds after final stdio exit")
                time.sleep(0.05)

    def test_interrupted_write_is_not_replayed_on_reconnect(self):
        self.start()
        old = self.window(write=True)
        second = Agent(self, self.port)
        sid = second.sessions()["sessions"][0]["session"]
        second.send("online_call", session=sid, method="createProjectBoard", args={"requestId": "once"})
        self.expect(old, 1, "createProjectBoard", requestId="once")
        old.close()
        self.assertIn("未知", second.result(error=True)[0]["text"])
        new = self.window(write=True)
        current, = self.first.sessions()["sessions"]
        self.assertNotEqual(current["session"], sid)
        second.send("online_call", session=sid, method="bridgeInfo")
        second.result(error=True)
        self.first.send("online_call", session=current["session"], method="bridgeInfo")
        self.expect(new, 1, "bridgeInfo")
        new.send('{"id":1,"data":"fresh"}')
        self.assertEqual(self.first.data(), "fresh")

    def test_queued_write_dies_with_caller(self):
        self.start()
        ws = self.window(write=True)
        second = Agent(self, self.port)
        sid = second.sessions()["sessions"][0]["session"]
        self.first.send("online_call", session=sid, method="bridgeInfo")
        self.expect(ws, 1, "bridgeInfo")
        second.send("online_call", session=sid, method="createProjectBoard", args={"requestId": "queued"})
        with self.assertRaises(TimeoutError):
            ws.recv(timeout=0.3)
        second.kill()
        ws.send('{"id":1,"data":"done"}')
        self.assertEqual(self.first.data(), "done")
        self.first.send("online_call", session=sid, method="bridgeInfo")
        self.expect(ws, 2, "bridgeInfo")
        ws.send('{"id":2,"data":"still here"}')
        self.assertEqual(self.first.data(), "still here")

    def test_busy_timeout_does_not_send_a_late_write(self):
        self.start()
        ws = self.window(write=True)
        second = Agent(self, self.port)
        sid = second.sessions()["sessions"][0]["session"]
        self.first.send("online_call", session=sid, method="bridgeInfo")
        self.expect(ws, 1, "bridgeInfo")
        second.send("online_call", session=sid, method="createProjectBoard", args={"requestId": "expired"})
        self.assertIn("未下发", second.result(error=True)[0]["text"])
        ws.send('{"id":1,"data":"done"}')
        self.assertEqual(self.first.data(), "done")
        second.send("online_call", session=sid, method="bridgeInfo")
        self.expect(ws, 2, "bridgeInfo")
        ws.send('{"id":2,"data":"next"}')
        self.assertEqual(second.data(), "next")

    def test_browser_cannot_join_client_channel(self):
        self.start()
        with connect(f"ws://127.0.0.1:{self.port}/mcp/v1", origin="https://client", proxy=None) as ws:
            with self.assertRaises(ConnectionClosed):
                ws.recv(timeout=3)
        self.assertEqual(self.first.sessions()["sessions"], [])

    def test_wrong_key_cannot_join_or_displace_hub(self):
        self.start()
        self.window()
        status = self.first.sessions()
        other = Agent(self, self.port, key=b"cd" * 32)
        other.send("online_sessions")
        other.result(error=True)
        self.assertEqual(self.first.sessions(), status)

    def test_legacy_listener_rejects_sharing(self):
        # A single-client server closes connections on every path except /agent.
        legacy = serve(lambda ws: None, "127.0.0.1", 0)
        threading.Thread(target=legacy.serve_forever, daemon=True).start()
        self.addCleanup(legacy.shutdown)
        agent = Agent(self, legacy.socket.getsockname()[1])
        agent.send("online_sessions")
        agent.result(error=True)


if __name__ == "__main__":
    unittest.main()
