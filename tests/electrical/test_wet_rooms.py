"""Tests of electrical/wet_rooms.py: the doors of a wet room into dry rooms and the warning for a
box left inside."""

from __future__ import annotations

from floorplan_engine.electrical.wet_rooms import Exit, wet_exits, wet_note
from floorplan_engine.model.geometry import room_geometries
from floorplan_engine.model.schema import Plan
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_flat


def _exits(plan: Plan, room: str = "bath") -> list[Exit]:
    issues, contours = validate_plan(plan)
    assert not issues
    return wet_exits({g.room.id: g for g in room_geometries(plan, contours)}, room)


def _flat(bath_door: bool = True, kitchen_door: bool = True, kitchen_wet: bool = False) -> Plan:
    data = make_flat().model_dump()
    bath, kitchen = data["rooms"]
    if not bath_door:
        bath["openings"] = []
    if not kitchen_door:
        kitchen["openings"] = []
    kitchen["wet"] = kitchen_wet
    return Plan.model_validate(data)


def test_door_seen_from_both_sides_is_one_exit() -> None:
    """make_flat: the door is on the bathroom's w3 (1500…800 from its start), the kitchen has an
    opening there on its w1 (300…1000): one exit, on the kitchen wall."""
    assert _exits(make_flat()) == [Exit("kitchen", "w1", (300.0, 1000.0))]


def test_door_recorded_in_one_room_only() -> None:
    assert _exits(_flat(kitchen_door=False)) == [Exit("kitchen", "w1", (300.0, 1000.0))]
    assert _exits(_flat(bath_door=False)) == [Exit("kitchen", "w1", (300.0, 1000.0))]


def test_no_exit_without_a_door_or_into_a_wet_room() -> None:
    assert _exits(_flat(bath_door=False, kitchen_door=False)) == []
    assert _exits(_flat(kitchen_wet=True)) == []


def test_wet_note_says_why_and_checks_zones_below_their_top() -> None:
    high = wet_note("К1", "QF1", "Санузел", has_exit=False, height=2500)
    assert "двери в сухое помещение у него нет" in high
    assert "IP44" in high and "люк" in high
    assert "зон 0–2" not in high  # under the ceiling: above zones 1 and 2
    low = wet_note("К1", "QF2", "Санузел", has_exit=True, height=300, language="uk")
    assert "ззовні біля дверей немає вільного місця" in low
    assert "поза зонами 0–2" in low
