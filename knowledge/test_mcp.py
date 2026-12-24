"""Drive the shipped stdio entry point with real JSON-RPC messages."""
import json
import subprocess
import sys
import unittest

from kb import DATA_DIR


class KnowledgeMcp(unittest.TestCase):
    def test_scope_pagination_and_observation_contract(self):
        from mcp_server import TOOLS, invoke
        description, schema = TOOLS["kb_scopes"]
        self.assertIn("match", description)
        self.assertEqual(schema["if"], {"required":["match"]})
        self.assertEqual(schema["else"]["properties"], {"offset":{"const":0}, "limit":{"const":8}})
        with self.assertRaisesRegex(ValueError, "match"):
            invoke(None, "kb_scopes", {"limit":1})
        self.assertIn("matchingCards", invoke(None, "kb_scopes", {"limit":1,"match":"TinyFPGA"}))
        pair = TOOLS["kb_check_impedance"][1]["properties"]["observation"]["properties"]["pairNets"]
        self.assertEqual((pair["minItems"], pair["maxItems"], pair["uniqueItems"]), (2, 2, True))

    def test_protocol_and_tools(self):
        requests = []
        def packet(method, params=None):
            item = {"jsonrpc":"2.0", "id":len(requests) + 1, "method":method}
            if params is not None:
                item["params"] = params
            requests.append(item)
        packet("initialize", {"protocolVersion":"2025-06-18","clientInfo":{"name":"test","version":"1"},"capabilities":{}})
        requests.append({"jsonrpc":"2.0","method":"notifications/initialized"})
        packet("tools/list")
        packet("tools/call", {"name":"kb_scopes","arguments":{}})
        packet("tools/call", {"name":"kb_search","arguments":{"query":"线宽间距","scope":"lceda-pro","limit":1}})
        packet("tools/call", {"name":"kb_show","arguments":{"id":"locked-guard.clearance"}})
        packet("tools/call", {"name":"kb_check_impedance","arguments":{"observation":{"device":"ESP32-S3"}}})
        packet("tools/call", {"name":"kb_search","arguments":{"query":"USB","limit":"all"}})
        packet("tools/call", {"name":"kb_scopes","arguments":{"unexpected":True}})
        packet("tools/call", {"name":"missing","arguments":{}})
        packet("ping")
        packet("tools/call", {"name":"kb_scopes","arguments":{"match":"TinyFPGA","limit":1}})
        raw = b"bad json\n" + b"".join((json.dumps(p, ensure_ascii=False) + "\n").encode() for p in requests)
        out = subprocess.run([sys.executable, str(DATA_DIR / "mcp_server.py")], input=raw, capture_output=True,
                             cwd=DATA_DIR.parent, check=True, timeout=15)
        replies = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [None,1,3,4,5,6,7,8,9,10,11,12])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({tool["name"] for tool in replies[2]["result"]["tools"]},
                         {"kb_show", "kb_search", "kb_scopes", "kb_pdf_page", "kb_check_impedance", "kb_check_ddr4_skew"})
        def payload(index):
            return json.loads(replies[index]["result"]["content"][0]["text"])
        self.assertIn("esp32s3-native-usb", payload(3)["scopes"])
        self.assertEqual(payload(4)["hits"][0]["id"], "lceda.net-rules")
        self.assertEqual(payload(5)["id"], "locked-guard.clearance")
        self.assertEqual(payload(6)["status"], "unknown")
        self.assertTrue(replies[7]["result"]["isError"])
        self.assertTrue(replies[8]["result"]["isError"])
        self.assertEqual(replies[9]["error"]["code"], -32602)
        self.assertEqual(replies[10]["result"], {})
        self.assertEqual(set(payload(3)), {"defaultScope","scopes"})
        card, = payload(11)["matchingCards"]
        self.assertTrue(payload(11)["hasMore"])
        self.assertIn("tinyfpga", card["id"])
        self.assertEqual(card["scope"], "holdout-v2")


if __name__ == "__main__":
    unittest.main()
