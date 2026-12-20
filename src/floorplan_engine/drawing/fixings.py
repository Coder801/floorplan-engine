"""The rough-in sheet "Разметка: коробки и крепления" (decision 2026-12-20) in the model: the
installer marks out and shoots the junction boxes and every fixing by it, then pulls cable.

What and where is electrical/fixing_layout.py; here is how it is drawn, at the plan position
in model space, on its own layers (layers.ROUGH_LAYERS; the boxes are the wiring sheet's, W-BOX):

- a row of fixings: its axis a thin dashed line (R-ROW) across the room, each spot on it a mark
  (R-FIX): a filled square for a pad (a stack of flat cables), a ring for a conduit clip; "×2"
  beside a spot where the number of pads (clips) side by side changes along the row, as on the
  ceiling views;
- the row binding (R-MARK) along the row: "Р3: Y 1450 от 1.B · X 300 от 1.A · шаг 500 · ×8";
  where it does not fit off the boxes, the marks and the other labels inside the room, only
  "Р3" (the binding is then in the viewer hint and out/fixings.csv);
- a drop along a wall: a filled triangle at the wall with the number of its fixings, the
  heights are on the wall elevation;
- the codes of the walls the rows are bound to, small and grey, inside the room by the wall.

Objects (ids.py): a row "frow:<room>.<plane>.Р3" (axis and binding), each spot
"fix:<room>.<plane>.Р3.2", each drop "clamp:<room>.<wall>.<x>"; the viewer shows their cards
(epd/fixing_cards.py) on click.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ezdxf.colors import RGB, int2rgb
from ezdxf.layouts.base import BaseLayout
from ezdxf.layouts.layout import Modelspace, Paperspace
from shapely.geometry import Point, Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    R_FIX,
    R_MARK,
    R_ROW,
    TEXT_SMALL_MM,
    W_BOX,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.sample_legend import (
    LEGEND_SAMPLE_MM,
    LegendDraw,
    LegendRow,
    legend_variants,
)
from floorplan_engine.drawing.wire_style import LW_BOX, SYMBOL_GREY
from floorplan_engine.electrical.fixing_layout import FixingRow, RoughIn, SpotMark, WallDrop
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.mounting_fixings import CLIP
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.texts import Language, tr

LABEL_MM = TEXT_SMALL_MM
PAD_MM = 1.0  # side of a pad mark, sheet mm
CLIP_R_MM = 0.55  # radius of a clip mark
DROP_MM = 1.3  # side of a wall drop triangle
GAP_MM = 0.6  # from a mark or an axis to its label
LW_MARK = 25
LW_ROW = 13
CODE_MM = 1.2  # from the wall face to its code


@dataclass(frozen=True)
class Placed:
    """What the labels of the sheet could not do: the rows with only their label (the binding
    did not fit), the labels put over something for want of a free spot (object keys)."""

    short: tuple[str, ...]
    crowded: tuple[str, ...]


def draw_fixings(
    msp: Modelspace,
    rough: RoughIn,
    language: Language,
    free: BaseGeometry | None,
    keep_off: Sequence[BaseGeometry] = (),
) -> Placed:
    """Draw the rough-in sheet: the rows (axes, marks, bindings), the wall drops and the codes of
    the walls the rows are bound to. free: the rooms and openings (Wiring.free), a label stays
    inside it; keep_off: what labels keep off besides the marks (the boxes). Returns what did not
    find a free spot."""
    k = sheet(1.0)
    # The labels keep off the marks and the boxes; a dashed row axis may run under a label
    crowded: list[str] = []
    taken: list[BaseGeometry] = list(keep_off)
    for row in rough.rows:
        for s in row.spots:
            taken.append(Point(s.at.x, s.at.y).buffer(k * PAD_MM))
    for d in rough.drops:
        taken.append(Point(_drop_tip(d).x, _drop_tip(d).y).buffer(k * DROP_MM))
    # A label stays in the room of its row or drop (in the flat, for a room without an outline)
    flat = free.buffer(-k * 0.3) if free is not None else None
    rooms = {
        rid: Polygon([v.as_tuple() for v in outline]).buffer(-k * 0.3)
        for rid, outline in rough.outlines.items()
    }

    def room_of(rid: str) -> BaseGeometry | None:
        return rooms.get(rid, flat)

    for row in rough.rows:
        _draw_row(msp, row)
    for d in rough.drops:
        with tagged(msp, *d.key.split(":", 1)):
            _draw_drop(msp, d)

    # Labels by how tied they are to their spot: the wall codes, the drops, "×2", the bindings
    for w in rough.walls:
        mid = (w.start + w.end) * 0.5 + w.inward * (k * (CODE_MM + LABEL_MM / 2))
        along = w.end - w.start
        angle = 0.0 if abs(along.x) >= abs(along.y) else 90.0
        with tagged(msp, "wall", w.id):
            add_text(msp, w.code, mid, LABEL_MM, R_MARK.name, angle, color=SYMBOL_GREY)
        taken.append(_rect(mid, w.code, angle))
    for d in rough.drops:
        with tagged(msp, *d.key.split(":", 1)):
            tip = _drop_tip(d)
            if not _place(msp, str(d.total), tip, d.inward, taken, room_of(d.room), force=True):
                crowded.append(d.key)
    for row in rough.rows:
        crowded += _count_labels(msp, row, taken, room_of(row.room))
    # The bindings, longer rows first; a row whose binding finds no room gets its label only
    short = [
        row
        for row in sorted(rough.rows, key=lambda r: -len(r.spots))
        if not _bind_row(msp, row, row.binding(language), 2, taken, room_of(row.room))
    ]
    for row in short:
        if not _bind_row(msp, row, row.label, 3, taken, room_of(row.room), force=True):
            crowded.append(row.key)
    return Placed(tuple(r.key for r in short), tuple(crowded))


def _draw_row(msp: Modelspace, row: FixingRow) -> None:
    """The axis (dashed) and the marks: a pad a filled square, a clip a ring."""
    k = sheet(1.0)
    with tagged(msp, *row.key.split(":", 1)):
        for a, b in row.guide:
            msp.add_line(
                a.as_tuple(), b.as_tuple(), dxfattribs={"layer": R_ROW.name, "lineweight": LW_ROW}
            )
    for s in row.spots:
        with tagged(msp, *row.spot_key(s).split(":", 1)):
            attribs = {"layer": R_FIX.name, "true_color": WIRE_INK, "lineweight": LW_MARK}
            if _is_clip(s):
                msp.add_circle(s.at.as_tuple(), k * CLIP_R_MM, dxfattribs=attribs)
            else:
                h = k * PAD_MM / 2
                corners = [
                    (s.at.x - h, s.at.y - h),
                    (s.at.x + h, s.at.y - h),
                    (s.at.x + h, s.at.y + h),
                    (s.at.x - h, s.at.y + h),
                ]
                _fill(msp, corners)


def _is_clip(s: SpotMark) -> bool:
    return all(key.startswith(f"{CLIP}.") for key in s.keys)


def _drop_tip(d: WallDrop) -> Vec:
    """The middle of a drop's triangle: just inside the wall face."""
    return d.at + d.inward * (sheet(DROP_MM) * 0.5)


