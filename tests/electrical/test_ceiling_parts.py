"""A ceiling view in parts (electrical/ceiling_parts.py) on a synthetic room: the parts cover the
room, keep its origin and walls for the offsets, carry their cut lines and hold only what is in
their window; the cut goes where the fewest lines cross it."""

from __future__ import annotations

from dataclasses import replace

import pytest

from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.ceiling_parts import (
    CUT_SPREAD,
    CUT_STEP_MM,
    cut_cost,
    cut_options,
    part_drops,
    part_rows,
    split_view,
)
from floorplan_engine.electrical.ceilings import CeilingView, Cut, ceiling_views, view_offsets
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def _view() -> tuple[CeilingView, Wiring, RoughIn]:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    return view, wiring, fixing_layout(plan, contours, elec, wiring)


def test_parts_cover_the_room_and_keep_its_walls_for_the_offsets() -> None:
    """Two parts across y: the top one first; together they are the room with its walls; each
    keeps the room's origin and size, so its offsets count from the same walls, and its scale
    ends at the cut line; the cut "А–А" is on both, each naming the other part."""
    view, wiring, _ = _view()
    top, bottom = split_view(view, wiring, "y", [1500])
    assert (top.part, bottom.part) == (1, 2) and top.parts == bottom.parts == 2
    assert top.window is not None and top.window[1] == 1500  # the top part is above the cut
    assert top.cuts == (Cut("y", 1500, "А", 2),) and bottom.cuts == (Cut("y", 1500, "А", 1),)
    assert abs(top.clip.area + bottom.clip.area - view.clip.area) < 1.0
    assert abs(top.inner.area + bottom.inner.area - view.inner.area) < 1.0
    for part in (top, bottom):
        assert part.origin == view.origin and part.size == view.size
        assert (part.left, part.bottom) == (view.left, view.bottom)
        assert set(part.runs) <= set(view.runs)
    assert set(top.runs) | set(bottom.runs) == set(view.runs)
    # every line end and box in one part (none lies on the cut here)
    assert sorted(e.at.as_tuple() for e in (*top.ends, *bottom.ends)) == sorted(
        e.at.as_tuple() for e in view.ends
    )
    assert {b.id for b in (*top.boxes, *bottom.boxes)} == {b.id for b in view.boxes}
    # The scales: the whole width below each part, the depth from the bottom wall to the cut
    # and from the cut to the top wall on the right
    for part, (lo, hi) in ((top, (1500, view.size.y)), (bottom, (0, 1500))):
        xs, ys = view_offsets(part, wiring)
        assert (xs[0], xs[-1]) == (0, round(view.size.x))
        assert (ys[0], ys[-1]) == (lo, round(hi))
        assert all(lo <= y <= hi for y in ys)


def test_a_middle_part_has_two_cuts_lettered_in_reading_order() -> None:
    """Three parts across x, left to right: the cuts "А–А" and "Б–Б", the middle part has both;
    the walls of a part are the pieces of the room's walls in its window."""
    view, wiring, _ = _view()
    left, middle, right = split_view(view, wiring, "x", [1300, 2700])
    assert left.cuts == (Cut("x", 1300, "А", 2),)
    assert middle.cuts == (Cut("x", 1300, "А", 1), Cut("x", 2700, "Б", 3))
    assert right.cuts == (Cut("x", 2700, "Б", 2),)
    x0, _, x1, _ = middle.window or (0, 0, 0, 0)
    assert (x0, x1) == (1300, 2700)
    for w in middle.walls:
        assert all(x0 - 1e-6 <= p.x <= x1 + 1e-6 for p in (w.start, w.end))
        [whole] = [v for v in view.walls if v.id == w.id]
        assert w.outward == whole.outward  # the walk direction kept: the code goes outside
    # A wall across the room in another part is not in the middle one
    assert len(middle.walls) < len(view.walls)


def test_rows_and_drops_of_a_part_are_those_in_its_window() -> None:
    view, wiring, rough = _view()
    rows = rough.room_rows(view.room, view.plane)
    drops = rough.view_drops(view)
    assert part_rows(rows, view) == rows and part_drops(drops, view) == drops  # the whole view
    parts = split_view(view, wiring, "x", [2000])
    spots = 0
    for part in parts:
        assert part.window is not None
        x0, _, x1, _ = part.window
        mine = part_rows(rows, part)
        for row in mine:
            assert row.key in {r.key for r in rows}
            assert all(x0 <= s.at.x <= x1 for s in row.spots)
            assert all(x0 - 1e-6 <= p.x <= x1 + 1e-6 for a, b in row.guide for p in (a, b))
        spots += sum(len(r.spots) for r in mine)
        assert all(x0 <= d.at.x <= x1 for d in part_drops(drops, part))
    assert spots >= sum(len(r.spots) for r in rows)  # a spot on the cut is on both


def test_a_cut_costs_its_crossings_and_goes_where_they_are_fewest() -> None:
    """A lane across the cut costs 1, a box or a line end on it more; the options are the
    cheapest first, each within CUT_SPREAD of its even place."""
    view, wiring, _ = _view()
    paths, _ = lay_out(wiring)
    options = cut_options(view, wiring, paths, "x", 2)
    assert options and options == sorted(options)
    x0, _, x1, _ = view.clip.bounds
    half = (x1 - x0) / 2
    spread = half * CUT_SPREAD
    for cost, (at,) in options:
        assert abs(at - (x0 + half)) <= spread + CUT_STEP_MM
        assert cost == cut_cost(view, wiring, paths, "x", at)
    # the cheapest of every position tried
    steps = int(half * CUT_SPREAD // CUT_STEP_MM)
    tried = [x0 + half + CUT_STEP_MM * s for s in range(-steps, steps + 1)]
    assert options[0][0] == min(cut_cost(view, wiring, paths, "x", c) for c in tried)
    # on a line end it costs more than beside it
    end = view.ends[0]
    away = replace(view, ends=(), boxes=())
    assert cut_cost(view, wiring, paths, "x", end.at.x) > cut_cost(
        away, wiring, paths, "x", end.at.x
    )


@pytest.mark.parametrize("parts", [2, 3])
def test_cut_options_give_one_cut_per_border(parts: int) -> None:
    view, wiring, _ = _view()
    paths, _ = lay_out(wiring)
    for _, at in cut_options(view, wiring, paths, "y", parts):
        assert len(at) == parts - 1 and list(at) == sorted(at)
