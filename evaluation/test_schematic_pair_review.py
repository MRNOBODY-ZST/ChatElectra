"""Exercise native Board ownership and DRC comparisons independently of any EDA process."""
from copy import deepcopy
import json
import subprocess
import sys
import unittest

from schematic_pair_review import CASE, review, review_links
from drc_schematic_context import compare_context


def host(pcb, schematic, sheet):
    parent = "My Board"
    return {"boardId": pcb, "projectLinks": {"pcb": pcb, "project": "project", "parentBoardName": parent,
            "boards": [{"name": parent, "project": "project", "pcb": pcb, "schematic": schematic}],
            "schematics": [{"uuid": schematic, "project": "project", "parentBoardName": parent,
                            "pages": [{"uuid": sheet, "parentSchematicUuid": schematic}]}]}, "drc": []}


def fixture():
    preflight = {"project": {"pcbUuid": "src", "schematicUuid": "sch", "sheetUuid": "page"},
                 "source": {"files": [{"path": "test.epro", "sha256": "a" * 64}]}}
    masked = host("src", "sch", "page")
    masked["board"] = {"projectId": "project"}
    copy = host("copy", "other", "other-page")
    original = {"sourceSha256": "a" * 64, "host": deepcopy(masked)}
    report = {"sourceSha256": original["sourceSha256"], "maskedHost": masked,
              "attempt": {"write": {"sourceBoardId": "src", "copyId": "copy", "saved": True}},
              "verification": {"boardId": "copy", "sourceHost": deepcopy(masked), "copyHost": copy}}
    return report, original, preflight


