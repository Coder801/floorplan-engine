"""Line marks on a ceiling view (drawing/ceilings.py; decision 2026-12-23: the view reads like a
working drawing, the installer finds every cable without the viewer).

- A cable where it runs alone: its mark "QF3 3×1,5" (wiring_marks.mark_text, as on the wiring
  sheet) along the line, over it, on its longest stretch in the room where no other cable runs
  beside it; the next stretch if that one has no free room. One mark per line and view.
- A bundle (two or more cables side by side, a stack on one pad too): a stroke across all its
  lanes and a leader to a shelf; on the shelf the bundle's cables one under another in the order
  of their lanes (top to bottom, left to right on the view), "QF3 3×1,5 / QF11 3×2,5". One
  leader per bundle stretch with the same cables: where the set changes, a new one (the pieces
  of bundles.Bundle; pieces with the same set that meet at a turn are one stretch). Biggest
  bundles first.

Every label goes only where it is free of the labels and marks placed before it (taken) and off
every line (the cables, the walls, the leaders drawn before); a leader prefers not to cross a
cable. With no free place the label is left out: the line is still the card of its lane in the
viewer and its end label then names its group (ceilings._end_label). Each mark and each shelf
line is part of its line's object (lane_key), on its cable layer, in the wiring ink.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TypeVar

from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.affinity import affine_transform
from shapely.geometry import LineString
from shapely.geometry import box as shape_box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from floorplan_engine.drawing.callouts import reading
from floorplan_engine.drawing.layers import WIRE_INK, add_text, text_width
from floorplan_engine.drawing.wiring_marks import mark_text
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceilings import CeilingView, lane_key
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

MARK_MM = 2.0  # marks and shelf lines, sheet mm (2026-12-23: 1,8 read poorly on A3)
MARK_GAP = 0.6  # from the line to the near edge of its mark
NEAR_MM = 2.2  # a cable this close beside another runs in a bundle with it, sheet mm
SLOTS = (0.5, 0.35, 0.65, 0.2, 0.8)  # spots along a stretch, fractions of its length
STROKE_OUT = 0.9  # the stroke across a bundle goes this far past its outer lanes
LEADS = (3.0, 5.0, 8.0, 12.0, 17.0, 23.0)  # leader runs, each way, sheet mm
LEAD_TIERS = (8.0, 17.0, 23.0)  # leaders up to this run are tried before longer ones
SHELF_PAD = 0.6  # shelf past its text either side
LINE_STEP = MARK_MM * 1.45  # shelf lines one under another
SHELF_GAP = 0.6  # from the shelf to its lowest line
MIN_BUNDLE_MM = 3.0  # a bundle piece shorter than this on the sheet takes no leader
LW_LEADER = 18
_TOL = 1.0  # model mm
Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm
At = Callable[[Vec], Vec]  # model mm → sheet mm
Tagged = list[tuple[DXFGraphic, str]]
_T = TypeVar("_T")


@dataclass
class Board:
    """What is on the view so far: boxes labels keep off (taken) and lines they keep off; the
    frame (the room with its walls on the sheet) they stay in."""

    taken: list[Box]
    lines: BaseGeometry
    frame: Box
    drawn: list[BaseGeometry] = field(default_factory=list)

    def add_line(self, line: BaseGeometry) -> None:
        self.drawn.append(line)
        self.lines = unary_union([self.lines, line])

    def free(self, box: Box, strict: bool = True) -> bool:
        if not _within(box, self.frame) or any(_hit(box, t) for t in self.taken):
            return False
        return not (strict and self.lines.intersects(shape_box(*box)))


@dataclass(frozen=True)
class Stretch:
    """A bundle stretch with one set of cables: its pieces (sheet start and end, axis "h"/"v")
    and the cables' line numbers in the wiring."""

    runs: frozenset[int]
    pieces: tuple[tuple[Bundle, Vec, Vec], ...]  # the bundle piece and its part in the room


