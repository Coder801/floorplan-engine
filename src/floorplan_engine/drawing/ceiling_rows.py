"""Fixing rows on a ceiling view (drawing/ceilings.py; decisions 2026-12-20 and 2026-12-22: the
rough-in sheets "Разметка" are merged into the ceiling views of the elevations).

What and where is electrical/fixing_layout.py — the same spots the estimate counts and
out/fixings.csv lists. On the view, over the cables:

- a row: its axis a thin dashed line along the bundle stretch, each spot a mark — a filled square
  for a pad (a stack of flat cables), a ring for a conduit clip; "×2" by a spot where the number
  of pads (clips) side by side changes along the row; the row number "Р3" by one of its ends.
  No binding on the drawing: it is in the rows table beside the view (rows_table), so a small
  room is not buried under long labels;
- a wall drop: a small filled triangle in the wall body, its point at the inner face; the drop's
  heights and fixings are on the wall elevation.

Objects (ids.py): a row "frow:<room>.<plane>.Р3" (axis and number), each spot
"fix:<room>.<plane>.Р3.2", each drop "clamp:<room>.<wall>.<x>"; the viewer shows their cards
(epd/fixing_cards.py) when hovered on the ceiling view.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from ezdxf.colors import RGB
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import box as shape_box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.layers import (
    MIN_TEXT_MM,
    TEXT_DIM_MM,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.tables import CELL_PAD, TEXT_GAP, Column, Table
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.fixing_layout import FixingRow, SpotMark, WallDrop, row_titles
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.mounting_fixings import CLIP
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language

LABEL_MM = MIN_TEXT_MM  # "Р3", "×2": as the other labels of the view
PAD_MM = 1.1  # side of a pad mark, sheet mm
CLIP_R_MM = 0.55  # radius of a clip mark
DROP_MM = 1.3  # side of a wall drop triangle
GAP_MM = 0.4  # from a mark to its label
AXIS_DASH, AXIS_GAP = 1.5, 1.0  # the row axis, sheet mm
TIERS = (1.0, 1.8, 2.6, 3.6)  # a label this many of its own offsets from the mark
AXIS_INK = 0x8A9099  # grey: the axis is a guide, the cables stay in front
LW_AXIS = 13
LW_MARK = 25
Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm
Tagged = list[tuple[DXFGraphic, str]]  # a primitive and the object it belongs to
At = Callable[[Vec], Vec]  # model mm → sheet mm


def draw_marks(
    psp: Paperspace,
    at: At,
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    layer: str,
    taken: list[Box],
) -> Tagged:
    """The row axes, the spot marks and the wall drop marks; the marks go to taken, so the labels
    drawn after them keep off."""
    out: Tagged = []
    for row in rows:
        start = len(psp)
        for a, b in row.guide:
            _dashed(psp, at(a), at(b), layer)
        out += [(psp[k], row.key) for k in range(start, len(psp))]
        for s in row.spots:
            start = len(psp)
            c = at(s.at)
            if _is_clip(s):
                attribs = {"layer": layer, "true_color": WIRE_INK, "lineweight": LW_MARK}
                psp.add_circle(c.as_tuple(), CLIP_R_MM, dxfattribs=attribs)
                half = CLIP_R_MM
            else:
                half = PAD_MM / 2
                _fill(psp, _square(c, half), layer)
            taken.append((c.x - half, c.y - half, c.x + half, c.y + half))
            out += [(psp[k], row.spot_key(s)) for k in range(start, len(psp))]
    for d in drops:
        start = len(psp)
        tip = at(d.at)
        side = Vec(-d.inward.y, d.inward.x)
        base = tip - d.inward * DROP_MM
        corners = [tip, base + side * (DROP_MM / 2), base - side * (DROP_MM / 2)]
        _fill(psp, corners, layer)
        xs, ys = [p.x for p in corners], [p.y for p in corners]
        taken.append((min(xs), min(ys), max(xs), max(ys)))
        out += [(psp[k], d.key) for k in range(start, len(psp))]
    return out


def draw_labels(
    psp: Paperspace,
    at: At,
    rows: Sequence[FixingRow],
    layer: str,
    taken: list[Box],
    lines: BaseGeometry | None = None,
) -> Tagged:
    """The row numbers "Р3" by an end of the row and "×2" by a spot where the number of pads
    (clips) side by side changes: wherever is free of the other labels and marks (taken) and, if
    they can, off the cable lines; the labels go to taken."""
    out: Tagged = []
    for row in rows:
        along = _along(row)
        first, last = at(row.spots[0].at), at(row.spots[-1].at)
        mid = (first + last) * 0.5
        s = row.label
        marks = [at(spot.at) for spot in row.spots]
        spots = _ends(s, along, first, last, mid, marks)
        out += _label(psp, s, spots, layer, taken, lines, row.key)
        before = 1
        for spot in row.spots:
            if spot.count > 1 and spot.count != before:
                c = at(spot.at)
                mark = f"×{spot.count}"
                spots = _around(mark, along, c)
                out += _label(psp, mark, spots, layer, taken, lines, row.spot_key(spot))
            before = spot.count
    return out


def rows_table(view: CeilingView, rows: Sequence[FixingRow], language: Language) -> Table | None:
    """The binding of the rows of a view, beside it on the sheet (2026-12-22): row, its axis from
    a wall, the first spot from the other wall, the step, the spots, what stands there; None
    without rows."""
    if not rows:
        return None
    cells = tuple(row.cells(language) for row in rows)
    titles = row_titles(language)
    columns = tuple(
        Column(t, _width([t, *(c[k] for c in cells)]), "left" if k in (1, 2, 5) else "center")
        for k, t in enumerate(titles)
    )
    plane = text(f"plane_{view.plane}", language)
    return Table(text("rows_title", language, room=view.room_name, plane=plane), columns, cells)


def _width(texts: Sequence[str]) -> float:
    return max(text_width(t, TEXT_DIM_MM) for t in texts) + 2 * CELL_PAD + TEXT_GAP


def _is_clip(s: SpotMark) -> bool:
    return all(key.startswith(f"{CLIP}.") for key in s.keys)


def _along(row: FixingRow) -> Vec:
    if row.axis == "h":
        return Vec(1.0, 0.0)
    if row.axis == "v":
        return Vec(0.0, 1.0)
    d = row.spots[-1].at - row.spots[0].at
    n = d.length()
    return d * (1 / n) if n > 0 else Vec(1.0, 0.0)


def _rect(c: Vec, s: str) -> Box:
    tw, th = text_width(s, LABEL_MM), max(LABEL_MM, MIN_TEXT_MM)
    return (c.x - tw / 2, c.y - th / 2, c.x + tw / 2, c.y + th / 2)


def _off(s: str, d: Vec) -> float:
    """From a mark's centre to the centre of a label beside it in direction d (a unit along an
    axis or diagonal): half the mark, the gap and half the label that way."""
    tw, th = text_width(s, LABEL_MM), max(LABEL_MM, MIN_TEXT_MM)
    return PAD_MM / 2 + GAP_MM + abs(d.x) * tw / 2 + abs(d.y) * th / 2


def _ends(s: str, along: Vec, first: Vec, last: Vec, mid: Vec, marks: Sequence[Vec]) -> list[Vec]:
    """Spots of a row number: before the first spot and past the last along the row, beside
    either end and the middle, beside any of its spots, then farther out."""
    across = Vec(-along.y, along.x)
    out: list[Vec] = []
    for n in TIERS:
        out += [first - along * (_off(s, along) * n), last + along * (_off(s, along) * n)]
        for c in (first, last, mid, *marks):
            out += [c + d * (_off(s, d) * n) for d in _ways(along, across)[2:]]
    return out


def _around(s: str, along: Vec, c: Vec) -> list[Vec]:
    """Spots of a "×2" by its mark: across the row on either side, along it, diagonally, then
    farther out."""
    across = Vec(-along.y, along.x)
    return [c + d * (_off(s, d) * n) for n in TIERS for d in _ways(along, across)]


def _ways(along: Vec, across: Vec) -> list[Vec]:
    """Directions from a mark: along the row both ways, across it both ways, the diagonals."""
    k = math.sqrt(0.5)
    diagonals = [(along * a + across * b) * k for a in (1.0, -1.0) for b in (1.0, -1.0)]
    return [along, along * -1.0, across, across * -1.0, *diagonals]


def _label(
    psp: Paperspace,
    s: str,
    spots: Sequence[Vec],
    layer: str,
    taken: list[Box],
    lines: BaseGeometry | None,
    key: str,
) -> Tagged:
    """The label at the first spot free of taken and of the lines; else free of taken; else where
    it covers the least of taken."""

    def free(c: Vec, strict: bool) -> bool:
        r = _rect(c, s)
        if any(_hit(r, t) for t in taken):
            return False
        return not (strict and lines is not None and lines.intersects(shape_box(*r)))

    def covered(c: Vec) -> float:
        r = _rect(c, s)
        return sum(_overlap(r, t) for t in taken)

    found = next((c for strict in (True, False) for c in spots if free(c, strict)), None)
    c = found if found is not None else min(spots, key=covered)
    taken.append(_rect(c, s))
    start = len(psp)
    centred = TextEntityAlignment.MIDDLE_CENTER
    add_text(psp, s, c, LABEL_MM, layer, align=centred, color=WIRE_INK, scale=1.0)
    return [(psp[k], key) for k in range(start, len(psp))]


def _overlap(a: Box, b: Box) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _square(c: Vec, half: float) -> list[Vec]:
    return [
        Vec(c.x - half, c.y - half),
        Vec(c.x + half, c.y - half),
        Vec(c.x + half, c.y + half),
        Vec(c.x - half, c.y + half),
    ]


def _fill(psp: Paperspace, pts: Sequence[Vec], layer: str) -> None:
    hatch = psp.add_hatch(dxfattribs={"layer": layer, "true_color": WIRE_INK})
    hatch.set_solid_fill(rgb=RGB(*_rgb(WIRE_INK)))
    hatch.paths.add_polyline_path([p.as_tuple() for p in pts], is_closed=True)


def _rgb(color: int) -> tuple[int, int, int]:
    return (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF


def _dashed(psp: Paperspace, a: Vec, b: Vec, layer: str) -> None:
    """Dashes as separate segments, so the axis looks the same in DXF, PNG and the viewer."""
    length = (b - a).length()
    if length < 1e-6:
        return
    step = (b - a) * (1 / length)
    attribs = {
        "layer": layer,
        "lineweight": LW_AXIS,
        "true_color": AXIS_INK,
        "linetype": "Continuous",
    }
    t = 0.0
    while t < length:
        end = min(t + AXIS_DASH, length)
        psp.add_line((a + step * t).as_tuple(), (a + step * end).as_tuple(), dxfattribs=attribs)
        t += AXIS_DASH + AXIS_GAP
