"""Independent toy format readers exercise prospective admission; no holdout is certified by these readers."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from fidelity_audit import DOMAINS, Extraction, compare_complete_import, inspect_trial
from fidelity_trial import complete_drc, evaluate_new_trial
from holdout import digest, inspect_eagle


SOURCE = b'''<eagle><drawing><board><designrules><param name="layerSetup" value="(1*16)"/></designrules>
<stock material="FR4" dielectricUm="1300"/><pad drillUm="250"/><outline widthMil="100"/>
<signals><signal name="T"><wire x1="0" y1="0" x2=".0254" y2="0" width=".0254" layer="1"/>
<wire x1=".0254" y1="0" x2=".0762" y2="0" width=".0254" layer="1"/>
<wire x1=".0762" y1="0" x2=".1016" y2="0" width=".0254" layer="1"/></signal></signals>
<zones/></board></drawing></eagle>'''
BOARD = {"id":"synthetic-not-a-holdout", "path":"test.brd", "sourceSha256":digest(SOURCE), "targetNet":"T"}
CATEGORIES = {"stock":"stackup-materials","param":"rules-and-overrides","signal":"nets-and-components",
              "wire":"routed-copper-and-vias","pad":"pads-and-mechanical-holes","zones":"zones-and-derived-copper",
              "outline":"outlines-and-drawings"}
TYPES = {"stock":"STACK","param":"RULE","signal":"NET","wire":"LINE","pad":"PAD","zones":"ZONES","outline":"OUTLINE"}


def row(tag, props):
    return {"kind":tag, "identity":tag, "properties":props}


def source_reader(raw):
    tree = ET.fromstring(raw)
    inv, used = set(), {}
    physical = {k:[] for k in DOMAINS}
    for i, node in enumerate(tree.iter()):
        tag = node.tag
        marker = str(i)
        inv.add(marker)
        # Container markers and empty collections are enumerated too.
        if tag in ("eagle","drawing","board","designrules","signals"):
            used[marker] = "rules-and-overrides"
            continue
        if tag not in CATEGORIES:
            continue
        domain = CATEGORIES[tag]
        props = dict(node.attrib)
        for name in props:
            field = marker + "/" + name
            inv.add(field)
            used[field] = domain
        used[marker] = domain
        if tag == "wire":
            props = {k:round(float(props[v])/.0254, 7) for k,v in
                     (("startX","x1"),("startY","y1"),("endX","x2"),("endY","y2"),("width","width"))}
            props.update(netName="T",layerId=int(node.attrib["layer"]))
        if tag != "zones":
            physical[domain].append(row(tag, props))
    return Extraction(inv, used, physical)


def epcb(raw):
    records = []
    for domain, values in source_reader(raw).values.items():
        for r in values:
            tag, props = r["kind"], r["properties"]
            ident = tag + (str(props["startX"]) if tag == "wire" else "")
            records.append(({"type":TYPES[tag],"id":ident}, props))
    records.append(({"type":"ZONES","id":"all-zones"}, {}))
    return b"".join((json.dumps(h) + "||" + json.dumps(v) + "|\n").encode() for h, v in records)


def native_reader(raw):
    physical = {k:[] for k in DOMAINS}
    inv, used = set(), {}
    for line in raw.decode().splitlines():
        h, v = line.split("||")
        header, props = json.loads(h), json.loads(v[:-1])
        tag = next((k for k,t in TYPES.items() if t == header["type"]), None)
        ids = [header["id"], *(header["id"] + "/" + key for key in props)]
        inv.update(ids)
        if tag is not None:
            domain = CATEGORIES[tag]
            used.update({key:domain for key in ids})
            if tag != "zones":
                physical[domain].append(row(tag, props))
    return Extraction(inv, used, physical)


def capture(id_, raw, disconnected):
    return {"boardId":id_,"raw":raw,"drc":[{"boardId":id_, "totalCount":0, "checkedAt":77, "failedItems":0,
             "state":"passed","offset":0,"truncated":False,"violations":[]}],
            "rats":{"boardId":id_,"net":"T","calculation":"active","hasMore":False,
                    "items":[{"start":{"x":1,"y":0},"end":{"x":3,"y":0}}] if disconnected else []}}


class Fidelity(unittest.TestCase):
    def setUp(self):
        self.full = epcb(SOURCE)
        mask = inspect_eagle(SOURCE, "T")[2].encode()
        self.before = capture("source", epcb(mask), True)
        self.after = capture("copy", self.full, False)
        self.actions = []

    def run_once(self, after=None, native=native_reader, event_count=1, existing_copy=False, change_inventory=None):
        inventory = ["source","unrelated"] + (["copy"] if existing_copy else [])
        def solver(id_, request, emit):
            self.actions.append(id_)
            for i in range(event_count):
                emit("candidate", "tool-call-" + str(i))
            if "copy" not in inventory:
                inventory.append("copy")
            if change_inventory is not None:
                change_inventory(inventory)
            return {"sourceBoardId":id_,"copyId":"copy","projectId":"p","requestId":request,"saved":True}
        return evaluate_new_trial(BOARD, SOURCE, {"raw":self.full,"boardId":"reference"}, self.before, source_reader, native,
                                  solver, lambda id_: (after or self.after) if id_=="copy" else self.before,
                                  lambda: {"projectId":"p","boards":inventory.copy()},
                                  mode="R1-deterministic", trial=1)

    def test_constructive_all_gates_path(self):
        result = self.run_once()
        self.assertEqual(result["status"], "passed")
        self.assertTrue(all(result["conditions"].values()))
        self.assertEqual(self.actions, ["source"])
        self.assertEqual(result["referenceGeometryMil"], [1,[1,0],[3,0],1])

    def test_opaque_or_unread_field_blocks_before_solver(self):
        self.before["raw"] += b'{"type":"FUTURE","id":"unknown"}||{"mode":"x"}|\n'
        result = self.run_once()
        self.assertEqual(result["status"], "not-qualified-for-run")
        self.assertEqual(self.actions, [])
        self.assertIn("unknown/mode", result["maskedImport"]["checks"][1]["evidence"]["unconsumed"])

    def test_already_routed_existing_board_cannot_be_returned_as_a_new_copy(self):
        result = self.run_once(existing_copy=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "no-new-saved-copy-bound-to-this-request")

    def test_only_one_board_may_be_added_and_all_existing_boards_must_remain(self):
        for change, added, removed in ((lambda ids: ids.append("stray"), ["stray"], []),
                                       (lambda ids: ids.remove("unrelated"), [], ["unrelated"])):
            result = self.run_once(change_inventory=change)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["reason"], "unexpected-project-inventory-change")
            self.assertEqual(result["unexpectedAdditions"], added)
            self.assertEqual(result["missingBoards"], removed)

    def test_contradicted_geometry_budget_or_protected_record_fails(self):
        after = deepcopy(self.after)
        after["raw"] = after["raw"].replace(b'"drillUm": "250"', b'"drillUm": "251"')
        result = self.run_once(after, event_count=3)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["conditions"]["protectedRecords"])
        self.assertFalse(result["conditions"]["withinBudget"])
        after["raw"] = self.before["raw"]
        result = self.run_once(after)
        self.assertFalse(result["conditions"]["maskRestored"])
        self.assertFalse(result["conditions"]["reopenedConnected"])

    def test_boolean_dimensions_cannot_match_numeric_copper_or_ratlines(self):
        after = deepcopy(self.after)
        after["raw"] = b"\n".join(line.replace(b'"width": 1.0', b'"width": true') if b'wire1.0' in line else line
                                    for line in after["raw"].splitlines())
        self.assertNotEqual(after["raw"], self.full)
        result = self.run_once(after)
        self.assertFalse(result["conditions"]["maskRestored"])
        self.assertFalse(result["conditions"]["reopenedConnected"])
        self.before["rats"]["items"][0]["start"]["x"] = True
        with self.assertRaises(ValueError):
            self.run_once()

    def test_complete_drc_and_unaltered_import_values_required(self):
        page = self.before["drc"][0]
        for change in ({"failedItems":1}, {"truncated":True}, {"totalCount":1}, {"boardId":"elsewhere"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete_drc([{**page, **change}], "source")
        bad = self.full.replace(b'"material": "FR4"', b'"material": "OTHER"')
        a = compare_complete_import(SOURCE, bad, source_reader, native_reader)
        self.assertFalse(a["nativeFidelity"])
        self.assertEqual(next(v["status"] for v in a["checks"] if v["id"]=="stackup-materials"), "mismatch")
        self.assertFalse(compare_complete_import(SOURCE, self.full, None, native_reader)["nativeFidelity"])

    def test_import_checkboxes_cannot_substitute_for_readers(self):
        with self.assertRaises(ValueError):
            compare_complete_import(SOURCE, self.full, lambda raw: {"nativeFidelity": True}, native_reader)

    def test_legacy_true_flags_conflicting_with_observations_do_not_validate(self):
        slot = {"board":BOARD["id"], "mode":"R0-native", "trial":1, "status":"passed", "wallSeconds":1,
                "maskedSha256":"m", "candidates":1, "replans":0}
        report = {**slot,"nativeFidelity":True, "maskRestored":True, "noNewDrc":True, "protectedRecords":True,
                  "reopenedConnected":True, "actualCopper":[], "introducedViolations":["new"], "removedTypes":["PAD"],
                  "reopenedRats":1, "candidates":99}
        pf = {"maskedSha256":"m","targetCopperDiff":{"removed":1,"added":0,"removedGeometryMil":[[1,[1,0],[3,0],1]]}}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            path.write_text(json.dumps(report))
            (path.parent/"runs.json").write_text(json.dumps([{**slot,"evidenceFile":path.name,"evidenceSha256":digest(path.read_bytes())}]))
            audited = inspect_trial(path, pf, BOARD)
        self.assertEqual({c["id"] for c in audited["checks"] if c["status"]=="mismatch"},
                         {"maskRestored","noNewDrc","protectedRecords","reopenedConnected","budget"})


if __name__ == "__main__":
    unittest.main()