def draw_line_marks(
    psp: Paperspace,
    at: At,
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    cable_layers: Mapping[str, str],
    leader_layer: str,
    board: Board,
    language: Language,
    big: Collection[frozenset[int]] = (),
) -> tuple[Tagged, set[str]]:
    """The marks of the lines running alone and the leaders of the bundles; the bundles of the
    sets in big take a bundle mark instead (ceiling_bundles.py), their cables count as marked;
    returns the primitives with the line objects they belong to and the lines that got a
    mark."""
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[rid] for rid in view.runs]
    o, ex, ey = at(Vec(0, 0)), at(Vec(1, 0)), at(Vec(0, 1))  # at is affine: model → sheet
    matrix = [ex.x - o.x, ey.x - o.x, ex.y - o.y, ey.y - o.y, o.x, o.y]
    inner = affine_transform(view.inner, matrix)
    lanes = {k: _lane(at, paths[k], inner) for k in here}
    out: Tagged = []
    marked: set[str] = set()
    for k in here:
        others = [lanes[j] for j in here if j != k and not lanes[j].is_empty]
        text = mark_text(wiring.runs[k])
        rid = wiring.runs[k].id
        layer = cable_layers.get(rid, leader_layer)
        for c, d in _alone_spots(lanes[k], others, text):
            box = _text_box(c, d, text)
            if board.free(box):
                board.taken.append(box)
                start = len(psp)
                angle = _angle(d)
                add_text(psp, text, c, MARK_MM, layer, angle, color=WIRE_INK, scale=1.0)
                out += [(psp[j], lane_key(view, rid)) for j in range(start, len(psp))]
                marked.add(rid)
                break
    alone = set(marked)
    covered: list[Stretch] = []
    for stretch in stretches(view, bundles, at, here):
        if stretch.runs in big:  # a bundle mark "Ж1" instead (ceiling_bundles.py)
            covered.append(stretch)
            marked |= {wiring.runs[k].id for k in stretch.runs}
            continue
        if any(_follows(stretch, t, wiring, alone) for t in covered):
            covered.append(stretch)
            continue
        drawn, runs = _draw_leader(
            psp, at, view, wiring, paths, stretch, cable_layers, leader_layer, board, language
        )
        if drawn:
            covered.append(stretch)
        out += drawn
        marked |= runs
    return out, marked


def _follows(s: Stretch, t: Stretch, wiring: Wiring, alone: set[str]) -> bool:
    """Stretch s needs no leader of its own: it goes on from t (they meet), with t's cables
    but some that leave it there, and each of those is marked where it runs alone, so the
    change reads on the drawing (2026-12-23: a leader at every cable that peels off buried the
    view)."""
    if not s.runs < t.runs:
        return False
    if not all(wiring.runs[k].id in alone for k in t.runs - s.runs):
        return False
    ends = [e for b, _, _ in s.pieces for e in _ends(b)]
    return any((e - f).length() <= _TOL * 5 for b, _, _ in t.pieces for f in _ends(b) for e in ends)


def stretches(
    view: CeilingView, bundles: Sequence[Bundle], at: At, here: Sequence[int]
) -> list[Stretch]:
    """The bundle stretches of the view: the pieces of two or more cables in the room, pieces
    with the same cables that meet (at a turn) joined; most cables first, then longest."""
    inner = view.inner
    on_view = set(here)
    pieces: list[tuple[Bundle, Vec, Vec]] = []
    for b in bundles:
        runs = set(b.runs)
        if len(runs) < 2 or not runs <= on_view:
            continue
        a, z = _ends(b)
        part = _longest(LineString([a.as_tuple(), z.as_tuple()]).intersection(inner))
        if part is None:
            continue
        p, q = (Vec(*part.coords[0]), Vec(*part.coords[-1]))
        if (at(q) - at(p)).length() < MIN_BUNDLE_MM:
            continue
        pieces.append((b, p, q))
    groups: list[list[tuple[Bundle, Vec, Vec]]] = []
    for piece in pieces:
        joined = [g for g in groups if _meets(g, piece)]
        merged = [piece, *(p for g in joined for p in g)]
        groups = [g for g in groups if g not in joined] + [merged]
    out = [
        Stretch(
            frozenset(g[0][0].runs),
            tuple(sorted(g, key=lambda t: (-(t[2] - t[1]).length(), t[1].x, t[1].y))),
        )
        for g in groups
    ]
    out.sort(key=lambda s: (-len(s.runs), -sum((q - p).length() for _, p, q in s.pieces),
                            sorted(s.runs)))  # fmt: skip
    return out


