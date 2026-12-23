"""Fixing rows on a ceiling view (drawing/ceiling_rows.py, decisions 2026-12-22 and 2026-12-23):
the pale marks without labels and the step on the line instead of a rows table. The rows on a
drawn view — tests/drawing/test_ceilings.py."""

from __future__ import annotations

from dataclasses import replace

from ezdxf.entities.text import Text
from shapely.geometry import LineString
from shapely.geometry import box as shape_box

from floorplan_engine.drawing.ceiling_marks import Board
from floorplan_engine.drawing.ceiling_rows import (
    AXIS_INK,
    MARK_INK,
    STEP_INK,
    STEP_MM,
    draw_axes,
    draw_marks,
    draw_steps,
    piece_step,
)
from floorplan_engine.drawing.clashes import text_box
from floorplan_engine.drawing.layers import M_FIX, new_document
from floorplan_engine.electrical.fixing_layout import SpotMark
from floorplan_engine.model.geometry import Vec
from tests.electrical.test_fixing_layout import _row


def _at(p: Vec) -> Vec:
    return p * (1 / 50)


def test_axes_and_marks_are_pale_and_unlabelled() -> None:
    """Decision 2026-12-23: the axis (under the cables) and the marks (over them) are pale, the
    marks go to taken so the labels keep off them, and no text is drawn: no "Р3", no "×2"."""
    row = replace(_row("h", 3), guide=((Vec(0.0, 1450.0), Vec(3000.0, 1450.0)),))
    doc = new_document()
    psp = doc.layouts.new("t")
    axes = draw_axes(psp, _at, [row], M_FIX.name)
    assert axes and {key for _, key in axes} == {row.key}
    assert {e.dxf.true_color for e, _ in axes} == {AXIS_INK}
    taken: list[tuple[float, float, float, float]] = []
    marks = draw_marks(psp, _at, [row], [], M_FIX.name, taken)
    assert {key for _, key in marks} == {row.spot_key(s) for s in row.spots}
    assert {e.dxf.true_color for e, _ in marks} == {MARK_INK}
    assert len(taken) == len(row.spots)  # the marks: the labels keep off them
    assert not psp.query("TEXT")


def _spaced(xs: list[float]) -> tuple[SpotMark, ...]:
    return tuple(
        SpotMark(f"Р3.{k + 1}", Vec(x, 1450.0), x, 1450.0, ("pad",), ("w",))
        for k, x in enumerate(xs)
    )


def test_piece_step_is_the_largest_gap_between_its_spots() -> None:
    """The step of a piece: the largest gap between neighbouring spots on it; spots off the
    piece do not count; fewer than two — no step."""
    a, b = Vec(0.0, 1450.0), Vec(3000.0, 1450.0)
    row = replace(_row("h", 3), spots=_spaced([300.0, 800.0, 1250.0, 2700.0]))
    assert piece_step(row, a, b) == 1450.0
    assert piece_step(row, a, Vec(1000.0, 1450.0)) == 500.0
    assert piece_step(row, Vec(0.0, 900.0), Vec(3000.0, 900.0)) is None  # another axis
    assert piece_step(row, Vec(2000.0, 1450.0), b) is None  # one spot


def test_step_is_signed_on_the_line_off_the_cable() -> None:
    """Decision 2026-12-23: "шаг 500" along the row's piece, beside the cable, not over it; part of
    the row's object, grey, as large as the marks; a short piece or no free room — none."""
    row = replace(_row("h", 6), guide=((Vec(0.0, 1450.0), Vec(3000.0, 1450.0)),))
    cable = LineString([(0.0, 29.0), (60.0, 29.0)])
    doc = new_document()
    psp = doc.layouts.new("t")
    board = Board([], cable, (-5.0, -5.0, 70.0, 70.0))
    drawn = draw_steps(psp, _at, [row], M_FIX.name, board, "uk")
    texts = [e for e, _ in drawn if isinstance(e, Text)]
    assert [e.dxf.text for e in texts] == ["крок 500"]
    assert {key for _, key in drawn} == {row.key}
    label = texts[0]
    assert label.dxf.true_color == STEP_INK and label.dxf.height == STEP_MM
    box = text_box(label)
    assert not cable.intersects(shape_box(*box))
    assert abs((box[1] + box[3]) / 2 - 29.0) < 3.0  # beside the line, not far off
    assert board.taken == [box]  # the labels after it keep off
    short = replace(row, guide=((Vec(300.0, 1450.0), Vec(800.0, 1450.0)),))
    assert draw_steps(psp, _at, [short], M_FIX.name, Board([], cable, board.frame), "ru") == []
    one = replace(_row("h", 1, None), guide=row.guide)
    assert draw_steps(psp, _at, [one], M_FIX.name, Board([], cable, board.frame), "ru") == []
