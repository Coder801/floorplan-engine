"""Line marks "QF3 3×1,5" on the wiring sheet."""

from __future__ import annotations

import itertools
import math

import shapely
from ezdxf.entities.text import Text

from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import ALL_LAYERS, new_document, text_width
from floorplan_engine.drawing.symbols import define_blocks
from floorplan_engine.drawing.wiring import draw_wiring, lay_out
from floorplan_engine.drawing.wiring_marks import (
    MARK_MM,
    cable_text,
    mark_text,
    marked_runs,
)
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec, wiring_of


def _run(rid: str, group: str, mark: str, source: str, length: float = 1000.0) -> Run:
    path = (Vec(0, 0), Vec(length, 0))
    return Run(rid, group, mark, False, source, f"{rid}_to", path, length, 0.0, 0.0, 0.0)


def test_cable_text_as_on_a_drawing() -> None:
    assert cable_text("3x1.5") == "3×1,5"
    assert cable_text("ВВГнг-LS 3х2.5") == "ВВГнг-LS 3×2,5"
    assert cable_text("UTP cat.6") == "UTP cat.6"
    low = _run("u", "Зв'язок", "UTP cat.6", "board")
    low = Run(**{**low.__dict__, "circuit": "low"})
    assert mark_text(low) == "UTP cat.6"
    assert mark_text(_run("a", "QF3", "4x1.5", "box_1")) == "QF3 4×1,5"


def test_marks_go_on_panel_lines_and_once_per_extra_cable_of_a_group() -> None:
    """Every line from the panel; legs repeating its cable get none; a group's other cable once,
    on its longest leg first; a group without a line from the panel still gets its cable."""
    runs = (
        _run("t", "QF1", "3x1.5", "board"),
        _run("a", "QF1", "3x1.5", "box_1"),
        _run("b", "QF1", "4x1.5", "box_1", 500.0),
        _run("c", "QF1", "4x1.5", "box_1", 900.0),
        _run("d", "QF2", "3x2.5", "board"),
        _run("e", "QF2", "3x2.5", "board"),
        _run("f", "QF3", "3x2.5", "p1"),
    )
    wiring = Wiring(2700.0, False, (), runs)
    assert marked_runs(wiring) == [[0], [4], [5], [3, 2], [6]]


def test_every_group_is_marked_beside_its_line_off_routes_and_labels() -> None:
    """End to end on the base model: each group marked, the mark is part of its line's object,
    lies off every route and inside the rooms."""
    plan = make_plan(RECT, [DOOR])
    elec = base_elec()
    wiring = wiring_of(plan, elec)
    doc = new_document(ALL_LAYERS)
    define_blocks(doc)
    msp = doc.modelspace()
    assert draw_wiring(msp, wiring, elec, line_classes(plan, elec)) == []
    by_id = {r.id: r for r in wiring.runs}
    marks: list[Text] = []
    groups: set[str] = set()
    for e in msp.query("TEXT"):
        oid = object_id(e)
        if oid is None or oid[0] != "wire" or not isinstance(e, Text):
            continue
        if e.dxf.text == mark_text(by_id[oid[1]]):
            marks.append(e)
            groups.add(by_id[oid[1]].group)
    assert groups == {r.group for r in wiring.runs}
    paths, _ = lay_out(wiring)
    routes = [shapely.LineString([p.as_tuple() for p in path]) for path in paths if len(path) > 1]
    for e in marks:
        angle = math.radians(e.dxf.rotation)
        d = Vec(math.cos(angle), math.sin(angle))
        c = Vec(e.dxf.align_point.x, e.dxf.align_point.y)
        hw = sheet(text_width(e.dxf.text, MARK_MM)) / 2 - sheet(0.05)
        hh = sheet(MARK_MM) / 2 - sheet(0.05)
        corners = [
            c + d * (sx * hw) + d.left() * (sy * hh)
            for sx, sy in itertools.product((-1, 1), (-1, 1))
        ]
        box = shapely.MultiPoint([p.as_tuple() for p in corners]).convex_hull
        assert not any(box.intersects(r) for r in routes), e.dxf.text
        assert wiring.free is None or wiring.free.contains(box), e.dxf.text  # off the walls


def test_a_line_of_two_cables_is_marked_with_both() -> None:
    """Decision 2026-12-18: a line of two cables — "2×(2×1,5)", different ones joined by "+"."""
    assert cable_text("2x1.5+2x1.5") == "2×(2×1,5)"
    assert cable_text("3x1.5+2x1.5") == "3×1,5 + 2×1,5"
    assert mark_text(_run("a", "QF3", "2x1.5+2x1.5", "box_1")) == "QF3 2×(2×1,5)"
