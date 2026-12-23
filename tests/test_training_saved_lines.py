"""Synthetic .epcb2 framing and cold readback. No board files needed."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/drive-lceda-cli/scripts/check_saved_lines.py"
SPEC = importlib.util.spec_from_file_location("saved_lines", SCRIPT)
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


def record(kind, body, key="w"):
    return json.dumps({"type": kind, "id": key}) + "||" + ("" if body is None else json.dumps(body)) + "|"


HEAD = record("DOCHEAD", {"docType": "PCB", "uuid": "B"})
WIRE = dict(netName="A||B", layerId=1, locked=False, startX=0, startY=2.1, endX=10, endY=0, width=7)
LINE = record("LINE", WIRE)
SAVED = HEAD + "\n" + LINE
ITEM = dict(id="w", type="Line", net="A||B", layer=1, locked=False,
            detail=dict(kind="line", start=dict(x=10, y=0), end=dict(x=0, y=2.1000000000000005), widthMil=7))
REPORT = dict(initial=dict(boardId="B", unit="mil", counts={"tracks": 1, "copperLayers": 2},
                           copperLayers=[{"id": 1}, {"id": 2}]),
              region=[dict(boardId="B", unit="mil", total=1, bbox={}, hasMore=False, items=[ITEM])])


class SavedLinesTest(unittest.TestCase):
    def test_last_record_and_document_local_ids(self):
        symbol = record("DOCHEAD", {"docType": "SYMBOL", "uuid": "S"})
        for source in (SAVED, SAVED[:-1], SAVED + "\n", SAVED + "\r\n",
                       "\n".join([SAVED, symbol, record("LINE", None)]),
                       "\n".join([SAVED, record("LINE", None), LINE])):
            self.assertEqual(check.compare(source, REPORT)["status"], "match")

    def test_missing_delimiter_before_newline(self):
        for source in (SAVED[:-1] + "\n", HEAD[:-1] + "\n" + LINE, SAVED[:-1] + "\r\n"):
            with self.assertRaisesRegex(ValueError, "delimiter"):
                check.compare(source, REPORT)

    def test_changed_or_missing_line(self):
        for change in [dict(width=8), dict(locked=True), dict(layerId=2), dict(endX=10.00001), dict(netName="A")]:
            self.assertEqual(check.compare(HEAD + "\n" + record("LINE", dict(WIRE, **change)), REPORT)["changed"], ["w"])
        self.assertEqual(check.compare(SAVED + "\n" + record("LINE", None), REPORT)["onlyInHost"], ["w"])
        other = record("LINE", WIRE, "v")
        self.assertEqual(check.compare(SAVED + "\n" + other, REPORT)["missingInHost"], ["v"])

    def test_wrong_context_or_missing_page(self):
        for change in [dict(boardId="X"), dict(total=2), dict(hasMore=True), dict(unit="mm"),
                       dict(items=[ITEM, ITEM], total=2), dict(items=[], total=0)]:
            bad = deepcopy(REPORT)
            bad["region"][0].update(change)
            with self.assertRaises(ValueError):
                check.compare(SAVED, bad)
        self.assertEqual(check.compare(HEAD, REPORT)["onlyInHost"], ["w"])
        for source in (SAVED + "\n" + HEAD, LINE, SAVED.replace('"width": 7', '"width": 7, "width": 8')):
            with self.assertRaises(ValueError):
                check.compare(source, REPORT)

    def test_all_pages(self):
        report = deepcopy(REPORT)
        first = report["region"][0]
        first.update(total=2, hasMore=True)
        report["region"].append(dict(first, hasMore=False, items=[dict(id="pad", type="ComponentPad")]))
        self.assertEqual(check.compare(SAVED, report)["status"], "match")
