"""Labels on the cables of a wall elevation (drawing/wall_marks.py): a mark
along a single drop, a shelf at a drop of several cables (up the wall where the drops stand too
close), the step of the fixings in the widest gap, labels only where free."""

from __future__ import annotations

from ezdxf.entities.text import Text
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString
from shapely.ops import unary_union

from floorplan_engine.drawing.ceiling_marks import Board
from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.wall_marks import (
    Lane,
    draw_drop_marks,
    draw_step,
    group_drops,
    place_label,
)
from floorplan_engine.model.geometry import Vec

MARKS = {"a": "QF1 3×1,5", "b": "QF2 3×2,5", "c": "QF2 3×2,5"}


def _board(lanes: list[Lane], frame: tuple[float, float, float, float]) -> Board:
    lines = unary_union([LineString([(ln.x, ln.lo), (ln.x, ln.hi)]) for ln in lanes])
    return Board([], lines, frame)


def _texts(psp: Paperspace) -> list[tuple[str, float]]:
    return [(t.dxf.text, t.dxf.rotation) for t in psp.query("TEXT") if isinstance(t, Text)]


def test_close_drops_are_one_bundle() -> None:
    a, b, c = Lane(10, ("a",), 0, 50), Lane(12, ("b",), 0, 50), Lane(40, ("c",), 0, 50)
    assert group_drops([[c], [a], [b]]) == [[a, b], [c]]
    low = Lane(12, ("b",), 60, 80)  # close, but never side by side
    assert group_drops([[a], [low]]) == [[a], [low]]


def test_single_drop_mark_reads_upwards_beside_it() -> None:
    psp = new_document().layouts.new("t")
    lane = Lane(50, ("a",), 0, 80)
    assert draw_drop_marks(psp, [[lane]], MARKS, lambda r: "0", _board([lane], (0, 0, 100, 100)),
                           "ru") == 1  # fmt: skip
    assert _texts(psp) == [("QF1 3×1,5", 90.0)]


def test_bundle_gets_a_shelf_with_the_same_marks_folded() -> None:
    psp = new_document().layouts.new("t")
    lanes = [Lane(50, ("a",), 0, 80), Lane(51.2, ("b", "c"), 0, 80)]
    assert draw_drop_marks(psp, [lanes], MARKS, lambda r: "0", _board(lanes, (0, 0, 100, 100)),
                           "ru") == 1  # fmt: skip
    assert _texts(psp) == [("QF1 3×1,5", 0.0), ("QF2 3×2,5 — 2 шт.", 0.0)]


def test_shelf_goes_up_the_wall_between_close_drops() -> None:
    """No room along the wall (another drop 6 and 12 mm off): the marks read upwards."""
    psp = new_document().layouts.new("t")
    lanes = [Lane(50, ("a",), 0, 80), Lane(51.2, ("b",), 0, 80)]
    others = [Lane(44, ("x",), 0, 80), Lane(63, ("y",), 0, 80)]
    board = _board([*lanes, *others], (40, 0, 66, 100))
    assert draw_drop_marks(psp, [lanes], MARKS, lambda r: "0", board, "ru") == 1
    assert {rot for _, rot in _texts(psp)} == {90.0}


def test_step_in_the_widest_gap_and_nothing_where_no_room() -> None:
    psp = new_document().layouts.new("t")
    board = Board([], LineString([(50, 0), (50, 100)]), (0, 0, 100, 100))
    ys = [2.0, 22.0, 42.0, 60.0]
    assert draw_step(psp, 49, 51, ys, [500.0, 500.0, 450.0], "0", board, "uk")
    (text,) = psp.query("TEXT")
    assert text.dxf.text == "крок 500" and 2.0 < text.dxf.insert.y < 42.0
    tight = Board([], LineString(), (49, 0, 51, 100))
    assert not draw_step(psp, 49, 51, ys, [500.0, 500.0, 450.0], "0", tight, "uk")


def test_label_is_left_out_with_nowhere_free() -> None:
    psp = new_document().layouts.new("t")
    board = Board([(0, 0, 100, 100)], LineString(), (0, 0, 100, 100))
    assert not place_label(psp, "12", Vec(50, 50), (1, 1), board, "0", 0)
    assert not psp.query("TEXT")
    free = Board([], LineString(), (0, 0, 100, 100))
    assert place_label(psp, "12", Vec(50, 50), (1, 1), free, "0", 0)
