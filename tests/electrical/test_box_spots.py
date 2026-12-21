"""Tests of electrical/box_spots.py: where a box stands, moved by hand, kept off foreign lines."""

from __future__ import annotations

from typing import Any, cast

import pytest
from shapely.geometry import LineString, Point, Polygon

from floorplan_engine.electrical import box_spots as box_spots_module
from floorplan_engine.electrical import boxes as boxes_module
from floorplan_engine.electrical import wiring_context as wiring_context_module
from floorplan_engine.electrical import wiring_routes as wiring_routes_module
from floorplan_engine.electrical.boxes import BOX_CLEARANCE, BOX_SIZE_MM, box_square, box_wall
from floorplan_engine.electrical.bundles import lane_paths
from floorplan_engine.electrical.route_bands import room_area
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import room_geometries
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_flat, make_plan
from tests.electrical.conftest import (
    DOOR,
    RECT,
    base_elec,
    edited_wiring,
    wall_point,
    wiring_of,
)


def test_box_not_in_doorway() -> None:
    w = wiring_of(make_plan(RECT, [DOOR]), base_elec())
    for b in w.boxes:
        a = b.anchor
        # The box on the top wall (w2, y = 3000) stays clear of the door 1000…1900 with a margin
        if abs(a.pos.y - 3000) < 1e-6:
            assert not (1000 - BOX_CLEARANCE < a.pos.x < 1900 + BOX_CLEARANCE)


def test_ceiling_box_in_center_of_its_points() -> None:
    """A ceiling box sits at the centre of its points, not at the wall on the panel side."""
    plan = make_plan(RECT, [DOOR])
    pts = [
        wall_point("s1", "socket", "w1", 1500, 300, "QF1"),
        wall_point("s2", "socket", "w3", 1500, 300, "QF1"),
    ]
    elec = Electrical.model_validate(
        {"points": pts, "board": {"room": "r", "wall": "w4", "offset": 500, "height": 1700},
         "path": "right"}  # along the axes the box stands by its box line instead
    )  # fmt: skip
    (box,) = wiring_of(plan, elec).boxes
    assert box.on_ceiling
    assert abs(box.anchor.node.x - 2000) <= 100 and abs(box.anchor.node.y - 1500) <= 100


def test_ceiling_route_box_is_on_ceiling_away_from_walls() -> None:
    from floorplan_engine.electrical.route_grid import CLEARANCE

    plan = make_plan(RECT, [DOOR])
    pts = [
        wall_point("l1", "light", "w1", 1500, 2400, "QF1"),
        wall_point("s1", "socket", "w2", 2000, 300, "QF1"),
        wall_point("s2", "socket", "w3", 1500, 300, "QF1"),
    ]
    elec = Electrical.model_validate(
        {"points": pts, "board": {"room": "r", "wall": "w4", "offset": 500, "height": 1700}}
    )
    w = wiring_of(plan, elec)
    (box,) = w.boxes
    assert box.on_ceiling and box.rise_mm == 0.0
    assert not [c for c in w.chases if c.kind == "box"]
    room = Polygon([(0, 0), (0, 3000), (4000, 3000), (4000, 0)])
    p = box.anchor.node
    assert room.exterior.distance(Point(p.x, p.y)) >= CLEARANCE - 1e-6


def test_wall_box_slides_along_its_wall() -> None:
    # A wall box only for a floor route
    elec = base_elec().model_copy(update={"route": "floor"})
    auto = wiring_of(make_plan(RECT, [DOOR]), elec)
    box = next(b for b in auto.boxes if not b.on_ceiling)
    a = box.anchor
    assert a.wall_dir is not None and a.inward is not None
    # Far along the wall and away from it: the box goes to the wall end, on the wall
    far = a.pos + a.wall_dir * 100000 + a.inward * 700
    edit = {"room": box.room, "group": box.group, "at": list(far.as_tuple())}
    w = edited_wiring({"boxes": {box.id: edit}}, elec)
    moved = next(b for b in w.boxes if b.id == box.id)
    assert moved.anchor.inward == a.inward
    assert abs((moved.anchor.pos - a.pos).cross(a.wall_dir)) < 1e-6  # on the same wall
    assert moved.anchor.pos != a.pos
    # Box lines start from the new spot
    for r in w.runs:
        if r.source == box.id:
            assert r.path[0] == moved.anchor.node
        if r.target == box.id:
            assert r.path[-1] == moved.anchor.node


