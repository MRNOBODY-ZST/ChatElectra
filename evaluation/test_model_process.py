from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
import unittest

from model_process import run_harness


class HarnessTree(unittest.TestCase):
    def test_exit_status_and_utf8_pipes(self):
        with tempfile.TemporaryDirectory() as root:
            py = [sys.executable, "-X", "utf8", "-c"]
            out = run_harness([*py, "import sys;print(sys.stdin.read());print('done',file=sys.stderr)"],
                              "原生评测", root, 10)
            self.assertEqual(out.stdout.strip(), "原生评测")
            self.assertEqual(out.stderr.strip(), "done")
            with self.assertRaises(subprocess.CalledProcessError) as exc:
                run_harness([*py, "raise SystemExit(17)"], "test", root, 10)
            self.assertEqual(exc.exception.returncode, 17)

    def test_timeout_terminates_grandchild_but_preserves_unrelated_worker(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child = root / "child.py"
            child.write_text("import time, sys\nfrom pathlib import Path\n"
                             "Path(sys.argv[1]+'.started').touch()\ntime.sleep(2)\nPath(sys.argv[1]).touch()\n")
            worker = root / "worker.py"
            worker.write_text("import subprocess, sys, time\n"
                              "subprocess.Popen([sys.executable,'child.py','owned'])\ntime.sleep(10)\n")
            with subprocess.Popen([sys.executable, str(child), "independent"], cwd=root) as unrelated:
                start = monotonic()
                with self.assertRaises(subprocess.TimeoutExpired):
                    run_harness([sys.executable, str(worker)], "test", root, timeout=1)
                self.assertLess(monotonic()-start, 6)
                self.assertTrue((root/"owned.started").is_file())
                self.assertEqual(unrelated.wait(timeout=5), 0)
            self.assertTrue((root/"independent").is_file())
            self.assertFalse((root/"owned").is_file())