class SchematicPairReview(unittest.TestCase):
    def test_drc_context_keeps_detachment_separate_from_zero_new_violations(self):
        report, _, _ = fixture()
        source = deepcopy(report["maskedHost"])
        copy = deepcopy(report["verification"]["copyHost"])
        for snapshot in (source, copy):
            snapshot["projectLinkWindow"] = {"before": snapshot["projectLinks"], "after": deepcopy(snapshot["projectLinks"])}
            snapshot["projectId"] = snapshot["projectLinks"]["project"]
        context = compare_context(source, copy)
        self.assertEqual(context["comparison"], "different-schematics")
        self.assertEqual(context["netlistConsistency"], "unverified")

    def test_drc_context_refuses_relation_drift_during_the_drc_window(self):
        report, _, _ = fixture()
        source = deepcopy(report["maskedHost"])
        source["projectLinkWindow"] = {"before": source["projectLinks"], "after": deepcopy(source["projectLinks"])}
        source["projectId"] = source["projectLinks"]["project"]
        source["projectLinkWindow"]["after"]["parentBoardName"] = None
        self.assertEqual(compare_context(source, source)["comparison"], "unknown")
    def test_generic_project_without_archive_still_requires_mutual_ownership(self):
        snapshot = host("pcb-124", "sch-7", "drawing-3")
        paired = review_links(snapshot, "pcb-124", "project")
        self.assertEqual((paired["status"], paired["schematic"], paired["pages"]), ("paired", "sch-7", ["drawing-3"]))
        snapshot["projectLinks"]["schematics"][0]["pages"][0]["parentSchematicUuid"] = "other"
        self.assertEqual(review_links(snapshot, "pcb-124", "project", None)["status"], "unknown")

    def test_confirmed_different_schematic_is_unverified_even_with_no_drc(self):
        result = review(*fixture())
        self.assertEqual(result["sourcePairingComparison"], "unchanged")
        pairs = result["pairing"]
        self.assertEqual(pairs["masked"]["status"], "paired-frozen")
        self.assertEqual(pairs["reopenedSource"]["pages"], ["page"])
        self.assertEqual(pairs["reopenedCopy"]["status"], "paired-other-unverified")
        self.assertEqual(result["netlistConsistency"], "unverified")

    def paired_trial(self):
        return tuple(json.loads((CASE / name).read_bytes())
                     for name in ("paired-repair-2.json", "original-host-1.json", "preflight.json"))

    def test_real_paired_receipt_confirms_both_page_observations_but_keeps_import_changes(self):
        data = self.paired_trial()
        data[0]["pairedVerification"]["checks"] = {}
        result = review(*data)
        observed = result["pairedCopyReview"]
        self.assertEqual(observed["status"], "paired-copy-verified")
        self.assertEqual(result["pairing"]["reopenedCopy"]["status"], observed["status"])
        copy_page, = observed["copyPages"].values()
        self.assertEqual((copy_page["drawingRecords"], copy_page["components"], copy_page["pins"]), (905, 25, 97))
        delta = result["drc"]["changes"]["originalToReopenedCopy"]
        self.assertEqual((delta["removed"], delta["added"], delta["importChanges"]), ([], [], {"before": 1, "after": 1}))
        self.assertEqual(result["netlistConsistency"], "unverified")

    def test_inconsistent_receipt_or_missing_page_evidence_cannot_be_verified_by_a_summary_flag(self):
        cases = [
            (("attempt", "write", "sourcePair", "schematicId"), "elsewhere"),
            (("attempt", "write", "copyPair", "pageIds"), []),
            (("attempt", "write", "copyBoardName"), "unrelated"),
            (("attempt", "write", "copyScope"), "pcb-only"),
            (("attempt", "write", "requestId"), "different-request"),
            (("pairedVerification", "copyPages", 0, "documentUuid"), "another-page"),
            (("pairedVerification", "copyPages", 0, "docType"), "PCB"),
            (("pairedVerification", "copyPages", 0, "drawingSha256"), "0" * 64),
            (("pairedVerification", "copyPages", 0, "drawingRecords"), 906),
            (("pairedVerification", "copyPages", 0, "electrical", "components"), 26),
            (("pairedVerification", "copyPages", 0, "electrical", "pins"), True),
            (("pairedVerification", "copyPages", 0, "electrical", "componentAndPinSha256"), "0" * 64),
            (("pairedVerification", "copyPages", 0, "electrical", "canonicalNetlistSha256"), "bad"),
            (("sourcePagesBefore", 0, "electrical", "canonicalNetlistSha256"), "1" * 64),
            (("pairedVerification", "sourcePages"), []),
        ]
        for path, value in cases:
            with self.subTest(field=path):
                data = self.paired_trial()
                field = data[0]
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = value
                observed = review(*data)
                self.assertEqual(observed["pairedCopyReview"]["status"], "unverified")
                self.assertNotEqual(observed["pairing"]["reopenedCopy"]["status"], "paired-copy-verified")

    def test_two_pages_with_repeated_names_use_uuid_binding_and_full_signatures_regardless_of_order(self):
        data = self.paired_trial()
        report = data[0]
        write = report["attempt"]["write"]
        second_pages = {write["sourcePair"]["schematicId"]: "new-source-page", write["copyPair"]["schematicId"]: "new-copy-page"}
        for snapshot in (report["maskedHost"], report["verification"]["sourceHost"], report["verification"]["copyHost"]):
            for schematic in snapshot["projectLinks"]["schematics"]:
                parent = schematic["uuid"]
                schematic["pages"].append({"uuid": second_pages[parent], "parentSchematicUuid": parent})
        for pair in (write["sourcePair"], write["copyPair"]):
            pair["pageIds"].append(second_pages[pair["schematicId"]])
        for pages, uid in ((report["sourcePagesBefore"], "new-source-page"),
                           (report["pairedVerification"]["sourcePages"], "new-source-page"),
                           (report["pairedVerification"]["copyPages"], "new-copy-page")):
            extra = deepcopy(pages[0])
            extra.update(uuid=uid, documentUuid=uid, drawingSha256="e" * 64)
            extra["electrical"].update(components=3, pins=5, canonicalNetlistSha256="9" * 64)
            pages.append(extra)
        report["pairedVerification"]["copyPages"].reverse()
        self.assertEqual(review(*data)["pairedCopyReview"]["status"], "paired-copy-verified")
        report["pairedVerification"]["sourcePages"][0]["uuid"] = "new-source-page"
        self.assertEqual(review(*data)["pairedCopyReview"]["status"], "unverified")

    def test_null_parent_must_also_have_no_reverse_owner_for_detached(self):
        data = fixture()
        links = data[0]["verification"]["copyHost"]["projectLinks"]
        links["parentBoardName"] = None
        self.assertEqual(review(*data)["pairing"]["reopenedCopy"]["status"], "unknown")
        for field in ("boards", "schematics"):
            links[field] = data[0]["maskedHost"]["projectLinks"][field]
        self.assertEqual(review(*data)["pairing"]["reopenedCopy"]["status"], "detached")
        del links["parentBoardName"]
        self.assertEqual(review(*data)["pairing"]["reopenedCopy"]["status"], "unknown")

    def test_missing_page_ambiguous_membership_or_mismatched_reverse_links_remain_unknown(self):
        for mode in ("other-project", "missing-member", "duplicate-board", "wrong-pcb", "wrong-sch-parent",
                     "missing-frozen-page", "wrong-page-parent", "duplicate-page", "shared-page"):
            with self.subTest(mode=mode):
                data = fixture()
                links = data[0]["verification"]["sourceHost"]["projectLinks"]
                sch = links["schematics"][0]
                if mode == "other-project":
                    links["project"] = "other"
                elif mode == "missing-member":
                    links["boards"] = []
                elif mode == "duplicate-board":
                    links["boards"].append(deepcopy(links["boards"][0]))
                elif mode == "wrong-pcb":
                    links["pcb"] = "other"
                elif mode == "wrong-sch-parent":
                    sch["parentBoardName"] = "another"
                elif mode == "missing-frozen-page":
                    sch["pages"][0]["uuid"] = "another"
                elif mode == "wrong-page-parent":
                    sch["pages"][0]["parentSchematicUuid"] = "other"
                elif mode == "duplicate-page":
                    sch["pages"] *= 2
                else:
                    links["schematics"].append({**sch, "uuid": "other"})
                result = review(*data)
                self.assertEqual(result["pairing"]["reopenedSource"]["status"], "unknown")
                self.assertEqual(result["sourcePairingComparison"], "unknown")

    def test_source_is_changed_if_it_has_lost_its_binding_after_reopen(self):
        data = fixture()
        reopened = data[0]["verification"]["sourceHost"]["projectLinks"]
        reopened.update(parentBoardName=None, boards=[])
        reopened["schematics"][0]["parentBoardName"] = None
        self.assertEqual(review(*data)["sourcePairingComparison"], "changed")

    def test_copy_must_belong_to_its_saved_trial(self):
        for change in ({"saved": False}, {"copyId": "src"}, {"sourceBoardId": "outside"}):
            with self.subTest(change=change):
                data = fixture()
                data[0]["attempt"]["write"].update(change)
                result = review(*data)
                self.assertEqual(result["pairing"]["reopenedCopy"]["status"], "unknown")
                self.assertEqual(result["drc"]["changes"]["reopenedSourceToReopenedCopy"]["status"], "unknown")

    def test_counts_and_differences_use_full_drc_rows_and_multiplicity(self):
        data = fixture()
        source = data[0]["verification"]["sourceHost"]
        target = data[0]["verification"]["copyHost"]
        row = {"kind": "Netlist Error", "rule": "Import Changes", "objects": [["pin", "J1"]]}
        source["drc"] = [row, row]
        target["drc"] = [{**row, "objects": [["pin", "J2"]]}]
        changes = review(*data)["drc"]["changes"]["reopenedSourceToReopenedCopy"]
        self.assertEqual(changes["importChanges"], {"before": 2, "after": 1})
        self.assertEqual(changes["removed"], [{"count": 2, "record": row}])
        self.assertEqual(changes["added"], [{"count": 1, "record": target["drc"][0]}])
        del target["drc"]
        self.assertEqual(review(*data)["drc"]["stages"]["reopenedCopy"]["status"], "unknown")

    def test_cli_reads_legacy_report_and_preserves_observed_drc_with_unknown_ownership(self):
        helper = CASE.parent / "schematic_pair_review.py"
        child = subprocess.run([sys.executable, "-B", str(helper), str(CASE / "direct-gap-1.json")],
                               check=True, capture_output=True, encoding="utf8", timeout=15)
        result = json.loads(child.stdout)
        self.assertTrue(all(s["status"] == "unknown" for s in result["pairing"].values()))
        stages = result["drc"]["stages"]
        self.assertEqual([stages[k]["total"] for k in ("original", "masked", "reopenedSource", "reopenedCopy")],
                         [12, 14, 14, 11])
        self.assertEqual(stages["reopenedCopy"]["kinds"], {"Safe Spacing": 11})
        self.assertEqual(result["drc"]["changes"]["reopenedSourceToReopenedCopy"]["importChanges"],
                         {"before": 1, "after": 0})
        self.assertEqual(result["netlistConsistency"], "unverified")
