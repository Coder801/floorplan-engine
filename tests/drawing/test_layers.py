from __future__ import annotations

from floorplan_engine.drawing.layers import text_width, wrap


def test_wrap_by_font_metrics() -> None:
    text = "Штроби по стінах: 86 шт, 95,4 м (до 4 кабелів, якщо спуски ближче 150 мм)"
    lines = wrap(text, 60.0, 2.0)
    assert len(lines) > 1 and " ".join(lines) == text
    assert all(text_width(line, 2.0) <= 60.0 for line in lines)


def test_sheet_font_is_osifont_with_cap_height_as_text_height() -> None:
    """osifont (ISO 3098) from the package; ezdxf draws capitals exactly as tall as the text
    height, so sizes in mm need no factor."""
    from ezdxf.fonts import fonts

    from floorplan_engine.drawing.layers import FONT_DIR, TEXT_FONT, register_fonts

    assert TEXT_FONT == "osifont-lgpl3fe.ttf" and (FONT_DIR / TEXT_FONT).is_file()
    register_fonts()
    assert fonts.make_font(TEXT_FONT, 2.5).measurements.cap_height == 2.5


def test_ellipsis_is_measured_and_drawn_as_three_dots() -> None:
    """osifont has no "…": every sheet text (model, sheets, blocks, attributes) gets "...", and
    widths are measured for the same string."""
    from ezdxf.entities.mtext import MText
    from ezdxf.entities.text import Text

    from floorplan_engine.drawing.layers import new_document, sheet_text, sheet_texts

    assert sheet_text("Кухня, коридор,…") == "Кухня, коридор,..."
    assert text_width("а…", 2.0) == text_width("а...", 2.0)
    doc = new_document()
    doc.modelspace().add_text("QF1 …")
    doc.modelspace().add_mtext("два…")
    block = doc.blocks.new("B")
    block.add_attdef("TAG", text="x…")
    ref = doc.paperspace().add_blockref("B", (0, 0))
    ref.add_attrib("TAG", "y…")
    sheet_texts(doc)
    texts = [e.dxf.text for e in doc.modelspace() if isinstance(e, Text)]
    texts += [e.text for e in doc.modelspace() if isinstance(e, MText)]
    texts += [a.dxf.text for a in ref.attribs] + [e.dxf.text for e in block if isinstance(e, Text)]
    assert texts == ["QF1 ...", "два...", "y...", "x..."]


def test_line_types_are_in_sheet_mm_for_viewports() -> None:
    """2026-12-10: a pattern in model mm came out 25 times longer in a 1:25 viewport (AutoCAD
    with $PSLTSCALE = 1 scales it by the viewport): patterns are sheet mm, $PSLTSCALE is on."""
    from floorplan_engine.drawing.layers import LINETYPES, LOW_LINETYPE, W_CABLES, new_document
    from floorplan_engine.model.scale import drawing_scale

    with drawing_scale(50):
        doc = new_document()
    assert doc.header["$PSLTSCALE"] == 1
    low = doc.linetypes.get(LOW_LINETYPE)
    assert [t.value for t in low.pattern_tags.tags if t.code == 49] == [2.0, -1.0]
    assert LINETYPES[LOW_LINETYPE][1] == (2.0, -1.0)
    # the cable layers: on the ceiling solid, low voltage a short dash, in the screed dash-dot
    assert W_CABLES[("light", False, False)].linetype == "Continuous"
    assert W_CABLES[("low", False, False)].linetype == LOW_LINETYPE
    assert doc.layers.get(W_CABLES[("socket", True, False)].name).rgb == (0x34, 0x46, 0x5A)
