"""Assumptions by code after the analyzer (service/analysis/defaults.py, automation-plan step 9)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from floorplan_engine.service.analysis import defaults
from floorplan_engine.service.analysis.defaults import (
    MARK,
    Q_BOARD,
    Q_MATERIAL,
    Q_MEDIA,
    Q_SEWER,
    Q_SOCKET,
    Q_SWITCH,
    fill_defaults,
    fill_electrical,
    fill_intake,
    fill_project,
)
from floorplan_engine.validation.validate import validate_project

ROOM = """units: mm
name: "Тест"
language: uk
default_wall_thickness: 120
source: photo
rooms:
  - id: r
    name: "Кімната"
    walls:
      - { id: w1, length: 3000 }
      - { id: w2, length: 4000 }
      - { id: w3, length: 3000 }
      - { id: w4, length: 4000 }
"""
ELEC = """units: mm
points:
  # кухня
  - { id: r_socket_1, room: r, wall: w2, offset: 500, type: socket, count: 2 }  # лист 3
  - { id: r_data_1, room: r, wall: w2, offset: 500, type: data }
  - { id: r_switch_1, room: r, wall: w1, offset: 300, type: switch, height: 1000 }
  - { id: r_switch_2, room: r, wall: w1, offset: 300, type: pass_switch }
  - id: r_switch_3
    room: r
    wall: w3
    offset: 800
    type: switch
  - { id: r_socket_2, room: r, wall: w4, offset: 900, type: socket, height: 1100 }  # лист 3
  - { id: r_thermo_1, room: r, wall: w4, offset: 2000, type: thermostat }
  - { id: r_light_1, room: r, ceiling: [1000, 1000], type: light }
board:
  room: r
  wall: w4
  offset: 200
"""
INTAKE = """sources:
  - { file: "source/a.pdf" }   # план
questions:
  - id: q1
    stage: plan
    text: "Обмер?"
    answer: text
    severity: major
