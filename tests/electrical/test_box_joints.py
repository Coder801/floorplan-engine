"""Joints in junction boxes by core (electrical/box_joints.py, decisions 2026-11-28): the colours
of each cable, which core joins which, spare cores and warnings; two 2-core cables to two-key,
pass and cross switches from a box (decision 2026-12-18)."""

from __future__ import annotations

from typing import Any

import pytest

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.box_joints import (
    SWITCH_PAIR_MARK,
    BoxJoint,
    BoxWarning,
    BoxWires,
    Core,
    End,
    box_joints,
    box_switch_mark,
    cores,
)
from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical, ElectricalPoint
from tests.conftest import room_wiring
from tests.conftest import wall_point as _pt

L3 = (Core("brown", "L"), Core("blue", "N"), Core("yellow_green", "PE"))


def _lamp(pid: str, x: float, kind: str = "downlight", group: str = "QF1") -> dict[str, Any]:
    return {"id": pid, "room": "r", "type": kind, "ceiling": [x, 2000], "group": group}


def _only(wiring: Wiring, elec: Electrical) -> BoxWires:
    out = box_joints(wiring, elec)
    assert len(out) == 1
    (w,) = out.values()
    assert w is not None
    return w


def _run_to(wiring: Wiring, target: str) -> Run:
    return next(r for r in wiring.runs if r.target == target)


def _joint(w: BoxWires, role: str, key: int | None = None) -> BoxJoint:
    return next(j for j in w.joints if j.role == role and (key is None or j.key == key))


@pytest.mark.parametrize(
    ("mark", "n"),
    [("3x1.5", 3), ("NYM 5х2,5", 5), ("2x4", 2), ("4×1.5", 4), ("UTP cat.6", None),
     ("7x1.5", None), ("", None)],
)  # fmt: skip
def test_cores_from_cable_type(mark: str, n: int | None) -> None:
    assert cores(mark) == n


@pytest.mark.parametrize(
    ("point", "mark", "expected"),
    [
        ({"type": "switch", "keys": 2}, "3x1.5", (SWITCH_PAIR_MARK, True)),
        ({"type": "pass_switch"}, "3x1.5", (SWITCH_PAIR_MARK, True)),
        ({"type": "cross_switch"}, "3x1.5", (SWITCH_PAIR_MARK, True)),
        ({"type": "cross_switch"}, "4x1.5", (SWITCH_PAIR_MARK, True)),
        ({"type": "cross_switch"}, "5x1.5", ("5x1.5", False)),
        ({"type": "switch"}, "3x1.5", ("3x1.5", False)),
        ({"type": "switch", "keys": 2}, "5x1.5", ("5x1.5", False)),  # the group cable has enough
        ({"type": "socket"}, "3x2.5", ("3x2.5", False)),
    ],
)
def test_box_switch_mark(point: dict[str, Any], mark: str, expected: tuple[str, bool]) -> None:
    """From a box a two-key, a pass or a cross switch takes two 2-core cables (an assumption:
    only 2- and 3-core cable on site, decision 2026-12-18) unless the group cable is a single one
    with enough cores (four, five for a cross switch)."""
    p = ElectricalPoint.model_validate(_pt("p", point.pop("type"), 500, 900, "QF1", **point))
    assert box_switch_mark(p, mark, False) == expected


