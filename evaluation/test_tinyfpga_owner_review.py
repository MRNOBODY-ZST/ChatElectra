"""Falsify owner and per-occurrence pad bindings without an EDA session or real archive."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import tinyfpga_owner_review as owner
from tinyfpga_pad_geometry import extract_geometry


BOARD_BYTES = b'''(kicad_pcb (version 4) (layers(0 F.Cu signal)(31 B.Cu signal))
  (net 1 LED)(net 2 GND)
  (module Demo:J (layer B.Cu)(at 2.54 5.08 90)(fp_text reference J1)(fp_text value Conn)
    (pad 6 smd rect(at .254 0 90)(size .5 1)(layers B.Cu)(net 1 LED))
    (pad 6 smd rect(at -.254 0 90)(size .5 1)(layers B.Cu)(net 1 LED)))
  (module Demo:R (layer F.Cu)(at 2.54 5.08)(fp_text reference R1)(fp_text value R)
    (pad 1 smd circle(at 0 0)(size .6 .6)(layers F.Cu)(net 2 GND))))'''


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(raw):
    return sha256(raw).hexdigest()


def native_pad(uid, number, layer, xy, net):
    return {"id":uid, "number":number, "layer":layer, "xy":xy, "net":net,
            "angle":90 if layer == 2 else 0, "shape":["RECT",20,40]}


def capture():
    components = [
        {"id":"j", "ref":"J1", "layer":2, "angle":90, "xy":[100,-200],
         "pads":[native_pad("ja","6",2,[100,-190],"LED"),native_pad("jb","6",2,[100,-210],"LED")]},
        {"id":"r", "ref":"R1", "layer":1, "angle":0, "xy":[100,-200], "pads":[native_pad("rc","1",1,[100,-200],"GND")]}]
    records = []
    for c in components:
        uid = c["id"]
        def add(kind, key, body):
            records.append({"id":key, "type":kind, "canonicalBody":canonical(body)})
        add("COMPONENT",uid,{"x":c["xy"][0], "y":c["xy"][1], "angle":c["angle"], "layerId":c["layer"]})
        add("ATTR",uid+"-d",{"key":"Designator","value":c["ref"],"parentId":uid})
        for p in c["pads"]:
            body = {"attrsMap":{},"padLen":None,"padNet":p["net"],"partitionId":"","propagationDelay":None}
            add("PAD_NET",canonical(["PAD_NET",uid,p["number"],p["id"][1:]]),body)
    fresh = {"schema":"chatelectra.tinyfpga-native-pads/1", "sourceSha256":digest(BOARD_BYTES),
             "upstreamRevision":owner.BOARD["revision"], "boardId":"orig", "projectId":"project",
             "bridge":{"boardId":"orig","counts":{"components":len(components)}}, "unit":"mil", "hostVersion":"fixture", "equalGeometryReadbacks":True,
             "sourceBeforeSha256":"e"*64, "sourceAfterSha256":"e"*64, "components":components, "records":records}
    hashes = {canonical({"id":r["id"],"type":r["type"]}):digest(r["canonicalBody"].encode()) for r in records}
    old = {stage:{"boardId":"copied" if stage == "copy" else "orig", "recordHashes":hashes.copy(),
                  "normalizedRecordSha256":"f"*64} for stage in owner.STAGES}
    return fresh, old


def review(fresh, history):
    # Change only the fixed trial's input digest. The actual raw board reader,
    # native parser, candidate matcher and per-stage hash comparison all run.
    with patch.dict(owner.BOARD, {"sourceSha256":digest(BOARD_BYTES)}):
        return owner.review(BOARD_BYTES, fresh, history)


class TinyFpgaOwnerReview(unittest.TestCase):
    def test_opposite_faces_and_repeated_pin_numbers_bind_to_distinct_occurrences(self):
        fresh, old = capture()
        r = review(fresh, old)
        self.assertEqual((r["uniqueGeometricOwners"],r["uniquePhysicalPadCandidates"]), (2,3))
        self.assertEqual({p["sdkPadId"]:p["sourcePadId"] for p in r["rows"]},
                         {"ja":"J1:pad[1]", "jb":"J1:pad[2]", "rc":"R1:pad[1]"})
        self.assertEqual([r["stages"][s]["boundPhysicalPads"] for s in owner.STAGES], [3]*4)
        self.assertEqual([r["stages"][s]["matchedNets"] for s in owner.STAGES], [3]*4)
        # Mirroring the already flipped back-side coordinate swaps the local
        # geometry of two physical occurrences of the same pin.
        j = fresh["components"][0]
        j["pads"][0]["xy"] = [100,-210]
        conflict = review(fresh, old)
        self.assertEqual({p["sdkPadId"] for p in conflict["rows"] if p["geometryAndDesignatorAgree"]}, {"rc"})

    def test_equal_same_face_placements_never_resolved_by_reference_or_net(self):
        source = extract_geometry(BOARD_BYTES)
        fresh, _ = capture()
        copy_j = deepcopy(source["components"][0]); copy_j["ref"] = "J2"
        source["components"].append(copy_j)
        owners, pads, _, options, _ = owner.match_geometry(source, fresh["components"])
        self.assertCountEqual(options["j"], ["J1","J2"])
        self.assertNotIn("j",owners)
        self.assertNotIn("ja",pads)
        source["components"].pop()
        c = deepcopy(fresh["components"][0]); c.update(id="new", ref="J2")
        for p in c["pads"]:
            p["id"] = "new"+p["id"]
        fresh["components"].append(c)
        owners, placements, *_ = owner.match_geometry(source, fresh["components"])
        self.assertEqual(owners, {"r":"R1"})
        self.assertEqual(placements, {"rc":"R1:pad[1]"})

    def test_multiple_source_occurrences_can_compete_for_one_native_pad(self):
        source, (fresh, _) = extract_geometry(BOARD_BYTES), capture()
        source["pads"][1]["centerMm"] = source["pads"][0]["centerMm"]
        _, placements, _, _, options = owner.match_geometry(source, fresh["components"])
        self.assertCountEqual(options["ja"], ["J1:pad[1]","J1:pad[2]"])
        self.assertEqual(options["jb"], [])
        self.assertEqual(placements, {"rc":"R1:pad[1]"})

    def test_geometry_ignores_net_names_and_conflicting_reference_is_not_bound(self):
        fresh, old = capture()
        before = owner.match_geometry(extract_geometry(BOARD_BYTES),fresh["components"])
        fresh["components"][0]["pads"][0]["net"] = "OTHER"
        now = owner.match_geometry(extract_geometry(BOARD_BYTES),fresh["components"])
        self.assertEqual((now[0],now[1]), (before[0],before[1]))
        r = review(fresh,old)
        self.assertEqual((r["stages"]["copy"]["boundPhysicalPads"],r["stages"]["copy"]["matchedNets"]), (3,2))
        fresh["components"][0]["ref"] = "R1"
        r = review(fresh,old)
        self.assertEqual((r["uniquePhysicalPadCandidates"],r["stages"]["copy"]["boundPhysicalPads"]), (3,1))

    def test_no_single_stage_binding_survives_changed_designator_or_pad_payload(self):
        fresh, old = capture()
        labels = next(r for r in fresh["records"] if r["id"] == "j-d")
        assignment = next(r for r in fresh["records"] if r["type"] == "PAD_NET" and json.loads(r["id"])[-1] == "a")
        for record, expected in ((labels,1),(assignment,2)):
            with self.subTest(kind=record["type"]):
                changed = deepcopy(old)
                key = canonical({"type":record["type"],"id":record["id"]})
                changed["copy"]["recordHashes"][key] = "a"*64
                r = review(fresh,changed)
                self.assertEqual(r["stages"]["copy"]["boundPhysicalPads"],expected)
                self.assertEqual(r["stages"]["source"]["boundPhysicalPads"],3)
        # A well-formed hash for a Designator that no longer belongs to this
        # component is not evidence of its old owner.
        label = json.loads(labels["canonicalBody"])
        label["parentId"] = "r"
        labels["canonicalBody"] = canonical(label)
        with self.assertRaises(ValueError):
            review(fresh,old)

    def test_incomplete_sdk_or_archive_cannot_disappear_from_a_success(self):
        fresh, old = capture()
        fresh["components"][0]["pads"].pop()
        with self.assertRaises(ValueError):
            review(fresh,old)
        fresh, old = capture()
        key = next(k for k in old["before"]["recordHashes"] if json.loads(k)["type"] == "PAD_NET")
        del old["before"]["recordHashes"][key]
        with self.assertRaises(ValueError):
            review(fresh,old)
        fresh, old = capture()
        fresh["bridge"]["counts"]["components"] -= 1
        with self.assertRaises(ValueError):
            review(fresh,old)
        fresh, old = capture()
        key = canonical({"type":"COMPONENT","id":"j"})
        del old["original"]["recordHashes"][key]
        with self.assertRaises(ValueError):
            review(fresh,old)

    def test_archived_owner_identity_and_whole_component_payload_have_separate_evidence(self):
        fresh, old = capture()
        old["copy"]["recordHashes"][canonical({"type":"COMPONENT","id":"j"})] = "a"*64
        result = review(fresh,old)
        self.assertEqual(result["stages"]["copy"]["boundPhysicalPads"],3)
        self.assertEqual(result["stages"]["copy"]["alsoSharingEntireComponentPayload"],1)
        self.assertEqual(result["stages"]["source"]["alsoSharingEntireComponentPayload"],3)

    def test_boolean_sdk_layer_or_reused_sdk_pad_id_is_invalid(self):
        fresh, old = capture()
        for path in ("component","pad"):
            changed = deepcopy(fresh)
            row = changed["components"][1]
            if path == "pad":
                row = row["pads"][0]
            row["layer"] = True
            with self.subTest(path=path), self.assertRaises(ValueError):
                review(changed,old)
        fresh["components"][0]["pads"][0]["id"] = fresh["components"][1]["pads"][0]["id"]
        with self.assertRaises(ValueError):
            review(fresh,old)


if __name__ == "__main__":
    unittest.main()
