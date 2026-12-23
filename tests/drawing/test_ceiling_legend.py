"""Legend and notes of a ceiling view (drawing/ceiling_legend.py, decision 2026-12-23) on the
synthetic room of tests/drawing/test_ceilings.py: only what is on the view, the numbers of the
notes from the code."""

from __future__ import annotations

from floorplan_engine.drawing.ceiling_legend import ceiling_legend, ceiling_notes, legend_rows
from floorplan_engine.drawing.ceilings import common_radius
from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.mounting import lane_turns
from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.bundles import SOCKET_STACK_MAX, STACK_MAX
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.electrical.mounting_conduits import CONDUIT_CABLES
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def _legend(elec: Electrical | None = None) -> tuple[list[str], list[str], float]:
    """Legend captions, notes and the drawn block's text count of the WALLS room."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = elec if elec is not None else _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    paths, bundles = lay_out(wiring)
    turns = lane_turns(wiring, paths, elec.conduit_level)
    rough = fixing_layout(plan, contours, elec, wiring)
    rows, drops = rough.room_rows(view.room, view.plane), rough.view_drops(view)
    families = group_families(elec)
    captions = [c for c, _ in legend_rows(view, wiring, bundles, rows, drops, families, "ru")]
    notes = ceiling_notes(view, bundles, turns, elec.conduit_level, "ru")
    panel = ceiling_legend(
        view, wiring, bundles, turns, rows, drops, families, elec.conduit_level, "ru"
    )
    psp = new_document().layouts.new("t")
    panel.draw(psp, Vec(0, 0))
    for e in psp.query("TEXT"):
        assert e.dxf.height >= 2.0  # not smaller than the view's labels
    assert common_radius(view, turns) > 0
    return captions, notes, len(psp.query("TEXT"))


def test_legend_shows_only_what_is_on_the_view() -> None:
    """Lighting and sockets lines (no heavy, low voltage or LED here), the mark, the bundle,
    the line ends present, the boxes, the pads, the wall drops."""
    captions, _, texts = _legend()
    assert captions[:2] == ["Освещение", "Розетки"]
    assert not any(c.startswith(("Силовые", "Слаботочные", "Линии 12 В")) for c in captions)
    assert "Марка линии: группа и кабель" in captions
    assert any(c.startswith("Пучок") for c in captions)
    assert any(c.startswith("Спуск по стене к точке") for c in captions)
    assert any(c.startswith("Точка на потолке") for c in captions)
    assert "Подъём от щита" in captions and "Распаечная коробка" in captions
    assert any(c.startswith("Площадка крепления") for c in captions)
    assert not any(c.startswith("Клипса") for c in captions)
    assert texts >= len(captions) + 2  # the headings, the captions and the notes


def test_notes_take_their_numbers_from_the_norms() -> None:
    """The bend radius, the first fixing and the step on the lines, the cables per pad; in
    conduit the cables per conduit instead."""
    _, notes, _ = _legend()
    assert notes[0].startswith(f"Радиус изгиба кабеля — не меньше R{PRACTICE.bare_bend:g} мм")
    step = PRACTICE.step("ceiling", False)
    assert f"не реже чем через {step:g} мм" in notes[1]
    assert f"{PRACTICE.offset:g} мм от поворота" in notes[1]
    assert f"не больше {STACK_MAX} плоских" in notes[2]
    assert f"не больше {SOCKET_STACK_MAX};" in notes[2]
    # the step is signed on the lines, the rows are bound in no table on the sheet (2026-12-23)
    assert "шаг подписан на линии («шаг 500»)" in notes[1]
    assert not any("Ряды креплений" in n for n in notes)
    _, conduit, _ = _legend(_elec(_points(), conduit="ceiling"))
    assert any(f"не больше {CONDUIT_CABLES} кабелей" in n for n in conduit)
    captions, _, _ = _legend(_elec(_points(), conduit="ceiling"))
    assert any(c.startswith("Клипса гофры") for c in captions)
