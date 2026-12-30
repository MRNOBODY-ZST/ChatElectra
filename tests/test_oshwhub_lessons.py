"""Exercise the real project index without touching the user's knowledge library."""
import hashlib
import json
import os
import subprocess

import pytest

from training.tools import oshwhub_lessons as lessons

KEY = "20261226t154048z-demo"
ROW = {"path": "pcb-routing-style/SKILL.md", "mode": "retain",
       "quote": "按实际钻孔与槽壁检查间距", "reason": "练习板的孔槽反例已由正式方法覆盖"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=lessons.ROOT, text=True).strip()


def receipt(note, row=None, *, commit=True, base=None):
    proof = note.parents[1] / "transfers" / (note.stem + ".json")
    proof.parent.mkdir(exist_ok=True)
    data = {"repo_commit": base or git("rev-parse", "HEAD"), "transfer": [row or ROW],
            "source_sha256": hashlib.sha256(note.read_text(encoding="utf-8").encode()).hexdigest()}
    proof.write_text(json.dumps(data), encoding="utf-8")
    if commit:
        git("add", "--", ".agents", "training")
        git("commit", "-qm", "case and transfer")
    return proof


@pytest.fixture
def notes(tmp_path, monkeypatch):
    folder = tmp_path / "training" / "oshwhub-study" / "lessons"
    folder.mkdir(parents=True)
    monkeypatch.setattr(lessons, "ROOT", tmp_path)
    monkeypatch.setattr(lessons, "LESSONS", folder)
    monkeypatch.setenv("CHATELECTRA_KB_LIBRARY", str(tmp_path / "library.sqlite3"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    skill = tmp_path / ".agents/skills" / ROW["path"]
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: pcb-routing-style\ndescription: Test\n---\n" + ROW["quote"] + "。\n", encoding="utf8")
    git("add", ".agents")
    git("commit", "-qm", "baseline")
    monkeypatch.setattr(lessons, "LEGACY", git("rev-parse", "HEAD"))
    note = folder / f"{KEY}.md"
    note.write_text("# 训练样例\n\n## 首稿\n定位孔间距待核。\n", encoding="utf8")
    return note


def test_check_is_read_only_and_rejects_a_stale_revision(notes):
    receipt(notes)
    with pytest.raises(ValueError, match="未在"):
        lessons.check(KEY)
    assert not lessons.local_library.library_path().exists()
    first = lessons.check(KEY, sync=True)
    assert first["changed"] and first["locator"].startswith("L")
    assert lessons.check(KEY)["card"] == first["card"]
    assert not lessons.check(KEY, sync=True)["changed"]
    notes.write_text("# 训练样例\n定位槽反例已复测。", encoding="utf8")
    with pytest.raises(ValueError, match="案例摘要"):
        lessons.check(KEY, sync=True)
    receipt(notes)
    with pytest.raises(ValueError, match="未在"):
        lessons.check(KEY)
    second = lessons.check(KEY, sync=True)
    assert first["sha256"] != second["sha256"]
    assert "首稿" in lessons.local_library.source(lessons.SCOPE, KEY, first["sha256"])["text"]
    hit = lessons.kb.search(None, "定位槽反例", lessons.SCOPE)["hits"][0]
    assert hit["id"] == second["card"]


def test_independent_batches_and_scopes(notes):
    other = "20261227t000000z-test"
    notes.with_name(other + ".md").write_text(notes.read_text(encoding="utf8"), encoding="utf8")
    receipt(notes)
    receipt(notes.with_name(other + ".md"), base=lessons.LEGACY)
    lessons.local_library.import_file(notes, "project:other", KEY, "其他项目")
    lessons.check(other, sync=True)
    with pytest.raises(ValueError, match="未在"):
        lessons.check(KEY)
    lessons.check(KEY, sync=True)
    assert lessons.check(other)["document"] == other


@pytest.mark.parametrize("key", ["../private", "20261226t154048z-demo/../a", "trial", KEY + ".md"])
def test_only_explicit_case_ids(notes, key):
    with pytest.raises(ValueError, match="文档 ID"):
        lessons.check(key, sync=True)
    assert not lessons.local_library.library_path().exists()


def test_no_library_write_before_production_evidence(notes):
    with pytest.raises(ValueError, match="缺少"):
        lessons.check(KEY, sync=True)
    receipt(notes, commit=False)
    with pytest.raises(ValueError, match="一起提交"):
        lessons.check(KEY, sync=True)
    receipt(notes, ROW | {"mode": "change"})
    with pytest.raises(ValueError, match="旧文"):
        lessons.check(KEY, sync=True)
    assert not lessons.local_library.library_path().exists()


def test_old_receipt_uses_the_issuing_revision_after_retraction(notes):
    skill = lessons.ROOT / ".agents/skills" / ROW["path"]
    previous = skill.read_text(encoding="utf8")
    quote = "同时排查相邻信号下的参考铜缺口"
    skill.write_text(previous + quote, encoding="utf8")
    receipt(notes, ROW | {"mode": "change", "quote": quote})
    issued = git("rev-parse", "HEAD")
    assert lessons.check(KEY, transfer_only=True)["verified_commit"] == issued
    assert not lessons.local_library.library_path().exists()
    skill.write_text(previous, encoding="utf8")
    git("commit", "-qam", "narrow a rule")
    with pytest.raises(ValueError, match="正文"):
        lessons.check(KEY, transfer_only=True, current=True)
    with pytest.raises(ValueError, match="正文"):
        lessons.check(KEY, sync=True, current=True)
    assert not lessons.local_library.library_path().exists()
    assert lessons.check(KEY, sync=True)["verified_commit"] == issued


def test_only_exact_legacy_note_is_allowed_without_receipt(notes, monkeypatch):
    git("add", "training")
    git("commit", "-qm", "last pre-gate snapshot")
    monkeypatch.setattr(lessons, "LEGACY", git("rev-parse", "HEAD"))
    assert lessons.check(KEY, transfer_only=True)["legacy"] == lessons.LEGACY
    with pytest.raises(ValueError, match="历史案例"):
        lessons.check(KEY, current=True, sync=True)
    notes.write_text("新内容", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少"):
        lessons.check(KEY, sync=True)
    assert not lessons.local_library.library_path().exists()


def test_draft_pins_the_frozen_input_and_cannot_be_accepted_unchanged(notes):
    data = lessons.draft(KEY, lessons.LEGACY)
    assert data["repo_commit"] == lessons.LEGACY
    assert data["source_sha256"] == hashlib.sha256(notes.read_bytes()).hexdigest()
    receipt(notes, data["transfer"][0])
    with pytest.raises(ValueError, match="transfer.path"):
        lessons.check(KEY, sync=True)
    assert not lessons.local_library.library_path().exists()


def test_current_transfer_checks_issued_head_and_worktree(notes):
    receipt(notes)
    issued = git("rev-parse", "HEAD")
    assert lessons.check(KEY, transfer_only=True, current=True)["current_commit"] == issued
    git("commit", "--allow-empty", "-qm", "unrelated revision")
    head = git("rev-parse", "HEAD")
    skill = lessons.ROOT / ".agents/skills" / ROW["path"]
    previous = skill.read_bytes()
    skill.write_bytes(previous + b"worktree drift")
    with pytest.raises(ValueError, match="工作区"):
        lessons.check(KEY, sync=True, current=True)
    assert not lessons.local_library.library_path().exists()
    skill.write_bytes(previous)
    proof = lessons.check(KEY, sync=True, current=True)
    assert proof["verified_commit"] == issued
    assert proof["current_commit"] == head
    assert proof["changed"]


def test_restore_after_earlier_snapshot_merged_on_another_branch(notes, monkeypatch):
    # main first imported an older snapshot, then merged the later LEGACY
    # checkpoint. An earlier merge touching this path is not a new revision.
    git("switch", "-qc", "study")
    git("add", "training")
    git("commit", "-qm", "first lesson")
    first = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-qm", "last pre-gate snapshot")
    monkeypatch.setattr(lessons, "LEGACY", git("rev-parse", "HEAD"))
    git("switch", "-q", "main")
    git("merge", "--no-ff", "-qm", "first import", first)
    git("merge", "--no-ff", "-qm", "final import", "study")
    assert lessons.check(KEY, transfer_only=True)["legacy"] == lessons.LEGACY
    with pytest.raises(ValueError, match="历史案例"):
        lessons.check(KEY, current=True, transfer_only=True)
    original = notes.read_bytes()
    notes.write_bytes(original + b"revision\n")
    git("commit", "-qam", "post-gate edit")
    notes.write_bytes(original)
    with pytest.raises(ValueError, match="缺少"):
        lessons.check(KEY, transfer_only=True)
    git("commit", "-qam", "restore bytes without receipt")
    with pytest.raises(ValueError, match="缺少"):
        lessons.check(KEY, transfer_only=True)
    assert not lessons.local_library.library_path().exists()
