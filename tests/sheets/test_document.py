from __future__ import annotations

import itertools
import math
import re
from typing import Any

import pytest
from ezdxf.document import Drawing

from floorplan_engine.drawing.layers import W_BOX, WIRE_INK
from floorplan_engine.drawing.wire_style import SYMBOL_GREY
from floorplan_engine.epd.artifact import record_page
from floorplan_engine.model.scale import DEFAULT_SCALE, SCALES
from floorplan_engine.model.schema import Electrical, Plan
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


# A 9000 × 4000 L room with a 4000 × 1200 wing: too wide for A1 at 1:10, cut where it narrows
WIDE_L = [
    {"length": 4000},
    {"length": 9000},
    {"length": 1200},
    {"length": 4000, "turn": 270},
    {"length": 2800},
    {"length": 5000},
]


# The same, 400 mm lower: on A3 its fragments fit beside the wall rulers (fixing_rulers.py)
LOW_L = [
    {"length": 3600},
    {"length": 9000},
    {"length": 1200},
    {"length": 4000, "turn": 270},
    {"length": 2400},
    {"length": 5000},
]


def _wide_l(fmt: str, walls: list[dict[str, Any]] = WIDE_L) -> Drawing:
    """The set of the L room (WIDE_L) on paper fmt: a light in the square, one in the wing."""
    plan = make_plan(walls, [{"wall": "w6", "type": "door", "offset": 1000, "width": 900}])
    plan = plan.model_copy(update={"sheet": plan.sheet.model_copy(update={"format": fmt})})
    _, contours = validate_plan(plan)
    light = {"room": "r", "type": "downlight", "group": "QF1"}
    points = [{"id": "l1", "ceiling": [1000, 1000], **light}]
    points.append({"id": "l2", "ceiling": [8000, 3400], **light})
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    return build_project_document(
        plan, contours, Electrical.model_validate({"points": points, "board": board})
    )


def test_a_room_too_large_at_1_10_goes_on_consecutive_fragment_sheets() -> None:
    """Fragments of a room (fixing_parts, decision 2026-12-20): consecutive sheets that share the
    room's name and differ in the part, each with the match line naming its neighbour's sheet."""
    doc = _wide_l("A1")
    names = [layout.name for layout in sheet_layouts(doc)]
    parts = [n for n in names if n.split(" ", 1)[1].startswith("Разметка — ")]
    assert [n.split(" ", 1)[1] for n in parts] == [
        "Разметка — Комната, часть 1 из 2",
        "Разметка — Комната, часть 2 из 2",
    ]
    numbers = [int(n.split(" ", 1)[0]) for n in parts]
    assert numbers[1] == numbers[0] + 1 and "Проводка" in names[numbers[0] - 2]
    for k, name in enumerate(parts):
        texts = " ".join(
            e.dxf.text for e in doc.layouts.get(name) if e.dxftype() in ("TEXT", "ATTRIB")
        )
        assert f"часть {k + 1} из 2" in texts
        assert f"линия разрыва — продолжение на л. {numbers[1 - k]}" in texts


def test_a_match_line_names_the_fragment_sheet_not_its_continuation() -> None:
    """On A3 the legend and notes of a fragment go to a continuation sheet after it: the match
    line names the neighbour fragment's own sheet."""
    doc = _wide_l("A3", LOW_L)
    names = [layout.name for layout in sheet_layouts(doc)]
    parts = [n for n in names if ", часть " in n]
    numbers = [int(n.split(" ", 1)[0]) for n in parts]
    assert len(parts) == 2
    for k, name in enumerate(parts):
        texts = [e.dxf.text for e in doc.layouts.get(name) if e.dxftype() == "TEXT"]
        assert f"линия разрыва — продолжение на л. {numbers[1 - k]}" in texts


def test_a_small_sheet_does_not_cut_a_room_into_many_parts() -> None:
    """At most three parts: on A2 the 4000 × 3000 room would need four at 1:10, it stays whole."""
    plan = make_plan(RECT, [DOOR])
    plan = plan.model_copy(update={"sheet": plan.sheet.model_copy(update={"format": "A2"})})
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours, base_elec())
    names = [layout.name for layout in sheet_layouts(doc)]
    assert [n.split(" ", 1)[1] for n in names if "Разметка" in n] == ["Разметка — Комната"]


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
