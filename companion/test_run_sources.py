import subprocess
import tempfile
import unittest
from pathlib import Path

from chatelectra import checkout_at_launch, compare_controller_sources, controller_sources


class LaunchSourcesTests(unittest.TestCase):
    def test_shared_turn_parser_is_part_of_the_controller_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parser = root / "evaluation/model_process.py"
            parser.parent.mkdir()
            parser.write_bytes(b"# turn parser\n")
            baseline = controller_sources(root)
            self.assertIn("evaluation/model_process.py", baseline)
            (parser.parent / "unrelated-fixture.py").write_bytes(b"# not a controller\n")
            self.assertEqual(compare_controller_sources(baseline, controller_sources(root)), 1)
            parser.write_bytes(b"# changed parser\n")
            with self.assertRaisesRegex(ValueError, "evaluation/model_process.py"):
                compare_controller_sources(baseline, controller_sources(root))

    def test_checkout_and_exact_source_bytes_change_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "-q"], check=True)
            script = root / "extension/scripts/decision.mjs"
            script.parent.mkdir(parents=True)
            script.write_bytes(b"// first\r\n")
            subprocess.run([*git, "-c", "core.autocrlf=false", "add", "."], check=True)
            subprocess.run([*git, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
                            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"], check=True)
            head, clean = checkout_at_launch(root)
            self.assertTrue(clean)
            baseline = controller_sources(root)
            self.assertEqual(compare_controller_sources(baseline, controller_sources(root)), 1)
            (root / "notes.md").write_text("edited during development")
            self.assertEqual(checkout_at_launch(root), (head, False))
            self.assertEqual(compare_controller_sources(baseline, controller_sources(root)), 1)
            script.write_bytes(b"// first\n")
            with self.assertRaisesRegex(ValueError, "extension/scripts/decision.mjs"):
                compare_controller_sources(baseline, controller_sources(root))
            script.unlink()
            replacement = root / "companion/model.py"
            replacement.parent.mkdir()
            replacement.write_text("pass")
            with self.assertRaisesRegex(ValueError, "companion/model.py, extension/scripts/decision.mjs"):
                compare_controller_sources(baseline, controller_sources(root))

    def test_unversioned_checkout_and_legacy_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(checkout_at_launch(Path(directory)), (None, None))
        with self.assertRaisesRegex(ValueError, "did not record"):
            compare_controller_sources(None, {})
