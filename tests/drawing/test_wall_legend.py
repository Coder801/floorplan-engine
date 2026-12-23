"""Legend and notes of a wall elevation (drawing/wall_legend.py): only what
is on the wall, the numbers of the notes from the code."""

from __future__ import annotations

from dataclasses import replace

from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.wall_legend import legend_rows, wall_legend, wall_notes
from floorplan_engine.drawing.wall_table import wall_links
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_elevations import DOOR, WALLS, _elec


def test_legend_and_notes_of_what_is_on_the_wall() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    wall = {"room": "r", "wall": "w2"}
    elec = _elec(
        [
            {**wall, "id": "s1", "type": "socket", "offset": 1000, "height": 300, "group": "QF2"},
            {**wall, "id": "k1", "type": "switch", "offset": 2000, "height": 900, "group": "QF1"},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (e,) = [x for x in wall_elevations(plan, contours, elec, wiring) if x.wall == "w2"]
    links = wall_links(elec, wiring, "ru")
    captions = [c for c, _ in legend_rows(e, links, "ru")]
    assert captions[:2] == ["Розетки", "Марка линии: группа и кабель"]
    assert "Розетка (подрозетник Ø68)" in captions and "Выключатель" in captions
    assert "Розетка интернета (RJ45)" not in captions  # not on this wall
    assert "Крепление кабеля; «шаг 500» на линии — шаг креплений" in captions
    notes = wall_notes(e, "ru")
    assert notes[0].startswith("Размеры — в мм")
    assert any("Ø68" in n and "71 мм" in n and "80 мм" in n for n in notes)
    step = f"{PRACTICE.step('wall', False):g}"
    assert any(f"через {step} мм" in n for n in notes)
    assert any("* — высота не из проекта" in n for n in notes)  # the ceiling is assumed
    bare = replace(e, cables=(), fixings=(), chases=(), height_assumed=False, openings=())
    assert [c for c, _ in legend_rows(bare, links, "ru")] == [
        "Розетка (подрозетник Ø68)",
        "Выключатель",
    ]
    assert len(wall_notes(bare, "ru")) == 2
    psp = new_document().layouts.new("t")
    panel = wall_legend(e, links, "uk")
    panel.draw(psp, Vec(0, 0))
    assert panel.width > 0 and all(t.dxf.height >= 2.0 for t in psp.query("TEXT"))
