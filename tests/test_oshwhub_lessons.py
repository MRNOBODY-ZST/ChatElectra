"""Exercise the real project index without touching the user's knowledge library."""
import pytest

from training.tools import oshwhub_lessons as lessons

KEY = "20261226t154048z-demo"


@pytest.fixture
def notes(tmp_path, monkeypatch):
    folder = tmp_path / "lessons"
    folder.mkdir()
    monkeypatch.setattr(lessons, "LESSONS", folder)
    monkeypatch.setenv("CHATELECTRA_KB_LIBRARY", str(tmp_path / "library.sqlite3"))
    note = folder / f"{KEY}.md"
    note.write_text("# 训练样例\n\n## 首稿\n定位孔间距待核。\n", encoding="utf8")
    return note


def test_check_is_read_only_and_rejects_a_stale_revision(notes):
    with pytest.raises(ValueError, match="未在"):
        lessons.check(KEY)
    assert not lessons.local_library.library_path().exists()
    first = lessons.check(KEY, sync=True)
    assert first["changed"] and first["locator"].startswith("L")
    assert lessons.check(KEY)["card"] == first["card"]
    assert not lessons.check(KEY, sync=True)["changed"]
    notes.write_text("# 训练样例\n定位槽反例已复测。", encoding="utf8")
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
