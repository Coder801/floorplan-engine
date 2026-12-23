"""Labels on the cables of a wall elevation (drawing/elevations.py: as on the
ceiling views, drawing/ceiling_marks.py).

- A drop of one cable: its mark "QF3 3×1,5" (wiring_marks.mark_text) along the line, beside it,
  reading upwards, where it is free.
- A drop of several cables (side by side, or several in one conduit): a stroke across them and a
  45° leader to a shelf; on the shelf the cables left to right, one under another, the same
  marks folded into "QF3 3×1,5 — 2 шт." (ceiling_marks.fold_marks).
- The fixings: a pale stroke across the drop at each one, no count; the step on the line,
  "крок 450", in the widest gap between two fixings (the largest gap, as the fixing rule:
  mounting_fixings.spots).
- Point numbers, box and radius labels go next to what they name where it is free, farther out
  with a thin leader; with nowhere free they are left out.

Every label goes only where the board (ceiling_marks.Board: the wall on the sheet, the labels and
frames placed before, the cables and opening outlines) is free.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString
from shapely.geometry import box as shape_box

from floorplan_engine.drawing.ceiling_marks import (
    LINE_STEP,
    LW_LEADER,
    MARK_GAP,
    MARK_MM,
    SHELF_GAP,
    SHELF_PAD,
    SLOTS,
    STROKE_OUT,
    Board,
    fold_marks,
)
from floorplan_engine.drawing.ceiling_room import LABEL_MM
from floorplan_engine.drawing.ceiling_rows import MARK_INK, STEP_INK, STEP_MM, STEP_SPACE
from floorplan_engine.drawing.layers import WIRE_INK, add_text, text_width
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

LEADS = (3.0, 5.0, 8.0, 12.0)  # leader runs, each way, sheet mm
FIX_HALF = 1.4  # half a fixing stroke past the outer cables, sheet mm
LW_FIX = 25
NEAR_DROPS = 4.0  # drops this close on the sheet are one bundle, mm
GAPS = (0.6, 1.6, 2.8, 4.2)  # from a symbol to its label, sheet mm; the last two with a leader
LEADER_INK = 0xB0A99D
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Lane:
    """A cable line on a drop as drawn: its sheet x, the lines it carries (several in one
    conduit) and the sheet heights of its vertical part."""

    x: float
    runs: tuple[str, ...]
    lo: float
    hi: float


def group_drops(drops: Sequence[Sequence[Lane]], near: float = NEAR_DROPS) -> list[list[Lane]]:
    """Drops whose cables run within near of each other (sheet mm) and side by side somewhere are
    one bundle with one shelf: the drops of one frame (its sockets and switches come in at the
    sides of their posts) are too close for a mark each."""
    out: list[list[Lane]] = []
    for lanes in sorted(drops, key=lambda d: min(ln.x for ln in d)):
        if out:
            last = out[-1]
            gap = min(ln.x for ln in lanes) - max(ln.x for ln in last)
            beside = max(ln.lo for ln in (*last, *lanes)) < min(ln.hi for ln in (*last, *lanes))
            if gap < near and beside:
                last.extend(lanes)
                continue
        out.append(list(lanes))
    return out


def draw_drop_marks(
    psp: Paperspace,
    drops: Sequence[Sequence[Lane]],
    marks: Mapping[str, str],
    layer_of: Callable[[str], str],
    board: Board,
    language: Language,
) -> int:
    """The marks of the drops (each its lanes left to right); returns how many were drawn."""
    drawn = 0
    for lanes in group_drops(drops):
        runs = [r for lane in lanes for r in lane.runs if r in marks]
        if not runs:
            continue
        if len(runs) == 1 and len(lanes) == 1:
            drawn += _single(psp, lanes[0], marks[runs[0]], layer_of(runs[0]), board)
        else:
            drawn += _shelf(psp, lanes, runs, marks, layer_of, board, language)
    return drawn


def _single(psp: Paperspace, lane: Lane, s: str, layer: str, board: Board) -> int:
    w = text_width(s, MARK_MM)
    span = lane.hi - lane.lo - w - 2 * MARK_GAP
    if span < 0:
        return 0
    for t in SLOTS:
        cy = lane.lo + MARK_GAP + w / 2 + span * t
        for side in (-1.0, 1.0):
            cx = lane.x + side * (MARK_GAP + MARK_MM / 2)
            box = (cx - MARK_MM / 2, cy - w / 2, cx + MARK_MM / 2, cy + w / 2)
            if board.free(box):
                board.taken.append(box)
                add_text(psp, s, Vec(cx, cy), MARK_MM, layer, 90.0,
                         TextEntityAlignment.MIDDLE_CENTER, color=WIRE_INK, scale=1.0)  # fmt: skip
                return 1
    return 0


Option = tuple[tuple[Vec, Vec], tuple[Vec, Vec], tuple[Vec, Vec], Box, float]


def _shelf(
    psp: Paperspace,
    lanes: Sequence[Lane],
    runs: Sequence[str],
    marks: Mapping[str, str],
    layer_of: Callable[[str], str],
    board: Board,
    language: Language,
) -> int:
    """A stroke across the lanes, a 45° leader and the shelf with the marks: the first place free
    of everything, a leader crossing no line first. A shelf along the wall first; where the drops
    stand too close for one (a shelf is wider than the gap to the next drop), a shelf up the wall
    with the marks reading upwards, as the mark of a single cable."""
    lines = fold_marks([(marks[r], r) for r in runs], language)
    width = max(text_width(s, MARK_MM) for s, _ in lines) + 2 * SHELF_PAD
    height = SHELF_GAP + len(lines) * LINE_STEP
    lo, hi = max(lane.lo for lane in lanes), min(lane.hi for lane in lanes)
    if hi - lo < 1.0:
        return 0
    left, right = min(lane.x for lane in lanes), max(lane.x for lane in lanes)
    along: list[Option] = []
    up_wall: list[Option] = []
    for lead in LEADS:
        for t in SLOTS:
            y = lo + (hi - lo) * t
            stroke = (Vec(left - STROKE_OUT, y), Vec(right + STROKE_OUT, y))
            for side in (1.0, -1.0):
                e = Vec(right + STROKE_OUT, y) if side > 0 else Vec(left - STROKE_OUT, y)
                for up in (1.0, -1.0):
                    s = e + Vec(side * lead, up * lead)
                    x0, x1 = sorted((s.x, s.x + side * width))
                    along.append((stroke, (e, s), (s, Vec(s.x + side * width, s.y)),
                                  (x0, s.y, x1, s.y + height), 0.0))  # fmt: skip
                    v0, v1 = sorted((s.x, s.x + side * height))
                    y0, y1 = sorted((s.y, s.y + up * width))
                    up_wall.append((stroke, (e, s), (s, Vec(s.x, s.y + up * width)),
                                    (v0, y0, v1, y1), side))  # fmt: skip
    for options, strict in ((along, True), (up_wall, True), (along, False), (up_wall, False)):
        for stroke, lead_line, shelf, box, vertical in options:
            if not board.free(box):
                continue
            leader = LineString([lead_line[0].as_tuple(), lead_line[1].as_tuple()])
            if any(leader.intersects(shape_box(*t)) for t in board.taken):
                continue
            if strict and board.lines.intersects(leader):
                continue
            attribs = {"layer": layer_of(runs[0]), "lineweight": LW_LEADER,
                       "true_color": WIRE_INK, "linetype": "Continuous"}  # fmt: skip
            for a, b in (stroke, lead_line, shelf):
                psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=attribs)
                board.add_line(LineString([a.as_tuple(), b.as_tuple()]))
            board.taken.append(box)
            _shelf_texts(psp, lines, box, vertical, layer_of)
            return 1
    return 0


def _shelf_texts(
    psp: Paperspace,
    lines: Sequence[tuple[str, str]],
    box: Box,
    vertical: float,
    layer_of: Callable[[str], str],
) -> None:
    """The marks on a shelf: along the wall one under another; up the wall (vertical: the side the
    marks stand of the shelf) side by side, left to right, reading upwards."""
    left = TextEntityAlignment.MIDDLE_LEFT
    for n, (mark, run) in enumerate(lines):
        if vertical:
            x = box[0] + SHELF_GAP + (n + 0.5) * LINE_STEP if vertical > 0 else (
                box[2] - SHELF_GAP - (len(lines) - n - 0.5) * LINE_STEP)  # fmt: skip
            add_text(psp, mark, Vec(x, box[1] + SHELF_PAD), MARK_MM, layer_of(run), 90.0,
                     left, color=WIRE_INK, scale=1.0)  # fmt: skip
            continue
        spot = Vec(box[0] + SHELF_PAD, box[3] - (n + 0.5) * LINE_STEP)
        add_text(psp, mark, spot, MARK_MM, layer_of(run), align=left, color=WIRE_INK, scale=1.0)


def draw_fixing(psp: Paperspace, x0: float, x1: float, y: float, layer: str, board: Board) -> None:
    """A pale stroke across a drop's cables at a fixing (x0…x1: its outer cables)."""
    a, b = Vec(x0 - FIX_HALF, y), Vec(x1 + FIX_HALF, y)
    attribs = {"layer": layer, "lineweight": LW_FIX, "true_color": MARK_INK,
               "linetype": "Continuous"}  # fmt: skip
    psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=attribs)
    board.add_line(LineString([a.as_tuple(), b.as_tuple()]))


