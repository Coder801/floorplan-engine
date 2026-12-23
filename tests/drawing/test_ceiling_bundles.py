"""Bundle marks and the table "Пучки" on a ceiling view (drawing/ceiling_bundles.py, decision
2026-12-23) on the synthetic room of tests/drawing/test_ceilings.py. Its bundles are small (a
shelf of a few lines), so the threshold is lowered here to make marks of them."""

from __future__ import annotations

import pytest
from ezdxf.entities.text import Text

from floorplan_engine.drawing import ceiling_bundles
from floorplan_engine.drawing.ceiling_bundles import (
    CABLES_MM,
    MAX_SHELF,
    BundleMark,
    bundle_marks,
    bundles_table,
    cable_rows,
    shown_marks,
)
from floorplan_engine.drawing.ceiling_legend import ceiling_notes, legend_rows
from floorplan_engine.drawing.ceiling_marks import shelf_lines, stretch_lanes, stretches
from floorplan_engine.drawing.clashes import view_clashes
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import TEXT_DIM_MM, text_width
from floorplan_engine.drawing.mounting import lane_turns
from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceilings import CeilingView, ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.drawing.test_ceilings import _drawn
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points

Laid = tuple[CeilingView, Wiring, list[list[Vec]], list[Bundle]]


def _laid() -> Laid:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    wiring = box_wiring(plan, contours, _elec(_points()))
    assert wiring is not None
    view = ceiling_views(plan, contours, _elec(_points()), wiring)[0]
    paths, bundles = lay_out(wiring)
    return view, wiring, [list(p) for p in paths], list(bundles)


def _shelves(laid: Laid) -> dict[frozenset[int], int]:
    """Each stretch's set of cables and the number of its shelf lines."""
    view, wiring, paths, bundles = laid
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[r] for r in view.runs]
    return {
        s.runs: len(shelf_lines(wiring, stretch_lanes(s, paths), "ru"))
        for s in stretches(view, bundles, lambda p: p * (1 / 25), here)
    }


def test_only_shelves_longer_than_the_threshold_become_marks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stretch whose shelf has more than MAX_SHELF lines is a mark; the rest keep leaders."""
    laid = _laid()
    shelves = _shelves(laid)
    assert MAX_SHELF == 4 and shelves and max(shelves.values()) <= MAX_SHELF
    assert bundle_marks(*laid, 25.0, "ru") == []  # the small room: leaders only
    monkeypatch.setattr(ceiling_bundles, "MAX_SHELF", 1)
    marks = bundle_marks(*laid, 25.0, "ru")
    assert {m.runs for m in marks} == {r for r, n in shelves.items() if n > 1}
    for m in marks:
        assert len(m.lines) == shelves[m.runs] and m.count == len(m.runs)


def test_marks_are_numbered_in_reading_order_one_per_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Marks "Ж1", "Ж2"… with no gaps, a set of cables once, the same on every call."""
    monkeypatch.setattr(ceiling_bundles, "MAX_SHELF", 0)
    laid = _laid()
    marks = bundle_marks(*laid, 25.0, "ru")
    assert len(marks) >= 2
    assert [m.label for m in marks] == [f"Ж{n}" for n in range(1, len(marks) + 1)]
    assert len({m.runs for m in marks}) == len(marks)
    assert bundle_marks(*laid, 25.0, "ru") == marks
    assert [(m.label, m.runs) for m in bundle_marks(*laid, 25.0, "uk")] == [
        (m.label, m.runs) for m in marks
    ]
    # reading order: the first mark's stretch is not right of / below every other's
    view, wiring, _, bundles = laid
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[r] for r in view.runs]
    place: dict[frozenset[int], tuple[float, float]] = {}
    for s in stretches(view, bundles, lambda p: p * (1 / 25), here):
        _, p, q = s.pieces[0]
        mid = (p + q) * 0.5
        key = (float(round(mid.x)), float(-round(mid.y)))
        place[s.runs] = min(key, place.get(s.runs, key))
    keys = [place[m.runs] for m in marks]
    assert keys == sorted(keys)


