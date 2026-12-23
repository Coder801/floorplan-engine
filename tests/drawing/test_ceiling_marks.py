"""Line marks and bundle leaders on a ceiling view (drawing/ceiling_marks.py, decision 2026-12-23)
on the synthetic room of tests/drawing/test_ceilings.py: a single cable's mark along its line, a
bundle's stroke, leader and shelf with its cables in the order of the lanes."""

from __future__ import annotations

import math

from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.entities.text import Text
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString
from shapely.geometry import box as shape_box

from floorplan_engine.drawing.ceiling_marks import (
    LW_LEADER,
    MARK_GAP,
    MARK_MM,
    Stretch,
    _follows,
    shelf_lines,
    stretches,
)
from floorplan_engine.drawing.clashes import text_box, view_clashes
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import WIRE_INK
from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.drawing.test_ceilings import _drawn
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def _lane_of(psp: Paperspace, rid: str) -> LineString:
    """The drawn lane of a line on the sheet, its longest piece."""
    parts = [
        LineString([(p[0], p[1]) for p in e.get_points("xy")])
        for e in psp.query("LWPOLYLINE")
        if isinstance(e, LWPolyline) and object_id(e) == ("lane", f"r.ceiling.{rid}")
    ]
    return max(parts, key=lambda g: g.length)


def test_single_cable_mark_runs_along_its_line_over_no_cable() -> None:
    """A cable running alone gets "QF1 3×2,5" along its line, a gap off it, as part of its lane
    object, on its cable layer, in the wiring ink; the mark crosses no cable."""
    _, _, layers, _, _, psp = _drawn(scale=25.0)
    marks = [
        e
        for e in psp.query("TEXT")
        if (object_id(e) or ("",))[0] == "lane" and e.dxf.text == "QF1 3×2,5"
    ]
    wire_2 = next(e for e in marks if object_id(e) == ("lane", "r.ceiling.wire_2"))
    assert isinstance(wire_2, Text)
    assert wire_2.dxf.layer == layers["wire_2"] and wire_2.dxf.true_color == WIRE_INK
    assert wire_2.dxf.height == MARK_MM
    lane = _lane_of(psp, "wire_2")
    box = shape_box(*text_box(wire_2))
    # beside its own line, along it: the gap and half the text from it, no farther
    assert 0 < lane.distance(box) <= MARK_GAP + 0.05
    rotation = float(wire_2.dxf.get("rotation", 0.0)) % 180
    pieces = list(zip(lane.coords[:-1], lane.coords[1:], strict=True))
    near = min(pieces, key=lambda ab: LineString(ab).distance(box))
    along = math.degrees(math.atan2(near[1][1] - near[0][1], near[1][0] - near[0][0])) % 180
    assert abs(rotation - along) < 1e-6
    cables = [
        LineString([(p[0], p[1]) for p in e.get_points("xy")])
        for e in psp.query("LWPOLYLINE")
        if isinstance(e, LWPolyline) and (object_id(e) or ("",))[0] == "lane"
    ]
    assert not any(c.intersects(box) for c in cables)


def test_bundle_has_a_stroke_a_leader_and_a_shelf_in_lane_order() -> None:
    """Two or more cables side by side: a stroke across them, a 45° leader and a shelf; the
    shelf lines one under another, left-aligned, each part of its cable's object; nothing
    overlaps (clashes count the shelf lines)."""
    _, _, _, _, _, psp = _drawn(scale=25.0)
    leaders = [
        e
        for e in psp.query("LINE")
        if object_id(e) == ("elevation", "r.ceiling") and e.dxf.lineweight == LW_LEADER
    ]
    assert len(leaders) >= 3 and {e.dxf.true_color for e in leaders} == {WIRE_INK}
    diagonal = [
        e
        for e in leaders
        if abs(abs(e.dxf.end.x - e.dxf.start.x) - abs(e.dxf.end.y - e.dxf.start.y)) < 1e-6
    ]
    assert diagonal
    shelf = [
        e
        for e in psp.query("TEXT")
        if (object_id(e) or ("",))[0] == "lane" and e.dxf.text.endswith("шт.")
    ]
    assert shelf
    assert view_clashes(psp) == []


def _run(rid: str, group: str, mark: str) -> Run:
    return Run(rid, group, mark, False, "board", "p", (Vec(0, 0), Vec(1, 0)), 1, 0, 0, 0)


def test_shelf_lines_join_the_same_marks_next_to_each_other() -> None:
    """The shelf reads in lane order; the same marks one after another are one line "… — 3 шт.",
    the same mark apart stays apart (the order of the lanes is what the installer follows)."""
    runs = (
        _run("a", "QF3", "3x1.5"),
        _run("b", "QF3", "3x1.5"),
        _run("c", "QF11", "3x2.5"),
        _run("d", "QF3", "3x1.5"),
    )
    wiring = Wiring(2700.0, False, (), runs)
    assert shelf_lines(wiring, [0, 1, 2, 3], "ru") == [
        ("QF3 3×1,5 — 2 шт.", 0),
        ("QF11 3×2,5", 2),
        ("QF3 3×1,5", 3),
    ]
    assert shelf_lines(wiring, [2, 3], "uk") == [("QF11 3×2,5", 2), ("QF3 3×1,5", 3)]


def test_stretches_join_the_same_cables_at_a_turn_biggest_first() -> None:
    """A bundle piece of the same cables that turns is one stretch; bigger sets first; a piece
    of one cable is no stretch."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    _, bundles = lay_out(wiring)
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    found = stretches(view, bundles, lambda p: p * (1 / 25), [index[r] for r in view.runs])
    sizes = [len(s.runs) for s in found]
    assert sizes == sorted(sizes, reverse=True) and min(sizes) >= 2
    turning = [s for s in found if {b.axis for b, _, _ in s.pieces} == {"h", "v"}]
    assert turning  # the two cables from the panel to К1 turn together: one stretch


def test_a_stretch_goes_on_from_a_bigger_one_without_a_leader() -> None:
    """Where a cable peels off a bundle and is marked where it runs alone, the rest of the
    bundle reads from the bigger stretch: no leader of its own (2026-12-23); a cable that leaves
    unmarked, or a stretch that does not meet the bigger one, keeps its leader."""
    runs = tuple(_run(r, "QF1", "3x1.5") for r in ("a", "b", "c"))
    wiring = Wiring(2700.0, False, (), runs)
    big = Bundle("h", 0.0, 0.0, 1000.0, (0, 1, 2), (0.0, 0.0))
    small = Bundle("h", 0.0, 1000.0, 2000.0, (0, 1), (0.0, 0.0))
    far = Bundle("h", 0.0, 3000.0, 4000.0, (0, 1), (0.0, 0.0))
    t = Stretch(frozenset({0, 1, 2}), ((big, Vec(0, 0), Vec(1000, 0)),))
    s = Stretch(frozenset({0, 1}), ((small, Vec(1000, 0), Vec(2000, 0)),))
    apart = Stretch(frozenset({0, 1}), ((far, Vec(3000, 0), Vec(4000, 0)),))
    assert _follows(s, t, wiring, {"c"})
    assert not _follows(s, t, wiring, set())  # "c" leaves without a mark
    assert not _follows(apart, t, wiring, {"c"})
    assert not _follows(t, s, wiring, {"c"})