def draw_step(
    psp: Paperspace,
    x0: float,
    x1: float,
    ys: Sequence[float],
    steps: Sequence[float],
    layer: str,
    board: Board,
    language: Language,
) -> bool:
    """The step of a drop's fixings, "крок 450", along the drop in its widest gap: ys are the
    sheet heights of the fixings (ascending), steps the gaps between them in mm; beside the outer
    cables (x0…x1), where free and STEP_SPACE off every other label."""
    if len(ys) < 2:
        return False
    k = max(range(len(steps)), key=lambda i: (steps[i], -i))
    s = tr("ceiling_step", language, step=f"{steps[k]:.0f}")
    w = text_width(s, STEP_MM)
    gaps = sorted(range(len(steps)), key=lambda i: (abs(steps[i] - steps[k]) > 0.5, -steps[i], i))
    for i in gaps:
        a, b = ys[i], ys[i + 1]
        if b - a < w + 1.0:
            continue
        cy = (a + b) / 2
        for off in (0.6, 1.2, 2.0, 3.0):
            for side in (1.0, -1.0):
                edge = x1 if side > 0 else x0
                cx = edge + side * (off + STEP_MM / 2)
                box = (cx - STEP_MM / 2, cy - w / 2, cx + STEP_MM / 2, cy + w / 2)
                room = (box[0] - STEP_SPACE, box[1] - STEP_SPACE, box[2] + STEP_SPACE,
                        box[3] + STEP_SPACE)  # fmt: skip
                if board.free(box) and not any(_hit(room, t) for t in board.taken):
                    board.taken.append(box)
                    add_text(psp, s, Vec(cx, cy), STEP_MM, layer, 90.0,
                             TextEntityAlignment.MIDDLE_CENTER, color=STEP_INK,
                             scale=1.0)  # fmt: skip
                    return True
    return False


