"""Run the complete checkpoint protocol against isolated local bare repositories."""
from contextlib import chdir, redirect_stdout
from copy import deepcopy
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training"))
import sync_round as sync
from record_round import EXAMPLE, record, render
sys.path.pop(0)


class Sync(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.remote = str(root / "origin.git")
        work = root / "work"
        work.mkdir()
        self.enterContext(chdir(work))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0",
                                                  "GIT_CONFIG_GLOBAL": os.devnull,
                                                  "GIT_CONFIG_NOSYSTEM": "1"}))
        git = sync.git
        git("init", "-q", "-b", "main", "--bare", self.remote)
        git("init", "-q", "-b", "main")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Test")
        git("remote", "add", "origin", self.remote)
        Path("start").write_text("baseline")
        self.skill = Path(".agents/skills") / EXAMPLE["transfer"][0]["path"]
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("---\nname: design-power-supply\ndescription: Test\n---\n"
                              + EXAMPLE["transfer"][0]["quote"] + "。\n", encoding="utf-8")
        git("add", "--", "start", ".agents")
        git("commit", "-qm", "init")
        git("push", "-q", "origin", "main")
        self.base = git("rev-parse", "HEAD")
        self.data = deepcopy(EXAMPLE)
        self.data.update(repo_commit=self.base, run_id="run-1")
        self.data["transfer"][0]["reason"] = "演示板尚无负载电流，暂按单针核算"
        record(self.data, False)
        self.enterContext(patch.object(sync, "URLS", {self.remote}))

    def tip(self):
        return sync.git("--git-dir", self.remote, "rev-parse", "main")

    def test_preview_publish_retry_and_next_round(self):
        Path("other").write_text("leave staged")
        sync.git("add", "other")
        sync.sync(self.data, [], False)
        self.assertEqual(self.tip(), self.base)
        self.assertEqual(sync.git("rev-parse", "HEAD"), self.base)
        sync.sync(self.data, [], True)
        first = self.tip()
        self.assertEqual(sync.touched(first), {p.as_posix() for p in render(self.data)})
        self.assertEqual(sync.git("diff", "--cached", "--name-only"), "other")
        sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), first)
        self.data["round"] += 1
        self.data["batch"]["minutes_used"] += 1
        record(self.data, False)
        sync.sync(self.data, [], True)
        self.assertNotEqual(self.tip(), first)
        self.assertEqual(sync.git("rev-parse", sync.REMOTE), self.tip())
        self.assertEqual(sync.git("rev-list", "--count", self.base + ".." + self.tip()), "2")

    def test_verified_method_must_still_exist_at_publish(self):
        self.skill.write_text("uncommitted change\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "工作区"):
            sync.sync(self.data, [], True)
        sync.git("commit", "-qam", "removed method")
        with self.assertRaises(ValueError):
            sync.sync(self.data, [sync.git("rev-parse", "HEAD")], True)
        self.assertEqual(self.tip(), self.base)

    def test_changed_method_included_before_three_checkpoint_files(self):
        for path in render(self.data):
            path.unlink()
        new = "还要复核瞬态时的端口总功率"
        self.skill.write_text(self.skill.read_text(encoding="utf-8") + new + "。\n", encoding="utf-8")
        sync.git("commit", "-qam", "reviewed change")
        change = sync.git("rev-parse", "HEAD")
        self.data["skill"]["decision"] = "revise"
        self.data["transfer"][0].update(mode="change", quote=new)
        record(self.data, False)
        with self.assertRaises(ValueError):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), self.base)
        sync.sync(self.data, [change], True)
        self.assertIn(new, sync.git("show", f"{self.tip()}:{self.skill.as_posix()}"))
        self.assertEqual(sync.touched(self.tip()), {p.as_posix() for p in render(self.data)})
        self.assertEqual(sync.git("rev-parse", self.tip() + "^"), change)

    def test_origin_and_template(self):
        with patch.object(sync, "URLS", set()):
            with self.assertRaises(ValueError):
                sync.sync(self.data, [], True)
        with self.assertRaises(ValueError):
            sync.sync(EXAMPLE, [], True)
        self.assertEqual(self.tip(), self.base)

    def test_verify_material(self):
        first = next(iter(render(self.data)))
        first.write_text("{}")
        with self.assertRaises(ValueError):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), self.base)

    def test_verify_symlink(self):
        first = next(iter(render(self.data)))
        first.unlink()
        try:
            first.symlink_to(Path("start").resolve())
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows 未授予本进程创建符号链接的权限")
            raise
        with self.assertRaises(ValueError):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), self.base)

    def test_staging_interrupted_after_add(self):
        sync.git("add", "--", *map(str, render(self.data)))
        sync.sync(self.data, [], True)
        self.assertEqual(sync.touched(self.tip()), {p.as_posix() for p in render(self.data)})

    def commit_file(self, path):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"reviewed\n")
        sync.git("add", str(p))
        sync.git("commit", "-qm", "test extra commit")
        return sync.git("rev-parse", "HEAD")

    def test_explicit_extras_only(self):
        sha = self.commit_file("tests/test_added.py")
        with self.assertRaises(ValueError):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), self.base)
        sync.sync(self.data, [sha], True)
        self.assertEqual(self.tip(), sync.git("rev-parse", "HEAD"))

    def test_forbidden_extra(self):
        sha = self.commit_file("training/runs/input.md")
        with self.assertRaises(ValueError):
            sync.sync(self.data, [sha], True)
        self.assertEqual(self.tip(), self.base)

    def test_push_failure_retry(self):
        orig = sync.git

        def fail_push(*args):
            if args[0] == "push":
                raise OSError("simulated interruption")
            return orig(*args)
        with patch.object(sync, "git", fail_push), self.assertRaises(OSError):
            sync.sync(self.data, [], True)
        saved = orig("rev-parse", "HEAD")
        self.assertNotEqual(saved, self.base)
        self.assertEqual(self.tip(), self.base)
        sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), saved)

    def test_cannot_skip_unpublished_round(self):
        self.data["round"] = 2
        record(self.data, False)
        with self.assertRaisesRegex(ValueError, "首轮"):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), self.base)

    def test_recreated_history_cannot_overwrite_published_files(self):
        sync.sync(self.data, [], True)
        first = self.tip()
        for path in render(self.data):
            path.unlink()
        self.data["skill"]["evidence"] = "different"
        record(self.data, False)
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), first)

    def test_local_history_cannot_enlarge_remote_budget(self):
        sync.sync(self.data, [], True)
        first = self.tip()
        for path in render(self.data):
            path.unlink()
        self.data["batch"]["minutes_limit"] = 300
        record(self.data, False)
        self.data["round"] = 2
        record(self.data, False)
        with self.assertRaisesRegex(ValueError, "不能提高"):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), first)

    def test_intervening_batch_does_not_reset_remote_meter(self):
        sync.sync(self.data, [], True)
        other = self.data | dict(round=2, batch=self.data["batch"] | dict(id="batch-b"))
        record(other, False)
        sync.sync(other, [], True)
        tip = self.tip()
        for changes in (dict(minutes_used=0), dict(cases_limit=5)):
            resumed = self.data | dict(round=3, batch=self.data["batch"] | changes)
            with self.assertRaises(ValueError):
                sync.check_remote_sequence(resumed)
        sync.check_remote_sequence(self.data | dict(round=3))
        self.assertEqual(self.tip(), tip)

    def test_fixed_positive_count_requires_a_matching_published_run(self):
        sync.sync(self.data, [], True)
        resumed = self.data | dict(round=2)
        for change in (dict(run_id="new"), dict(case_id="other"), dict(level="L4"),
                       dict(run_id="new", case_id="other", level="L4")):
            with self.assertRaises(ValueError):
                sync.check_remote_sequence(resumed | change)
        sync.check_remote_sequence(resumed)
        new = resumed | dict(run_id="new", case_id="T0002", level="L4",
                             batch=self.data["batch"] | dict(cases_started=2))
        record(new, False)
        sync.sync(new, [], True)
        # Return to an earlier paused case in the same batch without counting it twice.
        back = self.data | dict(round=3, batch=new["batch"])
        record(back, False)
        sync.check_remote_sequence(back)

    def test_zero_new_cases_is_verified_against_published_run(self):
        sync.sync(self.data, [], True)
        continuation = self.data | dict(round=2, batch=self.data["batch"] | dict(id="next", cases_started=0))
        for change in (dict(run_id="fresh"), dict(case_id="other"), dict(level="L2")):
            with self.assertRaises(ValueError):
                sync.check_remote_sequence(continuation | change)
        record(continuation, False)
        sync.sync(continuation, [], True)
        sync.sync(continuation, [], True)
        self.assertEqual(self.tip(), sync.git("rev-parse", "HEAD"))

    def test_remote_advance(self):
        tree = sync.git("rev-parse", "HEAD^{tree}")
        other = sync.git("commit-tree", tree, "-p", self.base, "-m", "another writer")
        sync.git("push", "-q", "origin", other + ":refs/heads/main")
        with self.assertRaises(subprocess.CalledProcessError):
            sync.sync(self.data, [], True)
        self.assertEqual(self.tip(), other)
        self.assertEqual(sync.git("rev-parse", "HEAD"), self.base)


if __name__ == "__main__":
    unittest.main()