def test_stale_box_edit_is_ignored() -> None:
    auto = wiring_of(make_plan(RECT, [DOOR]), base_elec())
    box = auto.boxes[0]
    w = edited_wiring({"boxes": {box.id: {"room": box.room, "group": "QF99", "at": [100, 100]}}})
    assert next(b for b in w.boxes if b.id == box.id).anchor == box.anchor
    assert w.edit_notes[0][0] == f"boxes.{box.id}"


def _passing_run_elec() -> Electrical:
    """QF1 box at the centre of two lights; the QF2 line from the panel to a socket on w3 runs
    right where that box would stand."""
    return Electrical.model_validate(
        {
            "points": [
                {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1000, 1500],
                 "group": "QF1"},
                {"id": "l2", "room": "r", "type": "downlight", "ceiling": [3000, 1500],
                 "group": "QF1"},
                wall_point("s1", "socket", "w3", 1550, 300, "QF2"),
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
            "path": "right",  # the rules of path "right" (axes by default since 2026-12-18)
        }
    )  # fmt: skip


def _no_going_round(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nor the cost of a cell over a light of another line, nor the search again off a box a line
    passed over (decision 2026-12-21, Router over, wiring_routes._off_boxes): the QF2 line runs
    along the row of the lights and over the box between them again."""
    monkeypatch.setattr(
        wiring_routes_module,
        "_off_boxes",
        lambda router, ln, target, ties, path, boxes: (router, path),
    )
    monkeypatch.setattr(
        wiring_context_module.Context, "over_points", lambda self, route, skip="": ()
    )


def _touching(wiring: Wiring) -> list[str]:
    """Boxes whose square touches a line of their plane that does not go into them (a light
    chain behind the box is its own line too, as in box_spots._box_reach)."""
    paths, _ = lane_paths(wiring.runs, wiring.free)
    out = []
    for b in wiring.boxes:
        mine = {b.id}
        for r in wiring.runs:
            if r.source in mine:
                mine.add(r.target)
        lines = [
            LineString([p.as_tuple() for p in paths[k]])
            for k, r in enumerate(wiring.runs)
            if r.route == b.route and b.id != r.target and r.source not in mine
        ]
        if any(box_square(b.anchor, sheet(BOX_SIZE_MM)).intersects(ln) for ln in lines):
            out.append(b.id)
    return out


def test_box_is_moved_off_a_line_that_passes_by(monkeypatch: pytest.MonkeyPatch) -> None:
    """Decision 2026-11-17: a box does not stand on lines that do not go into it. Without the
    choice among equal routes (route_ties), which already takes the QF2 line round the box."""
    plan = make_plan(RECT, [DOOR])
    elec = _passing_run_elec()
    monkeypatch.setattr(wiring_routes_module, "_ties_of", lambda *a: None)
    _no_going_round(monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(box_spots_module, "BOX_CLEAR_ROUNDS", 0)
        before = wiring_of(plan, elec)
    assert _touching(before) == ["box_1"]  # the spot by the old rule is on the QF2 line
    after = wiring_of(plan, elec)
    assert _touching(after) == [] and after.box_notes == ()
    assert after.boxes[0].anchor.pos != before.boxes[0].anchor.pos
    # its own lines still go into it, the passing line is as it was
    targets = {r.target: r.source for r in after.runs}
    assert {targets["l1"], targets["l2"]} - {"box_1"} in ({"l1"}, {"l2"})  # one light set
    assert targets["box_1"] == "board"
    assert after == wiring_of(plan, elec)  # deterministic


def test_line_of_another_group_goes_round_a_box_at_equal_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 2026-11-28: of equal routes the QF2 line takes the one not over the QF1 box, so
    the box keeps its spot by the rule."""
    plan = make_plan(RECT, [DOOR])
    monkeypatch.setattr(box_spots_module, "BOX_CLEAR_ROUNDS", 0)
    w = wiring_of(plan, _passing_run_elec())
    assert _touching(w) == [] and w.box_notes == ()


def test_box_without_a_free_spot_stays_with_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    plan = make_plan(RECT, [DOOR])
    place = boxes_module.place_ceiling_box

    def nowhere(*args: Any, **kw: Any) -> Any:  # no spot off the passing line
        return None if len(args) > 5 and args[5] is not None else place(*args, **kw)

    monkeypatch.setattr(box_spots_module, "place_ceiling_box", nowhere)
    monkeypatch.setattr(wiring_routes_module, "_ties_of", lambda *a: None)  # line over the box
    _no_going_round(monkeypatch)
    w = wiring_of(plan, _passing_run_elec())
    assert _touching(w) == ["box_1"]
    assert len(w.box_notes) == 1
    box, text = w.box_notes[0]
    assert box == "box_1" and "К1" in text and "нет места" in text


def _bath_elec() -> Electrical:
    """make_flat: a light, its switch and two sockets in the bathroom, the panel in the kitchen."""

    def bath(pid: str, kind: str, wall: str, offset: float, height: float, group: str) -> Any:
        return {"id": pid, "room": "bath", "type": kind, "wall": wall, "offset": offset,
                "height": height, "group": group}  # fmt: skip

    return Electrical.model_validate(
        {
            "points": [
                {
                    "id": "l1",
                    "room": "bath",
                    "type": "downlight",
                    "ceiling": [1000, 1250],
                    "group": "QF1",
                },
                bath("k1", "switch", "w3", 1100, 900, "QF1"),
                bath("s1", "socket", "w1", 1000, 1100, "QF2"),
                bath("s2", "socket", "w2", 1000, 1100, "QF2"),
            ],
            "board": {"room": "kitchen", "wall": "w3", "offset": 1250, "height": 1700},
        }
    )


def _kitchen() -> Any:
    plan = make_flat()
    _, contours = validate_plan(plan)
    return next(g for g in room_geometries(plan, contours) if g.room.id == "kitchen")


def test_wet_room_box_stands_on_the_ceiling_outside_by_its_door() -> None:
    """Decision 2026-12-14 (on 2026-12-11): the boxes of a wet room stand in the dry room its door
    leads to, on its ceiling by the door, at most WET_BOX_REACH from the door span; they are not
    IP44, serve the bathroom and their branches go in through the door."""
    w = wiring_of(make_flat(), _bath_elec())
    assert {b.group for b in w.boxes} == {"QF1", "QF2"}
    kitchen = _kitchen()
    door_wall = kitchen.contour.segment("w1")  # the kitchen opening 300…1000 is the bath door
    door = LineString([door_wall.point_at(300).as_tuple(), door_wall.point_at(1000).as_tuple()])
    for b in w.boxes:
        assert (b.room, b.serves, b.wet, b.on_ceiling) == ("kitchen", "bath", False, True)
        gap = door.distance(Point(b.anchor.node.as_tuple()))
        assert gap <= box_spots_module.WET_BOX_REACH
        assert room_area(kitchen).contains(Point(b.anchor.node.as_tuple()))
        branches = [r for r in w.runs if r.source == b.id]
        assert branches  # into the bathroom through the door
    assert not w.box_notes  # nothing left inside
    a, b = w.boxes
    assert abs(a.anchor.node.x - b.anchor.node.x) + abs(a.anchor.node.y - b.anchor.node.y) >= 200
    again = wiring_of(make_flat(), _bath_elec())
    assert [(b.id, b.room, b.anchor) for b in again.boxes] == [
        (b.id, b.room, b.anchor) for b in w.boxes
    ]  # deterministic


def test_wet_room_box_on_a_floor_route_stands_on_the_door_wall() -> None:
    """A floor route keeps the rule of 2026-12-11: the socket box on the kitchen wall with the
    bathroom door, beside it, low on the wall; the light stays on the ceiling."""
    data = _bath_elec().model_dump(mode="json", by_alias=True, exclude_none=True)
    w = wiring_of(make_flat(), Electrical.model_validate({**data, "route": "floor"}))
    kitchen = _kitchen()
    door_wall = kitchen.contour.segment("w1")
    floor = [b for b in w.boxes if b.route == "floor"]
    assert floor and all(b.on_ceiling for b in w.boxes if b.route == "ceiling")
    for b in floor:
        assert (b.room, b.serves, b.on_ceiling) == ("kitchen", "bath", False)
        assert box_wall(kitchen, b.anchor) == door_wall
        offset = (b.anchor.pos - door_wall.start).dot(door_wall.direction)
        assert BOX_CLEARANCE <= max(300 - offset, offset - 1000) <= box_spots_module.WET_BOX_REACH


def test_wet_room_box_inside_when_no_spot_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    """No free spot by the door: the box goes inside, on the ceiling of the bathroom, IP44, with
    a warning about access to it."""
    monkeypatch.setattr(box_spots_module, "place_ceiling_door_box", lambda *a, **k: None)
    w = wiring_of(make_flat(), _bath_elec())
    assert w.boxes and all(
        (b.room, b.serves, b.wet, b.on_ceiling) == ("bath", "", True, True) for b in w.boxes
    )
    notes = dict(w.box_notes)
    assert set(notes) == {b.id for b in w.boxes}
    for text in notes.values():
        assert "снаружи у двери нет свободного места" in text
        assert "IP44" in text and "люк" in text


def test_ceiling_door_box_is_nearest_to_the_door_within_reach() -> None:
    """place_ceiling_door_box: the free ceiling spot nearest to the door span, off avoid and the
    boxes taken; None when everything within reach is taken."""
    kitchen = _kitchen()
    w1 = kitchen.contour.segment("w1")
    door = (w1.point_at(300), w1.point_at(1000))
    reach = box_spots_module.WET_BOX_REACH
    found = boxes_module.place_ceiling_door_box(kitchen, door, reach, [], [])
    assert found is not None
    gap, spot = found
    assert spot.inward is None and gap <= 250  # in front of the door, CLEARANCE off the wall
    block = Point(spot.node.as_tuple()).buffer(300)
    other = boxes_module.place_ceiling_door_box(kitchen, door, reach, [], [], block)
    assert other is not None and other[0] >= gap
    assert not box_square(other[1], sheet(BOX_SIZE_MM)).intersects(block)
    everything = Point(door[0].as_tuple()).buffer(3000)
    assert boxes_module.place_ceiling_door_box(kitchen, door, reach, [], [], everything) is None


def test_door_wall_taken_box_goes_round_the_corner() -> None:
    """Decision 2026-12-11 (a floor route): no spot on the wall with the bathroom door (here all of
    it is on foreign lines) — the box goes to a wall next to it at its corner, within
    WET_BOX_REACH of the door edge along the walls; the wall with the door goes first when it has
    a spot."""
    plan = make_flat()
    _, contours = validate_plan(plan)
    kitchen = next(g for g in room_geometries(plan, contours) if g.room.id == "kitchen")
    door_wall = kitchen.contour.segment("w1")  # x = 2100, the door 300…1000 from its start
    reach = box_spots_module.WET_BOX_REACH
    free = boxes_module.place_door_box(kitchen, door_wall, (300.0, 1000.0), reach, [])
    assert free is not None and free[0] == 0 and box_wall(kitchen, free[2]) == door_wall
    along = Polygon([(2000, -100), (2350, -100), (2350, 2600), (2000, 2600)])  # lines along w1
    found = boxes_module.place_door_box(kitchen, door_wall, (300.0, 1000.0), reach, [], along)
    assert found is not None
    rank, gap, spot = found
    wall = box_wall(kitchen, spot)
    assert rank == 1 and wall is not None and wall.id == "w4"  # the bottom wall, at the corner
    assert gap <= reach and not box_square(spot, sheet(BOX_SIZE_MM)).intersects(along)
    # the far wall w2 is beyond reach (1500 from the door edge to its corner)
    everywhere = Polygon([(2000, -100), (5300, -100), (5300, 2600), (2000, 2600)])
    assert boxes_module.place_door_box(kitchen, door_wall, (300.0, 1000.0), reach, [],
                                       everywhere) is None  # fmt: skip


def test_box_without_a_spot_is_tried_again_after_others_moved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 2026-12-11: a box with no free spot in a round is tried again in the next one,
    the boxes moved in the round may have freed a spot (two bathroom boxes by one door)."""
    from floorplan_engine.electrical.anchors import Anchor
    from floorplan_engine.electrical.wiring_model import JunctionBox
    from floorplan_engine.model.geometry import Vec

    def box(bid: str, x: float) -> JunctionBox:
        return JunctionBox(bid, bid, "r", "QF1", Anchor(Vec(x, 0), None, None, 1.0))

    a, b = box("a", 0), box("b", 500)
    hits = iter([{"a": Point(0, 0), "b": Point(500, 0)}, {"b": Point(500, 0)}, {}, {}, {}])
    monkeypatch.setattr(box_spots_module, "_foreign_hits", lambda *args: next(hits))
    calls: list[str] = []

    def spot(ctx: Any, bx: JunctionBox, *args: Any) -> Any:
        calls.append(bx.id)
        if bx.id == "b" and calls.count("b") == 1:
            return None  # no spot while a still stands there
        return ("r", Anchor(bx.anchor.pos + Vec(0, 1000), None, None, 1.0))

    monkeypatch.setattr(box_spots_module, "_new_spot", spot)
    boxes, _, _, notes = box_spots_module.clear_boxes(
        cast(Any, None), [a, b], [], [], lambda bs, ls: [], set()
    )
    assert calls == ["a", "b", "b"]
    assert [bx.anchor.pos for bx in boxes] == [Vec(0, 1000), Vec(500, 1000)]
    assert notes == []


def test_boxes_moved_in_one_round_see_each_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two boxes on foreign lines in one round: the second is placed with the first already at
    its new spot, so they do not both take the same free spot (two bathroom boxes by one door,
    vavilovykh-11, 2026-12-14)."""
    from floorplan_engine.electrical.anchors import Anchor
    from floorplan_engine.electrical.wiring_model import JunctionBox
    from floorplan_engine.model.geometry import Vec

    def box(bid: str, x: float) -> JunctionBox:
        return JunctionBox(bid, bid, "r", "QF1", Anchor(Vec(x, 0), None, None, 1.0))

    hits = iter([{"a": Point(0, 0), "b": Point(500, 0)}, {}, {}, {}])
    monkeypatch.setattr(box_spots_module, "_foreign_hits", lambda *args: next(hits))
    seen: dict[str, list[Vec]] = {}

    def spot(ctx: Any, bx: JunctionBox, part: Any, boxes: Any, avoid: Any) -> Any:
        seen[bx.id] = [o.anchor.pos for o in boxes]
        return ("r", Anchor(Vec(0, 1000) if bx.id == "a" else Vec(500, 1000), None, None, 1.0))

    monkeypatch.setattr(box_spots_module, "_new_spot", spot)
    box_spots_module.clear_boxes(cast(Any, None), [box("a", 0), box("b", 500)], [], [],
                                 lambda bs, ls: [], set())  # fmt: skip
    assert seen["b"] == [Vec(0, 1000), Vec(500, 0)]  # a at its new spot already


def test_line_up_puts_a_diagonal_box_in_a_row_and_tries_another_spot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 2026-12-21: two boxes of a room left diagonal after moving off passing lines —
    one goes in line with the other; a spot that the lines routed again pass over is not tried
    again, the next one is taken; a box moved by hand stays."""
    from floorplan_engine.electrical.anchors import Anchor
    from floorplan_engine.electrical.wiring_model import JunctionBox
    from floorplan_engine.model.geometry import Vec

    def box(bid: str, x: float, y: float) -> JunctionBox:
        return JunctionBox(bid, bid, "r", "QF1", Anchor(Vec(x, y), None, None, 1.0))

    a, b = box("a", 2280, 3250), box("b", 2180, 3450)
    first, second = Vec(2180, 3250), Vec(2180, 3150)
    asked: list[tuple[str, tuple[Vec, ...]]] = []

    def spot(ctx: Any, bx: JunctionBox, mates: Any, boxes: Any, runs: Any, links: Any,
             banned: Any) -> Anchor | None:  # fmt: skip
        asked.append((bx.id, tuple(banned)))
        if bx.id != "a":
            return None
        return Anchor(second if first in banned else first, None, None, 1.0)

    def hits(ctx: Any, boxes: Any, runs: Any, *args: Any) -> dict[str, Any]:
        by = {x.id: x.anchor.node for x in boxes}
        return {"a": Point(0, 0)} if by["a"] == first else {}

    monkeypatch.setattr(box_spots_module, "_in_line_spot", spot)
    monkeypatch.setattr(box_spots_module, "_foreign_hits", hits)
    routed: list[int] = []

    def route(bs: Any, ls: Any) -> list[Any]:
        routed.append(1)
        return []

    out, _, _ = box_spots_module._line_up(cast(Any, None), [a, b], [], [], route, set())
    assert [x.anchor.node for x in out] == [second, b.anchor.node]
    assert asked[0] == ("a", ()) and asked[-1] == ("a", (first,)) and len(routed) == 2
    # Moved by hand: stays diagonal
    kept, _, _ = box_spots_module._line_up(cast(Any, None), [a, b], [], [], route, {"box:a"})
    assert [x.anchor.node for x in kept] == [a.anchor.node, b.anchor.node]


def test_line_over_a_box_is_searched_again_round_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Decision 2026-12-21: the QF2 line laid over the QF1 box (no choice among equal routes, no
    going round the lights) is searched again off that box (wiring_routes._off_boxes), so the
    box keeps its spot by the rule and no line passes over it."""
    plan = make_plan(RECT, [DOOR])
    monkeypatch.setattr(wiring_routes_module, "_ties_of", lambda *a: None)
    monkeypatch.setattr(
        wiring_context_module.Context, "over_points", lambda self, route, skip="": ()
    )
    monkeypatch.setattr(box_spots_module, "BOX_CLEAR_ROUNDS", 0)
    w = wiring_of(plan, _passing_run_elec())
    assert _touching(w) == [] and w.box_notes == ()
