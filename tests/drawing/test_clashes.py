"""Label clashes on the ceiling views and the wall elevations counted from the primitives
(drawing/clashes.py)."""

from __future__ import annotations

from ezdxf.entities.text import Text
from ezdxf.enums import TextEntityAlignment

from floorplan_engine.drawing.clashes import text_box, view_clashes, wall_clashes
from floorplan_engine.drawing.ids import set_object_id, tagged
from floorplan_engine.drawing.layers import add_text, new_document, text_width
from floorplan_engine.model.geometry import Vec


def test_texts_boxes_ends_and_marks_that_overlap_are_found() -> None:
    """A text over a text, a box square, a line end or a fixing spot is a clash; a box's own label
    inside its square, a mark hidden under a box and a wall elevation's texts are not."""
    doc = new_document()
    psp = doc.layouts.new("t")
    left = TextEntityAlignment.MIDDLE_LEFT
    with tagged(psp, "elevation", "r.ceiling"):
        add_text(psp, "↓5 · QF1", Vec(0, 0), 1.8, "0", align=left, scale=1.0)
        add_text(psp, "R70–95", Vec(2, 0), 1.8, "0", align=left, scale=1.0)  # over the first
        psp.add_circle((30, 0), 0.7)  # a line end
        add_text(psp, "R70", Vec(29.5, 0), 1.8, "0", align=left, scale=1.0)  # over it
        add_text(psp, "9 · QF2", Vec(60, 0), 1.8, "0", align=left, scale=1.0)  # alone
    with tagged(psp, "vbox", "r.ceiling.box_1"):
        psp.add_lwpolyline([(100, 0), (105.5, 0), (105.5, 5.5), (100, 5.5)], close=True)
        add_text(psp, "К1", Vec(102.75, 2.75), 1.8, "0", scale=1.0)  # its own: fine
    with tagged(psp, "fix", "r.ceiling.Р1.1"):
        psp.add_circle((102, 2), 0.5)  # under the box: hidden
    with tagged(psp, "fix", "r.ceiling.Р1.2"):
        psp.add_circle((130.5, 0), 0.5)
    with tagged(psp, "elevation", "r.ceiling"):
        add_text(psp, "Р1", Vec(130, 0), 1.8, "0", align=left, scale=1.0)  # over the spot
    with tagged(psp, "elevation", "r.w1"):
        add_text(psp, "1100", Vec(0, 0), 1.8, "0", align=left, scale=1.0)  # another view
    found = {(c.text, c.other) for c in view_clashes(psp)}
    assert found == {
        ("↓5 · QF1", "R70–95"),
        ("R70", "elevation:r.ceiling"),
        ("Р1", "fix:r.ceiling.Р1.2"),
    }


def test_text_box_follows_alignment_and_rotation() -> None:
    doc = new_document()
    psp = doc.layouts.new("t")
    add_text(
        psp,
        "1450",
        Vec(10, 10),
        2.0,
        "0",
        angle=90.0,
        align=TextEntityAlignment.MIDDLE_RIGHT,
        scale=1.0,
    )
    w = text_width("1450", 2.0)
    (e,) = psp.query("TEXT")
    assert isinstance(e, Text)
    x0, y0, x1, y1 = text_box(e)
    assert abs(x0 - 9) < 1e-6 and abs(x1 - 11) < 1e-6
    assert abs(y0 - (10 - w)) < 1e-6 and abs(y1 - 10) < 1e-6
    set_object_id(e, "dim", "r.ceiling.x1450")
    assert view_clashes(psp) == []


def test_wall_texts_over_texts_rings_and_frames_are_found() -> None:
    """On a wall: a text over a text, a flush box ring or a frame is a clash; a box's own label
    inside its square, a turn arc and another wall's text are not (2026-12-23)."""
    psp = new_document().layouts.new("t")
    left = TextEntityAlignment.MIDDLE_LEFT
    with tagged(psp, "elevation", "r.w1"):
        add_text(psp, "850", Vec(0, 0), 2.0, "0", align=left, scale=1.0)
        add_text(psp, "900", Vec(2, 0), 2.0, "0", align=left, scale=1.0)  # over the first
        psp.add_circle((30, 0), 1.7)  # a flush box
        add_text(psp, "12", Vec(31, 0), 2.0, "0", align=left, scale=1.0)  # over it
        psp.add_lwpolyline([(50, -2), (58, -2), (58, 2), (50, 2)], close=True)  # a frame
        add_text(psp, "QF1 3×1,5", Vec(55, 0), 2.0, "0", align=left, scale=1.0)  # over it
        psp.add_lwpolyline([(80, 0), (86, 0), (86, 6), (80, 6)], close=True)  # a box
        add_text(psp, "К1", Vec(83, 3), 2.0, "0", scale=1.0)  # its own label: fine
        psp.add_arc((110, 0), 3.0, 0, 90)  # a turn: not a ring
        add_text(psp, "R70", Vec(108, 0), 2.0, "0", align=left, scale=1.0)
    with tagged(psp, "elevation", "r.w2"):
        add_text(psp, "300", Vec(1, 0), 2.0, "0", align=left, scale=1.0)  # another wall
    with tagged(psp, "elevation", "r.ceiling"):
        add_text(psp, "↓5", Vec(29, 0), 2.0, "0", align=left, scale=1.0)  # the ceiling's own
    found = {(c.text, c.other) for c in wall_clashes(psp)}
    assert found == {
        ("850", "900"),
        ("12", "elevation:r.w1"),
        ("QF1 3×1,5", "elevation:r.w1"),
    }
