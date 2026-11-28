from __future__ import annotations

from ezdxf import bbox
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.titleblock import FRAME_MARGIN, PADDING, STAMP_H
from floorplan_engine.sheets.document import build_project_document
from floorplan_engine.sheets.layout import (
    LEGEND_PAD,
    PANEL_GAP,
    Panel,
    SheetSpec,
    fit_bottom,
    fit_specs,
    grid,
    panels_fit,
)
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec

A1 = ("A1", 841.0, 594.0)


def _panel(w: float, h: float) -> Panel:
    return Panel(w, h, lambda psp, at: None)


def _spec(legends: tuple[Panel, ...], notes: tuple[Panel, ...]) -> SheetSpec:
    return SheetSpec("tab_electrical", "electrical_image", (), legends=legends, notes=notes)


def test_notes_go_right_of_the_lowest_legend_that_leaves_room() -> None:
    """The lowest legend (widest) leaves no room: a taller, narrower one is taken, notes beside
    it, both inside the section and its margins."""
    sec = grid(A1[1], A1[2]).legend
    room = sec[2] - sec[0] - 2 * PADDING
    low, tall = _panel(room - 50, 20), _panel(200, 40)
    notes = (_panel(room - 250, 30), _panel(150, 40))
    legend, placed = fit_bottom(_spec((tall, low), notes), sec)
    assert legend is not None and legend[0] is tall
    assert placed is not None and placed[0] is notes[0]
    assert placed[1].x == legend[1].x + tall.width + PANEL_GAP
    assert placed[1].y == legend[1].y  # tops level
    assert placed[1].x + placed[0].width <= sec[2] - PADDING
    assert placed[1].y - placed[0].height >= sec[1] + LEGEND_PAD


def test_notes_that_do_not_fit_go_to_a_continuation_and_do_not_change_the_paper() -> None:
    sec = grid(A1[1], A1[2]).legend
    spec = _spec((_panel(100, 20),), (_panel(sec[2] - sec[0], 20),))
    assert fit_bottom(spec, sec)[1] is None
    assert panels_fit(spec, A1)  # notes do not choose the paper
    first, cont = fit_specs([spec], A1)
    assert first.notes == () and first.legends == spec.legends
    assert cont.continued and cont.body is not None and cont.body(1, 1) is not None


def _bounds(psp: Paperspace, notes: bool) -> list[tuple[float, float, float, float]]:
    """Extents of the notes entities (notes=True) or of everything else on the sheet."""
    out = []
    for e in psp:
        oid = object_id(e)
        if (oid is not None and oid[0] == "notes") is not notes:
            continue
        box = bbox.extents([e])
        if box.has_data:
            out.append((box.extmin.x, box.extmin.y, box.extmax.x, box.extmax.y))
    return out


def test_electrical_and_wiring_sheets_get_notes_off_the_legend_and_the_plan() -> None:
    """End to end: the notes block sits by the legend on both sheets, overlaps nothing else on
    the sheet and stays inside the frame below the plan section."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours, base_elec())
    sheets = {psp.name: psp for psp in doc.layouts if isinstance(psp, Paperspace)}
    with_notes = [name for name, psp in sheets.items() if _bounds(psp, notes=True)]
    assert len(with_notes) == 2 and all("Электрика" in n or "Проводка" in n for n in with_notes)
    for name in with_notes:
        psp = sheets[name]
        own = _bounds(psp, notes=True)
        x0, y0 = min(b[0] for b in own), min(b[1] for b in own)
        x1, y1 = max(b[2] for b in own), max(b[3] for b in own)
        for bx0, by0, bx1, by1 in _bounds(psp, notes=False):
            frame = bx0 <= x0 and by0 <= y0 and bx1 >= x1 and by1 >= y1  # frame, viewport
            assert frame or bx1 <= x0 or bx0 >= x1 or by1 <= y0 or by0 >= y1, name
        assert y1 <= FRAME_MARGIN + STAMP_H  # inside the bottom section, under the plan