def _meets(group: Sequence[tuple[Bundle, Vec, Vec]], piece: tuple[Bundle, Vec, Vec]) -> bool:
    b = piece[0]
    if any(set(g[0].runs) != set(b.runs) for g in group):
        return False
    ends = _ends(b)
    return any((e - f).length() <= _TOL * 5 for g in group for e in _ends(g[0]) for f in ends)


def _ends(b: Bundle) -> tuple[Vec, Vec]:
    """The route ends of a bundle piece, model mm."""
    if b.axis == "h":
        return Vec(b.lo, b.fixed), Vec(b.hi, b.fixed)
    return Vec(b.fixed, b.lo), Vec(b.fixed, b.hi)


def _draw_leader(
    psp: Paperspace,
    at: At,
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    stretch: Stretch,
    cable_layers: Mapping[str, str],
    leader_layer: str,
    board: Board,
    language: Language,
) -> tuple[Tagged, set[str]]:
    """The leader of one bundle stretch at the first free place, shorter leaders first: a
    short one (up to the first of LEAD_TIERS) strictly (the leader crosses no line), then over
    cables (a short leader over a cable reads better than a long one around it); a longer one
    only strictly, nearer first; over cables only when nothing else is free (2026-12-23: long
    diagonals across the room crossed other cables); none free — no leader."""
    options = _leader_options(at, wiring, paths, stretch, language)
    options.sort(key=lambda o: _run_of(o[2]))  # stable: the spots keep their order
    short = LEAD_TIERS[0]
    tiers: list[tuple[float, float, bool]] = [(0.0, short, True), (0.0, short, False)]
    nearer = short
    for reach in LEAD_TIERS[1:]:
        tiers.append((nearer, reach, True))
        nearer = reach
    tiers.append((short, LEAD_TIERS[-1], False))
    for nearer, reach, strict in tiers:
        for lanes, stroke, lead, shelf, box in options:
            if not nearer < _run_of(lead) <= reach + 1e-6:
                continue
            if not board.free(box):
                continue
            leader = LineString([lead[0].as_tuple(), lead[1].as_tuple()])
            if any(leader.intersects(shape_box(*t)) for t in board.taken):
                continue
            if strict and board.lines.intersects(leader):
                continue
            drawn = _put_leader(
                psp, view, wiring, lanes, stroke, lead, shelf, box, cable_layers, leader_layer,
                board, language,
            )  # fmt: skip
            return drawn, {wiring.runs[k].id for k in lanes}
    return [], set()


Option = tuple[list[int], tuple[Vec, Vec], tuple[Vec, Vec], tuple[Vec, Vec], Box]


def _run_of(lead: tuple[Vec, Vec]) -> float:
    """How far a 45° leader runs each way, sheet mm."""
    return abs(lead[1].x - lead[0].x)


