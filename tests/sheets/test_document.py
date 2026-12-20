from __future__ import annotations

import itertools
import math
import re

import pytest

from floorplan_engine.drawing.layers import W_BOX, WIRE_INK
from floorplan_engine.drawing.wire_style import SYMBOL_GREY
from floorplan_engine.epd.artifact import record_page
from floorplan_engine.model.scale import DEFAULT_SCALE, SCALES
from floorplan_engine.model.schema import Plan
from floorplan_engine.sheets.document import build_project_document, choose_paper_and_scale
from floorplan_engine.sheets.preview import sheet_layouts
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec


def _rect(w: float, h: float, fmt: str = "auto") -> Plan:
    plan = make_plan([{"length": w}, {"length": h}, {"length": w}, {"length": h}])
    return plan.model_copy(update={"sheet": plan.sheet.model_copy(update={"format": fmt})})


def test_a_small_room_is_drawn_at_the_set_scale_on_small_paper() -> None:
    # Before 2026-11-15 the scale was picked to fill the sheet; now one scale (1:25) always
    plan = _rect(3000, 4000)
    issues, contours = validate_plan(plan)
    assert not issues
    paper, scale = choose_paper_and_scale(plan, contours, None)
    assert scale == DEFAULT_SCALE
    assert paper[0] in ("A4", "A3", "A2")


def test_a_plan_that_does_not_fit_the_paper_goes_to_a_smaller_scale() -> None:
    # A4 portrait: 12 m is 480 mm at 1:25 and 240 mm at 1:50, wider than the sheet; 120 mm at 1:100
    plan = _rect(12000, 8000, "A4")
    issues, contours = validate_plan(plan)
    assert not issues
    paper, scale = choose_paper_and_scale(plan, contours, None)
    assert (paper[0], scale) == ("A4", SCALES[-1])


def _dashes(d: str) -> list[float]:
    """Lengths of the dashes of a stroke path (M…L…), sheet mm: the engine draws a dash as
    touching pieces, so pieces that start where the last one ended are one dash."""
    out: list[float] = []
    last: tuple[float, float] | None = None
    for part in d.split("M")[1:]:
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", part)]
        pts = list(zip(nums[::2], nums[1::2], strict=False))
        length = sum(math.dist(a, b) for a, b in itertools.pairwise(pts))
        if last is not None and math.dist(last, pts[0]) < 0.02:
            out[-1] += length
        else:
            out.append(length)
        last = pts[-1]
    return out


def test_wiring_sheet_is_graphite_with_grey_symbols_and_dashes_in_sheet_mm() -> None:
    """Decision 2026-12-10, "Graphite": the cables and boxes of the wiring sheet in one ink, the
    point symbols grey on that sheet only (a viewport override); a dashed line type is in sheet
    mm, so the low-voltage line is short dashes, not one 25 times longer dash."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours, base_elec())
    layouts = {lay.name.split(" ", 1)[1]: lay for lay in sheet_layouts(doc)}
    wiring = record_page(doc, layouts["Проводка"])["items"]
    ink = f"#{WIRE_INK:06x}"
    cables = [it for it in wiring if it["l"].startswith("W-CABLE") and it["k"] == "s"]
    assert cables and {it["c"] for it in cables if it["c"] != "#ffffff"} == {ink}
    boxes = [it for it in wiring if it["l"] == W_BOX.name and it["k"] == "s"]
    assert boxes and {it["c"] for it in boxes} == {ink}
    grey = f"#{SYMBOL_GREY:06x}"
    assert {it["c"] for it in wiring if it["l"] == "E-SOCKET"} == {grey}
    electrical = record_page(doc, layouts["Электрика"])["items"]
    assert grey not in {it["c"] for it in electrical if it["l"] == "E-SOCKET"}
    low = [it for it in cables if it["l"] == "W-CABLE-LOW" and it["o"].startswith("wire:")]
    dashes = [x for it in low for x in _dashes(it["d"])]
    assert len(dashes) > 10 and max(dashes) == pytest.approx(2.0, abs=0.05)
    lights = [x for it in cables if it["l"] == "W-CABLE-LIGHT" for x in _dashes(it["d"])]
    assert max(lights) > 20  # on the ceiling solid
    # weights by kind: lighting 0,25, sockets 0,30, low voltage 0,18
    weights = {it["l"]: it["w"] for it in cables if it["o"].startswith("wire:")}
    assert weights == {"W-CABLE-LIGHT": 0.25, "W-CABLE-SOCKET-RCD": 0.3, "W-CABLE-LOW": 0.18}


def test_a_tab_note_keeps_the_sheet_topic() -> None:
    """A rough-in sheet per room (2026-12-20): "05 Разметка — Кухня" is still the fixings
    topic and its PNG is NN-fixings."""
    from floorplan_engine.sheets.document import LAYOUT_FORBIDDEN, sheet_png_name, sheet_slug

    assert sheet_slug("05 Разметка — Кухня") == "fixings"
    assert sheet_slug("06 Розмітка — Зал + коридор") == "fixings"
    assert sheet_png_name("07 Розмітка — Санвузол") == "07-fixings.png"
    assert sheet_slug("02 Электрика") == "electrical"
    assert LAYOUT_FORBIDDEN.sub(" ", 'С/у "1": душ') == "С у  1   душ"


def test_a_sheet_per_room_for_the_rough_in() -> None:
    """Each room with fixings or boxes has its own rough-in sheet; the title block names the
    room and the scale it is drawn at."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours, base_elec())
    names = [layout.name for layout in sheet_layouts(doc)]
    rough = [n for n in names if " — " in n]
    assert rough and all(n.split(" ", 1)[1].startswith("Разметка — ") for n in rough)
    first = names.index(rough[0])
    assert "Проводка" in names[first - 1]
    for name in rough:
        texts = " ".join(
            e.dxf.text for e in doc.layouts.get(name) if e.dxftype() in ("TEXT", "ATTRIB")
        )
        room = name.split(" — ", 1)[1]
        assert room in texts and re.search(r"М 1:\d+", texts)
