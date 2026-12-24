"""Check that local Git line-ending preferences never change practice archives."""
from contextlib import chdir
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SPEC = spec_from_file_location("build_kit", Path(__file__).resolve().parents[1] / "training/build_kit.py")
kit = module_from_spec(SPEC)
SPEC.loader.exec_module(kit)


class PracticeArchive(unittest.TestCase):
    def test_detector_checks_are_runnable_from_the_archive_root(self):
        intro = kit.intro("0" * 40).decode()
        for name in ("placement_delta", "tps25730ad_contract", "pullup_release", "silk_clearance",
                     "discharge_screen"):
            item = f"tests/test_{name}.py"
            with self.subTest(item=item):
                self.assertIn(item, kit.SELECT)
                self.assertIn(f"python3 {item} -v\n", intro)
                self.assertTrue((Path(__file__).resolve().parents[1] / item).is_file())

    def test_worktree_preferences_do_not_convert_blobs(self):
        with TemporaryDirectory() as folder, chdir(folder), patch.object(kit, "SELECT", [kit.BENCHMARK.rstrip("/")]):
            kit.git("init", "-q")
            expected = {}
            for rev in ("Run04", "Run05"):
                name = "L3-STM32F411-" + rev
                base = Path(kit.BENCHMARK, "Results", name)
                base.mkdir(parents=True)
                for item, data in [(name + ".epro", b"\x00\n\r\n"), ("Gerber.zip", b"\x00\n"),
                                   ("README.md", b"one\ntwo\n")]:
                    (base / item).write_bytes(data)
                    expected[(base / item).as_posix()] = data
            kit.git("-c", "core.autocrlf=false", "add", ".")
            tree = kit.git("write-tree").decode().strip()
            for value in ("true", "input", "false"):
                with self.subTest(autocrlf=value):
                    kit.git("config", "--local", "core.autocrlf", value)
                    self.assertEqual(kit.export(tree), expected)
                    self.assertEqual(kit.git("config", "--local", "core.autocrlf").strip(), value.encode())


if __name__ == "__main__":
    unittest.main()
