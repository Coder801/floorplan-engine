"""Question "which key turns on what" (switch_questions.py, decision 2026-12-21)."""

from __future__ import annotations

from typing import Any

from floorplan_engine.electrical.switch_questions import SWITCH_PREFIX, switch_questions
from floorplan_engine.model.intake import QSeverity, Stage
from floorplan_engine.model.schema import Electrical
from tests.conftest import make_plan
from tests.electrical.conftest import RECT, wall_point


def _dl(pid: str, x: float) -> dict[str, Any]:
    return {"id": pid, "room": "r", "type": "downlight", "ceiling": [x, 1500], "group": "QF1"}


def _elec(*switches: dict[str, Any]) -> Electrical:
    return Electrical.model_validate({"points": [*switches, _dl("l1", 1000), _dl("l2", 2000)]})


def test_two_guessed_keys_in_a_room_ask_which_turns_on_what() -> None:
    elec = _elec(
        wall_point("s1", "switch", "w1", 500, 900, "QF1"),
        wall_point("s2", "switch", "w1", 1500, 900, "QF1"),
    )
    (q,) = switch_questions(make_plan(RECT), elec)
    assert q.id == f"{SWITCH_PREFIX}r"
    assert q.stage is Stage.LIGHTING and q.severity is QSeverity.MINOR
    assert q.object == "point:s1"
    assert q.text.startswith("Комната: какая клавиша что включает?")
    assert "№1 Выключатель — №3, 4; №2 Выключатель — №3, 4" in q.text


def test_a_two_key_switch_alone_is_asked_too() -> None:
    elec = _elec({**wall_point("s1", "switch", "w1", 500, 900, "QF1"), "keys": 2})
    assert [q.id for q in switch_questions(make_plan(RECT), elec)] == [f"{SWITCH_PREFIX}r"]


def test_one_key_or_controls_leave_nothing_to_ask() -> None:
    plan = make_plan(RECT)
    assert switch_questions(plan, _elec(wall_point("s1", "switch", "w1", 500, 900, "QF1"))) == []
    named = _elec(
        {**wall_point("s1", "switch", "w1", 500, 900, "QF1"), "controls": ["l1"]},
        {**wall_point("s2", "switch", "w1", 1500, 900, "QF1"), "controls": ["l2"]},
    )
    assert switch_questions(plan, named) == []
