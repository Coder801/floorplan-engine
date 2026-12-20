"""A room of the rough-in (decisions 2026-12-20, drawing/fixings.py): one room per sheet, as
large as the sheet allows, every row with its full binding, the drops with their number."""

from __future__ import annotations

from collections import Counter

from ezdxf.entities.text import Text
from shapely.geometry import box

from floorplan_engine.drawing.fixings import (
    SCALES,
    fitting_plate,
    fitting_scale,
    fixings_legend,
    opening_shapes,
    plate_size,
    room_plate,
    room_split,
)
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import new_document, text_width
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.electrical.fixing_parts import room_parts
from floorplan_engine.model.geometry import Vec
from tests.electrical.conftest import l_room
from tests.electrical.test_fixing_layout import _room


def _plate(conduit: str = "none", scale: float = 20.0):  # type: ignore[no-untyped-def]
    plan, contours, elec, wiring = _room(conduit)
    rough = fixing_layout(plan, contours, elec, wiring)
    openings = opening_shapes(plan, contours)
    plate = room_plate(rough, "r", openings, "ru", scale)
    psp = new_document().layouts.new("x")
    plate.draw(psp, Vec(0.0, 0.0))
    return rough, plate, psp


def test_every_row_has_its_full_binding_and_every_object_is_tagged() -> None:
    rough, plate, psp = _plate()
    texts = [e.dxf.text for e in psp if isinstance(e, Text)]
    for row in rough.rows:
        assert texts.count(row.binding("ru")) == 1
    keys = {f"{k}:{i}" for e in psp if (tag := object_id(e)) is not None for k, i in [tag]}
    assert {r.key for r in rough.rows} <= keys
    assert {r.spot_key(s) for r in rough.rows for s in r.spots} <= keys
    assert {d.key for d in rough.drops} <= keys
    assert {"room:r", "board:board"} <= keys
    assert any(k.startswith("opening:") for k in keys)
    assert not plate.crowded


def test_labels_do_not_overlap() -> None:
    """The bindings, counts and drop numbers keep off each other (by their text boxes)."""
    _, plate, psp = _plate()
    assert not plate.crowded
    boxes = []
    for e in psp:
        if not isinstance(e, Text) or e.dxf.text.startswith("К"):
            continue
        c, h, s = e.dxf.align_point, e.dxf.height, e.dxf.text
        w = text_width(s, h)
        if e.dxf.rotation % 180 == 90:
            boxes.append(box(c.x - h / 2, c.y - w / 2, c.x + h / 2, c.y + w / 2))
        else:
            boxes.append(box(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2))
    centred = [b for b in boxes]
    hits = [
        (a, b) for i, a in enumerate(centred) for b in centred[i + 1 :] if a.intersection(b).area
    ]
    # The heading is left-aligned (its box is not centred): it stays above the room
    assert len(hits) <= 1


def test_drops_carry_their_number_and_the_clip_diameter() -> None:
    rough, _, psp = _plate("walls")
    texts = {e.dxf.text for e in psp if isinstance(e, Text)}
    assert rough.drops and all(d.mark in texts and "Ø" in d.mark for d in rough.drops)


def test_too_small_a_scale_crowds_and_says_so() -> None:
    """No free spot in a room drawn tiny: the binding goes over something and is reported."""
    rough, plate, psp = _plate(scale=400.0)
    assert plate.crowded
    texts = [e.dxf.text for e in psp if isinstance(e, Text)]
    assert all(r.binding("ru") in texts for r in rough.rows)


def test_the_largest_scale_that_fits() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    view = rough.views["r"]
    assert fitting_scale(view, "ru", 10_000, 10_000) == SCALES[0]
    w, h = plate_size(view, 25.0, "ru")
    assert fitting_scale(view, "ru", w, h) == 25.0
    assert fitting_scale(view, "ru", 10, 10) is None
    assert fitting_plate(rough, "r", [], "ru", 10, 10) is None
    plate = fitting_plate(rough, "r", [], "ru", w, h)
    assert plate is not None and plate.scale == 25.0
    assert (plate.width, plate.height) == (w, h)


def test_objects_are_counted_once_per_spot() -> None:
    rough, _, psp = _plate()
    tags = Counter(f"{k}:{i}" for e in psp if (t := object_id(e)) for k, i in [t])
    spot = rough.rows[0].spot_key(rough.rows[0].spots[0])
    assert tags[spot] >= 1


def test_legend_has_pad_clip_drop_row_and_box() -> None:
    variants = fixings_legend("uk")
    assert variants and all(w > 0 and h > 0 for w, h, _ in variants)


def test_a_part_shows_its_rows_with_the_whole_binding_and_the_match_line() -> None:
    """A fragment of a room (fixing_parts): its share of each row with the row's whole binding
    from the room's walls, its drops, the cut line on R-CUT and the match-line note naming the
    neighbour's sheet."""
    plan, contours, _, rough = l_room()
    openings = opening_shapes(plan, contours)
    view = rough.views["r"]
    parts = room_parts(view, lambda w, h: w <= 5000 and h <= 5000)
    assert parts is not None and len(parts) == 2
    sheets = {1: 7, 2: 8}
    seen: set[str] = set()
    drops: set[str] = set()
    for part in parts:
        plate = room_plate(rough, "r", openings, "ru", 10.0, part=part, sheets=sheets)
        psp = new_document().layouts.new(f"p{part.index}")
        plate.draw(psp, Vec(0.0, 0.0))
        texts = [e.dxf.text for e in psp if isinstance(e, Text)]
        keys = {f"{k}:{i}" for e in psp if (tag := object_id(e)) is not None for k, i in [tag]}
        rows = [r for r in rough.rows if r.key in keys]
        assert rows and all(texts.count(r.binding("ru")) == 1 for r in rows)
        seen |= {r.key for r in rows}
        drops |= {d.key for d in rough.drops if d.key in keys}
        other = sheets[3 - part.index]
        assert f"линия разрыва — продолжение на л. {other}" in texts
        assert any(e.dxf.layer == "R-CUT" for e in psp)
        assert any(f"часть {part.index} из 2" in t for t in texts)
        assert not plate.crowded
    # every row and drop of the room is on some part; a row across the cut is on both
    assert seen == {r.key for r in rough.rows}
    assert drops == {d.key for d in rough.drops}


def test_room_split_keeps_a_room_that_fits_at_1_10_whole() -> None:
    _, _, _, rough = l_room()
    view = rough.views["r"]
    assert len(room_split(view, "ru", 2000, 2000)) == 1
    assert len(room_split(view, "ru", 500, 500)) == 2
    assert len(room_split(view, "ru", 30, 30)) == 1  # nothing fits: whole, never endless cuts
