"""A ceiling view in parts: a room whose ceiling does not fit one sheet of its room file at the
working scale is drawn on two sheets (more only if needed), each a part of the room cut by a cut
line across it (sheets/room_files.py chooses when and on what paper; drawing/ceilings.py draws a
part as it draws the whole view).

A part keeps the whole room's outline, origin and size: its offsets are counted from the same
walls (CeilingView.span), so the installer joins the parts by the figures. Its window is the
strip of the room it shows; the lines are cut by the room with its walls and the window, and the
boxes, the line ends, the fixing rows and the wall drops are those in the window. The cut lines
are lettered "А–А", "Б–Б" in order, each on the edges of both parts it divides.

Where a cut goes (cut_options): across the longer side of the room, near the middle of the strip
the parts share, where the fewest lines cross it; a line running along the cut close to it, a box
or a line end on it costs more, as such a line would be split along its length and a box drawn
on two sheets.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import replace

from shapely.geometry import LineString
from shapely.geometry import box as shape_box

from floorplan_engine.electrical.ceilings import MIN_PIECE_MM, CeilingView, CeilingWall, Cut
from floorplan_engine.electrical.fixing_layout import FixingRow, WallDrop
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec

CUT_LETTERS = "АБВГДЕЖИКЛМН"  # the cut lines in order, as on a drawing (no Ё, З, Й, О)
CUT_STEP_MM = 50.0  # cut positions are tried this far apart, model mm
CUT_SPREAD = 0.2  # a cut may move off its even place by this share of a part's length
NEAR_MM = 150.0  # a lane along the cut, a box or a line end this close is "on" it, model mm
ALONG_COST = 3  # a lane along the cut costs as many crossings
SPOT_COST = 4  # a box or a line end on the cut
MAX_OPTIONS = 6  # cut sets tried per axis, the cheapest first
Window = tuple[float, float, float, float]


def view_part(
    view: CeilingView, wiring: Wiring, window: Window, cuts: Sequence[Cut], part: int, parts: int
) -> CeilingView:
    """The part of view in window (model mm): the lines that cross the room with its walls in it,
    its boxes and line ends, its walls clipped to it; the outline, origin and offsets' walls of
    the whole room."""
    area = shape_box(*window)
    clip = view.clip.intersection(area)
    runs = {r.id: r for r in wiring.runs}
    shown = tuple(
        rid
        for rid in view.runs
        if len(runs[rid].path) > 1
        and LineString([p.as_tuple() for p in runs[rid].path]).intersection(clip).length
        >= MIN_PIECE_MM
    )
    return replace(
        view,
        clip=clip,
        walls=tuple(w for w in (_clipped(w, window) for w in view.walls) if w is not None),
        runs=shown,
        boxes=tuple(b for b in view.boxes if _inside(b.at, window)),
        ends=tuple(e for e in view.ends if _inside(e.at, window)),
        window=window,
        cuts=tuple(cuts),
        part=part,
        parts=parts,
    )


def part_rows(rows: Sequence[FixingRow], view: CeilingView) -> tuple[FixingRow, ...]:
    """The fixing rows of a part: each with its spots in the window and its axis cut by it; a row
    with nothing in the window is left out. The whole view keeps them as they are."""
    if view.window is None:
        return tuple(rows)
    area = shape_box(*view.window)
    out: list[FixingRow] = []
    for row in rows:
        spots = tuple(s for s in row.spots if _inside(s.at, view.window))
        guide: list[tuple[Vec, Vec]] = []
        for a, b in row.guide:
            piece = LineString([a.as_tuple(), b.as_tuple()]).intersection(area)
            if isinstance(piece, LineString) and piece.length >= MIN_PIECE_MM:
                guide.append((Vec(*piece.coords[0]), Vec(*piece.coords[-1])))
        if spots or guide:
            out.append(replace(row, spots=spots, guide=tuple(guide)))
    return tuple(out)


def part_drops(drops: Sequence[WallDrop], view: CeilingView) -> tuple[WallDrop, ...]:
    """The wall drops in the window of a part (all of them on the whole view)."""
    if view.window is None:
        return tuple(drops)
    return tuple(d for d in drops if _inside(d.at, view.window))


def split_view(
    view: CeilingView, wiring: Wiring, axis: str, at: Sequence[float]
) -> list[CeilingView]:
    """The parts of view cut by the lines axis = each of at (ascending), in order from the left
    (axis "x") or from the top (axis "y", as the sheet reads)."""
    x0, y0, x1, y1 = view.clip.bounds
    lo, hi = (x0, x1) if axis == "x" else (y0, y1)
    edges = [lo, *at, hi]
    n = len(edges) - 1

    def order(i: int) -> int:  # the reading order of the i-th span from the low end
        return i if axis == "x" else n - 1 - i

    out: list[CeilingView | None] = [None] * n
    for i, (a, b) in enumerate(itertools.pairwise(edges)):
        window = (a, y0, b, y1) if axis == "x" else (x0, a, x1, b)
        cuts: list[Cut] = []
        for j, c in enumerate(at):
            if c not in (a, b):
                continue
            # Cut j lies between the spans j and j + 1 from the low end; lettered in reading order
            near, far = order(j), order(j + 1)
            letter = CUT_LETTERS[min(near, far) % len(CUT_LETTERS)]
            other = far if order(i) == near else near
            cuts.append(Cut(axis, c, letter, other + 1))
        out[order(i)] = view_part(view, wiring, window, cuts, order(i) + 1, n)
    return [v for v in out if v is not None]


def cut_options(
    view: CeilingView, wiring: Wiring, paths: Sequence[Sequence[Vec]], axis: str, parts: int
) -> list[tuple[float, tuple[float, ...]]]:
    """Cut sets that divide the view into parts along axis ("x": cut lines x = c), the cheapest
    first (at most MAX_OPTIONS): the cost of a set (the sum of cut_cost) and its cut positions,
    ascending. Cut k goes near the even place k/parts of the room, within CUT_SPREAD of a part's
    length, every CUT_STEP_MM; the cheaper position first, then the one nearer the even place."""
    x0, y0, x1, y1 = view.clip.bounds
    lo, hi = (x0, x1) if axis == "x" else (y0, y1)
    length = (hi - lo) / parts
    choices: list[list[tuple[float, float]]] = []
    for k in range(1, parts):
        even = lo + length * k
        steps = int(length * CUT_SPREAD // CUT_STEP_MM)
        spots = [even + CUT_STEP_MM * s for s in range(-steps, steps + 1)]
        ranked = sorted(
            ((cut_cost(view, wiring, paths, axis, c), c) for c in spots),
            key=lambda t: (t[0], abs(t[1] - even), t[1]),
        )
        choices.append(ranked[:MAX_OPTIONS])
    sets = [
        (sum(cost for cost, _ in combo), tuple(round(c) for _, c in combo))
        for combo in itertools.product(*choices)
    ]
    sets.sort(key=lambda t: (t[0], t[1]))
    return [(float(cost), at) for cost, at in sets[:MAX_OPTIONS]]


def cut_cost(
    view: CeilingView, wiring: Wiring, paths: Sequence[Sequence[Vec]], axis: str, at: float
) -> float:
    """What a cut line axis = at costs: a lane crossing it in the room 1, a lane running along it
    within NEAR_MM ALONG_COST, a box or a line end within NEAR_MM SPOT_COST."""
    inner = view.inner
    x0, y0, x1, y1 = view.clip.bounds
    line = LineString([(at, y0), (at, y1)] if axis == "x" else [(x0, at), (x1, at)])
    cut = line.intersection(inner)
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    cost = 0.0
    for rid in view.runs:
        lane = paths[index[rid]]
        for a, b in itertools.pairwise(lane):
            piece = LineString([a.as_tuple(), b.as_tuple()])
            if piece.length < MIN_PIECE_MM or not piece.intersects(inner):
                continue
            ca, cb = (a.x, b.x) if axis == "x" else (a.y, b.y)
            if abs(ca - cb) < MIN_PIECE_MM:  # along the cut
                if abs(ca - at) <= NEAR_MM and piece.intersection(inner).length >= MIN_PIECE_MM:
                    cost += ALONG_COST
            elif piece.intersects(cut):
                cost += 1
    for p in [*(b.at for b in view.boxes), *(e.at for e in view.ends)]:
        if abs((p.x if axis == "x" else p.y) - at) <= NEAR_MM:
            cost += SPOT_COST
    return cost


def _inside(p: Vec, window: Window) -> bool:
    x0, y0, x1, y1 = window
    return x0 <= p.x <= x1 and y0 <= p.y <= y1


def _clipped(wall: CeilingWall, window: Window) -> CeilingWall | None:
    """The wall's inner face in the window (its code goes to the middle of what is shown); None if
    it is not there."""
    face = LineString([wall.start.as_tuple(), wall.end.as_tuple()])
    piece = face.intersection(shape_box(*window))
    if not isinstance(piece, LineString) or piece.length < MIN_PIECE_MM:
        return None
    a, b = Vec(*piece.coords[0]), Vec(*piece.coords[-1])
    # Keep the walk direction: the outward normal depends on it
    if (b - a).dot(wall.end - wall.start) < 0:
        a, b = b, a
    return replace(wall, start=a, end=b)