def _draw_drop(msp: Modelspace, d: WallDrop) -> None:
    """A filled triangle at the wall, its point on the wall face: the cable goes down there."""
    k = sheet(DROP_MM)
    side = Vec(-d.inward.y, d.inward.x)
    base = d.at + d.inward * k
    corners = [d.at, base + side * (k / 2), base - side * (k / 2)]
    _fill(msp, [(p.x, p.y) for p in corners])


def _fill(msp: BaseLayout, corners: Sequence[tuple[float, float]]) -> None:
    """A solid shape in the wiring ink."""
    fill = msp.add_hatch(dxfattribs={"layer": R_FIX.name, "true_color": WIRE_INK})
    fill.set_solid_fill(rgb=RGB(*int2rgb(WIRE_INK)))
    fill.paths.add_polyline_path(corners, is_closed=True)


def _rect(c: Vec, s: str, angle: float) -> Polygon:
    """The area of a label centred at c, model mm."""
    k = sheet(1.0)
    w, h = text_width(s, LABEL_MM) * k, LABEL_MM * k * 1.3
    if abs(angle) % 180 > 45:
        w, h = h, w
    return box(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)


def _fits(area: Polygon, taken: Sequence[BaseGeometry], room: BaseGeometry | None) -> bool:
    if room is not None and not room.contains(area):
        return False
    return not any(area.intersects(t) for t in taken)


def _bind_row(
    msp: Modelspace,
    row: FixingRow,
    s: str,
    far: int,
    taken: list[BaseGeometry],
    room: BaseGeometry | None,
    force: bool = False,
) -> bool:
    """Label s along the row on a free side, up to far label heights off its axis: centred on
    the row, at either end, past either end; with force, beside the first spot all the same.
    True if it found a free spot."""
    k = sheet(1.0)
    along = _along(row)
    angle = 0.0 if abs(along.x) >= abs(along.y) else 90.0
    across = Vec(-along.y, along.x)
    first, last = row.spots[0].at, row.spots[-1].at
    mid = (first + last) * 0.5
    off = k * (GAP_MM + LABEL_MM * 0.65)
    half = text_width(s, LABEL_MM) * k / 2
    spots = [mid, first + along * half, last - along * half, first - along * (half + k)]
    spots.append(last + along * (half + k))
    for n in range(1, far + 1):
        for at in spots:
            for side in (1.0, -1.0):
                c = at + across * (off * side * n)
                area = _rect(c, s, angle)
                if _fits(area, taken, room):
                    with tagged(msp, *row.key.split(":", 1)):
                        add_text(msp, s, c, LABEL_MM, R_MARK.name, angle, color=WIRE_INK)
                    taken.append(area)
                    return True
    if force:
        c = first + across * off
        with tagged(msp, *row.key.split(":", 1)):
            add_text(msp, s, c, LABEL_MM, R_MARK.name, angle, color=WIRE_INK)
        taken.append(_rect(c, s, angle))
    return False


