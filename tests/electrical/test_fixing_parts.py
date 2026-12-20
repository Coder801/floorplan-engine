"""A room too large for its rough-in sheet at 1:10 goes in fragments (decision 2026-12-20,
electrical/fixing_parts.py): cut at a narrowing if there is one, else straight across."""

from __future__ import annotations

from typing import Any

from floorplan_engine.electrical.ceilings import CeilingView, ceiling_views
from floorplan_engine.electrical.fixing_parts import Fits, RoomPart, room_parts
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import L_ROOM

RECT = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]


def _view(walls: list[dict[str, Any]]) -> CeilingView:
    plan = make_plan(walls)
    _, contours = validate_plan(plan)
    points = [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1000, 1000], "group": "QF1"}
    ]
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    elec = Electrical.model_validate({"points": points, "board": board})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return next(v for v in ceiling_views(plan, contours, elec, wiring) if v.room == "r")


def _within(w: float, h: float) -> Fits:
    return lambda a, b: a <= w and b <= h


def _parts(view: CeilingView, w: float, h: float) -> list[RoomPart]:
    parts = room_parts(view, _within(w, h))
    assert parts is not None
    return parts


def test_a_room_that_fits_stays_whole() -> None:
    view = _view(L_ROOM)
    [part] = _parts(view, 10_000, 10_000)
    assert (part.index, part.count, part.cuts) == (1, 1, ())
    assert part.clip.equals(view.clip)


def test_an_l_room_is_cut_at_its_narrowing() -> None:
    """Not across the middle (x = 3500) but where the room narrows: x = 4000, 1200 mm long."""
    view = _view(L_ROOM)
    parts = _parts(view, 5000, 5000)
    assert [(p.index, p.count) for p in parts] == [(1, 2), (2, 2)]
    for p in parts:
        x0, y0, x1, y1 = p.clip.bounds
        assert x1 - x0 <= 5000 and y1 - y0 <= 5000
        [(line, other)] = p.cuts
        assert other == 3 - p.index
        assert round(line.length) == 1200
        assert {round(x) for x, _ in line.coords} == {4000}
    # the square is the left part, the wing the right one; a point holds in one part only
    square, wing = sorted(parts, key=lambda p: p.clip.bounds[0])
    assert square.holds((1000.0, 1000.0)) and not wing.holds((1000.0, 1000.0))
    assert wing.holds((6000.0, 3400.0)) and not square.holds((6000.0, 3400.0))


def test_a_room_with_no_narrowing_is_cut_across_its_longer_side() -> None:
    view = _view(RECT)  # 4000 wide, 3000 high: cut at x = 2000
    parts = _parts(view, 3000, 4000)
    assert len(parts) == 2
    for p in parts:
        [(line, _)] = p.cuts
        assert {round(x) for x, _ in line.coords} == {2000}
    # on one level: the left part first
    assert parts[0].clip.bounds[0] < parts[1].clip.bounds[0]


def test_parts_are_cut_again_until_each_fits() -> None:
    view = _view(L_ROOM)
    parts = _parts(view, 3000, 3000)
    assert len(parts) > 2 and {p.count for p in parts} == {len(parts)}
    assert [p.index for p in parts] == list(range(1, len(parts) + 1))
    for p in parts:
        x0, y0, x1, y1 = p.clip.bounds
        assert x1 - x0 <= 3000 and y1 - y0 <= 3000
        assert p.cuts and all(1 <= other <= len(parts) and other != p.index for _, other in p.cuts)


def test_a_room_that_needs_too_many_parts_is_not_cut() -> None:
    """More parts than allowed, or a sheet too small for any part: None, the caller decides."""
    view = _view(L_ROOM)
    assert room_parts(view, _within(3000, 3000), most=3) is None
    assert room_parts(view, _within(10, 10)) is None