def place_label(
    psp: Paperspace,
    s: str,
    c: Vec,
    half: tuple[float, float],
    board: Board,
    layer: str,
    color: int,
    size: float = LABEL_MM,
) -> bool:
    """A label next to a symbol (half: its half width and height): right, left, above, below,
    then the corners; farther out with a thin leader. The first place free on the board; nowhere
    free — no label. Returns whether it is drawn."""
    tw, th = text_width(s, size), size
    hx, hy = half
    for n, gap in enumerate(GAPS):
        gx, gy = hx + gap, hy + gap
        options = [
            (c.x + gx, c.y - th / 2, c.x + gx + tw, c.y + th / 2),
            (c.x - gx - tw, c.y - th / 2, c.x - gx, c.y + th / 2),
            (c.x - tw / 2, c.y + gy, c.x + tw / 2, c.y + gy + th),
            (c.x - tw / 2, c.y - gy - th, c.x + tw / 2, c.y - gy),
            (c.x + gx, c.y + gy, c.x + gx + tw, c.y + gy + th),
            (c.x - gx - tw, c.y + gy, c.x - gx, c.y + gy + th),
            (c.x + gx, c.y - gy - th, c.x + gx + tw, c.y - gy),
            (c.x - gx - tw, c.y - gy - th, c.x - gx, c.y - gy),
        ]
        for box in options:
            if not board.free(box):
                continue
            far = n >= 2
            if far:
                near = Vec(min(max(c.x, box[0]), box[2]), min(max(c.y, box[1]), box[3]))
                d = near - c
                start = c + d * (min(hx, hy) / max(d.length(), 1e-9))
                leader = LineString([start.as_tuple(), near.as_tuple()])
                if board.lines.intersects(leader):
                    continue
                psp.add_line(start.as_tuple(), near.as_tuple(),
                             dxfattribs={"layer": layer, "lineweight": 13,
                                         "true_color": LEADER_INK})  # fmt: skip
            board.taken.append(box)
            add_text(psp, s, Vec(box[0], (box[1] + box[3]) / 2), size, layer,
                     align=TextEntityAlignment.MIDDLE_LEFT, color=color, scale=1.0)  # fmt: skip
            return True
    return False


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
