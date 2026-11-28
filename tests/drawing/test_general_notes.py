from __future__ import annotations

from ezdxf.entities.text import Text

from floorplan_engine.drawing.general_notes import NOTES_WIDTHS_MM, notes_variants
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import E_TEXT, TEXT_SMALL_MM, new_document, text_width
from floorplan_engine.model.geometry import Vec

LINES = [
    "Размеры — в мм; высоты — от уровня чистого пола",
    "Кабель: " + "; ".join(f"линия {k} — 3x2.5" for k in range(12)),
]


def test_variants_wrap_to_their_width_widest_first() -> None:
    variants = notes_variants("Общие указания", LINES, "electrical")
    widths = [w for w, _, _ in variants]
    heights = [h for _, h, _ in variants]
    assert widths == sorted(widths, reverse=True) and heights == sorted(heights)
    assert all(w <= NOTES_WIDTHS_MM[0] for w in widths)
    assert notes_variants("Общие указания", [], "electrical") == []


def test_block_is_numbered_with_a_hanging_indent_and_tagged() -> None:
    """Heading, "1." and "2." at the left edge, wrapped parts of a line under its text; every
    entity on E-TEXT, tagged notes:<key>, inside the block size."""
    w, h, draw = notes_variants("Общие указания", LINES, "wiring")[-1]
    doc = new_document()
    psp = doc.paperspace()
    draw(psp, Vec(10, 100))
    texts = [e for e in psp.query("TEXT") if isinstance(e, Text)]
    assert all(object_id(t) == ("notes", "wiring") and t.dxf.layer == E_TEXT.name for t in texts)
    title, *rows = texts
    assert title.dxf.text == "Общие указания"
    numbers = [t for t in rows if t.dxf.align_point.x == 10]
    body = [t for t in rows if t.dxf.align_point.x > 10]
    assert [t.dxf.text for t in numbers] == ["1.", "2."]
    assert len(body) > len(LINES)  # the long line wrapped
    indent = text_width("2. ", TEXT_SMALL_MM)
    for t in body:
        x, y = t.dxf.align_point.x, t.dxf.align_point.y
        assert abs(x - (10 + indent)) < 1e-6
        assert x + text_width(t.dxf.text, TEXT_SMALL_MM) <= 10 + w + 1e-6
        assert 100 - h <= y <= 100
