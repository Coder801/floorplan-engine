"""The analysis cache file and key (service/analysis/analysis_cache.py); the cache in a run —
tests/service/test_llm_analyzer.py."""

from __future__ import annotations

from pathlib import Path

from floorplan_engine.service.analysis import analysis_cache as ac
from floorplan_engine.service.analysis.llm_backends import ApiBackend, ClaudeCodeBackend


def _key(project: Path, system: str = "правила", context: str = "модель") -> str:
    return ac.step_key(project, "fake", system, context)


def test_the_key_follows_every_input(tmp_path: Path) -> None:
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "a.jpg").write_bytes(b"1")
    key = _key(tmp_path)
    assert _key(tmp_path) == key
    assert _key(tmp_path, system="правила!") != key
    assert _key(tmp_path, context="модель!") != key
    assert ac.step_key(tmp_path, "other", "правила", "модель") != key
    (tmp_path / "source" / "a.jpg").write_bytes(b"2")
    changed = _key(tmp_path)
    assert changed != key
    (tmp_path / "source" / "a.jpg").rename(tmp_path / "source" / "b.jpg")  # a name counts too
    assert _key(tmp_path) != changed
    renamed = _key(tmp_path)
    (tmp_path / "source" / ".DS_Store").write_bytes(b"finder")  # not an input
    assert _key(tmp_path) == renamed
    (tmp_path / "answers.yaml").write_text("answers: {}\n", "utf-8")
    assert _key(tmp_path) != renamed


def test_backend_id_names_the_model() -> None:
    assert ac.backend_id(ApiBackend(model="claude-sonnet-5-5", effort="low")) == (
        "api:claude-sonnet-5-5:low"
    )
    assert ac.backend_id(ClaudeCodeBackend()).startswith("claude-code:claude-opus-5-5")


def test_save_and_load(tmp_path: Path) -> None:
    assert ac.load(tmp_path) == {}
    entry = ac.Entry("a", "b", {"room.yaml": "units: mm\n"}, "готово")
    ac.save(tmp_path, {"intake.yaml,room.yaml": entry})
    assert ac.load(tmp_path) == {"intake.yaml,room.yaml": entry}


def test_a_damaged_or_old_file_is_empty(tmp_path: Path) -> None:
    for text in ("{", "[]", '{"version": 0, "steps": {}}', '{"version": 1, "steps": {"x": 1}}'):
        (tmp_path / ac.CACHE_FILE).write_text(text, "utf-8")
        assert ac.load(tmp_path) == {}
