"""Fixing rows on a ceiling view (drawing/ceiling_rows.py, decision 2026-12-22): the table of
their binding and where the labels go when the view is crowded. The rows on a drawn view —
tests/drawing/test_ceilings.py."""

from __future__ import annotations

from dataclasses import replace

from floorplan_engine.drawing.ceiling_rows import draw_labels, draw_marks, rows_table
from floorplan_engine.drawing.layers import M_FIX, new_document
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.model.geometry import Vec
from tests.electrical.test_fixing_layout import _room, _row


def test_rows_table_binds_every_row_of_the_view() -> None:
    """The table beside the ceiling view: a line per row with its axis, first spot, step, spots
    and items; no rows, no table."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    view = rough.views["r"]
    table = rows_table(view, rough.room_rows("r", "ceiling"), "ru")
    assert table is not None
    assert table.title == "Ряды креплений — Комната, потолок"
    assert [c.title for c in table.columns] == ["Ряд", "Ось ряда", "Первое", "Шаг", "Мест", "Что"]
    assert table.rows == tuple(r.cells("ru") for r in rough.rows)
    assert rows_table(view, (), "ru") is None


def _at(p: Vec) -> Vec:
    return p * (1 / 50)


def test_labels_keep_off_what_is_signed_and_still_go_on_when_crowded() -> None:
    """A row number goes where nothing is signed yet; with every spot taken it still goes, where
    it covers the least."""
    row = replace(_row("h", 3), guide=((Vec(0.0, 1450.0), Vec(3000.0, 1450.0)),))
    doc = new_document()
    psp = doc.layouts.new("t")
    taken: list[tuple[float, float, float, float]] = []
    marks = draw_marks(psp, _at, [row], [], M_FIX.name, taken)
    assert {key for _, key in marks} == {row.key, *(row.spot_key(s) for s in row.spots)}
    assert len(taken) == 3  # the marks: the labels keep off them
    first = _at(row.spots[0].at)
    blocker = (first.x - 6.0, first.y - 0.5, first.x - 0.6, first.y + 0.5)  # before the first spot
    taken.append(blocker)
    labels = draw_labels(psp, _at, [row], M_FIX.name, taken)
    (number,) = [e for e, key in labels if key == row.key]
    x, y = number.dxf.align_point.x, number.dxf.align_point.y
    assert not (blocker[0] < x < blocker[2] and blocker[1] < y < blocker[3])
    crowded: list[tuple[float, float, float, float]] = [(-1e3, -1e3, 1e3, 1e3)]
    again = draw_labels(psp, _at, [row], M_FIX.name, crowded)
    assert [key for _, key in again] == [row.key]  # drawn all the same
