import copy
import hashlib
import json
import unittest

from tinyfpga_native_pin_hashes import payload_digest, recover


def host():
    rows = {}
    nets = {"LED", "GND"}
    for i, (uid, number, pad) in enumerate((("u", "B3", "p1"), ("j", "3", "p2"), ("d", "2", "p3"))):
        key = json.dumps({"type": "PAD_NET", "id": json.dumps(["PAD_NET", uid, number, pad], separators=(",", ":"))})
        rows[key] = payload_digest("LED")
    for n in nets:
        key = json.dumps({"type": "NET", "id": json.dumps(["NET", n], separators=(",", ":"))})
        rows[key] = "a"*64
    for uid in ("u", "j", "d"):
        key = json.dumps({"type": "COMPONENT", "id": uid})
        rows[key] = "a"*64
    return {"recordHashes": rows, "lines": [{"net": "LED"}]}


PARTS = {"U1": {"physicalPads": 1, "padNumbers": ["B3"]},
         "J5": {"physicalPads": 1, "padNumbers": ["3"]},
         "D2": {"physicalPads": 1, "padNumbers": ["2"]}}
EXPORTED = {("U1", "B3"): "LED", ("J5", "3"): "LED", ("D2", "2"): "LED"}


class NativePinHashes(unittest.TestCase):
    def test_exact_pad_fingerprint_and_conservative_binding(self):
        report = recover(host(), PARTS, EXPORTED)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["counts"], {"match": 3})

    def test_net_name_mismatch_is_detected_after_identity_binding(self):
        data = host()
        key = next(k for k in data["recordHashes"] if json.loads(k)["type"] == "PAD_NET"
                   and json.loads(json.loads(k)["id"])[1] == "u")
        data["recordHashes"][key] = payload_digest("GND")
        result = recover(data, PARTS, EXPORTED)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["counts"]["net-mismatch"], 1)

    def test_ambiguous_equal_footprints_remain_unknown(self):
        parts = {**PARTS, "D3": {"physicalPads": 1, "padNumbers": ["2"]}}
        result = recover(host(), parts, EXPORTED)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["counts"], {"unverified-designator": 3})

    def test_tampered_header_or_source_pad_inventory_is_unknown(self):
        data = host()
        key = next(k for k in data["recordHashes"] if json.loads(k)["type"] == "PAD_NET")
        data["recordHashes"][key] = "b"*64
        self.assertIn("unknown", recover(data, PARTS, EXPORTED))
        parts = copy.deepcopy(PARTS)
        parts["U1"]["padNumbers"] = ["C4"]
        result = recover(host(), parts, EXPORTED)
        self.assertEqual(result["status"], "partial")
        self.assertGreater(result["counts"]["unverified-designator"], 0)


if __name__ == "__main__":
    unittest.main()