def _along(row: FixingRow) -> Vec:
    if row.axis == "h":
        return Vec(1.0, 0.0)
    if row.axis == "v":
        return Vec(0.0, 1.0)
    d = row.spots[-1].at - row.spots[0].at
    n = d.length()
    return d * (1 / n) if n > 0 else Vec(1.0, 0.0)


def _count_labels(
    msp: Modelspace, row: FixingRow, taken: list[BaseGeometry], room: BaseGeometry | None
) -> list[str]:
    """ "×2" by a spot where the number of pads (clips) side by side changes along the row."""
    across = Vec(-_along(row).y, _along(row).x)
    before = 1
    crowded: list[str] = []
    for s in row.spots:
        if s.count > 1 and s.count != before:
            with tagged(msp, *row.spot_key(s).split(":", 1)):
                if not _place(msp, f"×{s.count}", s.at, across, taken, room, force=True):
                    crowded.append(row.spot_key(s))
        before = s.count
    return crowded


def _place(
    msp: Modelspace,
    s: str,
    at: Vec,
    toward: Vec,
    taken: list[BaseGeometry],
    room: BaseGeometry | None,
    force: bool = False,
) -> bool:
    """A short label next to a mark: toward, away, then to either side, wherever is free; with
    force, toward all the same."""
    k = sheet(1.0)
    half = text_width(s, LABEL_MM) * k / 2 + k * GAP_MM + k * PAD_MM
    side = Vec(-toward.y, toward.x)
    tries = [
        d * (half * n)
        for n in (1.0, 2.0, 3.0)
        for d in (
            toward,
            toward * -1.0,
            side,
            side * -1.0,
            (toward + side) * 0.7,
            (toward - side) * 0.7,
        )
    ]
    for d in tries:
        area = _rect(at + d, s, 0.0)
        if _fits(area, taken, room):
            add_text(msp, s, at + d, LABEL_MM, R_MARK.name, color=WIRE_INK)
            taken.append(area)
            return True
    if force:
        c = at + toward * half
        add_text(msp, s, c, LABEL_MM, R_MARK.name, color=WIRE_INK)
        taken.append(_rect(c, s, 0.0))
    return False


def fixings_legend(language: Language) -> list[tuple[float, float, LegendDraw]]:
    """The legend of the sheet: a pad, a clip, a wall drop, a row axis, a box, drawn as on the
    sheet (sheet mm)."""
    mid_x = LEGEND_SAMPLE_MM / 2
    ink = {"layer": R_FIX.name, "true_color": WIRE_INK, "lineweight": LW_MARK}

    def pad(psp: Paperspace, mid: Vec) -> None:
        c, h = Vec(mid.x + mid_x, mid.y), PAD_MM / 2
        _fill(psp, [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)])

    def clip(psp: Paperspace, mid: Vec) -> None:
        psp.add_circle((mid.x + mid_x, mid.y), CLIP_R_MM, dxfattribs=ink)

    def drop(psp: Paperspace, mid: Vec) -> None:
        tip = Vec(mid.x + mid_x, mid.y - DROP_MM / 2)
        psp.add_line((tip.x - 2.0, tip.y), (tip.x + 2.0, tip.y), dxfattribs=ink)
        corners = [
            tip,
            Vec(tip.x - DROP_MM / 2, tip.y + DROP_MM),
            Vec(tip.x + DROP_MM / 2, tip.y + DROP_MM),
        ]
        _fill(psp, [(p.x, p.y) for p in corners])

    def row(psp: Paperspace, mid: Vec) -> None:
        attribs = {"layer": R_ROW.name, "lineweight": LW_ROW}
        psp.add_line(mid.as_tuple(), (mid.x + LEGEND_SAMPLE_MM, mid.y), dxfattribs=attribs)
        pad(psp, mid)

    def junction(psp: Paperspace, mid: Vec) -> None:
        h = 1.5
        c = Vec(mid.x + mid_x, mid.y)
        corners = [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]
        attribs = {"layer": W_BOX.name, "true_color": WIRE_INK, "lineweight": LW_BOX}
        psp.add_lwpolyline(corners, close=True, dxfattribs=attribs)

    rows: list[LegendRow] = [
        (text("legend_row", language), row),
        (text("legend_pad", language), pad),
        (text("legend_clip", language), clip),
        (text("legend_drop", language), drop),
        (text("legend_box", language), junction),
    ]
    return legend_variants(tr("legend", language), rows)
