"""Fixing rows on a ceiling view (drawing/ceilings.py; decisions 2026-12-20 and 2026-12-22: the
rough-in sheets "Разметка" are merged into the ceiling views of the elevations).

What and where is electrical/fixing_layout.py — the same spots the estimate counts and
out/fixings.csv lists. On the view, pale under the cables (decision 2026-12-23: the cables are
the subject of the view, the fixings a background to them):

- a row: its axis a thin dashed line along the bundle stretch, each spot a mark — a filled square
  for a pad (a stack of flat cables), a ring for a conduit clip. No row number "Р3", no "×2";
  the one label of a row is its step on the line, "шаг 500" (draw_steps: the largest gap between
  neighbouring spots of its longest straight piece, beside the cables, where free; a short piece
  gets none — the notes give the rule). No rows table on the sheet (2026-12-23: the binding of
  every row read as too much); the binding is in the viewer's row cards and out/fixings.csv;
- a wall drop: a small filled triangle in the wall body, its point at the inner face; the drop's
  heights and fixings are on the wall elevation.

Objects (ids.py): a row "frow:<room>.<plane>.Р3" (its axis), each spot
"fix:<room>.<plane>.Р3.2", each drop "clamp:<room>.<wall>.<x>"; the viewer shows their cards
(epd/fixing_cards.py) when hovered on the ceiling view.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence

from ezdxf.colors import RGB
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.callouts import reading
from floorplan_engine.drawing.ceiling_marks import MARK_MM, Board
from floorplan_engine.drawing.layers import add_text, text_width
from floorplan_engine.electrical.fixing_layout import FixingRow, SpotMark, WallDrop
from floorplan_engine.electrical.mounting_fixings import CLIP
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

PAD_MM = 1.0  # side of a pad mark, sheet mm
CLIP_R_MM = 0.5  # radius of a clip mark
DROP_MM = 1.3  # side of a wall drop triangle
AXIS_DASH, AXIS_GAP = 1.5, 1.0  # the row axis, sheet mm
MARK_INK = 0xA4AAB2  # pale grey: the fixings are a background to the cables (2026-12-23)
AXIS_INK = 0xC8CCD2  # paler still: the axis is a guide
LW_AXIS = 9
LW_MARK = 18
STEP_MM = MARK_MM  # "шаг 500" on a line, as large as the line marks
STEP_INK = 0x6E7681  # grey: a fixing figure, quieter than the cable marks
STEP_GAP = 1.0  # a piece shorter than the label and this either side gets none, sheet mm
STEP_SLOTS = (0.5, 0.3, 0.7, 0.15, 0.85)  # spots along the piece, fractions of its length
STEP_OFFSETS = tuple(0.5 + 0.5 * k for k in range(14))  # from the axis to the label, sheet mm
STEP_SPACE = 0.8  # from another label: a step label right by a mark read as one word, sheet mm
STEP_TOL = 5.0  # a spot this close to a piece is on it, model mm
Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm
Tagged = list[tuple[DXFGraphic, str]]  # a primitive and the object it belongs to
At = Callable[[Vec], Vec]  # model mm → sheet mm


def draw_axes(psp: Paperspace, at: At, rows: Sequence[FixingRow], layer: str) -> Tagged:
    """The row axes, pale dashes, under the cables (2026-12-23: over a single cable they cut it
    into dashes)."""
    out: Tagged = []
    for row in rows:
        start = len(psp)
        for a, b in row.guide:
            _dashed(psp, at(a), at(b), layer)
        out += [(psp[k], row.key) for k in range(start, len(psp))]
    return out


def draw_marks(
    psp: Paperspace,
    at: At,
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    layer: str,
    taken: list[Box],
) -> Tagged:
    """The spot marks and the wall drop marks, pale, over the cables; the marks go to taken, so
    the labels drawn after them keep off."""
    out: Tagged = []
    for row in rows:
        for s in row.spots:
            start = len(psp)
            c = at(s.at)
            if _is_clip(s):
                attribs = {"layer": layer, "true_color": MARK_INK, "lineweight": LW_MARK}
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


def draw_steps(
    psp: Paperspace, at: At, rows: Sequence[FixingRow], layer: str, board: Board, language: Language
) -> Tagged:
    """The step of each row on its line, "шаг 500" (2026-12-23: instead of the rows table): along
    the row's longest straight piece, beside its cables, at the first spot free of every label,
    mark and line; a short piece with no room — no label (the step is in the notes). The step of
    a piece is the largest between its neighbouring spots; part of the row's object."""
    out: Tagged = []
    for row in rows:
        found = _step_spot(at, row, language, board)
        if found is None:
            continue
        s, c, d, box = found
        board.taken.append(box)
        start = len(psp)
        add_text(psp, s, c, STEP_MM, layer, math.degrees(math.atan2(d.y, d.x)), color=STEP_INK,
                 scale=1.0)  # fmt: skip
        out += [(psp[k], row.key) for k in range(start, len(psp))]
    return out


def piece_step(row: FixingRow, a: Vec, b: Vec) -> float | None:
    """The largest step between neighbouring spots on the piece a–b of the row (model mm), None
    with fewer than two spots on it."""
    length = (b - a).length()
    if length < 1e-6:
        return None
    d = (b - a) * (1 / length)
    on = sorted(
        (s.at - a).dot(d)
        for s in row.spots
        if -STEP_TOL <= (s.at - a).dot(d) <= length + STEP_TOL
        and abs((s.at - a).dot(d.left())) <= STEP_TOL
    )
    if len(on) < 2:
        return None
    return max(q - p for p, q in itertools.pairwise(on))


def _step_spot(
    at: At, row: FixingRow, language: Language, board: Board
) -> tuple[str, Vec, Vec, Box] | None:
    pieces = sorted(row.guide, key=lambda ab: -(ab[1] - ab[0]).length())
    for a, b in pieces:
        step = piece_step(row, a, b)
        if step is None:
            continue
        s = tr("ceiling_step", language, step=f"{step:.0f}")
        p, q = at(a), at(b)
        length = (q - p).length()
        w = text_width(s, STEP_MM)
        if length < w + 2 * STEP_GAP:
            continue
        d, up = reading((q - p) * (1 / length))
        for t in STEP_SLOTS:
            m = p + (q - p) * t
            for off in STEP_OFFSETS:
                for side in (1.0, -1.0):
                    c = m + up * (side * (off + STEP_MM / 2))
                    box = _box(c, d, up, w / 2, STEP_MM / 2)
                    room = (box[0] - STEP_SPACE, box[1] - STEP_SPACE, box[2] + STEP_SPACE,
                            box[3] + STEP_SPACE)  # fmt: skip
                    if board.free(box) and not any(_hit(room, t) for t in board.taken):
                        return s, c, d, box
    return None


def _box(c: Vec, d: Vec, up: Vec, hw: float, hh: float) -> Box:
    pts = [c + d * (sx * hw) + up * (sy * hh) for sx in (-1, 1) for sy in (-1, 1)]
    return (min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts),
            max(p.y for p in pts))  # fmt: skip


def _is_clip(s: SpotMark) -> bool:
    return all(key.startswith(f"{CLIP}.") for key in s.keys)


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
    hatch = psp.add_hatch(dxfattribs={"layer": layer, "true_color": MARK_INK})
    hatch.set_solid_fill(rgb=RGB(*_rgb(MARK_INK)))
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