def test_one_key_switch_blue_back_marked_brown() -> None:
    """A one-key switch on 3x1.5: brown — the phase to it, blue — the switched phase back with
    brown heat shrink, PE to the common PE; the light: brown switched, blue N."""
    wiring, elec = room_wiring(
        [_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1", controls=["l1"])]
    )
    w = _only(wiring, elec)
    feed, sw, lamp = _run_to(wiring, w.box), _run_to(wiring, "k1"), _run_to(wiring, "l1")
    assert sw.mark == "3x1.5"  # the group's
    cores_by = dict(w.cores)
    assert cores_by[feed.id] == L3
    assert cores_by[sw.id] == (
        Core("brown", "L"),
        Core("blue", "SW", 1, "brown"),
        Core("yellow_green", "PE"),
    )
    assert cores_by[lamp.id] == (
        Core("brown", "SW", 1),
        Core("blue", "N"),
        Core("yellow_green", "PE"),
    )
    assert [j.role for j in w.joints] == ["L", "N", "PE", "SW"]
    assert _joint(w, "L").ends == (End(feed.id, "brown"), End(sw.id, "brown"))
    assert _joint(w, "N").ends == (End(feed.id, "blue"), End(lamp.id, "blue"))
    assert len(_joint(w, "PE").ends) == 3
    assert _joint(w, "SW") == BoxJoint(
        "SW", (End(sw.id, "blue"), End(lamp.id, "brown")), 1, "k1", False
    )
    assert w.spare == () and w.warnings == () and w.sleeves == 4


def test_link_by_group_and_room_is_assumed() -> None:
    wiring, elec = room_wiring([_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1")])
    assert _joint(_only(wiring, elec), "SW").assumed


def test_two_key_switch_takes_two_pairs_and_a_key_per_light_cable() -> None:
    """A two-key switch from a box: two 2x1.5 (decision 2026-12-18) — the first brown L, blue key
    1 (marked brown), the second brown key 2, blue spare; no PE to the switch. The first light
    cable by point order is key 1, the next key 2, always assumed."""
    points = [
        _lamp("l1", 1000),
        _lamp("l2", 2000, "pendant"),
        _pt("k1", "switch", 2500, 900, "QF1", keys=2, controls=["l1", "l2"]),
    ]
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    sw = _run_to(wiring, "k1")
    assert (sw.mark, sw.mark_assumed) == (SWITCH_PAIR_MARK, True) and sw.cables == 2
    assert dict(w.cores)[sw.id] == (
        Core("brown", "L"),
        Core("blue", "SW", 1, "brown"),
        Core("brown", "SW", 2, cable=1),
        Core("blue", None, cable=1),
    )
    k1, k2 = _joint(w, "SW", 1), _joint(w, "SW", 2)
    assert k1.ends[0] == End(sw.id, "blue") and k2.ends[0] == End(sw.id, "brown", 1)
    assert {k1.ends[1].run, k2.ends[1].run} == {_run_to(wiring, "l1").id, _run_to(wiring, "l2").id}
    assert k1.assumed and k2.assumed and w.warnings == ()
    assert w.spare == (End(sw.id, "blue", 1),)


def test_two_key_switch_with_one_light_cable_has_a_spare_key() -> None:
    points = [_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1", keys=2, controls=["l1"])]
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    sw = _run_to(wiring, "k1")
    assert w.spare == (End(sw.id, "brown", 1), End(sw.id, "blue", 1))
    assert w.warnings == (BoxWarning("spare_key", switch="k1", key=2),)


def test_pass_switches_from_one_box_join_their_travellers() -> None:
    """Through a box each pass switch has a line of its own (box → A, box → B) of two 2x1.5
    (decision 2026-12-18): A — brown L and a spare blue, then brown T1, blue T2 (marked brown); B
    — brown the switched phase to the light and a spare blue, then T1, T2 the same way."""
    points = [
        _lamp("l1", 1500),
        _pt("a", "pass_switch", 2500, 900, "QF1", controls=["l1"]),
        _pt("b", "pass_switch", 600, 900, "QF1", controls=["l1"]),
    ]
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    ra, rb, lamp = _run_to(wiring, "a"), _run_to(wiring, "b"), _run_to(wiring, "l1")
    assert ra.source == rb.source == w.box  # not a → b
    assert ra.mark == rb.mark == SWITCH_PAIR_MARK
    by = dict(w.cores)
    assert by[ra.id] == (
        Core("brown", "L"),
        Core("blue", None),
        Core("brown", "T1", cable=1),
        Core("blue", "T2", remark="brown", cable=1),
    )
    assert by[rb.id] == (
        Core("brown", "SW", 1),
        Core("blue", None),
        Core("brown", "T1", cable=1),
        Core("blue", "T2", remark="brown", cable=1),
    )
    assert [j.role for j in w.joints] == ["L", "N", "PE", "SW", "T1", "T2"]
    assert _joint(w, "L").ends == (End(_run_to(wiring, w.box).id, "brown"), End(ra.id, "brown"))
    assert _joint(w, "SW") == BoxJoint(
        "SW", (End(rb.id, "brown"), End(lamp.id, "brown")), 1, "b", False
    )
    assert _joint(w, "T1") == BoxJoint(
        "T1", (End(ra.id, "brown", 1), End(rb.id, "brown", 1)), switch="a"
    )
    assert _joint(w, "T2").ends == (End(ra.id, "blue", 1), End(rb.id, "blue", 1))
    assert w.spare == (End(ra.id, "blue"), End(rb.id, "blue")) and w.warnings == ()


def test_light_from_three_places_through_a_cross_switch() -> None:
    """Light from three places (decision 2026-12-18): pass A, cross, pass B, each with a line of
    its own from the box of two 2x1.5; the cross switch — brown T1, blue T2 in, brown T1', blue
    T2' out (the blue ones marked brown); A's travellers join the cross switch's T1 / T2, its
    T1' / T2' join B's. No cross_needed."""
    points = [
        _lamp("l1", 1500),
        _pt("a", "pass_switch", 2500, 900, "QF1", controls=["l1"]),
        _pt("c", "cross_switch", 1800, 900, "QF1", controls=["l1"]),
        _pt("b", "pass_switch", 600, 900, "QF1", controls=["l1"]),
    ]
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    ra, rc, rb = (_run_to(wiring, s) for s in ("a", "c", "b"))
    lamp = _run_to(wiring, "l1")
    assert ra.source == rb.source == rc.source == w.box
    assert ra.mark == rb.mark == SWITCH_PAIR_MARK
    assert (rc.mark, rc.mark_assumed) == (SWITCH_PAIR_MARK, True)
    by = dict(w.cores)
    assert by[rc.id] == (
        Core("brown", "T1"),
        Core("blue", "T2", remark="brown"),
        Core("brown", "T1'", cable=1),
        Core("blue", "T2'", remark="brown", cable=1),
    )
    assert by[rb.id] == (
        Core("brown", "SW", 1),
        Core("blue", None),
        Core("brown", "T1'", cable=1),
        Core("blue", "T2'", remark="brown", cable=1),
    )
    assert [j.role for j in w.joints] == ["L", "N", "PE", "SW", "T1", "T2", "T1'", "T2'"]
    assert _joint(w, "SW") == BoxJoint(
        "SW", (End(rb.id, "brown"), End(lamp.id, "brown")), 1, "b", False
    )
    assert _joint(w, "T1") == BoxJoint(
        "T1", (End(ra.id, "brown", 1), End(rc.id, "brown")), switch="a"
    )
    assert _joint(w, "T2").ends == (End(ra.id, "blue", 1), End(rc.id, "blue"))
    assert _joint(w, "T1'") == BoxJoint(
        "T1'", (End(rc.id, "brown", 1), End(rb.id, "brown", 1)), switch="a"
    )
    assert _joint(w, "T2'").ends == (End(rc.id, "blue", 1), End(rb.id, "blue", 1))
    assert w.spare == (End(ra.id, "blue"), End(rb.id, "blue")) and w.warnings == ()


def test_two_cross_switches_number_the_traveller_pairs() -> None:
    """Light from four places: A — cross 1 — cross 2 — B; the travellers carry the pair number
    (key) so the middle pair does not join the last one."""
    points = [
        _lamp("l1", 1500),
        _pt("a", "pass_switch", 2500, 900, "QF1", controls=["l1"]),
        _pt("c1", "cross_switch", 2000, 900, "QF1", controls=["l1"]),
        _pt("c2", "cross_switch", 1200, 900, "QF1", controls=["l1"]),
        _pt("b", "pass_switch", 600, 900, "QF1", controls=["l1"]),
    ]
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    ra, r1, r2, rb = (_run_to(wiring, s).id for s in ("a", "c1", "c2", "b"))
    by = dict(w.cores)
    assert [(c.role, c.key, c.cable) for c in by[r2]] == [
        ("T1'", 2, 0), ("T2'", 2, 0), ("T1'", 3, 1), ("T2'", 3, 1)
    ]  # fmt: skip
    travellers = [(j.role, j.key, {e.run for e in j.ends}) for j in w.joints if j.role[0] == "T"]
    assert travellers == [
        ("T1", 1, {ra, r1}),
        ("T2", 1, {ra, r1}),
        ("T1'", 2, {r1, r2}),
        ("T2'", 2, {r1, r2}),
        ("T1'", 3, {r2, rb}),
        ("T2'", 3, {r2, rb}),
    ]
    assert w.warnings == ()


def test_three_pass_switches_need_a_cross_one() -> None:
    """Three pass switches on one light and no cross one: cross_needed, the light is not wired."""
    points = [
        _lamp("l1", 1500),
        *(_pt(s, "pass_switch", x, 900, "QF1", controls=["l1"])
          for s, x in (("a", 2500), ("m", 1800), ("b", 600))),
    ]  # fmt: skip
    wiring, elec = room_wiring(points)
    w = _only(wiring, elec)
    assert BoxWarning("cross_needed", switch="a") in w.warnings
    assert not any(j.role[0] == "T" for j in w.joints)


def test_light_without_a_switch_is_spare_with_a_warning() -> None:
    wiring, elec = room_wiring([_lamp("l1", 1000), _lamp("l2", 2000, "pendant")])
    w = _only(wiring, elec)
    browns = {End(_run_to(wiring, p).id, "brown") for p in ("l1", "l2", w.box)}
    assert set(w.spare) == browns  # the phase in has nothing to go to either
    assert [j.role for j in w.joints] == ["N", "PE"]
    assert BoxWarning("unswitched", point="l1") in w.warnings


def test_sockets_go_straight_through() -> None:
    wiring, elec = room_wiring(
        [_pt(f"s{k}", "socket", 600 + 900 * k, 300, "QF2") for k in range(3)]
    )
    w = _only(wiring, elec)
    assert all(cs == L3 for _, cs in w.cores)
    assert [len(j.ends) for j in w.joints] == [4, 4, 4] and w.sleeves == 3


# Hand-made boxes: a switch in one box, its light in the next one


def _box(n: int) -> JunctionBox:
    return JunctionBox(f"box_{n}", f"К{n}", "r", "QF1", Anchor(Vec(0, 0), None, None, 0.0))


def _run(rid: str, source: str, target: str, mark: str = "3x1.5") -> Run:
    return Run(rid, "QF1", mark, False, source, target, (Vec(0, 0), Vec(1, 0)), 1.0, 0, 0, 0)


def _elec(points: list[dict[str, Any]]) -> Electrical:
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    return Electrical.model_validate({"points": points, "board": board})


def test_switch_and_its_light_in_different_boxes() -> None:
    """A 3-core cable between boxes has no core for the switched phase: both ends stay spare,
    and both boxes warn."""
    elec = _elec([_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1", controls=["l1"])])
    runs = (
        _run("w1", "board", "box_1"),
        _run("w2", "box_1", "k1"),
        _run("w3", "box_1", "box_2"),
        _run("w4", "box_2", "l1"),
    )
    out = box_joints(Wiring(2700.0, False, (_box(1), _box(2)), runs), elec)
    first, second = out["box_1"], out["box_2"]
    assert first is not None and second is not None
    warning = BoxWarning("switched_elsewhere", switch="k1")
    assert first.warnings == (warning,) and second.warnings == (warning,)
    assert first.spare == (End("w2", "blue"),)
    assert second.spare == (End("w3", "brown"), End("w4", "brown"))
    assert [j.role for j in first.joints] == ["L", "N", "PE"]  # N and PE go on to box_2
    assert first.joints[0].ends == (End("w1", "brown"), End("w2", "brown"), End("w3", "brown"))


def test_box_without_a_known_cable_type_has_no_calculation() -> None:
    elec = _elec([_pt("s1", "socket", 500, 300, "QF1"), _pt("s2", "socket", 900, 300, "QF1")])
    runs = (
        _run("w1", "board", "box_1"),
        _run("w2", "box_1", "s1", "ВВГ"),
        _run("w3", "box_1", "s2"),
    )
    assert box_joints(Wiring(2700.0, False, (_box(1),), runs), elec) == {"box_1": None}
    four = (_run("w1", "board", "box_1", "5x2.5"), _run("w2", "box_1", "s1"))
    assert box_joints(Wiring(2700.0, False, (_box(1),), four), elec) == {"box_1": None}
    assert box_joints(Wiring(2700.0, False, (_box(1),), ()), elec) == {"box_1": None}  # no feed


def test_too_few_cores_for_a_two_key_switch() -> None:
    """A 3-core cable to a two-key switch (a hand-made line): key 2 has no core — a warning."""
    elec = _elec(
        [
            _lamp("l1", 1000),
            _lamp("l2", 2000, "pendant"),
            _pt("k1", "switch", 2500, 900, "QF1", keys=2, controls=["l1", "l2"]),
        ]
    )
    runs = (
        _run("w1", "board", "box_1"),
        _run("w2", "box_1", "k1"),
        _run("w3", "box_1", "l1"),
        _run("w4", "box_1", "l2"),
    )
    w = box_joints(Wiring(2700.0, False, (_box(1),), runs), elec)["box_1"]
    assert w is not None
    assert dict(w.cores)["w2"] == (
        Core("brown", "L"),
        Core("blue", "SW", 1, "brown"),
        Core("yellow_green", "PE"),
    )
    assert BoxWarning("too_few_cores", point="k1") in w.warnings
    assert End("w4", "brown") in w.spare  # key 2 has no wire back


def test_many_switches_on_one_light_the_one_from_this_box_takes_it() -> None:
    elec = _elec(
        [
            _lamp("l1", 1500),
            _pt("k1", "switch", 2500, 900, "QF1", controls=["l1"]),
            _pt("k2", "switch", 600, 900, "QF1", controls=["l1"]),
        ]
    )
    runs = (_run("w1", "board", "box_1"), _run("w2", "box_1", "k2"), _run("w3", "box_1", "l1"))
    w = box_joints(Wiring(2700.0, False, (_box(1),), runs), elec)["box_1"]
    assert w is not None
    assert _joint(w, "SW").switch == "k2"
    assert w.warnings == (BoxWarning("many_switches", point="l1"),)


def test_fan_a_switch_turns_on_takes_the_switched_phase() -> None:
    """A fan output in a switch's controls is wired as a light: brown — the switched phase; a fan
    no switch names takes L straight through, as an appliance output, with no warning."""
    fan = _pt("f1", "fan", 1500, 2400, "QF1", note="витяжка")
    wiring, elec = room_wiring(
        [_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1", controls=["l1", "f1"]), fan]
    )
    w = _only(wiring, elec)
    assert dict(w.cores)[_run_to(wiring, "f1").id] == (
        Core("brown", "SW", 1),
        Core("blue", "N"),
        Core("yellow_green", "PE"),
    )
    assert End(_run_to(wiring, "f1").id, "brown") in _joint(w, "SW").ends
    assert w.warnings == ()
    wiring, elec = room_wiring(
        [_lamp("l1", 1500), _pt("k1", "switch", 2500, 900, "QF1", controls=["l1"]), fan]
    )
    w = _only(wiring, elec)
    assert dict(w.cores)[_run_to(wiring, "f1").id] == L3
    assert End(_run_to(wiring, "f1").id, "brown") in _joint(w, "L").ends
    assert w.warnings == ()


def test_switch_under_its_sconces_feeds_them_itself() -> None:
    """Decision 2026-12-14: light through boxes, but a one-key switch that turns on only a set of
    sconces and stands under one of them feeds the set itself: box → switch (L, N, PE through,
    no switched phase back), up the wall 600 mm to the sconce over it; the second one from the
    switch too, up its chase, so nothing rises over the first sconce; no branch of the box. A
    two-key switch, or one that also turns on another light, stays as before."""
    points = [
        _lamp("l1", 1500),
        _pt("k1", "switch", 3000, 900, "QF1", controls=["l1"]),
        _pt("sc1", "sconce", 1000, 1300, "QF1"),
        _pt("sc2", "sconce", 2000, 1300, "QF1"),
        _pt("k", "switch", 1000, 700, "QF1", controls=["sc1", "sc2"]),
    ]
    wiring, elec = room_wiring(points, path="right")  # the rules of path "right"
    up = _run_to(wiring, "sc1")
    assert (up.source, up.jump_mm, up.rise_start_mm, up.rise_end_mm) == ("k", 600, 0, 0)
    assert _run_to(wiring, "sc2").source == "k"  # up the switch's chase, not over sc1
    between = next(c for c in wiring.chases if c.span is not None)
    assert (between.offset, between.span, between.targets) == (1000, (700, 1300), ("k", "sc1"))
    assert not any(c.span is None and "sc1" in c.targets for c in wiring.chases)
    (box,) = wiring.boxes
    assert {r.target for r in wiring.runs if r.source == box.id} == {"k", "k1", "l1"}
    w = _only(wiring, elec)
    assert dict(w.cores)[_run_to(wiring, "k").id] == L3
    assert not w.warnings
    for other in ({"keys": 2, "controls": ["sc1", "l1"]}, {"controls": ["sc1", "sc2", "l1"]}):
        changed = [*points[:4], _pt("k", "switch", 1000, 700, "QF1", **other)]
        wiring, _ = room_wiring(changed, path="right")
        assert _run_to(wiring, "sc1").source.startswith("box_")
