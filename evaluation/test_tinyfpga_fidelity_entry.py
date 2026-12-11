"""Run the public fidelity audit entry point with isolated, offline cache states."""
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fidelity_audit import DOMAINS, audit
import fidelity_tinyfpga
from holdout import MANIFEST
from tinyfpga_electrical import BOARD, HASHES


class TinyFpgaFidelityEntry(unittest.TestCase):
    def setUp(self):
        self.raw = (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
                    / "ChatElectra" / "holdout-v1")
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)

    def seed_board(self, board):
        for name in (board["id"]+Path(board["path"]).suffix, board["id"]+".rights.txt"):
            source = self.raw/name
            if not source.is_file():
                self.skipTest("frozen baseline unavailable locally: "+name)
            copyfile(source, self.cache/name)

    def seed_electrical(self):
        folder = Path("tinyfpga-electrical", BOARD["revision"])
        dst = self.cache/folder
        dst.mkdir(parents=True)
        for name in HASHES:
            source = self.raw/folder/name
            if not source.is_file():
                self.skipTest("pinned electrical source unavailable locally: "+name)
            copyfile(source, dst/name)
        return dst

    def assert_legacy_gates(self, report):
        self.assertIs(report["nativeFidelity"], False)
        self.assertEqual({r["id"]: r["status"] for r in report["fullImportGates"]},
                         {k: "unverified" for k in DOMAINS})

    def assert_archived_counts(self, electrical):
        upstream = electrical["upstream"]["counts"]
        self.assertEqual(upstream["schematicToExportGroups"], 70)
        self.assertEqual(upstream["matchedEndpointIdentities"], 224)
        differences = electrical["upstream"]["footprintDifferences"]
        self.assertIn("J3", {row["reference"] for row in differences})
        self.assertEqual(electrical["native"]["physicalPadRows"], 231)
        self.assertEqual(electrical["native"]["comparablePhysicalPads"], 130)
        self.assertEqual(electrical["native"]["counts"]["unverified-designator"], 101)
        spatial = electrical["native"]["drcMarkerCorrespondence"]
        self.assertEqual(spatial["counts"], {"priorUniqueNumbering": 130, "additionalSpatialRows": 28,
                                             "spatialRowsMatchingSourceNet": 28, "unlocatedRows": 73})
        self.assertEqual(spatial["references"], {"ie5": "J1", "ie105": "J2"})
        self.assertTrue(spatial["allFourMarkerInventoriesEqual"])
        owners = electrical["native"]["placementOwnership"]
        self.assertEqual(owners["status"], "replayed")
        self.assertEqual((owners["uniqueGeometricOwners"], owners["matchingComponentAngles"]), (45, 45))
        self.assertEqual((owners["uniquePhysicalPadCandidates"], owners["matchingPadShapeSizeAngle"]), (231, 231))
        previous = owners["previousCoverage"]
        self.assertEqual((previous["priorUniquePinInventory"], previous["priorDrcMarkers"], previous["newlyProved"],
                          previous["remaining"]), (130, 28, 73, 0))
        self.assertEqual(len(set(previous["newlyProvedSdkIds"])), 73)
        self.assertEqual(set(owners["stages"]), {"original", "before", "source", "copy"})
        for stage in owners["stages"].values():
            self.assertEqual((stage["boundPhysicalPads"], stage["matchedNets"], stage["alsoSharingEntireComponentPayload"]),
                             (231, 231, 231))
        for key, name in (("capture", "native-geometry.json"), ("report", "owner-summary.json")):
            self.assertEqual(Path(owners[key]["file"]).name, name)
            self.assertEqual(owners[key]["sha256LF"], fidelity_tinyfpga.PINNED[name])
        self.assertIs(electrical["native"]["originalSchematicImported"], False)

    def test_archive_is_available_without_supplementary_cache(self):
        self.seed_board(BOARD)
        report = audit(BOARD, self.cache)
        electrical = report["tinyfpgaElectrical"]
        self.assertEqual(electrical["cacheReplay"]["status"], "not-cached")
        self.assert_archived_counts(electrical)
        self.assert_legacy_gates(report)

    def test_replay_from_all_five_pinned_files(self):
        self.seed_board(BOARD)
        self.seed_electrical()
        report = audit(BOARD, self.cache)
        electrical = report["tinyfpgaElectrical"]
        self.assertEqual(electrical["cacheReplay"]["status"], "replayed")
        self.assertEqual(electrical["cacheReplay"]["matchesArchivedReports"], {"upstream": True, "nativePads": True})
        self.assert_archived_counts(electrical)
        self.assert_legacy_gates(report)

    def test_present_but_damaged_symbol_cache_cannot_replay(self):
        self.seed_board(BOARD)
        sources = self.seed_electrical()
        with (sources/"TinyFPGA-BX-cache.lib").open("ab") as file:
            file.write(b"\n# mismatched source revision\n")
        (sources/"TinyFPGA-BX.xml").unlink()
        report = audit(BOARD, self.cache)
        electrical = report["tinyfpgaElectrical"]
        self.assertEqual(electrical["cacheReplay"]["status"], "invalid-cache")
        self.assertIn("TinyFPGA-BX-cache.lib", electrical["cacheReplay"]["invalid"])
        self.assertIn("TinyFPGA-BX.xml", electrical["cacheReplay"]["missing"])
        self.assert_archived_counts(electrical)
        self.assert_legacy_gates(report)

    def test_other_board_does_not_publish_tinyfpga_evidence(self):
        other = next(b for b in MANIFEST["boards"] if b["id"] == "bmp280")
        self.seed_board(other)
        report = audit(other, self.cache)
        self.assertEqual(report["board"], other["id"])
        self.assertNotIn("tinyfpgaElectrical", report)
        self.assert_legacy_gates(report)

    def test_refuses_changed_capture_or_summary_bytes(self):
        for name in ("native-geometry.json", "owner-summary.json"):
            with self.subTest(name=name):
                payload = (fidelity_tinyfpga.ARCHIVE/name).read_bytes()
                (self.cache/name).write_bytes(payload+b" ")
                with patch.object(fidelity_tinyfpga, "ARCHIVE", self.cache), self.assertRaisesRegex(ValueError, name):
                    fidelity_tinyfpga.archive(name)

    def test_replayed_previous_coverage_must_match_pinned_summary(self):
        self.seed_board(BOARD)
        with patch.object(fidelity_tinyfpga, "previous_coverage", return_value={"remaining": 1}):
            with self.assertRaisesRegex(ValueError, "Placement ownership differs"):
                audit(BOARD, self.cache)


if __name__ == "__main__":
    unittest.main()
