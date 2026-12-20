"""The rulers of a rough-in plate (decision 2026-12-20), on the coordinates layer R-COORD that the
viewer can switch off, with the row binding:

- the wall rulers — where the axes are: outside the room, along its left side the axes of the
  rows along X ("h") at their Y from the bottom wall, along its bottom side the axes of the rows
  along Y ("v") at their X from the left wall; a tick per axis with "1650 · Р3, Р7" (rows on one
  axis share a tick), the values the rows' own offsets (FixingRow.offset, as in the binding and
  out/fixings.csv), the labels spread apart with a jog where ticks are close, as the scales of
  the ceiling views; zero at the wall, "0 · 1.J";
- the chain along a straight row — where the spots are: parallel to its axis on the freer side,
  from the wall (the room's edge) to the first spot, then between spots (FixingRow.chain); every
  spot a tick; a run of equal steps that does not fit between its ticks is written once, "4×600";
  a value that does not fit goes one or two rows further out; one that does not fit there
  either is left out, never over a mark or a label, and the plate says so (RoomPlate.skipped).

Slanted rows have neither: their spots are bound by X and Y in the card and the CSV.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import groupby

from ezdxf.enums import TextEntityAlignment
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.elevations import GREY, JOG, ORD_GAP, TICK, spread
from floorplan_engine.drawing.fixing_plate import (
    CODE_PAD,
    PAD_MM,
    SMALL_MM,
    Band,
    Plate,
    fits,
    label_rect,
)
from floorplan_engine.drawing.layers import R_COORD, WIRE_INK, text_width
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.fixing_layout import FixingRow, RulerTick, ruler_ticks
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language

LW_RULER = 13
LABEL_GAP = 0.5  # from the jog to its label, sheet mm
BAND_EDGE = 0.5  # free sheet beyond the longest label of a wall ruler
ROW_H = SMALL_MM * 1.35  # a ruler label across its line, sheet mm
CHAIN_OFF = PAD_MM / 2 + 0.6  # from a row axis to its chain line: clear of the pad marks
CHAIN_TEXT = 0.3  # from the chain line to its labels
SLASH = 0.5  # half a tick of the chain, along and across (45°)
TEXT_PAD = 0.4  # a value between ticks keeps this clear of each, sheet mm
TIERS = 3  # the value rows of a chain: between its ticks, then further out


def _zero(code: str | None) -> str:
    """The zero of a wall ruler: "0 · 1.J", the wall it is counted from."""
    return f"0 · {code}" if code else "0"


def ruler_band(rows: Sequence[FixingRow], view: CeilingView, language: Language) -> Band:
    """The sheet the wall rulers of a room take, mm: left of it (the "h" rows) and below it (the
    "v" rows); nothing without such rows. The labels of all the room's rows: every fragment of
    the room keeps the same band."""

    def depth(ticks: list[RulerTick], zero: str) -> float:
        if not ticks:
            return 0.0
        longest = max(text_width(s, SMALL_MM) for s in [zero, *(t.label(language) for t in ticks)])
        return TICK + JOG + LABEL_GAP + longest + BAND_EDGE

    return (
        depth(ruler_ticks(rows, "h"), _zero(view.bottom)),
        depth(ruler_ticks(rows, "v"), _zero(view.left)),
    )


def wall_rulers(
    plate: Plate,
    rows: Sequence[FixingRow],
    language: Language,
    height: float,
    taken: list[BaseGeometry],
) -> list[str]:
    """Both wall rulers of the plate's rows (those on this part of the room); height: of the
    plate, sheet mm. The bands are taken: no other label goes there. Returns the rows whose tick
    label had no room (the ticks are drawn all the same)."""
    view, part, at = plate.view, plate.part, plate.at
    o, size = view.origin, view.size
    px0, py0, px1, py1 = part.clip.bounds
    m = plate.margin
    left, bottom = plate.band
    skipped: list[str] = []
    room_key = f"room:{view.room}"
    top = at(Vec(o.x, py1)).y + CODE_PAD
    yb = at(Vec(o.x, py0)).y - CODE_PAD  # the bottom ruler's base line
    if left > 0:
        taken.append(box(m, yb - bottom, m + left, top))
    if bottom > 0:
        taken.append(box(m, -height + m, plate.at(Vec(px1, py0)).x + CODE_PAD, yb))
    placed: list[Polygon] = []

    # The left ruler: the "h" rows at their Y from the bottom wall
    ticks = ruler_ticks(rows, "h")
    if ticks and left > 0:
        xb = m + left
        lo, hi = max(o.y, py0), min(o.y + size.y, py1)
        y_lo, y_hi = at(Vec(o.x, lo)).y, at(Vec(o.x, hi)).y
        plate.key = room_key
        plate.line(Vec(xb, y_lo), Vec(xb, y_hi), R_COORD.name, LW_RULER, WIRE_INK)
        marks = [(0.0, _zero(view.bottom), room_key)] if o.y >= py0 - 1.0 else []
        marks += [(t.value, t.label(language), t.rows[0].key) for t in ticks]
        wanted = [at(Vec(o.x, o.y + v)).y for v, _, _ in marks]
        places = spread(wanted, SMALL_MM + ORD_GAP, y_lo - SMALL_MM, y_hi + SMALL_MM)
        for (_, s, key), want, place in zip(marks, wanted, places, strict=True):
            plate.key = key
            plate.line(Vec(xb, want), Vec(xb - TICK, want), R_COORD.name, LW_RULER, WIRE_INK)
            end = Vec(xb - TICK - JOG, place)
            plate.line(Vec(xb - TICK, want), end, R_COORD.name, LW_RULER, WIRE_INK)
            c = end - Vec(LABEL_GAP, 0.0)
            w = text_width(s, SMALL_MM)
            area = box(c.x - w, c.y - ROW_H / 2, c.x, c.y + ROW_H / 2)
            if area.bounds[0] < 0 or any(area.intersects(p) for p in placed):
                skipped.append(key)
                continue
            align = TextEntityAlignment.MIDDLE_RIGHT
            plate.text(s, c, SMALL_MM, WIRE_INK, align=align, layer=R_COORD.name)
            placed.append(area)
            plate.take(area, taken)

    # The bottom ruler: the "v" rows at their X from the left wall
    ticks = ruler_ticks(rows, "v")
    if ticks and bottom > 0:
        lo, hi = max(o.x, px0), min(o.x + size.x, px1)
        x_lo, x_hi = at(Vec(lo, o.y)).x, at(Vec(hi, o.y)).x
        plate.key = room_key
        plate.line(Vec(x_lo, yb), Vec(x_hi, yb), R_COORD.name, LW_RULER, WIRE_INK)
        marks = [(0.0, _zero(view.left), room_key)] if o.x >= px0 - 1.0 else []
        marks += [(t.value, t.label(language), t.rows[0].key) for t in ticks]
        wanted = [at(Vec(o.x + v, o.y)).x for v, _, _ in marks]
        places = spread(wanted, SMALL_MM + ORD_GAP, x_lo - SMALL_MM, x_hi + SMALL_MM)
        for (_, s, key), want, place in zip(marks, wanted, places, strict=True):
            plate.key = key
            plate.line(Vec(want, yb), Vec(want, yb - TICK), R_COORD.name, LW_RULER, WIRE_INK)
            end = Vec(place, yb - TICK - JOG)
            plate.line(Vec(want, yb - TICK), end, R_COORD.name, LW_RULER, WIRE_INK)
            c = end - Vec(0.0, LABEL_GAP)
            w = text_width(s, SMALL_MM)
            area = box(c.x - ROW_H / 2, c.y - w, c.x + ROW_H / 2, c.y)
            if c.y - w < -height or any(area.intersects(p) for p in placed):
                skipped.append(key)
                continue
            align = TextEntityAlignment.MIDDLE_RIGHT
            plate.text(s, c, SMALL_MM, WIRE_INK, 90.0, align, R_COORD.name)
            placed.append(area)
            plate.take(area, taken)
    plate.key = None
    return skipped


_Label = tuple[str, int, int, bool]  # text, from point, to point, written between its ticks


def _labels(values: Sequence[float], ts: Sequence[float]) -> list[_Label]:
    """The values of a chain on its points ts (sheet mm along the row): the first segment, then
    the gaps; a run of equal gaps that do not all fit between their ticks is written once."""

    def inline(s: str, i: int, j: int) -> bool:
        return text_width(s, SMALL_MM) + 2 * TEXT_PAD <= abs(ts[j] - ts[i])

    first = f"{values[0]:.0f}"
    out: list[_Label] = [(first, 0, 1, inline(first, 0, 1))]
    k = 1
    for v, run in groupby(values[1:]):
        n = len(list(run))
        s = f"{v:.0f}"
        if all(inline(s, i, i + 1) for i in range(k, k + n)):
            out += [(s, i, i + 1, True) for i in range(k, k + n)]
        elif n > 1:
            many = f"{n}×{s}"
            out.append((many, k, k + n, inline(many, k, k + n)))
        else:
            out.append((s, k, k + 1, False))
        k += n
    return out


def chains(
    plate: Plate,
    rows: Sequence[FixingRow],
    region: BaseGeometry,
    taken: list[BaseGeometry],
) -> list[str]:
    """The chain of every straight row of the plate (its spots on this part), the longest rows
    first; region: where the values may stand. Returns the rows with a value left out."""
    skipped: list[str] = []
    for row in sorted(rows, key=lambda r: (-len(r.spots), r.label)):
        if row.axis in ("h", "v") and row.spots and not _chain(plate, row, region, taken):
            skipped.append(row.key)
    return skipped


def _chain(plate: Plate, row: FixingRow, region: BaseGeometry, taken: list[BaseGeometry]) -> bool:
    """One row's chain on the freer side of its axis; False if a value had no room."""
    view, at = plate.view, plate.at
    o = view.origin
    along = Vec(1.0, 0.0) if row.axis == "h" else Vec(0.0, 1.0)
    across = Vec(-along.y, along.x)
    angle = 0.0 if row.axis == "h" else 90.0
    a0 = at(row.spots[0].at)
    base = a0 - along * a0.dot(along)  # the axis through the sheet origin

    # The wall the chain starts from; on a fragment without it, from the fragment's edge (no tick)
    s0 = row.spots[0].at
    start = Vec(o.x, s0.y) if row.axis == "h" else Vec(s0.x, o.y)
    px0, py0, _, _ = plate.part.clip.bounds
    edge = px0 if row.axis == "h" else py0
    broken = start.dot(along) < edge - 1.0
    if broken:
        start = Vec(edge, s0.y) if row.axis == "h" else Vec(s0.x, edge)
    ts = [at(start).dot(along), *(at(s.at).dot(along) for s in row.spots)]
    labels = _labels(row.chain(row.spots), ts)

    def point(t: float, d: float) -> Vec:
        return base + along * t + across * d

    def lay(side: float) -> tuple[list[tuple[str, Vec, Polygon] | None], int]:
        """Where each value goes on this side (None — no room) and how many labels the chain
        line crosses."""
        out: list[tuple[str, Vec, Polygon] | None] = []
        mine: list[BaseGeometry] = []
        for s, i, j, inline in labels:
            mid = (ts[i] + ts[j]) / 2
            # between its ticks: the middle, then slid toward either tick
            free = abs(ts[j] - ts[i]) - text_width(s, SMALL_MM) - 2 * TEXT_PAD
            slides = [0.0, -free / 2, free / 2, -free / 4, free / 4] if inline else [0.0]
            spots = [(tier, slide) for tier in range(TIERS) for slide in slides]
            got = None
            for tier, slide in spots if inline else [(t, 0.0) for t in range(1, TIERS)]:
                d = side * (CHAIN_OFF + CHAIN_TEXT + ROW_H / 2 + tier * (ROW_H + 0.2))
                c = point(mid + slide, d)
                area = label_rect(c, s, SMALL_MM, angle)
                if fits(area, [*taken, *mine], region):
                    got = (s, c, area)
                    mine.append(area)
                    break
            out.append(got)
        d = side * CHAIN_OFF
        line = LineString([point(ts[0], d).as_tuple(), point(ts[-1], d).as_tuple()]).buffer(0.2)
        return out, sum(1 for lb in plate.labels if line.intersects(lb))

    tries = [(side, *lay(side)) for side in (1.0, -1.0)]
    side, placed, _ = min(tries, key=lambda t: (sum(p is None for p in t[1]), t[2]))
    d = side * CHAIN_OFF
    plate.key = row.key
    # the line and ticks grey: they run along the axis, the values in ink
    plate.line(point(ts[0], d), point(ts[-1], d), R_COORD.name, LW_RULER, GREY)
    slash = (along + across) * SLASH
    for k, t in enumerate(ts):
        if k == 0 and broken:
            continue
        c = point(t, d)
        plate.line(c - slash, c + slash, R_COORD.name, LW_RULER, GREY)
    for got in placed:
        if got is not None:
            s, c, area = got
            plate.text(s, c, SMALL_MM, WIRE_INK, angle, layer=R_COORD.name)
            plate.take(area, taken)
    plate.key = None
    return all(p is not None for p in placed)
