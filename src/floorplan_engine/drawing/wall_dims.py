"""Dimensions of a wall elevation (drawing/elevations.py: as on a working
drawing, no scales with dashes across the wall).

- Below the floor: dimension chains with 45° ticks and extension lines down from the floor line.
  The first row runs from the left corner through the axis of every frame (a point alone — its
  axis; points sharing a frame — one stop at the frame's middle, the chain is never split inside
  it: the frame is drawn true to size, each point's own axis is in the table of points), the
  panel, the boxes, the water outlets and the edges of the openings to the right corner; stops
  closer than MIN_STEP_MM are one (the corner, then an opening edge, then a point or the panel
  stays); the second row is the whole wall. A value sits over its dimension line
  between the ticks; one that does not fit goes beside, under the line or a tier up, where it
  clashes with no other value and no extension line.
- On the right: the heights from the clean floor to the axes, as ordinates: a dimension line up
  from the floor, a tick at each height and the value beside it (close values spread, a short
  jog to the tick); "*" marks a typical height.
- On the left: level marks, the clean floor "±0,000" and the ceiling "+2,950", in metres.

Every value and tick is drawn by the wall's pen in sheet mm; the boxes the values take are
returned, so the clash count of the walls (drawing/clashes.py) can see them.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence

from ezdxf.enums import TextEntityAlignment

from floorplan_engine.drawing.ceiling_room import LABEL_MM, Pen
from floorplan_engine.drawing.layers import text_width
from floorplan_engine.drawing.views import DARK, spread
from floorplan_engine.electrical.elevation_views import WallElevation
from floorplan_engine.electrical.frames import POST_PITCH_MM
from floorplan_engine.model.geometry import Vec

DIM_MM = LABEL_MM  # dimension values, sheet mm
MIN_STEP_MM = 30.0  # stops of a chain closer than this are one: a shorter step reads as nothing
CHAIN_GAP = 8.0  # from the floor line to the first dimension line and between the rows
EXT_GAP = 1.0  # an extension line starts this far from the drawing
EXT_OVER = 1.5  # and goes this far past its dimension line
TICK_HALF = 0.8  # half a 45° tick
LIFT = 0.6  # from a dimension line to its value
SPACE = 0.4  # between a value and a line
SPACE_VALUES = 1.2  # between two values: closer, "71" and "36" read as "7136"
# Shifts of a value under the line from its segment's middle when short segments crowd, sheet mm
SHIFTS = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
LW_DIM = 13
LW_TICK = 35
INK = DARK
HEIGHT_GAP = 5.0  # from the wall to the height dimension line
JOG = 1.5  # a moved height value: the jog from its tick
LEVEL_TIP = 3.0  # from the wall to the level mark's tip
LEVEL_H = 1.4  # level triangle height
LEVEL_ROOM = LEVEL_H + 0.4 + DIM_MM + 0.6  # a level mark above its level, sheet mm
Box = tuple[float, float, float, float]


def axis_x(p_x: float, slot: float) -> float:
    """The axis of a point on the wall, mm: the middle of its own posts in a shared frame."""
    return p_x + slot * POST_PITCH_MM


def chain_rows(e: WallElevation) -> list[list[float]]:
    """The stops of the dimension chains, mm from the left corner: the first row everything on the
    wall (a frame once, by its middle) and the opening edges, the second the whole wall (only if
    the first has more)."""
    length = round(e.length)
    # Stop → its rank: which of close stops stays (merge_stops), the lower the stronger
    ranked: dict[int, int] = {}

    def add(x: float, rank: int) -> None:
        s = round(x)
        if 0 <= s <= length:
            ranked[s] = min(rank, ranked.get(s, rank))

    for s in (0, length):
        add(s, 0)
    for o in e.openings:
        add(o.x0, 1)
        add(o.x1, 1)
    for p in e.points:
        add(p.x, 2)  # the frame's middle: the block centre, not the point's own posts
    if e.board is not None:
        add(e.board.x, 2)
    for x in (*(b.x for b in e.boxes), *(w.x for w in e.water)):
        add(x, 3)
    first = [float(s) for s in merge_stops(ranked)]
    rows = [first]
    if len(first) > 2:
        rows.append([0.0, float(length)])
    return rows


def merge_stops(ranked: dict[int, int]) -> list[int]:
    """The stops, ascending, with no two closer than MIN_STEP_MM: of two such the one of the
    higher rank goes (the later one of the same rank); the corners (rank 0) always stay."""
    stops = sorted(ranked)
    while True:
        close = [
            (a, b)
            for a, b in itertools.pairwise(stops)
            if b - a < MIN_STEP_MM and ranked[a] + ranked[b] > 0  # not both corners
        ]
        if not close:
            return stops
        a, b = close[0]
        stops.remove(a if ranked[a] > ranked[b] else b)


def chains_height(rows: int) -> float:
    """Room under the floor line for the chains, sheet mm."""
    return rows * CHAIN_GAP + EXT_OVER


def draw_chains(pen: Pen, rows: Sequence[Sequence[float]], x_of: Callable[[float], float],
                floor: float) -> list[Box]:  # fmt: skip
    """The chains under the floor line at sheet height floor; x_of: sheet x of a wall mm.
    Returns the boxes of the values."""
    deepest: dict[float, int] = {}
    for k, row in enumerate(rows):
        for s in row:
            deepest[s] = k
    ext = {s: floor - (k + 1) * CHAIN_GAP - EXT_OVER for s, k in deepest.items()}
    for s, bottom in ext.items():
        x = x_of(s)
        pen.line(Vec(x, floor - EXT_GAP), Vec(x, bottom), LW_DIM, INK)
    placed: list[Box] = []
    for k, row in enumerate(rows):
        y = floor - (k + 1) * CHAIN_GAP
        xs = [x_of(s) for s in row]
        pen.line(Vec(xs[0] - TICK_HALF, y), Vec(xs[-1] + TICK_HALF, y), LW_DIM, INK)
        for x in xs:
            pen.line(Vec(x - TICK_HALF, y - TICK_HALF), Vec(x + TICK_HALF, y + TICK_HALF),
                     LW_TICK, INK)  # fmt: skip
        crossing = [(x_of(s), bottom) for s, bottom in ext.items()]
        last = len(row) - 2
        for k, ((a, b), (xa, xb)) in enumerate(zip(_pairs(row), _pairs(xs), strict=True)):
            value = f"{b - a:.0f}"
            box = _value_box(value, xa, xb, y, (k == 0, k == last), crossing, placed)
            placed.append(box)
            pen.label(value, Vec((box[0] + box[2]) / 2, box[1]), DIM_MM,
                      align=TextEntityAlignment.BOTTOM_CENTER, color=INK)  # fmt: skip
    return placed


def _pairs(xs: Sequence[float]) -> list[tuple[float, float]]:
    return list(itertools.pairwise(xs))


def _value_box(
    value: str,
    xa: float,
    xb: float,
    y: float,
    ends: tuple[bool, bool],
    crossing: Sequence[tuple[float, float]],
    placed: Sequence[Box],
) -> Box:
    """Where the value of the segment xa–xb on the dimension line at y goes: over the line
    between the ticks; else under the line (one tier, then two), never inside a neighbouring
    segment, where it would read as that one's; past the chain's end only for its first or last
    segment (ends); short segments side by side push their values aside under the line
    (SHIFTS). The first place crossing no extension line but the segment's own ends and
    keeping SPACE_VALUES from every value placed before."""
    w, h = text_width(value, DIM_MM), DIM_MM
    mid = (xa + xb) / 2
    up = y + LIFT
    down = y - EXT_OVER - 0.3 - h
    lower = down - h - SPACE
    out = TICK_HALF + SPACE
    options: list[Box] = [
        (mid - w / 2, up, mid + w / 2, up + h),
        (mid - w / 2, down, mid + w / 2, down + h),
        (mid - w / 2, lower, mid + w / 2, lower + h),
    ]
    if ends[1]:
        options.append((xb + out, up, xb + out + w, up + h))
    if ends[0]:
        options.append((xa - out - w, up, xa - out, up + h))
    for d in SHIFTS:  # short segments side by side: under the line, a little aside
        for tier in (down, lower):
            options += [(mid + c - w / 2, tier, mid + c + w / 2, tier + h) for c in (d, -d)]

    def fits(b: Box, k: int) -> bool:
        if k == 0 and w + 2 * SPACE > xb - xa:
            return False
        for x, bottom in crossing:
            if b[0] + 0.05 < x < b[2] - 0.05 and bottom < b[3]:
                return False
        room = (b[0] - SPACE_VALUES, b[1], b[2] + SPACE_VALUES, b[3])
        return not any(_hit(room, p) for p in placed)

    return next((b for k, b in enumerate(options) if fits(b, k)), options[1])


def heights_width(values: Sequence[str]) -> float:
    """Room right of the wall for the heights, sheet mm."""
    longest = max((text_width(v, DIM_MM) for v in values), default=0.0)
    return HEIGHT_GAP + JOG + 0.6 + longest


def draw_heights(
    pen: Pen,
    values: Sequence[tuple[float, str]],
    right: float,
    floor: float,
    scale: float,
    top: float,
) -> list[Box]:
    """The heights right of the wall (right: its sheet x): values are (mm from the floor, text),
    ascending; top is the sheet y the values stay under. Returns the boxes of the values."""
    if not values:
        return []
    x = right + HEIGHT_GAP
    ys = [floor + v / scale for v, _ in values]
    pen.line(Vec(x, floor), Vec(x, ys[-1] + TICK_HALF), LW_DIM, INK)
    h = DIM_MM
    places = spread(ys, h + SPACE, floor - h / 2, top)
    out: list[Box] = []
    for (_, s), want, place in zip(values, ys, places, strict=True):
        pen.line(Vec(right + EXT_GAP, want), Vec(x + EXT_OVER, want), LW_DIM, INK)
        pen.line(Vec(x - TICK_HALF, want - TICK_HALF), Vec(x + TICK_HALF, want + TICK_HALF),
                 LW_TICK, INK)  # fmt: skip
        tx = x + JOG + 0.6
        if abs(place - want) > 0.05:
            pen.line(Vec(x + EXT_OVER, want), Vec(x + JOG, place), LW_DIM, INK)
        pen.label(s, Vec(tx, place), h, color=INK)
        out.append((tx, place - h / 2, tx + text_width(s, h), place + h / 2))
    return out


def level_text(mm: float) -> str:
    """A level in metres as on a drawing: 0 → "±0,000", 2950 → "+2,950"."""
    if round(mm) == 0:
        return "±0,000"
    sign = "+" if mm > 0 else "−"
    return f"{sign}{abs(mm) / 1000:.3f}".replace(".", ",")


def levels_width(texts: Sequence[str]) -> float:
    """Room left of the wall for the level marks, sheet mm."""
    longest = max((text_width(t, DIM_MM) for t in texts), default=0.0)
    return LEVEL_TIP + 1.0 + longest + 0.6


def draw_levels(pen: Pen, levels: Sequence[tuple[float, str]], left: float) -> list[Box]:
    """Level marks left of the wall (left: its sheet x), each (sheet y, text): a short line out of
    the wall, a triangle with its tip on it, a shelf and the value over the shelf. Returns the
    boxes of the values."""
    out: list[Box] = []
    tip = left - LEVEL_TIP
    for y, s in levels:
        w = text_width(s, DIM_MM)
        shelf = y + LEVEL_H
        pen.line(Vec(left - EXT_GAP / 2, y), Vec(tip - LEVEL_H, y), LW_DIM, INK)
        pen.line(Vec(tip, y), Vec(tip - LEVEL_H, shelf), LW_DIM, INK)
        pen.line(Vec(tip, y), Vec(tip + LEVEL_H, shelf), LW_DIM, INK)
        pen.line(Vec(tip + LEVEL_H, shelf), Vec(tip - LEVEL_H - w - 0.4, shelf), LW_DIM, INK)
        x0 = tip - LEVEL_H - w - 0.2
        pen.label(s, Vec(x0, shelf + 0.4 + DIM_MM / 2), DIM_MM, color=INK)
        out.append((x0, shelf + 0.4, x0 + w, shelf + 0.4 + DIM_MM))
    return out


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
