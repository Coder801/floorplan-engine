"""Legend and notes block beside a view of the "Electrical elevations" sheets and the room files:
the ceiling views (drawing/ceiling_legend.py) and the wall elevations (drawing/wall_legend.py) share
it, so both read the same way.

The block: "Условные обозначения" with a sample and a caption per row, then "Примечания" with the
numbered notes, wrapped at NOTES_W. The samples shared by both views are here: a cable line in
its look, the line mark "QF3 3×1,5", the bundle leader with its shelf and the junction box.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ceiling_marks import MARK_MM
from floorplan_engine.drawing.layers import A_TEXT, WIRE_INK, add_text, text_width, wrap
from floorplan_engine.drawing.views import BOX, DARK, ElevationPanel
from floorplan_engine.drawing.wire_style import LW_BOX, WireLook
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

TITLE_MM = 2.5
TEXT_MM = 2.0
ROW_MM = 5.0  # legend row, sheet mm
SAMPLE_MM = 12.0  # line sample
CAPTION_GAP = 3.0
NOTES_W = 120.0  # the notes wrap at this width, sheet mm
NOTE_STEP = TEXT_MM * 1.6
GAP_MM = 3.0  # between the legend and the notes
LEFT = TextEntityAlignment.MIDDLE_LEFT
Sample = Callable[[Paperspace, Vec], None]  # draws from the middle of the sample's left end


def legend_panel(
    legend: Sequence[tuple[str, Sample]], notes: Sequence[str], language: Language
) -> ElevationPanel:
    """The legend rows (caption and sample) and the notes, numbered, one under the other."""
    lines = [f"{n}. {s}" for n, s in enumerate(notes, 1)]
    wrapped = [part for line in lines for part in wrap(line, NOTES_W, TEXT_MM)]
    legend_w = max(
        (SAMPLE_MM + CAPTION_GAP + text_width(c, TEXT_MM) for c, _ in legend), default=0.0
    )
    width = max(
        legend_w,
        text_width(tr("legend", language), TITLE_MM),
        *(text_width(s, TEXT_MM) for s in wrapped),
    )
    legend_h = TITLE_MM + 1.5 + len(legend) * ROW_MM
    notes_h = GAP_MM + TITLE_MM + 1.5 + len(wrapped) * NOTE_STEP if wrapped else 0.0
    height = legend_h + notes_h

    def draw(psp: Paperspace, top_left: Vec) -> None:
        x, y = top_left.x, top_left.y
        text(psp, tr("legend", language), Vec(x, y - TITLE_MM / 2), TITLE_MM)
        y -= TITLE_MM + 1.5
        for caption, sample in legend:
            mid = y - ROW_MM / 2
            sample(psp, Vec(x, mid))
            text(psp, caption, Vec(x + SAMPLE_MM + CAPTION_GAP, mid), TEXT_MM)
            y -= ROW_MM
        if not wrapped:
            return
        y -= GAP_MM
        text(psp, tr("ceiling_notes", language), Vec(x, y - TITLE_MM / 2), TITLE_MM)
        y -= TITLE_MM + 1.5
        for k, s in enumerate(wrapped):
            text(psp, s, Vec(x, y - (k + 0.5) * NOTE_STEP), TEXT_MM)

    return ElevationPanel(width, height, draw)


def text(psp: Paperspace, s: str, at: Vec, size: float) -> None:
    add_text(psp, s, at, size, A_TEXT.name, align=LEFT, color=DARK, scale=1.0)


def attribs(lw: int, color: int, linetype: str = "Continuous") -> dict[str, object]:
    return {"layer": A_TEXT.name, "lineweight": lw, "true_color": color, "linetype": linetype}


def line_sample(look: WireLook) -> Sample:
    """A cable line in its look."""

    def draw(psp: Paperspace, at: Vec) -> None:
        a = attribs(look.lineweight, WIRE_INK, look.linetype)
        psp.add_lwpolyline([at.as_tuple(), (at.x + SAMPLE_MM, at.y)], dxfattribs=a)

    return draw


def mark_sample(psp: Paperspace, at: Vec) -> None:
    """The line mark over a line."""
    y = at.y - 1.2
    psp.add_line((at.x, y), (at.x + SAMPLE_MM, y), dxfattribs=attribs(25, WIRE_INK))
    s = "QF3 3×1,5"
    size = min(MARK_MM, MARK_MM * SAMPLE_MM / text_width(s, MARK_MM))
    add_text(psp, s, Vec(at.x, y + 0.5 + size / 2), size, A_TEXT.name, align=LEFT,
             color=WIRE_INK, scale=1.0)  # fmt: skip


def bundle_sample(psp: Paperspace, at: Vec) -> None:
    """Three lines, a stroke across them and a leader to a shelf."""
    for dy in (-1.4, -0.6, 0.2):
        psp.add_line((at.x, at.y + dy), (at.x + 5.0, at.y + dy), dxfattribs=attribs(25, WIRE_INK))
    x = at.x + 2.5
    for a, b in (
        ((x, at.y - 2.0), (x, at.y + 0.8)),
        ((x, at.y + 0.8), (x + 2.0, at.y + 2.4)),
        ((x + 2.0, at.y + 2.4), (at.x + SAMPLE_MM, at.y + 2.4)),
    ):
        psp.add_line(a, b, dxfattribs=attribs(18, WIRE_INK))


def box_sample(psp: Paperspace, at: Vec) -> None:
    """A junction box square."""
    c, h = Vec(at.x + SAMPLE_MM / 2, at.y), BOX_SIZE_MM / 2
    pts = [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]
    psp.add_lwpolyline(pts, close=True, dxfattribs=attribs(LW_BOX, BOX))
