"""Exercise the checkpoint CLI in disposable workspaces only."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "training" / "record_round.py"


class RoundRecord(unittest.TestCase):
    def setUp(self):
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.root = Path(workdir.name)
        self.training = self.root / "training"
        self.training.mkdir()
        shutil.copyfile(SCRIPT, self.training / SCRIPT.name)
        shutil.copyfile(SCRIPT.with_name("skill_transfer.py"), self.training / "skill_transfer.py")
        self.enterContext(patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0", "GIT_CONFIG_GLOBAL": os.devnull,
                                                  "GIT_CONFIG_NOSYSTEM": "1"}))
        self.input = self.root / "summary.json"
        self.example = json.loads(self.invoke("--example"))
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        row = self.example["transfer"][0]
        self.skill = self.root / ".agents/skills" / row["path"]
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("---\nname: design-power-supply\ndescription: Test\n---\n"
                              + row["quote"] + "。\n", encoding="utf-8")
        self.git("add", "--", ".agents")
        self.git("commit", "-qm", "baseline")
        self.example["repo_commit"] = self.git("rev-parse", "HEAD")
        row["reason"] = "演示板尚无负载电流，暂按单针核算"
        self.progress = self.training / "progress/demo-01/0001.json"
        self.log = self.training / "skill-log/demo-01/0001.md"
        self.pointer = self.training / "progress/NEXT.md"

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def invoke(self, *args, fail=False):
        result = subprocess.run([sys.executable, "training/record_round.py", *args],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2 if fail else 0, result.stderr)
        return result.stderr if fail else result.stdout

    def write(self, fail=False, **updates):
        self.input.write_text(json.dumps(self.example | updates), encoding="utf-8")
        return self.invoke(self.input.name, fail=fail)

    def test_check_and_replay(self):
        self.input.write_text(json.dumps(self.example), encoding="utf-8")
        self.assertIn("剩余 115 分钟", self.invoke("--check", self.input.name))
        self.assertFalse(self.pointer.parent.exists())
        self.assertFalse(self.log.parent.parent.exists())
        self.write()
        self.assertEqual(json.loads(self.progress.read_text(encoding="utf-8")), self.example)
        self.assertIn("pending", self.log.read_text(encoding="utf-8"))
        self.assertIn("demo-01/0001.json", self.pointer.read_text(encoding="utf-8"))
        before = self.pointer.stat().st_mtime_ns
        self.write()
        self.assertEqual(self.pointer.stat().st_mtime_ns, before)

    def test_global_sequence_across_runs(self):
        self.write()
        first = self.progress.read_bytes()
        self.write(checks="overwrite", fail=True)
        self.write(round=3, fail=True)
        self.write(round=2, batch=self.example["batch"] | {"minutes_used": 0}, fail=True)
        for key in ("minutes_limit", "cases_limit"):
            self.write(round=2, batch=self.example["batch"] | {key: 300}, fail=True)
        for change in (dict(run_id="second"), dict(case_id="another"), dict(level="L4"),
                       dict(run_id="second", case_id="another", level="L4")):
            self.write(round=2, fail=True, **change)
        self.write(round=2, run_id="second", case_id="T0002", status="blocked", pending_write=True,
                   batch=self.example["batch"] | {"cases_started": 2})
        latest = self.pointer.read_bytes()
        self.assertIn(b"second/0002.json", latest)
        self.write(fail=True)
        self.assertEqual(latest, self.pointer.read_bytes())
        self.assertEqual(first, self.progress.read_bytes())

    def test_switching_batches_cannot_reset_usage_or_raise_limits(self):
        batch = self.example["batch"]
        self.write(batch=batch | dict(minutes_used=120, cases_started=3))
        self.write(round=2, batch=batch | dict(id="second"))
        before = self.pointer.read_bytes()
        self.write(round=3, fail=True)
        self.write(round=3, batch=batch | dict(minutes_limit=200, minutes_used=120, cases_started=3), fail=True)
        self.assertEqual(self.pointer.read_bytes(), before)
        self.write(round=3, batch=batch | dict(minutes_used=120, cases_started=3))

    def test_zero_new_cases_requires_matching_incomplete_run(self):
        self.example["input_sha256"] = "c" * 64
        continuation = self.example["batch"] | dict(id="next", cases_started=0)
        self.write(fail=True, batch=continuation)
        self.write()
        for change in (dict(run_id="new"), dict(case_id="T0002"), dict(family_id="new"),
                       dict(input_sha256="b" * 64), dict(track="P"), dict(source_id="OH-18")):
            with self.subTest(change=change):
                self.write(fail=True, round=2, batch=continuation, **change)
        self.write(round=2, batch=continuation)
        self.write(round=3, batch=continuation, status="done", stage="done",
                   input_sha256="a" * 64, output_sha256="b" * 64, fail=True)
        self.write(round=3, batch=continuation, status="done", stage="done", output_sha256="b" * 64)
        self.write(round=4, fail=True,
                   batch=continuation | dict(id="later"))

    def test_do_not_clobber_manual_edits(self):
        self.write()
        edited = self.pointer.read_bytes() + b"pending local edits"
        self.pointer.write_bytes(edited)
        self.write(round=2, fail=True)
        self.assertEqual(self.pointer.read_bytes(), edited)
        self.assertFalse(self.progress.with_name("0002.json").exists())

    def test_interrupted_write(self):
        self.write()
        self.pointer.unlink()
        self.log.unlink()
        self.write(run_id="collision", fail=True)
        self.write()
        self.assertTrue(self.pointer.is_file() and self.log.is_file())
        self.log.write_text("edited", encoding="utf-8")
        self.write(fail=True)
        self.assertEqual(self.log.read_text(encoding="utf-8"), "edited")

    def test_untrusted_paths_and_private_fields(self):
        for key, value in (("run_id", "../../escape"), ("run_id", "/outside"), ("cookie", "private"),
                           ("risks", "foo@example.com"), ("checks", "ghp_" + "x" * 36),
                           ("next_action", "token=example"), ("stage", "/Users/demo/private"),
                           ("resume_requires", "ok\n# injected"), ("environment", {"token": "x"})):
            with self.subTest(key=key, value=value):
                self.assertNotIn(value if isinstance(value, str) else "private",
                                 self.write(fail=True, **{key: value}))
        self.assertFalse(self.pointer.parent.exists())

    def test_symlinks(self):
        actual = self.root / "other"
        actual.mkdir()
        try:
            self.pointer.parent.symlink_to(actual, target_is_directory=True)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows 未授予本进程创建符号链接的权限")
            raise
        self.write(fail=True)
        self.assertEqual(list(actual.iterdir()), [])
        self.pointer.parent.unlink()
        self.log.parent.mkdir(parents=True)
        self.log.symlink_to(actual / "outside")
        self.write(fail=True)
        self.assertFalse(self.progress.exists())
        self.log.unlink()
        (self.root / "link").symlink_to(self.input)
        self.invoke("link", fail=True)
        self.assertFalse(self.progress.exists())

    def test_budget_score_hash_and_status_checks(self):
        for changes in ({"batch": self.example["batch"] | {"minutes_used": 121}},
                        {"batch": self.example["batch"] | {"cases_started": 4}},
                        {"scores": {"first": 101, "revised": None}}, {"output_sha256": "short"},
                        {"status": "done", "stage": "done"}, {"round": True},
                        {"skill": self.example["skill"] | {"decision": "unknown"}}):
            with self.subTest(changes=changes):
                self.write(fail=True, **changes)
        done = dict(status="done", stage="done", input_sha256="a" * 64, output_sha256="b" * 64)
        self.write(pending_write=True, fail=True, **done)
        self.write(**done)
        self.assertIn("done", self.pointer.read_text(encoding="utf-8"))

    def test_requires_real_reachable_production_method_before_record(self):
        row = self.example["transfer"][0]
        data = dict(self.example)
        del data["transfer"]
        self.input.write_text(json.dumps(data), encoding="utf-8")
        self.invoke(self.input.name, fail=True)
        for invalid in ([], [row, row], [row | {"path": "learn-power-layout/SKILL.md"}],
                        [row | {"path": "../../private.md"}], [row | {"quote": "从未写入主 Skill 的方法"}],
                        [row | {"reason": "token=private"}], [row | {"reason": "TODO"}]):
            self.write(transfer=invalid, fail=True)
        for reason in ("已分别核对单针与整板负载，现有方法能检出两者混算。",
                       "仅核题面，未取得各负载峰值，沿用现行核算方法待复测"):
            self.assertIn("示例理由", self.write(
                transfer=[row | {"mode": "retain", "reason": reason}],
                skill=self.example["skill"] | {"decision": "retain"}, fail=True))
        self.assertIn("训练任务书", self.write(
            transfer=[row | {"path": "chatelectra-agent/references/oshwhub-reroute.md"}], fail=True))
        self.write(skill=self.example["skill"] | {"decision": "revise"}, fail=True)
        self.write(transfer=[row | {"mode": "change"}],
                   skill=self.example["skill"] | {"decision": "add"}, fail=True)
        self.assertFalse(self.pointer.exists())

    def test_change_requires_new_prose_and_link_in_committed_tree(self):
        row = self.example["transfer"][0]
        page = self.skill.parent / "references/power.md"
        page.parent.mkdir()
        quote = "逐一比较单针和整组电流的上限"
        draft = dict(skill=self.example["skill"] | {"decision": "revise"},
                     transfer=[row | {"path": "design-power-supply/references/power.md",
                                      "quote": quote, "mode": "change"}])
        page.write_text(quote + "。\n", encoding="utf-8")
        self.git("add", "--", ".agents")
        self.git("commit", "-qm", "orphan page")
        self.assertIn("直接链接", self.write(**draft, fail=True))
        original = self.skill.read_text(encoding="utf-8")
        self.skill.write_text(original + "`[电流](references/power.md)`\n", encoding="utf-8")
        self.git("commit", "-qam", "example link only")
        self.assertIn("直接链接", self.write(**draft, fail=True))
        entry = self.skill.read_text(encoding="utf-8") + "[电流](references/power.md)\n"
        self.skill.write_text(entry, encoding="utf-8")
        self.assertIn("工作区", self.write(**draft, fail=True))
        page.write_text(f"<!-- {quote} -->\n", encoding="utf-8")
        self.git("commit", "-qam", "comment only")
        self.assertIn("正文", self.write(**draft, fail=True))
        page.write_text(quote + "。\n", encoding="utf-8")
        self.git("commit", "-qam", "reviewed rule")
        self.write(**draft)
        self.assertIn(quote, self.log.read_text(encoding="utf-8"))
        self.git("add", "training/progress", "training/skill-log")
        self.git("commit", "-qm", "checkpoint")
        self.write(round=2, **draft, fail=True)  # cannot re-use a stale baseline
        self.write(round=2, repo_commit=self.git("rev-parse", "HEAD"), **draft, fail=True)

    def test_retraction_requires_evidence_and_a_remaining_method(self):
        row = self.example["transfer"][0]
        change = dict(skill=self.example["skill"] | {"decision": "remove"},
                      transfer=[row | {"mode": "remove"}])
        self.write(**change, fail=True)
        new = "分别核对端口总功率和瞬态负载"
        change["transfer"].append(row | {"mode": "change", "quote": new})
        self.write(**change, fail=True)
        text = self.skill.read_text(encoding="utf-8")
        self.skill.write_text(text.replace(row["quote"], new), encoding="utf-8")
        self.git("commit", "-qam", "replace withdrawn advice")
        self.write(**change)