def _leader_options(
    at: At,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    stretch: Stretch,
    language: Language,
) -> list[Option]:
    """Where a leader may go: at spots along the stretch's pieces, longest first; the stroke
    across the lanes, a 45° leader from its end on either side, either way, nearer first, and the
    shelf on from the leader's end. Each: the cables in lane order, the stroke, the leader, the
    shelf and the box of the shelf text."""
    out: list[Option] = []
    for b, p, q in stretch.pieces:
        for t in SLOTS:
            m = p + (q - p) * t
            crosses = lane_crosses(b, m, paths)
            if crosses is None:
                continue
            lanes = lane_order(b, crosses)
            texts = [t for t, _ in shelf_lines(wiring, lanes, language)]
            lo, hi = min(c for _, c in crosses), max(c for _, c in crosses)
            if b.axis == "h":
                a, z = at(Vec(m.x, lo)), at(Vec(m.x, hi))
                ends = [(z + Vec(0, STROKE_OUT), Vec(0, 1)), (a - Vec(0, STROKE_OUT), Vec(0, -1))]
            else:
                a, z = at(Vec(lo, m.y)), at(Vec(hi, m.y))
                ends = [(z + Vec(STROKE_OUT, 0), Vec(1, 0)), (a - Vec(STROKE_OUT, 0), Vec(-1, 0))]
            stroke = (ends[1][0], ends[0][0])
            width = max(text_width(s, MARK_MM) for s in texts) + 2 * SHELF_PAD
            height = SHELF_GAP + len(texts) * LINE_STEP
            for lead in LEADS:
                for e, out_dir in ends:
                    for side in (1.0, -1.0):
                        d = Vec(side, out_dir.y) if b.axis == "h" else Vec(out_dir.x, side)
                        s = e + d * lead
                        w = width if d.x > 0 else -width
                        shelf = (s, s + Vec(w, 0))
                        x0, x1 = sorted((s.x, s.x + w))
                        box = (x0, s.y, x1, s.y + height)
                        out.append((lanes, stroke, (e, s), shelf, box))
    return out


def lane_order(b: Bundle, crosses: Sequence[tuple[int, float]]) -> list[int]:
    """The cables of a bundle piece in reading order: top to bottom on a piece along x, left to
    right along y (crosses: lane_crosses)."""
    sign = -1.0 if b.axis == "h" else 1.0
    return [k for k, _ in sorted(crosses, key=lambda kc: (sign * kc[1], kc[0]))]


def stretch_lanes(stretch: Stretch, paths: Sequence[Sequence[Vec]]) -> list[int]:
    """The cables of a stretch in reading order where it is first found (its longest piece, the
    spots along it); without a lane found, in the order of the wiring."""
    for b, p, q in stretch.pieces:
        for t in SLOTS:
            crosses = lane_crosses(b, p + (q - p) * t, paths)
            if crosses is not None:
                return lane_order(b, crosses)
    return sorted(stretch.runs)


def lane_crosses(
    b: Bundle, m: Vec, paths: Sequence[Sequence[Vec]]
) -> list[tuple[int, float]] | None:
    """Where each cable of the bundle piece lies across it at m (model mm): line number and its
    lane's coordinate across; None if a lane is not found there (a jog)."""
    out: list[tuple[int, float]] = []
    lo, hi = b.band
    for k in dict.fromkeys(b.runs):
        found = None
        for a, z in itertools.pairwise(paths[k]):
            if b.axis == "h" and abs(a.y - z.y) <= _TOL:
                inside = min(a.x, z.x) - _TOL <= m.x <= max(a.x, z.x) + _TOL
                if inside and b.fixed + lo - _TOL <= a.y <= b.fixed + hi + _TOL:
                    found = a.y
            elif b.axis == "v" and abs(a.x - z.x) <= _TOL:
                inside = min(a.y, z.y) - _TOL <= m.y <= max(a.y, z.y) + _TOL
                if inside and b.fixed + lo - _TOL <= a.x <= b.fixed + hi + _TOL:
                    found = a.x
            if found is not None:
                break
        if found is None:
            return None
        out.append((k, found))
    return out


def _put_leader(
    psp: Paperspace,
    view: CeilingView,
    wiring: Wiring,
    lanes: Sequence[int],
    stroke: tuple[Vec, Vec],
    lead: tuple[Vec, Vec],
    shelf: tuple[Vec, Vec],
    box: Box,
    cable_layers: Mapping[str, str],
    leader_layer: str,
    board: Board,
    language: Language,
) -> Tagged:
    attribs = {
        "layer": leader_layer,
        "lineweight": LW_LEADER,
        "true_color": WIRE_INK,
        "linetype": "Continuous",
    }
    for a, b in (stroke, lead, shelf):
        psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=attribs)
        board.add_line(LineString([a.as_tuple(), b.as_tuple()]))
    board.taken.append(box)
    out: Tagged = []
    x = box[0] + SHELF_PAD
    left = TextEntityAlignment.MIDDLE_LEFT
    for n, (s, k) in enumerate(shelf_lines(wiring, lanes, language)):
        run = wiring.runs[k]
        y = box[3] - (n + 0.5) * LINE_STEP
        start = len(psp)
        layer = cable_layers.get(run.id, leader_layer)
        add_text(psp, s, Vec(x, y), MARK_MM, layer, align=left, color=WIRE_INK, scale=1.0)
        out += [(psp[j], lane_key(view, run.id)) for j in range(start, len(psp))]
    return out


