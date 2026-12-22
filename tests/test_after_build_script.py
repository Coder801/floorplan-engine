"""The short summary after a build (scripts/after_build.py): what each step puts in the output."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("after_build", ROOT / "scripts" / "after_build.py")
assert spec is not None and spec.loader is not None
after_build = importlib.util.module_from_spec(spec)
sys.modules["after_build"] = after_build
spec.loader.exec_module(after_build)
Step = after_build.Step

BUILD = """[предупреждение] plumbing.yaml: fixtures.x: канализация по стене
[ошибка] room.yaml: rooms.bath.walls.w2: стена не замыкает контур
  bath «Санвузол»: 9 стен, контур замкнут, площадь 6.12 м², периметр 12.22 м
Ошибок: 1, предупреждений: 1
Этапы:
  План: строится, есть вопросы, открытых вопросов 5
  Электрика: готово
  projects/x/out/report.md
"""


def test_build_summary_keeps_verdict_errors_and_stages_only() -> None:
    lines = after_build.build_summary(Step("build", 1, BUILD))
    assert lines == [
        "Ошибок: 1, предупреждений: 1",
        "[ошибка] room.yaml: rooms.bath.walls.w2: стена не замыкает контур",
        "Этапы:",
        "  План: строится, есть вопросы, открытых вопросов 5",
        "  Электрика: готово",
    ]


def test_build_summary_without_verdict_reports_the_exit_code() -> None:
    assert after_build.build_summary(Step("build", 2, "Traceback …")) == ["сборка: код 2"]


def test_layout_summary_folds_good_sheets() -> None:
    ok = "x: tab_plan — A3 1:50 — ok\nx: tab_points — A3 1:50 — ok\n"
    assert after_build.layout_summary(Step("layout", 0, ok)) == ["листы: 2, все ok"]
    bad = ok + "x: tab_wiring — A3 1:50 — переполнен\n"
    assert after_build.layout_summary(Step("layout", 1, bad)) == [
        "листы:",
        "  x: tab_wiring — A3 1:50 — переполнен",
    ]


def test_layout_crash_shows_the_tail() -> None:
    lines = after_build.layout_summary(
        Step("layout", 1, "Traceback\nAssertionError: x: план не строится\n")
    )
    assert lines[0] == "листы: код 1"
    assert "AssertionError: x: план не строится" in lines


def test_rules_summary_keeps_violations() -> None:
    out = "x: линий 12, коробок 3 — wall 1\n  [wall] wire_3: через несущую стену\n"
    assert after_build.rules_summary(Step("rules", 1, out)) == [
        "правила: линий 12, коробок 3 — wall 1",
        "  [wall] wire_3: через несущую стену",
    ]


def test_tail_summary() -> None:
    assert after_build.tail_summary("база", Step("db", 0, "много строк")) == ["база: ok"]
    assert after_build.tail_summary("база", Step("db", 1, "a\nнет проекта")) == [
        "база: код 1",
        "a",
        "нет проекта",
    ]


def test_unknown_project_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert after_build.main(["nope"]) == 2  # нет projects/
    (tmp_path / "projects").mkdir()
    assert after_build.main(["nope"]) == 2


def test_changes_summary() -> None:
    assert after_build.changes_summary([]) == ["out/: как в git"]
    files = [f"f{i}" for i in range(10)]
    assert after_build.changes_summary(files) == [
        "out/ отличается от git (10): f0, f1, f2, f3, f4, f5, f6, f7 и ещё 2"
    ]


def test_all_projects_and_empty_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, room in (("kv1", True), ("kv2", False), ("kv3", True)):
        (tmp_path / "projects" / name).mkdir(parents=True)
        if room:
            (tmp_path / "projects" / name / "room.yaml").touch()
    monkeypatch.chdir(tmp_path)
    assert after_build.all_projects() == ["kv1", "kv3"]
    with pytest.raises(SystemExit):
        after_build.main([])
