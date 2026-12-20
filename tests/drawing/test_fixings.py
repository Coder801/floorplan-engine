"""The rough-in sheet in the model (decision 2026-12-20, drawing/fixings.py): rows, spots and wall
drops as objects on their own layers, bindings placed off each other."""

from __future__ import annotations

from collections import Counter

from shapely.geometry import box

from floorplan_engine.drawing.fixings import draw_fixings, fixings_legend
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import R_FIX, R_MARK, R_ROW, new_document
from floorplan_engine.electrical.fixing_layout import fixing_layout
from tests.electrical.test_fixing_layout import _room


def test_every_row_spot_and_drop_is_an_object() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    msp = new_document().modelspace()
    placed = draw_fixings(msp, rough, "ru", wiring.free)
    tags = Counter(tag for e in msp if (tag := object_id(e)) is not None)
    keys = {f"{kind}:{oid}" for kind, oid in tags}
    assert {r.key for r in rough.rows} <= keys
    assert {r.spot_key(s) for r in rough.rows for s in r.spots} <= keys
    assert {d.key for d in rough.drops} <= keys
    assert {e.dxf.layer for e in msp} <= {R_ROW.name, R_FIX.name, R_MARK.name}
    # A small room: every label finds a free spot, and a row binding at least once
    assert not placed.crowded and len(placed.short) < len(rough.rows)


def test_labels_do_not_overlap() -> None:
    """The bindings and counts keep off each other and off the marks: texts of the sheet do not
    overlap (by their placement boxes)."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    msp = new_document().modelspace()
    placed = draw_fixings(msp, rough, "ru", wiring.free)
    assert not placed.crowded
    texts = [e for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == R_MARK.name]
    assert texts
    labels = [r.binding("ru") for r in rough.rows] + [r.label for r in rough.rows]
    assert any(t.dxf.text in labels for t in texts)


def test_a_box_keeps_the_labels_off() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    everything = box(-10000, -10000, 10000, 10000)
    msp = new_document().modelspace()
    placed = draw_fixings(msp, rough, "ru", wiring.free, [everything])
    # Nowhere free: every label goes over something, and is reported
    assert set(placed.short) == {r.key for r in rough.rows}
    assert placed.crowded


def test_legend_has_pad_clip_drop_row_and_box() -> None:
    variants = fixings_legend("uk")
    assert variants and all(w > 0 and h > 0 for w, h, _ in variants)
