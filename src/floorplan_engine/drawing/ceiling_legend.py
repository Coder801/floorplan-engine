"""Legend and notes of a ceiling view (decision 2026-12-23): a block beside the view on the
"Electrical elevations" sheets and on the ceiling tab of a room file (sheets/elevation_sheets.py:
ceiling_blocks), so the view reads without the general notes of the set.

The legend shows only what is on this view: the kinds of its lines (wire_style.ceiling_look), the
line mark and the bundle leader, the line ends (a drop down a wall, a point on the ceiling, the
rise from the panel), the boxes, the fixing marks and the wall drops. The notes, a few numbered
lines, take their numbers from the code, never typed by hand: the usual bend radius of the view
(ceilings.common_radius, by the cables' norms, drawing/mounting.py), the fixing step and the
offset (electrical/mounting_norms.PRACTICE), the cables per pad (bundles.STACK_MAX,
SOCKET_STACK_MAX) or per conduit (mounting_conduits.CONDUIT_CABLES).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from ezdxf.colors import RGB
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ceiling_bundles import FRAME_PAD
from floorplan_engine.drawing.ceiling_marks import MARK_MM
from floorplan_engine.drawing.ceiling_rows import CLIP_R_MM, DROP_MM, MARK_INK, PAD_MM
from floorplan_engine.drawing.ceilings import END_R, common_radius
from floorplan_engine.drawing.elevations import BOX, DARK, ElevationPanel
from floorplan_engine.drawing.layers import (
    A_TEXT,
    FLOOR_LINETYPE,
    WIRE_INK,
    add_text,
    text_width,
    wrap,
)
from floorplan_engine.drawing.mounting import Turns
from floorplan_engine.drawing.wire_style import LW_BOX, WireLook, ceiling_family_look, run_family
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.electrical.bundles import SOCKET_STACK_MAX, STACK_MAX, Bundle
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.colors import LED_FAMILY, LOW_VOLTAGE
from floorplan_engine.electrical.fixing_layout import FixingRow, WallDrop
from floorplan_engine.electrical.loads import Kind
from floorplan_engine.electrical.mounting_conduits import CONDUIT_CABLES, plan_in_conduit
from floorplan_engine.electrical.mounting_fixings import CLIP
from floorplan_engine.electrical.mounting_norms import PRACTICE, Surface
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Conduit
from floorplan_engine.model.texts import Language, tr

TITLE_MM = 2.5
TEXT_MM = 2.0
ROW_MM = 5.0  # legend row, sheet mm
SAMPLE_MM = 12.0  # line sample
CAPTION_GAP = 3.0
NOTES_W = 120.0  # the notes wrap at this width, sheet mm
NOTE_STEP = TEXT_MM * 1.6
GAP_MM = 3.0  # between the legend and the notes
FAMILY_ORDER = (str(Kind.LIGHT), str(Kind.SOCKETS), str(Kind.HEAVY), LOW_VOLTAGE, LED_FAMILY)
LEFT = TextEntityAlignment.MIDDLE_LEFT
Sample = Callable[[Paperspace, Vec], None]  # draws from the middle of the sample's left end


def ceiling_legend(
    view: CeilingView,
    wiring: Wiring,
    bundles: Sequence[Bundle],
    turns: Turns,
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    families: Mapping[str, str],
    conduit: Conduit,
    language: Language,
    marked: bool = False,
) -> ElevationPanel:
    """The legend of the view and its notes, one under the other; families: the colour family of
    each group (colors.group_families)."""
    legend = legend_rows(view, wiring, bundles, rows, drops, families, language, marked)
    notes = ceiling_notes(view, bundles, turns, conduit, language, marked)
    lines = [f"{n}. {s}" for n, s in enumerate(notes, 1)]
    wrapped = [part for line in lines for part in wrap(line, NOTES_W, TEXT_MM)]
    legend_w = max(SAMPLE_MM + CAPTION_GAP + text_width(c, TEXT_MM) for c, _ in legend)
    width = max(
        legend_w,
        text_width(tr("legend", language), TITLE_MM),
        *(text_width(s, TEXT_MM) for s in wrapped),
    )
    legend_h = TITLE_MM + 1.5 + len(legend) * ROW_MM
    height = legend_h + GAP_MM + TITLE_MM + 1.5 + len(wrapped) * NOTE_STEP

    def draw(psp: Paperspace, top_left: Vec) -> None:
        x, y = top_left.x, top_left.y
        _text(psp, tr("legend", language), Vec(x, y - TITLE_MM / 2), TITLE_MM)
        y -= TITLE_MM + 1.5
        for caption, sample in legend:
            mid = y - ROW_MM / 2
            sample(psp, Vec(x, mid))
            _text(psp, caption, Vec(x + SAMPLE_MM + CAPTION_GAP, mid), TEXT_MM)
            y -= ROW_MM
        y -= GAP_MM
        _text(psp, tr("ceiling_notes", language), Vec(x, y - TITLE_MM / 2), TITLE_MM)
        y -= TITLE_MM + 1.5
        for k, s in enumerate(wrapped):
            _text(psp, s, Vec(x, y - (k + 0.5) * NOTE_STEP), TEXT_MM)

    return ElevationPanel(width, height, draw)


def legend_rows(
    view: CeilingView,
    wiring: Wiring,
    bundles: Sequence[Bundle],
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    families: Mapping[str, str],
    language: Language,
    marked: bool = False,
) -> list[tuple[str, Sample]]:
    """The legend rows of what is on the view: caption and sample."""
    runs = {r.id: r for r in wiring.runs}
    here = [runs[rid] for rid in view.runs]
    present = {run_family(r, families) for r in here}
    floor = view.plane == "floor"
    out: list[tuple[str, Sample]] = []
    for family in FAMILY_ORDER:
        if family in present:
            look = ceiling_family_look(family)
            if floor:
                look = WireLook(FLOOR_LINETYPE, look.lineweight)
            out.append((tr(f"wires_{family}", language), _line(look)))
    if floor:
        out.append((tr("ceiling_floor_line", language), _line(WireLook(FLOOR_LINETYPE, 25))))
    out.append((tr("ceiling_mark", language), _mark))
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    on_view = {index[rid] for rid in view.runs}
    if any(len(set(b.runs)) > 1 and set(b.runs) <= on_view for b in bundles):
        out.append((tr("ceiling_bundle", language), _bundle))
    if marked:
        prefix = tr("bundle_prefix", language)
        out.append((tr("ceiling_bundle_mark", language), _bundle_mark(f"{prefix}1")))
    kinds = {e.kind for e in view.ends}
    if "drop" in kinds:
        out.append((tr("ceiling_rise" if floor else "ceiling_drop", language), _end("drop")))
    if "light" in kinds:
        out.append((tr("ceiling_point", language), _end("light")))
    if "board" in kinds:
        out.append((tr("ceiling_board", language), _end("board")))
    if view.boxes:
        out.append((tr("ceiling_box", language), _box))
    spots = [s for r in rows for s in r.spots]
    clips = [all(k.startswith(f"{CLIP}.") for k in s.keys) for s in spots]
    if not all(clips):
        out.append((tr("ceiling_pad", language), _pad))
    if any(clips):
        out.append((tr("ceiling_clip", language), _clip))
    if drops:
        out.append((tr("ceiling_wall_drop", language), _wall_drop))
    return out


def ceiling_notes(
    view: CeilingView,
    bundles: Sequence[Bundle],
    turns: Turns,
    conduit: Conduit,
    language: Language,
    marked: bool = False,
) -> list[str]:
    """The notes of the view, without numbers: the bend radius, the fixing step, the cables per
    pad or conduit, how a bundle's shelf reads (2026-12-23: the rows are not bound in a table on
    the sheet, the step is signed on the lines)."""
    surface: Surface = "floor" if view.plane == "floor" else "ceiling"
    in_conduit = plan_in_conduit(view.plane, conduit)
    step = PRACTICE.step(surface, in_conduit)
    out = [
        tr("ceiling_note_bend", language, r=f"{common_radius(view, turns):.0f}"),
        tr("ceiling_note_step", language, step=f"{step:g}", offset=f"{PRACTICE.offset:g}"),
    ]
    if in_conduit:
        out.append(tr("ceiling_note_conduit", language, n=CONDUIT_CABLES))
    else:
        out.append(tr("ceiling_note_stack", language, n=STACK_MAX, s=SOCKET_STACK_MAX))
    if any(len(set(b.runs)) > 1 for b in bundles):
        out.append(tr("ceiling_note_bundle_table" if marked else "ceiling_note_bundle", language))
    return out


def _text(psp: Paperspace, s: str, at: Vec, size: float) -> None:
    add_text(psp, s, at, size, A_TEXT.name, align=LEFT, color=DARK, scale=1.0)


def _attribs(lw: int, color: int, linetype: str = "Continuous") -> dict[str, object]:
    return {"layer": A_TEXT.name, "lineweight": lw, "true_color": color, "linetype": linetype}


def _line(look: WireLook) -> Sample:
    def draw(psp: Paperspace, at: Vec) -> None:
        attribs = _attribs(look.lineweight, WIRE_INK, look.linetype)
        psp.add_lwpolyline([at.as_tuple(), (at.x + SAMPLE_MM, at.y)], dxfattribs=attribs)

    return draw


def _mark(psp: Paperspace, at: Vec) -> None:
    y = at.y - 1.2
    psp.add_line((at.x, y), (at.x + SAMPLE_MM, y), dxfattribs=_attribs(25, WIRE_INK))
    s = "QF3 3×1,5"
    size = min(MARK_MM, MARK_MM * SAMPLE_MM / text_width(s, MARK_MM))
    add_text(psp, s, Vec(at.x, y + 0.5 + size / 2), size, A_TEXT.name, align=LEFT,
             color=WIRE_INK, scale=1.0)  # fmt: skip


def _bundle(psp: Paperspace, at: Vec) -> None:
    for dy in (-1.4, -0.6, 0.2):
        psp.add_line((at.x, at.y + dy), (at.x + 5.0, at.y + dy), dxfattribs=_attribs(25, WIRE_INK))
    x = at.x + 2.5
    for a, b in (
        ((x, at.y - 2.0), (x, at.y + 0.8)),
        ((x, at.y + 0.8), (x + 2.0, at.y + 2.4)),
        ((x + 2.0, at.y + 2.4), (at.x + SAMPLE_MM, at.y + 2.4)),
    ):
        psp.add_line(a, b, dxfattribs=_attribs(18, WIRE_INK))


def _bundle_mark(label: str) -> Sample:
    def draw(psp: Paperspace, at: Vec) -> None:
        for dy in (-0.9, 0.9):
            y = at.y + dy
            psp.add_line((at.x, y), (at.x + SAMPLE_MM, y), dxfattribs=_attribs(25, WIRE_INK))
        w = text_width(label, MARK_MM) + 2 * FRAME_PAD
        h = MARK_MM + 2 * FRAME_PAD
        c = Vec(at.x + SAMPLE_MM / 2, at.y)
        corners = [
            (c.x - w / 2, c.y - h / 2),
            (c.x + w / 2, c.y - h / 2),
            (c.x + w / 2, c.y + h / 2),
            (c.x - w / 2, c.y + h / 2),
        ]
        back = psp.add_hatch(dxfattribs={"layer": A_TEXT.name, "true_color": 0xFFFFFF})
        back.set_solid_fill(rgb=RGB(255, 255, 255))
        back.paths.add_polyline_path(corners, is_closed=True)
        psp.add_lwpolyline(corners, close=True, dxfattribs=_attribs(25, WIRE_INK))
        add_text(psp, label, c, MARK_MM, A_TEXT.name, color=WIRE_INK, scale=1.0)

    return draw


def _end(kind: str) -> Sample:
    def draw(psp: Paperspace, at: Vec) -> None:
        c = Vec(at.x + SAMPLE_MM / 2, at.y)
        r = END_R
        if kind == "board":
            pts = [(c.x - r, c.y - r), (c.x + r, c.y - r), (c.x + r, c.y + r), (c.x - r, c.y + r)]
            psp.add_lwpolyline(pts, close=True, dxfattribs=_attribs(25, DARK))
            return
        psp.add_circle(c.as_tuple(), r, dxfattribs=_attribs(25, WIRE_INK))
        if kind == "drop":
            psp.add_circle(c.as_tuple(), r / 3, dxfattribs=_attribs(25, WIRE_INK))
        else:
            d = r * 0.7
            psp.add_line((c.x - d, c.y - d), (c.x + d, c.y + d), dxfattribs=_attribs(13, WIRE_INK))
            psp.add_line((c.x - d, c.y + d), (c.x + d, c.y - d), dxfattribs=_attribs(13, WIRE_INK))

    return draw


def _box(psp: Paperspace, at: Vec) -> None:
    c, h = Vec(at.x + SAMPLE_MM / 2, at.y), BOX_SIZE_MM / 2
    pts = [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]
    psp.add_lwpolyline(pts, close=True, dxfattribs=_attribs(LW_BOX, BOX))


def _fill(psp: Paperspace, pts: Sequence[tuple[float, float]]) -> None:
    hatch = psp.add_hatch(dxfattribs={"layer": A_TEXT.name, "true_color": MARK_INK})
    hatch.set_solid_fill(rgb=RGB((MARK_INK >> 16) & 0xFF, (MARK_INK >> 8) & 0xFF, MARK_INK & 0xFF))
    hatch.paths.add_polyline_path(list(pts), is_closed=True)


def _pad(psp: Paperspace, at: Vec) -> None:
    c, h = Vec(at.x + SAMPLE_MM / 2, at.y), PAD_MM / 2
    _fill(psp, [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)])


def _clip(psp: Paperspace, at: Vec) -> None:
    c = Vec(at.x + SAMPLE_MM / 2, at.y)
    psp.add_circle(c.as_tuple(), CLIP_R_MM, dxfattribs=_attribs(18, MARK_INK))


def _wall_drop(psp: Paperspace, at: Vec) -> None:
    c = Vec(at.x + SAMPLE_MM / 2, at.y)
    h = DROP_MM / 2
    _fill(psp, [(c.x, c.y - h), (c.x - h, c.y + h), (c.x + h, c.y + h)])
