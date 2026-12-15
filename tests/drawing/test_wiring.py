"""Wiring sheet: route pieces along axes, small formatters, turns and wall ends."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from floorplan_engine.drawing.wiring import (
    _m,
    _readable,
    _to_walls,
    _unit,
    lay_out,
    length_label,
    turned,
    wiring_notes,
)
from floorplan_engine.electrical.bundles import Bundle, Segment, segments
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.texts import Language


def test_segments_axis_and_order_of_ends() -> None:
    path = [Vec(500, 0), Vec(100, 0), Vec(100, 300)]
    assert segments([path]) == [
        Segment(0, 0, "h", 0, 100, 500),
        Segment(0, 1, "v", 100, 0, 300),
    ]


def test_segments_number_runs_and_skip_diagonals() -> None:
    paths = [[Vec(0, 0), Vec(100, 100)], [Vec(0, 0), Vec(0, 50), Vec(80, 50)]]
    assert segments(paths) == [
        Segment(1, 0, "v", 0, 0, 50),
        Segment(1, 1, "h", 50, 0, 80),
    ]


@pytest.mark.parametrize(
    "path",
    [
        [],
        [Vec(0, 0)],
        [Vec(0, 0), Vec(0, 0)],
        [Vec(0, 0), Vec(1, 0)],  # no longer than the 1 mm tolerance
        [Vec(0, 0), Vec(0, 0.5)],
    ],
)
def test_segments_ignore_points_and_tiny_steps(path: list[Vec]) -> None:
    assert segments([path]) == []


def test_segments_fixed_coordinate_is_rounded() -> None:
    (seg,) = segments([[Vec(0, 99.6), Vec(200, 100.4)]])
    assert seg.axis == "h" and seg.fixed == 100


def test_bundle_length() -> None:
    assert Bundle("h", 0, 150, 900, (0, 1), (0.0, 30.0)).length == 750


def test_unit_vector() -> None:
    u = _unit(Vec(3, 4))
    assert u.as_tuple() == pytest.approx((0.6, 0.8))
    assert math.isclose(_unit(Vec(0, -250)).length(), 1)


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        (Vec(1, 0), Vec(1, 0)),
        (Vec(-1, 0), Vec(1, 0)),
        (Vec(0, 1), Vec(0, 1)),
        (Vec(0, -1), Vec(0, 1)),
        (Vec(-1, 1), Vec(1, -1)),  # left-up → right-down
        (Vec(1, -1), Vec(1, -1)),
        (Vec(1e-12, -1), Vec(-1e-12, 1)),  # almost vertical down: vertical within tolerance
    ],
)
def test_readable_reads_left_to_right_or_bottom_up(direction: Vec, expected: Vec) -> None:
    assert _readable(direction) == expected


@pytest.mark.parametrize(
    ("mm", "text"), [(0, "0,0"), (1000, "1,0"), (1260, "1,3"), (12340, "12,3"), (49, "0,0")]
)
def test_m_meters_with_comma(mm: float, text: str) -> None:
    assert _m(mm) == text


@pytest.mark.parametrize("along", [Vec(1, 0), Vec(0, 1)])
def test_label_box_covers_the_real_text_with_descender(along: Vec) -> None:
    """A label's reserved box is the drawn text's extents, descender included: two labels the
    placer puts side by side never overlap on the sheet."""
    from ezdxf import bbox

    from floorplan_engine.drawing.layers import add_text, new_document
    from floorplan_engine.drawing.wiring import LENGTH_MM, _Labels

    labels = _Labels([])
    center = Vec(1000, 1000)
    text = "↑h1,0"
    rect = labels._rect(text, center, along)
    msp = new_document().modelspace()  # with the sheet text style: its font
    add_text(msp, text, center, LENGTH_MM, "0", math.degrees(math.atan2(along.y, along.x)))
    ext = bbox.extents(msp.query("TEXT"))
    tol = 1e-6
    x0, y0, x1, y1 = rect.bounds
    assert x0 <= ext.extmin.x + tol and y0 <= ext.extmin.y + tol
    assert x1 >= ext.extmax.x - tol and y1 >= ext.extmax.y - tol


def test_turned_rounds_a_cable_at_its_radius_and_low_voltage_small() -> None:
    """Wiring sheet turns (decision 2026-11-17): a bare 3x1.5 turns at 70 mm, as on the ceiling
    views; a cable without sizes (UTP) gets the small sheet fillet."""
    path = (Vec(0, 0), Vec(2000, 0), Vec(2000, 2000))
    far = tuple(p + Vec(0, 5000) for p in path)
    runs = (
        Run("a", "QF1", "3x1.5", False, "board", "a", path, 4000.0, 0.0, 0.0, 0.0),
        Run("u", "QF1", "UTP", False, "board", "u", far, 4000.0, 0.0, 0.0, 0.0),
    )
    wiring = Wiring(2700.0, False, (), runs)
    paths, _ = lay_out(wiring)
    drawn = turned(wiring, paths, "none")
    # the arc starts 70 mm before the corner on a right angle (tangent length = radius)
    assert drawn[0][1].x == pytest.approx(paths[0][1].x - 70.0)
    assert drawn[1][1].x == pytest.approx(paths[1][1].x - sheet(1.5))


def test_to_walls_carries_point_ends_on_to_the_wall() -> None:
    # point p1 at the wall y=0 (symbol tip 60 mm into the room) → point p2, a daisy chain
    path = (Vec(0, 60), Vec(0, 1000), Vec(500, 1000), Vec(500, 60))
    run = Run("w", "QF1", "3x1.5", False, "p1", "p2", path, 2000.0, 1900.0, 1900.0, 0.0)
    walls = {"p1": 60.0, "p2": 60.0}
    got = _to_walls(path, walls, run)
    want = [(0, 0), (0, 1000), (500, 1000), (500, 0)]
    assert [(v.x, v.y) for v in got] == [pytest.approx(w, abs=1e-9) for w in want]


def test_to_walls_keeps_boxes_ceiling_points_and_ends_without_a_drop() -> None:
    path = (Vec(0, 60), Vec(0, 1000))
    to_box = Run("w", "QF1", "3x1.5", False, "board", "box_1", path, 940.0, 0.0, 0.0, 0.0)
    assert _to_walls(path, {"p1": 60.0}, to_box) == list(path)
    no_drop = Run("w", "QF1", "3x1.5", False, "p1", "p2", path, 940.0, 0.0, 0.0, 0.0)
    assert _to_walls(path, {"p1": 60.0, "p2": 60.0}, no_drop) == list(path)


def test_labels_keep_off_soft_areas_but_not_at_any_cost() -> None:
    """The point labels of the electrical sheet (avoid): a wiring label takes another spot if it
    has one, and still goes there when it has none, so the printed sheet loses nothing."""
    from shapely.geometry import box

    from floorplan_engine.drawing.wiring import _Labels

    labels = _Labels([])
    first, second = (Vec(0, 0), Vec(1, 0)), (Vec(0, 100), Vec(1, 0))
    labels.avoid(box(-50, -50, 50, 50))
    placed = labels.place("↓h1,0", [first, second])
    assert placed is not None and placed[1] == second[0]
    alone = _Labels([])
    alone.avoid(box(-50, -50, 50, 50))
    assert alone.place("↓h1,0", [first]) is not None


def test_route_areas_split_lighting_from_the_rest() -> None:
    """Cable lines for the point labels to keep off: the lighting sheet takes the light lines, the
    electrical sheet the rest (route_areas)."""
    from floorplan_engine.drawing.wiring import route_areas
    from floorplan_engine.electrical.panel_parts import LineClass

    def run(group: str, y: float) -> Run:
        path = (Vec(0, y), Vec(1000, y))
        return Run(group, group, "3x1.5", False, "board", group, path, 1000.0, 0.0, 0.0, 0.0)

    wiring = Wiring(2700.0, False, (), (run("QF1", 0), run("QF2", 500)))
    classes = {"QF1": LineClass("light", False), "QF2": LineClass("socket", False)}
    light = route_areas(wiring, classes, light=True)
    rest = route_areas(wiring, classes, light=False)
    assert len(light) == 1 and abs(light[0].centroid.y) < 1e-6
    assert len(rest) == 1 and abs(rest[0].centroid.y - 500) < 1e-6


def test_length_label_gives_the_stacks() -> None:
    """Decision 2026-12-14: a stack is drawn as one line, the label tells the lanes apart."""
    assert length_label(2000.0, 1) == "L2,0"
    assert length_label(2000.0, 3, [3]) == "L2,0 ×3"  # one stack: one line, ×3
    assert length_label(2000.0, 5, [3, 2]) == "L2,0 ×5 (3+2)"
    assert length_label(2000.0, 2, [1, 1]) == "L2,0 ×2"  # no stack: lanes as before
    # Shared conduits (decision 2026-12-15): square brackets, a single one is told too
    assert length_label(2000.0, 5, [3, 2], in_conduit=True) == "L2,0 ×5 [3+2]"
    assert length_label(2000.0, 3, [3], in_conduit=True) == "L2,0 ×3 [3]"
    assert length_label(2000.0, 2, [1, 1], in_conduit=True) == "L2,0 ×2"


def test_notes_explain_the_stacks_only_with_stacks() -> None:
    run = Run("w1", "QF1", "3x1.5", False, "board", "p", (Vec(0, 0), Vec(1000, 0)), 1000.0, 0.0,
              0.0, 0.0)  # fmt: skip
    plain = Wiring(2700.0, False, (), (run,))
    stacked = Wiring(2700.0, False, (), (replace(run, stack=True),))
    assert not any("(3+2)" in n for n in wiring_notes(plain, "ru"))
    assert any("(3+2)" in n and "3 плоских" in n for n in wiring_notes(stacked, "ru"))


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_notes_explain_shared_conduits_only_when_shared(lang: Language) -> None:
    run = Run("w1", "QF1", "3x1.5", False, "board", "p", (Vec(0, 0), Vec(1000, 0)), 1000.0, 0.0,
              0.0, 0.0)  # fmt: skip
    two = (run, replace(run, id="w2"))
    shared = Wiring(2700.0, False, (), two, conduit="ceiling")
    assert any("[3+2]" in n and "3 " in n for n in wiring_notes(shared, lang))
    assert not any("(3+2)" in n for n in wiring_notes(shared, lang))
    alone = replace(shared, runs=tuple(replace(r, heavy=True) for r in two))
    assert not any("[3+2]" in n for n in wiring_notes(alone, lang))
    bare = replace(shared, conduit="none")
    assert not any("[3+2]" in n for n in wiring_notes(bare, lang))
