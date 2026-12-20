"""Only the needed sections of the rules (service/analysis/prompt_sections.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.intake import INTAKE_FILE
from floorplan_engine.model.plumbing import PLUMBING_FILE
from floorplan_engine.service.analysis import llm_backends
from floorplan_engine.service.analysis import prompt_sections as ps
from floorplan_engine.service.analysis.analyzer import MODEL_FILES
from floorplan_engine.service.analysis.llm_backends import FLOOR_HEATING_PART
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE

ALL_STEP = (
    "Что ты возвращаешь",
    "Главные правила",
    "Выжимка из PDF",
    "Черновой план по масштабу",
    "room.yaml — план",
    "electrical.yaml — электрика",
    "furniture.yaml — мебель",
    "plumbing.yaml — вода и канализация",
    "intake.yaml — источники, этапы, вопросы",
    "Раунды",
)


def _titles(text: str) -> list[str]:
    return [title for title, _ in ps.split(text)[1]]


def _system(task: str, files: tuple[str, ...], pdf: bool = False) -> list[str]:
    return _titles(ps.system_prompt(ps.Need(task, frozenset(files), pdf)))


def test_every_heading_of_the_rules_is_in_the_table() -> None:
    """A new `# ` section of analyzer_prompt.md must get a line in SECTIONS, and the table names
    only sections that exist: nothing is dropped silently."""
    titles = _titles(llm_backends.PROMPT)
    assert sorted(titles) == sorted(ps.SECTIONS)
    assert len(titles) == len(set(titles))


def test_the_file_stays_whole() -> None:
    """Claude Code sessions read the file whole: the role and all sections give it back."""
    head, sections = ps.split(llm_backends.PROMPT)
    assert head.startswith("Ты — анализатор") and not head.lstrip().startswith("#")
    assert head + "".join(body for _, body in sections) == llm_backends.PROMPT


def test_hash_lines_in_code_blocks_are_not_headings() -> None:
    text = "роль\n# A\n```yaml\n# комментарий\n```\nтекст\n# B\nконец\n"
    head, sections = ps.split(text)
    assert head == "роль\n" and [t for t, _ in sections] == ["A", "B"]
    assert "# комментарий" in sections[0][1]


def test_an_unknown_heading_is_an_error() -> None:
    with pytest.raises(ValueError, match="Новый раздел"):
        ps.system_prompt(ps.Need(ps.ANALYSIS, frozenset()), "роль\n# Новый раздел\nтекст\n")


def test_full_analysis_with_and_without_a_pdf() -> None:
    assert _system(ps.ANALYSIS, MODEL_FILES, pdf=True) == list(ALL_STEP)
    without = _system(ps.ANALYSIS, MODEL_FILES)
    assert "Выжимка из PDF" not in without and "Черновой план по масштабу" not in without
    assert len(without) == len(ALL_STEP) - 2


def test_plan_and_electrical_steps() -> None:
    plan = _system(ps.ANALYSIS, (INTAKE_FILE, ROOM_FILE), pdf=True)
    assert "Черновой план по масштабу" in plan and "Раунды" in plan
    assert not {"electrical.yaml — электрика", "furniture.yaml — мебель"} & set(plan)
    electrical = _system(
        ps.ANALYSIS, (INTAKE_FILE, ELECTRICAL_FILE, PLUMBING_FILE, FURNITURE_FILE), pdf=True
    )
    assert "Выжимка из PDF" in electrical and "Черновой план по масштабу" not in electrical
    assert "room.yaml — план" in electrical  # walls, origin and the id rules


def test_targeted_steps() -> None:
    furniture = _system(ps.TARGETED, (FURNITURE_FILE,), pdf=True)
    assert furniture == [
        "Что ты возвращаешь",
        "Главные правила",
        "Выжимка из PDF",
        "room.yaml — план",
        "furniture.yaml — мебель",
        "Точечный разбор",
    ]
    heating = _system(ps.TARGETED, (FLOOR_HEATING_PART,))
    assert "electrical.yaml — электрика" in heating and "furniture.yaml — мебель" not in heating
    assert "intake.yaml — источники, этапы, вопросы" not in heating and "Раунды" not in heating


def test_answer_check_and_note() -> None:
    check = _system(ps.CHECK, (ROOM_FILE,))
    assert check == [
        "Главные правила",
        "room.yaml — план",
        "intake.yaml — источники, этапы, вопросы",
        "Проверка ответа",
    ]
    assert "plumbing.yaml — вода и канализация" in _system(ps.CHECK, (ROOM_FILE, PLUMBING_FILE))
    note = _system(ps.NOTE, (ELECTRICAL_FILE,))
    assert note == [
        "Главные правила",
        "room.yaml — план",
        "electrical.yaml — электрика",
        "Правка по заметке",
    ]


def test_has_pdf(tmp_path: Path) -> None:
    assert not ps.has_pdf(tmp_path)
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "photo.jpg").write_bytes(b"jpeg")
    assert not ps.has_pdf(tmp_path)
    (tmp_path / "source" / "plan.PDF").write_bytes(b"%PDF")
    assert ps.has_pdf(tmp_path)