"""


def _files(**over: str) -> dict[str, str]:
    return {"room.yaml": ROOM, "electrical.yaml": ELEC, "intake.yaml": INTAKE, **over}


def _questions(text: str) -> dict[str, dict[str, object]]:
    return {q["id"]: q for q in yaml.safe_load(text)["questions"]}


def test_fills_missing_heights_and_keeps_given() -> None:
    text, changes = fill_electrical(ELEC)
    points = {p["id"]: p for p in yaml.safe_load(text)["points"]}
    assert points["r_socket_1"]["height"] == 300
    assert points["r_data_1"]["height"] == 300  # the frame of the socket
    assert points["r_switch_2"]["height"] == 1000  # a frame-mate gave it
    assert points["r_switch_3"]["height"] == 900
    assert points["r_socket_2"]["height"] == 1100  # from the source: not overwritten
    assert "height" not in points["r_thermo_1"]  # no typical height: the core asks the model
    assert "height" not in points["r_light_1"]
    assert yaml.safe_load(text)["board"]["height"] == 1700
    assert len(changes) == 5


def test_text_is_kept_and_comments_added() -> None:
    text, _ = fill_electrical(ELEC)
    lines = text.splitlines()
    assert lines[2] == "  # кухня"
    assert lines[3].endswith(f"# лист 3; {MARK}")
    assert "height: 300" in lines[3]
    assert lines[6].endswith("# рамка: высота как у r_switch_1")
    assert f"    height: 900  # {MARK}" in lines
    assert f"  height: 1700  # {MARK}" in lines
    # The lines without a change are byte for byte
    untouched = [s for s in ELEC.splitlines() if "r_socket_2" in s or "r_light_1" in s]
    assert all(s in lines for s in untouched)


def test_null_height_is_filled_in_place() -> None:
    elec = "points:\n  - { id: a, room: r, wall: w1, offset: 1, type: socket, height: null }\n"
    text, _ = fill_electrical(elec)
    assert text == (
        "points:\n  - { id: a, room: r, wall: w1, offset: 1, type: socket, height: 300 }"
        f"  # {MARK}\n"
    )


def test_unparsable_or_flow_list_is_left_alone() -> None:
    assert fill_electrical("points: [")[1] == []
    flow = "points: [{ id: a, room: r, wall: w1, offset: 1, type: socket }, { id: b }]\n"
    assert fill_electrical(flow) == (flow, [])  # no room for the comment: the model fills


def test_questions_are_added_after_the_models_own() -> None:
    filled = fill_defaults(_files())
    intake = filled.files["intake.yaml"]
    assert intake.startswith(INTAKE)  # the model's text stays byte for byte
    qs = _questions(intake)
    assert list(qs) == ["q1", Q_MATERIAL, Q_SOCKET, Q_SWITCH, Q_BOARD, Q_MEDIA]
    assert qs[Q_SOCKET]["target"] == "points.r_socket_1.height"
    assert qs[Q_SOCKET]["also"] == ["points.r_data_1.height"]
    assert qs[Q_SOCKET]["assumption"] == 300
    assert qs[Q_SWITCH] == {
        "id": Q_SWITCH,
        "stage": "electrical",
        "target": "points.r_switch_3.height",
        "text": qs[Q_SWITCH]["text"],
        "answer": "value",
        "unit": "mm",
        "assumption": 900,
    }
    assert "Вимикачі" in str(qs[Q_SWITCH]["text"])  # the project language (uk)
    assert qs[Q_BOARD]["target"] == "board.height"
    assert qs[Q_MATERIAL]["option_labels"] == {
        "concrete": "Бетон",
        "claydite": "Керамзитобетон",
        "brick": "Цегла",
        "aerated": "Газоблок",
    }
    assert qs[Q_MEDIA]["severity"] == "minor" and "target" not in qs[Q_MEDIA]


def test_idempotent() -> None:
    first = fill_defaults(_files())
    again = fill_defaults(_files(**first.files))
    assert again.files == {} and again.changes == []


def test_the_model_passes_the_core_check(tmp_path: Path) -> None:
    for name, text in _files().items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    elec = ELEC.replace("type: thermostat }", "type: thermostat, height: 900 }")
    (tmp_path / "electrical.yaml").write_text(elec, encoding="utf-8")
    filled = fill_project(tmp_path)
    assert filled.changes
    assert not validate_project(tmp_path).errors


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    for name, text in _files().items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert fill_project(tmp_path, write=False).changes
    assert (tmp_path / "electrical.yaml").read_text("utf-8") == ELEC
    assert (tmp_path / "intake.yaml").read_text("utf-8") == INTAKE


def test_only_writable_files_change() -> None:
    filled = fill_defaults(_files(), writable=["intake.yaml", "room.yaml"])
    assert set(filled.files) == {"intake.yaml"}
    qs = _questions(filled.files["intake.yaml"])
    assert Q_SOCKET not in qs  # no point carries the comment yet
    assert Q_MATERIAL in qs and Q_MEDIA in qs


def test_a_new_point_without_height_joins_the_question() -> None:
    first = fill_defaults(_files())
    elec = first.files["electrical.yaml"] + ""
    elec = elec.replace(
        "board:",
        "  - { id: r_socket_3, room: r, wall: w3, offset: 2000, type: socket }\nboard:",
    )
    second = fill_defaults(_files(**{**first.files, "electrical.yaml": elec}))
    qs = _questions(second.files["intake.yaml"])
    assert list(qs) == ["q1", Q_MATERIAL, Q_SOCKET, Q_SWITCH, Q_BOARD, Q_MEDIA]  # in place
    assert qs[Q_SOCKET]["also"] == ["points.r_data_1.height", "points.r_socket_3.height"]
    assert "(3 шт.)" in str(qs[Q_SOCKET]["text"])
    assert "intake.yaml: вопрос typical_socket_height — поля" in " ".join(second.changes)


def test_a_field_asked_by_the_model_is_not_asked_again() -> None:
    intake = INTAKE + (
        "  - id: q2\n    stage: electrical\n    target: points.r_socket_1.height\n"
        '    text: "Розетка у плити?"\n    answer: value\n    unit: mm\n'
        "  - id: q3\n    stage: plan\n    target: default_wall_material\n"
        '    text: "Стіни?"\n    answer: choice\n    options: [brick, concrete]\n'
    )
    qs = _questions(fill_defaults(_files(**{"intake.yaml": intake})).files["intake.yaml"])
    assert qs[Q_SOCKET]["target"] == "points.r_data_1.height" and "also" not in qs[Q_SOCKET]
    assert Q_MATERIAL not in qs


def test_no_questions_when_the_source_gave_everything() -> None:
    room = ROOM.replace("source: photo", "source: photo\ndefault_wall_material: brick")
    elec = (
        "points:\n  - { id: a, room: r, wall: w1, offset: 1, type: socket, height: 300 }\n"
        "board: { room: r, wall: w4, offset: 200, height: 1500 }\n"
    )
    assert fill_defaults(_files(**{"room.yaml": room, "electrical.yaml": elec})).changes == []


SEWER_RISERS = (
    "risers:\n  - { id: riser_1, room: r, at: [100, 100] }\n"
    "  - { id: riser_2, room: r, at: [900, 100], sewer: false }\n"
    "  - { id: riser_3, room: r, at: [500, 100], sewer_inlet: 50 }\n"
)


@pytest.mark.usefixtures("plumbing_on")
def test_sewer_inlet_question() -> None:
    plumbing = SEWER_RISERS
    qs = _questions(fill_defaults(_files(**{"plumbing.yaml": plumbing})).files["intake.yaml"])
    assert qs[Q_SEWER]["target"] == "risers.riser_1.sewer_inlet" and "also" not in qs[Q_SEWER]
    assert qs[Q_SEWER]["assumption"] == 100 and qs[Q_SEWER]["stage"] == "plumbing"


def test_no_sewer_question_while_plumbing_is_off() -> None:
    """Plumbing switched off (model/plumbing.PLUMBING_ENABLED): no question about its file."""
    files = fill_defaults(_files(**{"plumbing.yaml": SEWER_RISERS})).files
    assert Q_SEWER not in _questions(files.get("intake.yaml", ""))


def test_questions_key_missing_empty_or_null() -> None:
    wanted = [
        {"id": Q_MEDIA, "stage": "electrical", "text": "Де?", "answer": "text", "severity": "minor"}
    ]
    for intake in (
        "sources: []\n",
        "sources: []\nquestions: []\n",
        "questions:\nsources: []\n",
        "",
    ):
        text, changes = fill_intake(intake, wanted)
        assert changes == [f"intake.yaml: вопрос {Q_MEDIA}"], intake
        assert [q["id"] for q in yaml.safe_load(text)["questions"]] == [Q_MEDIA]


def test_question_ids_are_stable_and_never_qn() -> None:
    ids = {Q_SOCKET, Q_SWITCH, Q_BOARD, Q_MATERIAL, Q_MEDIA, Q_SEWER}
    assert all(i.startswith(defaults.PREFIX) for i in ids)
    assert len(ids) == 6


def test_typical_heights_match_the_prompt() -> None:
    prompt = Path(defaults.__file__).with_name("analyzer_prompt.md").read_text(encoding="utf-8")
    assert "300 / 900 / 1700" in prompt
    assert "розетка 300, выключатель 900" in prompt  # the note edit sets them by itself
    assert "typical_" in prompt
