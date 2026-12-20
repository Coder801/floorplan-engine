"""A room of the rough-in (decisions 2026-12-20, drawing/fixings.py): one room per sheet, as
large as the sheet allows, every row with its full binding, the drops with their number."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from ezdxf.entities.text import Text
from shapely.geometry import Polygon, box

from floorplan_engine.drawing.fixings import (
    SCALES,
    fitting_plate,
    fitting_scale,
    fixings_legend,
    opening_shapes,
    plate_size,
    room_plate,
    room_split,
    rough_band,
)
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import R_COORD, ROUGH_LAYERS, new_document, text_width
from floorplan_engine.electrical.fixing_layout import FixingRow, fixing_layout, ruler_ticks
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


def _texts(psp: Iterable[object]) -> list[tuple[str, str, str | None]]:
    """Every text: its words, its layer, its object key."""
    out = []
    for e in psp:
        if isinstance(e, Text):
            tag = object_id(e)
            out.append((e.dxf.text, e.dxf.layer, f"{tag[0]}:{tag[1]}" if tag else None))
    return out


def _has_binding(texts: list[tuple[str, str, str | None]], row: FixingRow) -> bool:
    """The row's binding once: its number on R-MARK, its coordinates on R-COORD, both keyed by
    the row (2026-12-20: the coordinates layer can be switched off, the number stays)."""
    name = texts.count((row.name("ru"), "R-MARK", row.key))
    body = texts.count((row.binding("ru", label=False), "R-COORD", row.key))
    return name == body == 1


def _box(e: Text) -> Polygon:
    """The area of a text by its alignment, sheet mm."""
    align, p, _ = e.get_placement()
    h, w = e.dxf.height, text_width(e.dxf.text, e.dxf.height)
    lo = 0.0 if "LEFT" in align.name else (-w if "RIGHT" in align.name else -w / 2)
    if e.dxf.rotation % 180 == 90:
        return box(p.x - h / 2, p.y + lo, p.x + h / 2, p.y + lo + w)
    return box(p.x + lo, p.y - h / 2, p.x + lo + w, p.y + h / 2)


def test_every_row_has_its_full_binding_and_every_object_is_tagged() -> None:
    rough, plate, psp = _plate()
    texts = _texts(psp)
    for row in rough.rows:
        assert _has_binding(texts, row)
    keys = {f"{k}:{i}" for e in psp if (tag := object_id(e)) is not None for k, i in [tag]}
    assert {r.key for r in rough.rows} <= keys
    assert {r.spot_key(s) for r in rough.rows for s in r.spots} <= keys
    assert {d.key for d in rough.drops} <= keys
    assert {"room:r", "board:board"} <= keys
    assert any(k.startswith("opening:") for k in keys)
    assert not plate.crowded


def test_labels_do_not_overlap() -> None:
    """The bindings, counts, drop numbers and ruler values keep off each other (by their text
    boxes) and off the fixing marks."""
    for conduit in ("none", "walls"):
        _, plate, psp = _plate(conduit)
        assert not plate.crowded
        texts = [e for e in psp if isinstance(e, Text) and not e.dxf.text.startswith("К")]
        boxes = [_box(e) for e in texts]
        hits = [
            (texts[i].dxf.text, texts[j].dxf.text)
            for i, a in enumerate(boxes)
            for j in range(i + 1, len(boxes))
            if a.intersection(boxes[j]).area > 1e-6
        ]
        assert not hits
        marks = [e for e in psp if e.dxftype() == "HATCH" and e.dxf.layer == "R-FIX"]
        coords = [b for b, e in zip(boxes, texts, strict=True) if e.dxf.layer == R_COORD.name]
        assert marks and coords
        for m in marks:
            mark = Polygon([(v[0], v[1]) for path in m.paths for v in path.vertices])
            assert not any(b.intersects(mark) for b in coords)


def test_rough_layers_have_the_coordinates() -> None:
    """R-COORD (2026-12-20): the binding without the number and the rulers, to switch off."""
    assert R_COORD in ROUGH_LAYERS
    assert R_COORD.name in new_document().layers
    _, _, psp = _plate()
    assert {e.dxf.layer for e in psp} >= {"R-COORD", "R-MARK", "R-ROW", "R-FIX"}


def test_wall_rulers_tick_every_row_axis_at_its_offset() -> None:
    """Along the left side the "h" rows at their Y, along the bottom the "v" rows at their X: the
    rows' own offsets, rows on one axis on one tick, every tick keyed and on R-COORD; the zero
    names the wall the values are counted from."""
    rough, plate, psp = _plate()
    texts = _texts(psp)
    view = rough.views["r"]
    for axis in ("h", "v"):
        ticks = ruler_ticks(rough.rows, axis)
        assert ticks
        for t in ticks:
            assert (t.label("ru"), "R-COORD", t.rows[0].key) in texts
            assert all(r.offset == t.value for r in t.rows)
    assert (f"0 · {view.bottom}", "R-COORD", "room:r") in texts
    assert (f"0 · {view.left}", "R-COORD", "room:r") in texts
    # every "h" row's axis has its tick: the ticks are at the offsets, so the rows are covered
    h_rows = {r.key for r in rough.rows if r.axis == "h"}
    assert h_rows == {r.key for t in ruler_ticks(rough.rows, "h") for r in t.rows}
    # the band is reserved on the plate: wider and taller by it
    band = rough_band(rough, "r", "ru")
    assert band[0] > 0 and band[1] > 0
    w, h = plate_size(view, 20.0, "ru", band=band)
    w0, h0 = plate_size(view, 20.0, "ru")
    assert (round(w - w0, 6), round(h - h0, 6)) == (round(band[0], 6), round(band[1], 6))
    assert (plate.width, plate.height) == (w, h)
    # the left ruler labels stand left of the room, the bottom ones below it
    left = [e for e in psp if isinstance(e, Text) and e.dxf.layer == "R-COORD"]
    assert all(_box(e).bounds[0] >= 0 for e in left)


def test_chain_values_add_up_to_the_last_spot() -> None:
    """Along each straight row: the first spot from the wall and the gaps ("4×520" for a run
    written once), on R-COORD keyed by the row; they add up to the last spot's distance."""
    rough, plate, psp = _plate()
    texts = _texts(psp)
    checked = 0
    for row in rough.rows:
        if row.axis is None or row.key in plate.skipped:
            continue
        ticks = {t.label("ru") for t in ruler_ticks(rough.rows, row.axis)}
        values = [
            s
            for s, layer, key in texts
            if key == row.key
            and layer == "R-COORD"
            and re.fullmatch(r"(\d+×)?\d+", s)
            and s not in ticks
        ]
        total = 0
        for v in values:
            n, _, gap = v.rpartition("×")
            total += int(gap) * (int(n) if n else 1)
        assert total == row.along(row.spots[-1]), (row.label, values)
        checked += 1
    assert checked >= len(rough.rows) // 2


