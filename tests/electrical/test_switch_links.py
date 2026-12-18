"""Which switch turns on what (switch_links.py): from controls, or assumed by group, room and
switch label."""

from __future__ import annotations

from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.issues import parse_model

SW = {"room": "r", "wall": "w1", "height": 900, "group": "QF1"}
CEIL = {"room": "r", "type": "downlight", "group": "QF1"}


def _elec(points: list[dict[str, object]]) -> Electrical:
    elec, issues = parse_model(Electrical, {"points": points}, "e.yaml")
    assert elec is not None, issues
    return elec


def _links(elec: Electrical) -> dict[str, tuple[tuple[str, ...], bool]]:
    return {lk.switch: (lk.targets, lk.assumed) for lk in switch_links(elec)}


def test_controls_from_source_win() -> None:
    elec = _elec(
        [
            {"id": "s1", "type": "switch", "offset": 500, "controls": ["l2"], **SW},
            {"id": "l1", "ceiling": [1000, 1000], **CEIL},
            {"id": "l2", "ceiling": [2000, 1000], **CEIL},
        ]
    )
    assert _links(elec) == {"s1": (("l2",), False)}


def test_note_hints_and_rest() -> None:
    elec = _elec(
        [
            {"id": "s_bra", "type": "switch", "offset": 500, "note": "бра", **SW},
            {"id": "s_main", "type": "switch", "offset": 800, **SW},
            {"id": "s_led", "type": "switch", "offset": 1100, "note": "підсвітка кухні", **SW},
            {"id": "sc", "type": "sconce", "room": "r", "wall": "w2", "offset": 900,
             "height": 1500, "group": "QF1"},
            {"id": "l1", "ceiling": [1000, 1000], **CEIL},
            {"id": "led", "type": "led_output", "room": "r", "wall": "w3", "offset": 500,
             "height": 2200, "group": "QF1", "note": "підсвітка кухні"},
            # A light of another group is not linked
            {"id": "other", "ceiling": [2000, 2000], "room": "r", "type": "downlight",
             "group": "QF2"},
        ]
    )  # fmt: skip
    links = _links(elec)
    assert links["s_bra"] == (("sc",), True)
    assert links["s_led"] == (("led",), True)
    assert links["s_main"] == (("l1",), True)  # whatever the hinted ones did not take


def test_no_group_no_link() -> None:
    sw = {k: v for k, v in SW.items() if k != "group"}
    elec = _elec(
        [
            {"id": "s1", "type": "switch", "offset": 500, **sw},
            {"id": "l1", "ceiling": [1000, 1000], **CEIL},
        ]
    )
    assert switch_links(elec) == []  # no link is invented


def test_switch_outside_takes_lights_of_rooms_without_a_switch() -> None:
    # A switch by the door outside: the group's lights where the group has no switch of its own
    elec = _elec(
        [
            {"id": "s_out", "type": "switch", "offset": 500, **SW},
            {"id": "s_bath", "type": "switch", "offset": 500, **{**SW, "room": "bath"}},
            {"id": "l_store", "ceiling": [500, 500], **{**CEIL, "room": "store"}},
            {"id": "l_bath", "ceiling": [500, 500], **{**CEIL, "room": "bath"}},
        ]
    )
    links = _links(elec)
    assert links["s_out"] == (("l_store",), True)
    assert links["s_bath"] == (("l_bath",), True)


def test_switch_outside_with_every_light_switched_gets_nothing() -> None:
    elec = _elec(
        [
            {"id": "s_out", "type": "switch", "offset": 500, **SW},
            {"id": "s_bath", "type": "switch", "offset": 500, **{**SW, "room": "bath"}},
            {"id": "l_bath", "ceiling": [500, 500], **{**CEIL, "room": "bath"}},
        ]
    )
    assert "s_out" not in _links(elec)


def test_light_named_in_controls_is_not_guessed_onto_another_switch() -> None:
    # Decision 2026-12-09: the hall switch names its lights; the two-key switch without controls
    # takes the rest of the room, not the hall's lights too
    elec = _elec(
        [
            {"id": "s_hall", "type": "switch", "offset": 500, "controls": ["l_hall"], **SW},
            {"id": "s_two", "type": "switch", "offset": 800, "keys": 2, **SW},
            {"id": "l_hall", "ceiling": [500, 500], **CEIL},
            {"id": "l_main", "ceiling": [2000, 1000], **CEIL},
        ]
    )
    links = _links(elec)
    assert links["s_hall"] == (("l_hall",), False)
    assert links["s_two"] == (("l_main",), True)


def test_named_lights_are_guessed_when_nothing_else_is_left() -> None:
    elec = _elec(
        [
            {"id": "s1", "type": "switch", "offset": 500, "controls": ["l1"], **SW},
            {"id": "s2", "type": "switch", "offset": 800, **SW},
            {"id": "l1", "ceiling": [500, 500], **CEIL},
        ]
    )
    assert _links(elec)["s2"] == (("l1",), True)  # as before: all lights of the group


def test_pass_switch_controls_leave_its_lights_to_the_pair() -> None:
    # The other pass switch of the pair turns on the same lights
    elec = _elec(
        [
            {"id": "p1", "type": "pass_switch", "offset": 500, "controls": ["l1"], **SW},
            {"id": "p2", "type": "pass_switch", "offset": 800, **SW},
            {"id": "l1", "ceiling": [500, 500], **CEIL},
            {"id": "l2", "ceiling": [2000, 1000], **CEIL},
        ]
    )
    assert _links(elec)["p2"] == (("l1", "l2"), True)


def test_a_plain_switch_is_not_guessed_into_a_light_from_several_places() -> None:
    """Decision 2026-12-18: the lights a pass or a cross switch names are not guessed onto a plain
    switch without controls (it takes the rest); a pass switch without controls still may."""
    elec = _elec(
        [
            {"id": "p1", "type": "pass_switch", "offset": 500, "controls": ["l1"], **SW},
            {"id": "x", "type": "cross_switch", "offset": 600, "controls": ["l1"], **SW},
            {"id": "p2", "type": "pass_switch", "offset": 700, **SW},
            {"id": "k", "type": "switch", "offset": 900, **SW},
            {"id": "l1", "ceiling": [500, 500], **CEIL},
            {"id": "o1", "type": "led_output", "wall": "w1", "offset": 2000, "height": 2000,
             "room": "r", "group": "QF1"},
        ]
    )  # fmt: skip
    links = _links(elec)
    assert links["k"] == (("o1",), True)
    assert "l1" in links["p2"][0]
