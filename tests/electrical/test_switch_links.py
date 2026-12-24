"""Which switch turns on what (switch_links.py): from controls, or assumed by group, room and
switch label."""

from __future__ import annotations

from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.issues import parse_model
from tests.conftest import make_plan
from tests.electrical.conftest import OPEN_PLAN, wall_point

SW = {"room": "r", "wall": "w1", "height": 900, "group": "QF1"}
CEIL = {"room": "r", "type": "downlight", "group": "QF1"}


def _elec(points: list[dict[str, object]]) -> Electrical:
    elec, issues = parse_model(Electrical, {"points": points}, "e.yaml")
    assert elec is not None, issues
    return elec


def _links(elec: Electrical) -> dict[str, tuple[tuple[str, ...], bool]]:
    return {lk.switch: (lk.targets, lk.assumed) for lk in switch_links(elec, None)}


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
    assert switch_links(elec, None) == []  # no link is invented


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
    # The hall switch names its lights; the two-key switch without controls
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
    """The lights a pass or a cross switch names are not guessed onto a plain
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


# In an open-plan room a plain switch without controls guesses only the
# lights of its share of the room: its zone, and the zones with no switch, to the nearest one
THREE_ZONES = [
    {"name": "Коридор", "walls": ["w1", "w2"]},
    {"name": "Зал", "walls": ["w3", "w4"]},
    {"name": "Кухня", "walls": ["w5", "w6"]},
]


def _zoned_plan() -> Plan:
    data = make_plan(OPEN_PLAN).model_dump(exclude_unset=True)
    data["rooms"][0]["zones"] = THREE_ZONES
    return Plan.model_validate(data)


def _zoned_points() -> Electrical:
    sconce = {"type": "sconce", "height": 1800}
    return _elec(
        [
            {**wall_point("k1", "switch", "w1", 1500, 900, "QF1")},
            {**wall_point("k2", "switch", "w4", 1500, 900, "QF1")},
            {**wall_point("a1", "sconce", "w2", 1000, 0, "QF1"), **sconce},
            {**wall_point("b1", "sconce", "w3", 2000, 0, "QF1"), **sconce},
            {**wall_point("c1", "sconce", "w6", 2500, 0, "QF1"), **sconce},  # x 500: by k1
            {**wall_point("c2", "sconce", "w5", 500, 0, "QF1"), **sconce},  # x 5500: by k2
        ]
    )


def test_open_plan_switch_takes_its_zone_and_the_nearest_unswitched_lights() -> None:
    links = {
        lk.switch: (lk.targets, lk.assumed) for lk in switch_links(_zoned_points(), _zoned_plan())
    }
    assert links == {"k1": (("a1", "c1"), True), "k2": (("b1", "c2"), True)}


def test_without_the_plan_the_switches_split_the_room_in_file_order() -> None:
    assert _links(_zoned_points()) == {"k1": (("a1", "b1"), True), "k2": (("c1", "c2"), True)}


def test_switches_in_one_zone_split_its_lights() -> None:
    """Two switches of one zone no longer turn on the same lamps: each lamp goes to one of
    them, the nearest piece first (k1 by a1 on w2, k2 now beside it)."""
    elec = _zoned_points()
    elec.points[1] = elec.points[1].model_copy(update={"wall": "w2", "offset": 2000})
    links = {lk.switch: lk.targets for lk in switch_links(elec, _zoned_plan())}
    assert set(links["k1"]).isdisjoint(links["k2"])
    assert sorted(links["k1"] + links["k2"]) == ["a1", "b1", "c1", "c2"]


def test_switches_of_one_post_split_by_kind() -> None:
    # A two-key and a one-key switch side by side: lamps by kind, the two-key one takes two kinds
    elec = _elec(
        [
            {"id": "s2", "type": "switch", "offset": 500, "keys": 2, **SW},
            {"id": "s1", "type": "switch", "offset": 500, **SW},
            {"id": "d1", "ceiling": [1000, 1000], **CEIL},
            {"id": "d2", "ceiling": [2000, 1000], **CEIL},
            {"id": "pe", "ceiling": [1500, 1500], **{**CEIL, "type": "pendant"}},
            {"id": "led", "type": "led_output", "room": "r", "wall": "w3", "offset": 500,
             "height": 2200, "group": "QF1"},
        ]
    )  # fmt: skip
    links = _links(elec)
    assert links == {"s2": (("d1", "d2", "led"), True), "s1": (("pe",), True)}


def test_a_switch_in_one_post_with_a_wall_lamp_turns_it_on() -> None:
    # Bedside switches under their lamps; the door switch takes the ceiling
    elec = _elec(
        [
            {"id": "door", "type": "switch", "offset": 300, **SW},
            {"id": "bed1", "type": "switch", "wall": "w2", "offset": 400,
             **{k: v for k, v in SW.items() if k != "wall"}},
            {"id": "bed2", "type": "switch", "wall": "w2", "offset": 2400,
             **{k: v for k, v in SW.items() if k != "wall"}},
            {"id": "sc1", "type": "sconce", "room": "r", "wall": "w2", "offset": 400,
             "height": 1100, "group": "QF1"},
            {"id": "sc2", "type": "sconce", "room": "r", "wall": "w2", "offset": 2400,
             "height": 1100, "group": "QF1"},
            {"id": "d1", "ceiling": [1000, 1000], **CEIL},
        ]
    )  # fmt: skip
    links = _links(elec)
    assert links == {
        "door": (("d1",), True),
        "bed1": (("sc1",), True),
        "bed2": (("sc2",), True),
    }


def test_a_guessed_pass_pair_and_plain_switches_do_not_share_lamps() -> None:
    """A pass pair without controls is one share of the split: its lamps are on no plain
    switch (a lamp cannot hang on a pass pair and a plain switch at once)."""
    elec = _elec(
        [
            {"id": "k", "type": "switch", "offset": 500, "keys": 2, **SW},
            {"id": "p1", "type": "pass_switch", "offset": 600, **SW},
            {"id": "p2", "type": "pass_switch", "offset": 3000, **SW},
            {"id": "d1", "ceiling": [1000, 1000], **CEIL},
            {"id": "sc", "type": "sconce", "room": "r", "wall": "w2", "offset": 900,
             "height": 1500, "group": "QF1"},
        ]
    )  # fmt: skip
    links = _links(elec)
    assert links["p1"] == links["p2"]
    assert set(links["k"][0]).isdisjoint(links["p1"][0])
    assert sorted(links["k"][0] + links["p1"][0]) == ["d1", "sc"]
