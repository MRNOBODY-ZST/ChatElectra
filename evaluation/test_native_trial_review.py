"""Adversarial receipts for the independent native one-segment repair review."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from native_trial_review import review_trial


SOURCE = "a" * 64
MASK = "b" * 64
DIRECTORY = "c" * 64
RULES = "d" * 64
BOARD = "a" * 16
COPY = "b" * 16
NET = "KEY1"
LAYER = 2
WIDTH = 6


def record_key(kind, uid):
    return json.dumps({"id": uid, "type": kind}, separators=(",", ":"))


def line(uid, start, end):
    return {"id": uid, "net": NET, "layer": LAYER, "a": list(start), "b": list(end),
            "width": WIDTH, "locked": False}


def host(board_id, lines, rats):
    hashes = {record_key("LINE", r["id"]): sha256(json.dumps(r, sort_keys=True).encode()).hexdigest() for r in lines}
    hashes[record_key("COMPONENT", "guard")] = "1" * 64
    return {"boardId": board_id, "recordHashes": hashes, "normalizedRecordCount": len(hashes), "ruleHash": RULES,
            "rats": rats, "lines": lines, "ratlineCalculation": "active",
            "drc": [{"kind": "Clearance", "rule": "factory", "objects": ["guard", "pad"],
                     "position": {"x": 7, "y": 9}}]}


def trial_data():
    left = line("left", (0, 6), (12, 6))
    right = line("right", (60, 6), (66, 12))
    missing = line("deleted", (12, 6), (60, 6))
    # Reopening the copy can assign a different primitive ID and reverse the segment.
    replacement = line("repaired", (60, 6), (12, 6))
    gap = {"primitiveId": "gap", "net": NET, "startId": "left", "endId": "right",
           "start": {"x": 12, "y": 6}, "end": {"x": 60, "y": 6}, "length": 48}
    bare = host(BOARD, [left, right], [gap])
    original = {"board": "key-gle", "sourceSha256": SOURCE, "sourceAfterSha256": SOURCE,
                "convertedDirectorySha256": DIRECTORY, "convertedDirectoryAfterSha256": DIRECTORY,
                "host": host(BOARD, [left, missing, right], [])}
    reference = {"status": "masked-source-verified", "sourceSha256": SOURCE, "maskedSha256": MASK,
                 "removedPcbRecords": 1, "referenceRecord": ["LINE", "deleted", 0, NET, LAYER, 12, 6, 60, 6, WIDTH, 0]}
    proof = {"status": "masked-source-verified", "sourceSha256": SOURCE, "maskedSha256": MASK,
             "removedPcbRecords": 1, "solverInput": {"sha256": MASK, "net": NET, "layer": LAYER,
                        "maxWallSeconds": 120, "maxCandidates": 2, "maxReplans": 1}}
    # The self-reported gates stay true when individual tests corrupt the underlying readbacks.
    report = {"board": "key-gle", "mode": "R1-deterministic", "phase": "completed", "status": "passed",
              "sourceSha256": SOURCE, "maskedSha256": MASK, "maskedAfterSha256": MASK,
              "maskedConvertedDirectorySha256": DIRECTORY, "maskedConvertedAfterSha256": DIRECTORY,
              "net": NET, "layer": LAYER, "wallSeconds": 30, "wallLimitSeconds": 120, "candidates": 1, "replans": 0,
              "maskedHost": bare, "attempt": {"boardId": BOARD, "net": NET, "layer": LAYER, "gap": gap,
                   "plan": {"status": "planned", "baselineId": "fixture"}, "requestId": "fixture",
                   "solverWallSeconds": 20, "write": {"copyId": COPY, "sourceBoardId": BOARD, "saved": True,
                     "requestId": "fixture", "state": "completed", "net": NET, "layer": LAYER, "widthMil": WIDTH,
                     "segments": [{"id": replacement["id"]}]}},
              "verification": {"boardId": COPY, "gates": {"targetConnected": True, "referenceCopperRestored": True},
                               "sourceHost": deepcopy(bare), "copyHost": host(COPY, [left, right, replacement], [])}}
    return report, original, reference, proof


class NativeTrialReview(unittest.TestCase):
    def assert_rejected(self, data):
        result = review_trial(*data)
        self.assertFalse(result["accepted"])
        self.assertNotEqual(result["status"], "passed")

    def test_independent_raw_reopen_proves_the_reverse_oriented_repair(self):
        result = review_trial(*trial_data())
        self.assertEqual((result["accepted"], result["status"]), (True, "passed"))

    def test_both_reopened_snapshots_mandatory_even_if_summary_reports_pass(self):
        for key in ("copyHost", "sourceHost"):
            with self.subTest(missing=key):
                data = trial_data()
                del data[0]["verification"][key]
                self.assert_rejected(data)

    def test_original_and_mask_must_both_have_active_ratline_calculation(self):
        for role in ("original", "masked"):
            with self.subTest(role=role):
                data = trial_data()
                snapshot = data[1]["host"] if role == "original" else data[0]["maskedHost"]
                snapshot["ratlineCalculation"] = "inactive"
                self.assert_rejected(data)

    def test_observed_gap_must_bind_to_two_existing_copper_anchors(self):
        for anchor in ("left", "absent"):
            with self.subTest(end_id=anchor):
                data = trial_data()
                report = data[0]
                for snapshot in (report["maskedHost"], report["verification"]["sourceHost"]):
                    snapshot["rats"][0]["endId"] = anchor
                self.assert_rejected(data)

    def test_attempt_must_match_the_source_board_net_and_layer(self):
        for field, other in (("boardId", COPY), ("net", "unrelated"), ("layer", 1)):
            with self.subTest(field=field):
                data = trial_data()
                data[0]["attempt"][field] = other
                self.assert_rejected(data)

    def test_returned_write_receipt_belongs_to_this_request_and_native_reopened_copper(self):
        for field, value in (("sourceBoardId", COPY), ("requestId", "older"), ("state", "partial"),
                             ("net", "other"), ("widthMil", 1), ("segments", [{"id": "prior"}])):
            with self.subTest(field=field):
                data = trial_data()
                data[0]["attempt"]["write"][field] = value
                self.assert_rejected(data)

    def test_solver_gap_has_both_the_observed_anchor_ids_and_positions(self):
        data = trial_data()
        gap = deepcopy(data[0]["attempt"]["gap"])
        data[0]["attempt"]["gap"] = gap
        gap["start"], gap["end"] = gap["end"], gap["start"]
        gap["startId"], gap["endId"] = gap["endId"], gap["startId"]
        self.assertTrue(review_trial(*data)["accepted"])
        gap["startId"], gap["endId"] = gap["endId"], gap["startId"]
        self.assert_rejected(data)

    def test_time_and_candidate_budgets_are_taken_from_frozen_protocol(self):
        for field, value in (("wallSeconds", 120.001), ("candidates", 0), ("candidates", 3), ("replans", 2)):
            with self.subTest(field=field, invalid=value):
                data = trial_data()
                data[0][field] = value
                self.assert_rejected(data)

    def test_geometry_and_wall_time_tolerances_include_their_declared_boundaries(self):
        data = trial_data()
        report = data[0]
        report.update(wallSeconds=120, candidates=2, replans=1)
        measured = report["verification"]["copyHost"]["lines"][-1]
        measured["width"] += 0.001
        measured["a"][0] -= 0.001
        self.assertTrue(review_trial(*data)["accepted"])

    def test_unchanged_rule_hash_does_not_cover_other_protected_objects(self):
        for role in ("sourceHost", "copyHost"):
            with self.subTest(role=role):
                data = trial_data()
                reopened = data[0]["verification"][role]
                reopened["recordHashes"][record_key("COMPONENT", "guard")] = "2" * 64
                self.assert_rejected(data)

    def test_duplicate_drc_is_an_addition_even_when_its_signature_already_existed(self):
        data = trial_data()
        existing = data[0]["verification"]["copyHost"]["drc"]
        existing.append(deepcopy(existing[0]))
        self.assert_rejected(data)

    def test_source_alias_cannot_substitute_for_an_independent_saved_copy(self):
        data = trial_data()
        report = data[0]
        report["attempt"]["write"]["copyId"] = BOARD
        report["verification"]["boardId"] = BOARD
        report["verification"]["copyHost"]["boardId"] = BOARD
        self.assert_rejected(data)

    def test_width_and_each_endpoint_axis_are_checked_against_the_private_reference(self):
        for key, axis in (("width", None), ("a", 0), ("a", 1), ("b", 0), ("b", 1)):
            with self.subTest(field=key, axis=axis):
                data = trial_data()
                measured = data[0]["verification"]["copyHost"]["lines"][-1]
                if axis is None:
                    measured[key] += 0.0011
                else:
                    measured[key][axis] += 0.0011
                self.assert_rejected(data)

    def test_unsupported_outline_with_no_candidate_remains_a_no_route_receipt(self):
        data = trial_data()
        report = data[0]
        report.update(status="unsupported", candidates=0)
        report["attempt"]["plan"] = {"status": "unsupported", "reason": "unsupported-board-outline"}
        del report["attempt"]["write"]
        del report["verification"]
        result = review_trial(*data)
        self.assertEqual((result["accepted"], result["status"]), (False, "no-route"))

    def test_unsupported_outline_cannot_claim_no_route_if_a_write_or_readback_survives(self):
        for contradictory in ("write", "verification"):
            with self.subTest(evidence=contradictory):
                data = trial_data()
                report = data[0]
                report.update(status="unsupported", candidates=0)
                report["attempt"]["plan"] = {"status": "unsupported", "reason": "unsupported-board-outline"}
                if contradictory == "write":
                    del report["verification"]
                else:
                    del report["attempt"]["write"]
                result = review_trial(*data)
                self.assertEqual((result["accepted"], result["status"]), (False, "failed-verification"))