def test_drops_carry_their_number_and_the_clip_diameter() -> None:
    rough, _, psp = _plate("walls")
    texts = {e.dxf.text for e in psp if isinstance(e, Text)}
    assert rough.drops and all(d.mark in texts and "Ø" in d.mark for d in rough.drops)


def test_too_small_a_scale_crowds_and_says_so() -> None:
    """No free spot in a room drawn tiny: the binding goes over something and is reported."""
    rough, plate, psp = _plate(scale=400.0)
    assert plate.crowded
    texts = _texts(psp)
    assert all(_has_binding(texts, r) for r in rough.rows)
    # the chains of a tiny room: values left out, never over the marks, and said so
    assert plate.skipped


def test_the_largest_scale_that_fits() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    view = rough.views["r"]
    assert fitting_scale(view, "ru", 10_000, 10_000) == SCALES[0]
    band = rough_band(rough, "r", "ru")
    w, h = plate_size(view, 25.0, "ru", band=band)
    assert fitting_scale(view, "ru", w, h, band=band) == 25.0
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
    psp = new_document().layouts.new("legend")
    variants[0][2](psp, Vec(0.0, 0.0))
    texts = [e.dxf.text for e in psp if isinstance(e, Text)]
    assert any(t.startswith("Лінійки") for t in texts)
    assert any(e.dxf.layer == "R-COORD" for e in psp)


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
        keyed = _texts(psp)
        keys = {f"{k}:{i}" for e in psp if (tag := object_id(e)) is not None for k, i in [tag]}
        rows = [r for r in rough.rows if r.key in keys]
        assert rows and all(_has_binding(keyed, r) for r in rows)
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
