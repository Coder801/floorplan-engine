"""LED on the lighting sheet (drawing/led_marks.py): feed points, strip class, supply at the
strip; tagged as the strip and its output, on layer L-LED."""

from __future__ import annotations

from typing import Any

from ezdxf.document import Drawing
from ezdxf.filemanagement import new

from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import L_LED
from floorplan_engine.drawing.led_marks import class_label, strip_marks
from floorplan_engine.drawing.lighting import draw_lighting
from floorplan_engine.electrical.led_supply import output_loads
from floorplan_engine.model.geometry import room_geometries
from floorplan_engine.model.schema import Electrical
from floorplan_engine.sheets.document import build_project_document
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan

LONG = [{"length": 12000}, {"length": 4000}, {"length": 12000}, {"length": 4000}]


def _elec(supply: str, *strips: dict[str, Any]) -> Electrical:
    out = {"id": "o1", "room": "r", "type": "led_output", "wall": "w3", "offset": 500,
           "height": 2000, "group": "QF1"}  # fmt: skip
    sw = out | {"id": "k1", "type": "switch", "offset": 200, "height": 900, "controls": ["o1"]}
    return Electrical.model_validate(
        {
            "points": [sw, out],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
            "led_supply": supply,
            "led_strips": list(strips),
        }
    )


ONE = {"id": "one", "room": "r", "wall": "w3", "start": 1000, "end": 2500}
BOTH = {"id": "both", "room": "r", "wall": "w3", "start": 3000, "end": 10000}
SPLIT = {"id": "split", "room": "r", "wall": "w1", "start": 0, "end": 11000, "kind": "cob_24_15"}


def test_feed_points_by_the_feed_and_class_labels() -> None:
    plan = make_plan(LONG)
    _, contours = validate_plan(plan)
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    marks = {m.strip: m for m in strip_marks(plan, _elec("room", ONE, BOTH, SPLIT), geoms)}
    assert [len(marks[k].feeds) for k in ("one", "both", "split")] == [1, 2, 3]  # 2 pieces
    assert marks["one"].label == "COB 24В 10Вт/м*" and marks["one"].assumed
    assert marks["split"].label == "COB 24В 15Вт/м" and not marks["split"].assumed
    (ld,) = output_loads(_elec("room", ONE), plan)
    assert class_label(ld.feeds[0]) == "COB 24В 10Вт/м"


def _tags(supply: str) -> set[tuple[str, str, str]]:
    plan = make_plan(LONG)
    _, contours = validate_plan(plan)
    doc: Drawing = new()
    msp = doc.modelspace()
    doc.layers.add(L_LED.name)
    assumed = draw_lighting(msp, plan, contours, _elec(supply, ONE))
    assert assumed
    out = set()
    for e in msp:
        oid = object_id(e)
        if e.dxf.layer == L_LED.name and oid is not None:
            out.add((e.dxftype(), *oid))
    return out


def test_supply_box_at_the_output_only_with_the_supply_at_the_strip() -> None:
    room = _tags("room")
    assert ("HATCH", "led_strip", "one") in room and ("TEXT", "led_strip", "one") in room
    assert ("LWPOLYLINE", "point", "o1") in room and ("TEXT", "point", "o1") in room
    board = _tags("board")
    assert ("HATCH", "led_strip", "one") in board
    assert not any(t[1] == "point" for t in board)  # the supply is in the panel


def test_lighting_sheet_carries_the_layer_and_the_assumption_note() -> None:
    plan = make_plan(LONG)
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours, _elec("room", ONE))
    assert L_LED.name in doc.layers
    texts = [e.dxf.text for layout in doc.layouts for e in layout.query("TEXT")]
    assert any(t.startswith("* — класс LED-ленты не из проекта") for t in texts)


def test_class_label_steps_off_the_supply_box() -> None:
    from floorplan_engine.drawing.led_marks import _label_area, supply_areas, supply_marks
    from floorplan_engine.electrical.anchors import point_anchor, stack_shifts

    plan = make_plan(LONG)
    _, contours = validate_plan(plan)
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    short = {"id": "short", "room": "r", "wall": "w3", "start": 400, "end": 610}
    elec = _elec("room", short)
    shifts = stack_shifts(elec.points)
    anchors = {p.id: point_anchor(p, geoms, shifts[k]) for k, p in enumerate(elec.points)}
    boxes = supply_areas(supply_marks(plan, elec, anchors))
    plain = strip_marks(plan, elec, geoms)[0]
    (moved,) = strip_marks(plan, elec, geoms, boxes)
    assert _label_area(plain.label, plain.label_at, plain.angle).intersects(boxes[0])
    assert not _label_area(moved.label, moved.label_at, moved.angle).intersects(boxes[0])