def shelf_lines(wiring: Wiring, lanes: Sequence[int], language: Language) -> list[tuple[str, int]]:
    """The lines of a shelf in lane order: the mark of each cable; cables with the same mark one
    after another as one line, "QF3 3×1,5 — 3 шт."; each with the first of its cables."""
    return fold_marks([(mark_text(wiring.runs[k]), k) for k in lanes], language)


def fold_marks(items: Sequence[tuple[str, _T]], language: Language) -> list[tuple[str, _T]]:
    """Marks in order, the same ones one after another folded into one line, "QF3 3×1,5 — 3
    шт.", each with the first of its items (a shelf of the ceiling and of the wall elevations)."""
    out: list[tuple[str, _T, int]] = []  # mark, first item, how many
    for s, item in items:
        if out and out[-1][0] == s:
            out[-1] = (s, out[-1][1], out[-1][2] + 1)
        else:
            out.append((s, item, 1))
    return [(tr("ceiling_count", language, mark=s, n=n) if n > 1 else s, k) for s, k, n in out]


def _lane(at: At, path: Sequence[Vec], inner: BaseGeometry) -> BaseGeometry:
    """A lane on the sheet, straight (not rounded), in the room."""
    if len(path) < 2:
        return LineString()
    line = LineString([at(p).as_tuple() for p in path])
    return line.intersection(inner)


def _alone_spots(lane: BaseGeometry, others: Sequence[BaseGeometry], text: str) -> list[Spot]:
    """Spots for a mark beside the lane where no other cable runs within NEAR_MM: on straight
    pieces long enough for it, longest first, over the line before under it."""
    if lane.is_empty:
        return []
    near = unary_union(others).buffer(NEAR_MM) if others else None
    alone = lane.difference(near) if near is not None else lane
    width = text_width(text, MARK_MM)
    pieces: list[tuple[float, Vec, Vec]] = []
    for part in _parts(alone):
        for a, b in itertools.pairwise(part.coords):
            u, v = Vec(*a), Vec(*b)
            length = (v - u).length()
            if length >= width + 2 * MARK_GAP:
                pieces.append((length, u, v))
    pieces.sort(key=lambda t: (-t[0], t[1].x, t[1].y))
    out: list[Spot] = []
    for length, u, v in pieces:
        d, up = reading((v - u) * (1 / length))
        span = length - width - 2 * MARK_GAP
        for t in SLOTS:
            c = u + (v - u) * 0.5 + (v - u) * ((t - 0.5) * span / length)
            for side in (1.0, -1.0):
                out.append((c + up * (side * (MARK_GAP + MARK_MM / 2)), d))
    return out


Spot = tuple[Vec, Vec]  # text centre and reading direction, sheet mm


def _text_box(c: Vec, d: Vec, text: str) -> Box:
    """The box a text along d centred at c covers."""
    hw, hh = text_width(text, MARK_MM) / 2, MARK_MM / 2
    up = d.left()
    pts = [c + d * (sx * hw) + up * (sy * hh) for sx in (-1, 1) for sy in (-1, 1)]
    return (min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts),
            max(p.y for p in pts))  # fmt: skip


def _angle(d: Vec) -> float:
    return math.degrees(math.atan2(d.y, d.x))


def _longest(geom: BaseGeometry) -> LineString | None:
    parts = _parts(geom)
    return max(parts, key=lambda g: g.length) if parts else None


def _parts(geom: object) -> list[LineString]:
    if isinstance(geom, LineString):
        return [geom] if not geom.is_empty and geom.length > 0 else []
    parts = getattr(geom, "geoms", ())
    return [g for p in parts for g in _parts(p)]


def _within(a: Box, b: Box) -> bool:
    return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