def test_table_has_the_cables_in_rows_and_the_mark_on_the_first() -> None:
    """Mark | cables in lane order | how many; a mark's cables one after another on a row, as
    many as fit, "; " between, a row that goes on ends with ";"; the mark and the count only on
    its first row; the headings in the project's language; no marks — no table."""
    view = _laid()[0]
    many = tuple((f"QF{n} 3×2,5", n) for n in range(10, 22))
    marks = [
        BundleMark("Ж1", frozenset({0, 1, 2}), (("QF3 3×1,5 — 2 шт.", 0), ("QF11 3×2,5", 2)), 3),
        BundleMark("Ж2", frozenset(range(10, 22)), many, 12),
    ]
    table = bundles_table(view, marks, "uk")
    assert table is not None
    assert table.title.startswith("Пучки — ") and table.title.endswith("стеля")
    assert [c.title for c in table.columns] == ["Марка", table.columns[1].title, "Всього кабелів"]
    assert table.rows[0] == ("Ж1", "QF3 3×1,5 — 2 шт.; QF11 3×2,5", "3")
    rest = table.rows[1:]
    assert rest[0][0] == "Ж2" and rest[0][2] == "12" and len(rest) > 1
    assert all(r[0] == r[2] == "" for r in rest[1:])
    assert all(str(r[1]).endswith(";") for r in rest[:-1]) and not str(rest[-1][1]).endswith(";")
    cells = [str(r[1]).removesuffix(";") for r in rest]
    assert [s for c in cells for s in c.split("; ")] == [s for s, _ in many]  # in lane order
    assert all(text_width(str(r[1]), TEXT_DIM_MM) <= CABLES_MM for r in table.rows)
    assert cable_rows(["a"]) == ["a"] and cable_rows([]) == []
    assert bundles_table(view, [], "uk") is None


def test_marks_replace_the_leaders_and_are_part_of_a_cable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On the sheet: a framed "Ж…" per marked stretch, part of its first cable's lane object,
    no shelf of those cables, nothing overlaps (the clash count reads the marks)."""
    monkeypatch.setattr(ceiling_bundles, "MAX_SHELF", 0)
    _, _, _, _, _, psp = _drawn(scale=25.0)
    marks = [e for e in psp.query("TEXT") if isinstance(e, Text) and e.dxf.text.startswith("Ж")]
    assert marks
    for e in marks:
        oid = object_id(e)
        assert oid is not None and oid[0] == "lane" and oid[1].startswith("r.ceiling.")
    # every bundle is a mark here: no shelf is left
    assert not [e for e in psp.query("TEXT") if e.dxf.text.endswith("шт.")]
    assert view_clashes(psp) == []


def test_legend_and_note_point_to_the_table() -> None:
    """With marks the legend has the mark's row and the bundle note names the table."""
    view, wiring, paths, bundles = _laid()
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(_points())
    rough = fixing_layout(plan, contours, elec, wiring)
    rows, drops = rough.room_rows(view.room, view.plane), rough.view_drops(view)
    families = group_families(elec)
    plain = [c for c, _ in legend_rows(view, wiring, bundles, rows, drops, families, "ru")]
    marked = [c for c, _ in legend_rows(view, wiring, bundles, rows, drops, families, "ru", True)]
    assert not any("«Пучки»" in c for c in plain)
    assert any(c.startswith("Ж1 — пучок") and "«Пучки»" in c for c in marked)
    turns = lane_turns(wiring, paths, elec.conduit_level)
    notes = ceiling_notes(view, bundles, turns, elec.conduit_level, "ru", True)
    assert any("«Пучки»" in n for n in notes)


def test_a_part_shows_the_rooms_marks_that_lie_on_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A room drawn in parts is numbered as a whole: a part lists the room's marks whose
    stretches are on it, under the room's labels, and every mark is on some part."""
    from floorplan_engine.electrical.ceiling_parts import split_view

    monkeypatch.setattr(ceiling_bundles, "MAX_SHELF", 0)
    view, wiring, paths, bundles = _laid()
    marks = bundle_marks(view, wiring, paths, bundles, 20.0, "ru")
    assert shown_marks(view, wiring, paths, bundles, marks, 20.0) == marks
    x0, _, x1, _ = view.clip.bounds
    parts = split_view(view, wiring, "x", [round((x0 + x1) / 2)])
    shown = [shown_marks(p, wiring, paths, bundles, marks, 20.0) for p in parts]
    assert all(set(map(id, s)) <= set(map(id, marks)) for s in shown)
    assert {m.label for s in shown for m in s} == {m.label for m in marks}
    for s in shown:
        labels = [m.label for m in s]
        assert labels == sorted(labels, key=lambda t: int(t[1:]))  # the room's order kept
