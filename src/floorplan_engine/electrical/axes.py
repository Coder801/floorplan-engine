"""Ceiling routes along the room axes: the wire path "axes" (decision 2026-12-18,
docs/wiring-variants.md). Fewer lines on the ceiling instead of the shortest cable.

- a drop is where a cable comes down from the ceiling to a wall point of a group (beside an
  opening, where Context.drop puts it), and the panel and the low-voltage cabinet; internet and
  TV lines keep their rules (apart from power) and have no axes; drops of one wall line closer
  than MERGE_MM to each other along it make one cluster (chained);
- each cluster has an axis: a line from its middle drop (the lower median along the wall)
  square to the wall, across the room to the opposite wall (Axis);
- the box line is one of the axes: the one most other axes cross; of equal ones the nearest to
  the centre of the room, then by the drop's x and y (_box_line). All the room's boxes of a
  ceiling route stand beside it (place_line_box), not on it;
- the lanes of the room are the box line, the axes square to it, strips by the walls on the
  first row of free cells (STRIP_OFFSET from the wall face): one over the span of each cluster of
  several drops, and for a cluster whose axis is parallel to the box line (it would never cross
  it), from the cluster along its wall to the box line instead of its own axis; and an entry from
  the middle of each door and opening square into the room up to the nearest lane line
  (RoomAxes.lanes, doors; none where a lane line already reaches the door), so a cable from the
  panel comes in through the door onto the axes; an axis that ends at a drillable wall lets a
  route through it as before (a pass through a wall costs what it did);
- the route search makes a ceiling cell of such a room off the lanes cost OFF_LANE_COST more
  (route_search.Lanes): a cable goes along the box line to its axis and down the axis to the
  drop even when that is longer, and leaves the lanes only where they do not reach (a door, a
  room the axes do not join up), so there is always a route. Lines to ceiling lights and from
  light to light are routed as before (wiring_routes);
- a box stands BOX_ROWS grid steps beside the box line, off every lane, nearest to the centre of
  its points along the line, in the row of a box near it by a small shift (decision 2026-12-21,
  boxes.pick_in_line); all its cables leave it from one side, towards the line, through
  one lead (RoomAxes.lead, box_leads.one_side), and there go along the line both ways.

An open-plan room whose zones split its floor (rooms[].zones, model/zones.room_floors) has axes per
zone, cut by the zone's outline (decision 2026-12-09: a box stands in the zone of its points):
the drops, the box line, the door entries and the box spots of a zone are its own. The zones are
joined over their border, where no wall stands (decision 2026-12-20, join_zones): a lane line of one
zone that reaches the border goes on into the next one up to its nearest lane, as a door entry.

Ledges (decision 2026-12-20, route_bands.ledge: a short wall inside one room, solid) get lanes
round them (round_ledges): along both faces and round the free end, so the cables of its two sides
meet round its end and do not go through another room to stay on the lanes.

Only walls along the plan axes make axes: a drop on a slanted wall has none and is reached off
the lanes, at their cost.

Jogs at the ends (decision 2026-12-21, settle_path): the search runs on cell centres, so a route
to a point off them (a socket at x=5550 by a 5580 column) whose last piece runs off the lanes (a
lone drop whose strip a vent block breaks) had a short sideways step just before the wall. After
snap_path the jog at each end is slid back as without axes (route_grid.slide_jog), but only over
pieces off the lane lines (on_lane): what is not on an axis does not stay on a grid column, and
what is on one stays on its line and in its bundle.

Steps in the middle (decision 2026-12-21, align_path): a piece off the lanes that continues a lane
piece through a step of at most a grid step (it ran on a grid column where the line has no lanes:
the panel's room, which Context.lane_rooms leaves out for the panel's lines on purpose, a room
without axes, by a box) is put onto the lane's line, the lane's line going on back over it. Not
an end piece (the point, the box, the panel stay put), not closer than CLEARANCE to a wall, not
along an internet or TV line closer than APART (wiring_routes.align_runs, after they are routed);
the search and its costs stay as they were.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace

import shapely
import shapely.ops
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.boxes import (
    LINE_UP_REACH,
    box_apart,
    box_square,
    in_line,
    pick_in_line,
)
from floorplan_engine.electrical.route_bands import room_area
from floorplan_engine.electrical.route_grid import (
    CLEARANCE,
    OVER_REACH,
    STEP,
    Grid,
    foreign_spots,
    is_ortho,
    settle_ends,
    simplify,
)
from floorplan_engine.electrical.route_search import Lanes
from floorplan_engine.model.geometry import RoomGeometry, Vec
from floorplan_engine.model.schema import OpeningType

MERGE_MM = 500.0  # mm: drops of one wall this close along it share one axis
BOX_ROWS = (2, 3, 4)  # grid steps from the box line to a box, nearest first
LANE_HALF = STEP / 2 + 1.0  # mm: a cell this close to a lane line is on the lane
# mm from the wall face: the middle of the first row of free cells by a wall (CLEARANCE to one
# step further), where a strip runs
STRIP_OFFSET = CLEARANCE + STEP / 2
REACH = 100_000.0  # mm: an axis is cut from a ray this long by the room outline


@dataclass(frozen=True)
class Drop:
    """Where a cable comes down from the ceiling: the wall face spot and the way into the room."""

    pos: Vec
    inward: Vec


@dataclass(frozen=True)
class Axis:
    """A cluster of drops of one wall line and its axis: from the wall face at the middle drop
    across the room, square to the wall."""

    drops: tuple[Drop, ...]
    start: Vec
    end: Vec

    @property
    def horizontal(self) -> bool:
        return abs(self.end.y - self.start.y) <= abs(self.end.x - self.start.x)

    def line(self) -> LineString:
        return LineString([self.start.as_tuple(), self.end.as_tuple()])


@dataclass(frozen=True)
class RoomAxes:
    """The axes of one room: the box line, the axes kept as lanes (square to it), the strips by
    the walls, and their bands for the route search."""

    room: str
    area: Polygon
    box_line: Axis
    axes: tuple[Axis, ...]  # square to the box line
    # Along a wall, on the first row of free cells by it (STRIP_OFFSET from the wall face)
    strips: tuple[tuple[Vec, Vec], ...]
    lanes: tuple[Polygon, ...]
    # From the middle of each door and opening into the room up to the nearest lane line
    doors: tuple[tuple[Vec, Vec], ...] = ()
    zone: str = ""  # the zone of an open-plan room (rooms[].zones) these axes are of; "" — room

    def lines(self) -> list[tuple[Vec, Vec]]:
        """The lane lines: the box line, the axes square to it, the strips and the door entries."""
        lines = [(a.start, a.end) for a in (self.box_line, *self.axes)]
        return lines + list(self.strips) + list(self.doors)

    def along(self, p: Vec) -> float:
        """Position of p along the box line from its start."""
        b = self.box_line
        d = b.end - b.start
        return (p - b.start).dot(d * (1 / d.length()))

    def across(self, p: Vec) -> float:
        """Signed distance of p from the box line."""
        b = self.box_line
        d = b.end - b.start
        return d.cross(p - b.start) / d.length()

    def lead(self, node: Vec) -> Vec:
        """End of the lead from a box at node towards the box line: on the line, square to it."""
        b = self.box_line
        d = b.end - b.start
        return b.start + d * ((node - b.start).dot(d) / d.dot(d))


def room_axes(
    g: RoomGeometry,
    drops: Sequence[Drop],
    floor: Sequence[Vec] | None = None,
    zone: str = "",
    walls: Collection[str] | None = None,
) -> RoomAxes | None:
    """The axes of the room, or of its zone (floor: the zone's outline, model/zones.room_floors;
    walls: the zone's walls, whose doors get an entry), from its drops; None without a drop on a
    wall along the plan axes."""
    area = room_area(g)
    if floor is not None:
        area = area.intersection(Polygon([v.as_tuple() for v in floor]))
    if not isinstance(area, Polygon):
        area = max(getattr(area, "geoms", [area]), key=lambda p: p.area)
    clusters = _clusters([d for d in drops if _square(d.inward)])
    axes = [a for c in clusters if (a := _axis(area, c)) is not None]
    if not axes:
        return None
    line = _box_line(axes, area)
    across = [a for a in axes if a is not line and a.horizontal != line.horizontal]
    level = line.start.y if line.horizontal else line.start.x
    strips: list[tuple[Vec, Vec]] = []
    for a in axes:
        ts = [_t(d) for d in a.drops]
        lo, hi = min(ts), max(ts)
        if a is not line and a.horizontal == line.horizontal:
            lo, hi = min(lo, level), max(hi, level)  # along the wall to the box line
        if hi - lo > 1e-6:
            strips.append(_strip(a.drops[0], lo, hi))
    lines = [(a.start, a.end) for a in (line, *across)] + strips
    doors = _entries(g, area, lines, walls)
    bands = [_clip(area, _band(a, b)) for a, b in [*lines, *doors]]
    lanes = tuple(b for b in bands if b is not None and not b.is_empty)
    return RoomAxes(g.room.id, area, line, tuple(across), tuple(strips), lanes, doors, zone)


def _entries(
    g: RoomGeometry,
    area: Polygon,
    lines: Sequence[tuple[Vec, Vec]],
    walls: Collection[str] | None = None,
) -> tuple[tuple[Vec, Vec], ...]:
    """A lane from the middle of each door and opening square into the room up to the nearest
    lane line (across the room if it meets none): a cable comes in through the door onto the
    axes, not through a wall from the lanes' ends."""
    out: list[tuple[Vec, Vec]] = []
    net = shapely.unary_union([LineString([a.as_tuple(), b.as_tuple()]) for a, b in lines])
    for o in sorted(g.room.openings, key=lambda o: o.id):
        if o.type is OpeningType.WINDOW or (walls is not None and o.wall not in walls):
            continue
        seg = g.contour.segment(o.wall)
        if not _square(seg.inward):
            continue
        axis = _axis(area, (Drop(seg.point_at(o.offset + o.width / 2), seg.inward),))
        if axis is None or _through(
            seg.point_at(o.offset), seg.point_at(o.offset + o.width), lines
        ):
            continue
        hit = axis.line().intersection(net)
        spots = [Vec(*c) for part in getattr(hit, "geoms", [hit]) for c in part.coords]
        spots = [v for v in spots if (v - axis.start).length() > 1.0]
        end = min(spots, key=lambda v: (v - axis.start).length(), default=axis.end)
        out.append((axis.start, end))
    return tuple(out)


def join_zones(g: RoomGeometry, zones: Sequence[RoomAxes]) -> tuple[RoomAxes, ...]:
    """The zones of one open-plan room joined over their border, where no wall stands (decision
    2026-12-20): a lane line of one zone that reaches the border goes on square into the next zone
    up to its nearest lane line, as a door entry (_entries). So the cables of the panel in the
    corridor go on along the corridor's lane into the living-room zone through the open passage,
    instead of round through a wall or another room."""
    if len(zones) < 2:
        return tuple(zones)
    whole = room_area(g)
    out: list[RoomAxes] = []
    for zone in zones:
        edge = zone.area.boundary.difference(whole.boundary.buffer(1.0))
        if edge.is_empty:
            out.append(zone)
            continue
        own = zone.lines()
        extra: list[tuple[Vec, Vec]] = []
        for other in zones:
            if other is zone:
                continue
            for s, e in other.lines():
                for far, near in ((s, e), (e, s)):
                    d = near - far
                    if d.length() < 1e-6 or not _square(d):
                        continue
                    if edge.distance(Point(near.as_tuple())) > STEP:
                        continue
                    hit = shapely.ops.nearest_points(edge, Point(near.as_tuple()))[0]
                    start = Vec(hit.x, hit.y)
                    if _on_lane(start, own + extra):
                        continue
                    entry = _reach(zone.area, Drop(start, d * (1 / d.length())), own)
                    if entry is not None:
                        extra.append(entry)
        if not extra:
            out.append(zone)
            continue
        bands = [_clip(zone.area, _band(a, b)) for a, b in extra]
        lanes = tuple(b for b in bands if b is not None and not b.is_empty)
        out.append(replace(zone, doors=zone.doors + tuple(extra), lanes=zone.lanes + lanes))
    return tuple(out)


def round_ledges(
    g: RoomGeometry, zones: Sequence[RoomAxes], solid: Sequence[Polygon]
) -> tuple[RoomAxes, ...]:
    """Lanes round the ledges of the room (decision 2026-12-20, route_bands.ledge): a strip along
    each long face of a ledge, STRIP_OFFSET off it, on past its free end, and a line round that
    end from one face strip to the other. So the cables of a ledge's two sides meet round its end
    on lanes and do not go through another room to save the steps off them. Each line goes to the
    zone it lies in most; its band is cut by the room, not the zone."""
    if not zones:
        return tuple(zones)
    whole = room_area(g)
    extra: dict[int, list[tuple[Vec, Vec]]] = {}
    for p in solid:
        if not p.intersects(whole.buffer(1.0)):
            continue
        for a, b in _round(p, whole):
            line = LineString([a.as_tuple(), b.as_tuple()])
            k = max(range(len(zones)), key=lambda i: line.intersection(zones[i].area).length)
            extra.setdefault(k, []).append((a, b))
    out: list[RoomAxes] = []
    for i, zone in enumerate(zones):
        lines = extra.get(i, [])
        bands = [_clip(whole, _band(a, b)) for a, b in lines]
        lanes = tuple(b for b in bands if b is not None and not b.is_empty)
        out.append(replace(zone, doors=zone.doors + tuple(lines), lanes=zone.lanes + lanes))
    return tuple(out)


def _round(p: Polygon, whole: BaseGeometry) -> list[tuple[Vec, Vec]]:
    """The lane lines round one ledge (round_ledges), cut by the room."""
    x0, y0, x1, y1 = p.bounds
    o = STRIP_OFFSET
    if x1 - x0 >= y1 - y0:  # along x: faces below and above, ends left and right
        faces = [((x0 - o, y), (x1 + o, y)) for y in (y0 - o, y1 + o)]
        ends = [((x, y0 - o), (x, y1 + o)) for x in (x0 - o, x1 + o)]
        tips = [(x0 - o, (y0 + y1) / 2), (x1 + o, (y0 + y1) / 2)]
    else:
        faces = [((x, y0 - o), (x, y1 + o)) for x in (x0 - o, x1 + o)]
        ends = [((x0 - o, y), (x1 + o, y)) for y in (y0 - o, y1 + o)]
        tips = [((x0 + x1) / 2, y0 - o), ((x0 + x1) / 2, y1 + o)]
    free = [e for e, t in zip(ends, tips, strict=True) if whole.contains(Point(t))]
    out: list[tuple[Vec, Vec]] = []
    for a, b in [*faces, *free]:
        cut = LineString([a, b]).intersection(whole)
        pieces = [q for q in getattr(cut, "geoms", [cut]) if isinstance(q, LineString) and q.length]
        if pieces:
            q = max(pieces, key=lambda q: q.length)
            out.append((Vec(*q.coords[0]), Vec(*q.coords[-1])))
    return out


def _on_lane(p: Vec, lines: Sequence[tuple[Vec, Vec]]) -> bool:
    """A lane line passes within a grid step of p: no entry is needed there."""
    spot = Point(p.as_tuple())
    return any(
        LineString([a.as_tuple(), b.as_tuple()]).distance(spot) <= STEP
        for a, b in lines
        if (a - b).length() > 1e-6
    )


def _reach(area: Polygon, drop: Drop, lines: Sequence[tuple[Vec, Vec]]) -> tuple[Vec, Vec] | None:
    """From a spot on the room's outline square into it up to the nearest lane line (across the
    room if it meets none); None if the ray has no length inside."""
    axis = _axis(area, (drop,))
    if axis is None:
        return None
    net = shapely.unary_union([LineString([a.as_tuple(), b.as_tuple()]) for a, b in lines])
    hit = axis.line().intersection(net)
    spots = [Vec(*c) for part in getattr(hit, "geoms", [hit]) for c in part.coords]
    spots = [v for v in spots if (v - axis.start).length() > 1.0]
    return axis.start, min(spots, key=lambda v: (v - axis.start).length(), default=axis.end)


def snap_path(
    path: Sequence[Vec],
    axes: Mapping[str, Sequence[RoomAxes]],
    avoid: Sequence[Point] = (),
) -> tuple[Vec, ...]:
    """A route with its pieces along a lane put onto the lane's line (decision 2026-12-18): the
    searches of the panel, of a box and of a room run on grids of their own, a lane is a row of
    cells in each, up to half a step off its line; so the cables of one lane lie on one line and
    make one bundle. A piece is moved if it runs along a lane line closer than LANE_HALF and
    overlaps it by more than a step inside its room; the ends of the route stay where they are
    (a piece at an end moves only if that end is on the line already). Nor does a piece that
    would come closer than OVER_REACH to a point of avoid (decision 2026-12-21: a light of another
    line on the lane line, the search went round it, route_grid.Grid.over)."""
    pts = list(path)
    last = len(pts) - 2
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        horizontal = abs(a.y - b.y) < 1e-6 < abs(a.x - b.x)
        vertical = abs(a.x - b.x) < 1e-6 < abs(a.y - b.y)
        if not (horizontal or vertical):
            continue
        fixed = a.y if horizontal else a.x
        c = _lane_at(a, b, horizontal, axes)
        if c is None or abs(c - fixed) < 1e-6:
            continue
        if (i == 0 and abs(c - fixed) > 1.0) or (i == last and abs(c - fixed) > 1.0):
            continue
        if avoid:
            moved = LineString([(a.x, c), (b.x, c)] if horizontal else [(c, a.y), (c, b.y)])
            if any(moved.distance(s) < OVER_REACH for s in avoid):
                continue
        for k in (i, i + 1):
            pts[k] = Vec(pts[k].x, c) if horizontal else Vec(c, pts[k].y)
    return tuple(simplify(pts))


def settle_path(
    path: Sequence[Vec], axes: Mapping[str, Sequence[RoomAxes]], grid: Grid
) -> tuple[Vec, ...]:
    """A route along the room axes as laid (decision 2026-12-21): its lane pieces put onto the lane
    lines (snap_path; not over another ceiling point of the search, Grid.over_points), then the hook
    at each end taken off and the jog slid back on the route's search grid (route_grid.settle_ends:
    slide_hook, slide_jog) over the pieces off the lane lines only (on_lane). What is not on an axis
    is not kept on a grid column: the piece off the lanes leading to a point off the cell centres
    runs on the point's own line, and the jog disappears when that piece is clear of walls or goes
    to where it meets its lane; a piece on a lane line stays on it, so a point a few cm off a lane
    approached along the lane keeps its step. The steps in the middle of the route are put right
    later, when internet and TV are routed too (align_path)."""
    snapped = snap_path(path, axes, foreign_spots(grid, path))
    if not is_ortho(snapped):
        return snapped

    def fixed(a: Vec, b: Vec) -> bool:
        return on_lane(a, b, axes)

    return tuple(settle_ends(snapped, grid, fixed))


def align_path(
    path: Sequence[Vec],
    axes: Mapping[str, Sequence[RoomAxes]],
    clear: Callable[[Vec, Vec], bool],
) -> tuple[Vec, ...]:
    """A route whose piece off the lanes continues a lane piece through a step of at most a grid
    step, with that piece put onto the lane's line (decision 2026-12-21): the lane's line goes on
    back over the piece, and the step disappears. Such a piece ran on a grid column of a room or
    zone without lanes for the line (the panel's room, Context.lane_rooms, a room without axes, by
    a box), and snap_path moved only the lane piece. The piece is moved when it is not an end
    piece of the route (the point, the box and the panel stay put) and when clear(a, b) holds for
    it on its new line and for the stretch the piece joining it grows by (wiring_routes.align_runs:
    at least CLEARANCE from walls, so it crosses no wall the original did not, and not along an
    internet or TV line closer than APART); the pieces joining it keep their lines, so a piece on
    another lane stays on it. Steps between two lane pieces or two pieces off the lanes stay, as
    do those whose move is not clear. Only after the search: its costs are as they were.
    Deterministic: from the start of the route, one step at a time."""
    pts = list(simplify(path))
    if not is_ortho(pts):
        return tuple(path)

    def on(a: Vec, b: Vec) -> bool:
        return on_lane(a, b, axes)

    moved, changed = False, True
    while changed:
        changed = False
        for i in range(1, len(pts) - 2):
            step = lane_step(pts, i, on)
            if step is None:
                continue
            j, k, shift = step
            if not all(clear(u, v) for u, v in moved_pieces(pts, i, step)):
                continue
            pts[j], pts[k] = pts[j] + shift, pts[k] + shift
            pts = simplify(pts)
            moved = changed = True
            break
    return tuple(pts) if moved else tuple(path)


def lane_step(
    pts: Sequence[Vec], i: int, on: Callable[[Vec, Vec], bool]
) -> tuple[int, int, Vec] | None:
    """The step pts[i]–pts[i + 1] between two pieces going the same way, one on a lane line (on)
    and the other off it, at most a grid step long: the indices of the off-lane piece's points
    and the shift that puts it onto the lane's line (align_path); None otherwise, or when the
    off-lane piece is an end piece of the route."""
    a, b, c, d = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
    ab, jog, cd = b - a, c - b, d - c
    if (
        not (_square(ab) and _square(jog) and _square(cd))
        or min(ab.length(), jog.length(), cd.length()) < 1e-6
    ):
        return None
    if abs(ab.cross(cd)) > 1e-6 or ab.dot(cd) <= 0 or abs(ab.dot(jog)) > 1e-6:
        return None
    if jog.length() > STEP + 1e-6:
        return None
    first, second = on(a, b), on(c, d)
    if first == second:
        return None
    if second:  # the piece before the step goes onto the line of the one after it
        return None if i - 1 == 0 else (i - 1, i, jog)
    return None if i + 2 == len(pts) - 1 else (i + 1, i + 2, jog * -1)


def moved_pieces(pts: Sequence[Vec], i: int, step: tuple[int, int, Vec]) -> list[tuple[Vec, Vec]]:
    """The new stretches of a route when the off-lane piece of the step at i (lane_step) is put
    onto the lane's line: the piece on its new line and, if the piece joining it on the far side
    grows, the stretch it grows by."""
    j, k, shift = step
    outer, near = (j - 1, j) if j < i else (k + 1, k)
    moved = pts[near] + shift
    grows = (moved - pts[outer]).length() > (pts[near] - pts[outer]).length()
    return [(pts[j] + shift, pts[k] + shift), *([(pts[near], moved)] if grows else [])]


def on_lane(a: Vec, b: Vec, axes: Mapping[str, Sequence[RoomAxes]]) -> bool:
    """The piece a–b of a route lies on a lane line of the room axes (within a millimetre, where
    snap_path put it) overlapping it by more than a millimetre: a stretch the jog at a route's end
    is not slid over (decision 2026-12-21, route_grid.slide_jog fixed), so the cables of a lane
    stay on its line and in its bundle. A piece in a lane band but not put onto its line (too
    short, snap_path) is not on the lane."""
    horizontal = abs(a.y - b.y) < 1e-6 < abs(a.x - b.x)
    vertical = abs(a.x - b.x) < 1e-6 < abs(a.y - b.y)
    if not (horizontal or vertical):
        return False
    fixed = a.y if horizontal else a.x
    p_lo, p_hi = sorted((a.x, b.x) if horizontal else (a.y, b.y))
    for ax in (ax for room in sorted(axes) for ax in axes[room]):
        for s, e in ax.lines():
            if (abs(s.y - e.y) < 1e-6) != horizontal or (s - e).length() < 1e-6:
                continue
            if abs((s.y if horizontal else s.x) - fixed) > 1.0:
                continue
            lo, hi = sorted((s.x, e.x) if horizontal else (s.y, e.y))
            if min(hi, p_hi) - max(lo, p_lo) > 1.0:
                return True
    return False


def _lane_at(
    a: Vec, b: Vec, horizontal: bool, axes: Mapping[str, Sequence[RoomAxes]]
) -> float | None:
    """The coordinate of the lane line the piece a–b runs along, if any (snap_path)."""
    piece = LineString([a.as_tuple(), b.as_tuple()])
    for ax in (ax for room in sorted(axes) for ax in axes[room]):
        if piece.intersection(ax.area).length <= STEP:
            continue
        for s, e in ax.lines():
            if (abs(s.y - e.y) < 1e-6) != horizontal or (s - e).length() < 1e-6:
                continue
            c = s.y if horizontal else s.x
            if abs(c - (a.y if horizontal else a.x)) > LANE_HALF:
                continue
            lo, hi = sorted((s.x, e.x) if horizontal else (s.y, e.y))
            p_lo, p_hi = sorted((a.x, b.x) if horizontal else (a.y, b.y))
            if min(hi, p_hi) - max(lo, p_lo) > STEP:
                return c
    return None


def all_lanes(axes: Mapping[str, Sequence[RoomAxes]]) -> Lanes | None:
    """The lanes of every room (zone) with axes, for the route search; None without any."""
    every = [ax for r in sorted(axes) for ax in axes[r]]
    if not every:
        return None
    return Lanes(tuple(ax.area for ax in every), tuple(b for ax in every for b in ax.lanes))


def place_line_box(
    g: RoomGeometry,
    ax: RoomAxes,
    targets: Sequence[Vec],
    taken: Sequence[Vec],
    depth: float,
    avoid: BaseGeometry | None = None,
    clear: float = 0.0,
    points: Sequence[Vec] = (),
) -> Anchor | None:
    """A box spot beside the box line (decision 2026-12-18): a free cell BOX_ROWS steps from it
    (nearest row first), within the line's length, off every lane by clear (the box square), at
    least BOX_SPACING from the boxes taken and off avoid, its lead to the line (where all its
    cables leave it, box_leads.axis_leads) not over one of the ceiling points (closer than
    OVER_REACH, decision 2026-12-21); of equal rows the one nearest to the
    centre of the targets along the line, then nearest to that centre, then by x and y. A cell
    in line with a box of the zone taken near it is taken by a small shift (boxes.pick_in_line,
    decision 2026-12-21): in its row on the same side of the line first, else on one plan axis
    with it, so the boxes of a room stand in a row, not diagonally. None when no cell is so."""
    if not targets:
        return None
    mid = Vec(sum(t.x for t in targets) / len(targets), sum(t.y for t in targets) / len(targets))
    at = ax.along(mid)
    length = (ax.box_line.end - ax.box_line.start).length()
    lanes = shapely.unary_union(list(ax.lanes)).buffer(clear)
    keep_off = lanes if avoid is None else shapely.unary_union([lanes, avoid])
    shapely.prepare(keep_off)
    mine = [t for t in taken if ax.area.contains(Point(t.x, t.y))]
    sides = [ax.across(t) for t in mine]  # signed: a row on the same side of the line
    spots: list[tuple[tuple[float, ...], Vec]] = []
    for p in Grid.of(room_area(g)).free_points():
        if not ax.area.contains(Point(p.x, p.y)):  # in its zone
            continue
        rows = round(abs(ax.across(p)) / STEP)
        along = ax.along(p)
        if rows not in BOX_ROWS or not 0.0 <= along <= length:
            continue
        if not all(box_apart(p, t) for t in taken):
            continue
        if box_square(Anchor(p, None, None, depth), depth).intersects(keep_off):
            continue
        lead = LineString([p.as_tuple(), ax.lead(p).as_tuple()])
        if any(lead.distance(Point(q.x, q.y)) < OVER_REACH for q in points):
            continue
        key = (
            float(BOX_ROWS.index(rows)),
            round(abs(along - at) / STEP),
            round((p - mid).length(), 3),
            p.x,
            p.y,
        )
        spots.append((key, p))

    def rank(p: Vec) -> int:
        """0: in the row of a box near it, on the same side of the line; 1: on one plan axis with
        it; 2: neither."""
        side = ax.across(p)
        if any(abs(side - s) < 1.0 and _near(p, t) for s, t in zip(sides, mine, strict=True)):
            return 0
        return 1 if in_line(p, mine) else 2

    found = pick_in_line(spots, rank)
    return None if found is None else Anchor(found, None, None, depth)


def _near(p: Vec, t: Vec) -> bool:
    """Boxes close enough to stand in a row (boxes.LINE_UP_REACH, Manhattan)."""
    return abs(p.x - t.x) + abs(p.y - t.y) <= LINE_UP_REACH


def _square(v: Vec) -> bool:
    """Along a plan axis."""
    return abs(v.x) < 1e-6 or abs(v.y) < 1e-6


def _t(d: Drop) -> float:
    """Position of a drop along its wall: y on a vertical wall, x on a horizontal one."""
    return d.pos.y if abs(d.inward.x) > 0.5 else d.pos.x


def _wall_key(d: Drop) -> tuple[int, int, float]:
    """The wall line of a drop: its inward direction and the wall face coordinate."""
    face = d.pos.x if abs(d.inward.x) > 0.5 else d.pos.y
    return round(d.inward.x), round(d.inward.y), round(face)


def _clusters(drops: Sequence[Drop]) -> list[tuple[Drop, ...]]:
    """Drops of one wall line chained by MERGE_MM along it, in a fixed order."""
    by_wall: dict[tuple[int, int, float], list[Drop]] = {}
    for d in drops:
        by_wall.setdefault(_wall_key(d), []).append(d)
    out: list[tuple[Drop, ...]] = []
    for key in sorted(by_wall):
        row = sorted(by_wall[key], key=lambda d: (_t(d), d.pos.x, d.pos.y))
        part = [row[0]]
        for d in row[1:]:
            if _t(d) - _t(part[-1]) <= MERGE_MM:
                part.append(d)
            else:
                out.append(tuple(part))
                part = [d]
        out.append(tuple(part))
    return out


def _axis(area: Polygon, drops: tuple[Drop, ...]) -> Axis | None:
    """The axis of a cluster: from its middle drop across the room, the piece of the ray inside
    the room from that drop; None if it has no length."""
    mid = drops[(len(drops) - 1) // 2]
    ray = LineString([mid.pos.as_tuple(), (mid.pos + mid.inward * REACH).as_tuple()])
    cut = ray.intersection(area)
    pieces = [g for g in getattr(cut, "geoms", [cut]) if isinstance(g, LineString) and g.length]
    start = Point(mid.pos.as_tuple())
    near = [g for g in pieces if g.distance(start) < 1.0]
    if not near:
        return None
    coords = list(near[0].coords)
    a, b = Vec(*coords[0]), Vec(*coords[-1])
    if (a - mid.pos).length() > (b - mid.pos).length():
        a, b = b, a
    return Axis(drops, a, b)


def _box_line(axes: Sequence[Axis], area: Polygon) -> Axis:
    """The axis most other axes cross; of equal ones the nearest to the centre of the room, then
    by the start's x and y."""
    c = area.centroid

    def key(a: Axis) -> tuple[float, float, float, float]:
        crossed = sum(
            1
            for b in axes
            if b is not a and b.horizontal != a.horizontal and b.line().intersects(a.line())
        )
        return (-crossed, round(a.line().distance(c), 3), a.start.x, a.start.y)

    return min(axes, key=key)


def _strip(d: Drop, lo: float, hi: float) -> tuple[Vec, Vec]:
    """A strip along the wall of drop d from lo to hi (wall coordinates), STRIP_OFFSET from the
    wall face."""
    face = d.pos + d.inward * STRIP_OFFSET
    if abs(d.inward.x) > 0.5:  # a vertical wall
        return Vec(face.x, lo), Vec(face.x, hi)
    return Vec(lo, face.y), Vec(hi, face.y)


def _through(a: Vec, b: Vec, lines: Sequence[tuple[Vec, Vec]]) -> bool:
    """A lane line reaches the door span a–b (within a grid step of it): the door needs no entry
    of its own."""
    span = LineString([a.as_tuple(), b.as_tuple()])
    return any(
        LineString([s.as_tuple(), e.as_tuple()]).distance(span) <= STEP
        for s, e in lines
        if (s - e).length() > 1e-6
    )


def _band(a: Vec, b: Vec) -> Polygon:
    """A lane line as a band of the grid cells on it."""
    lo_x, hi_x = sorted((a.x, b.x))
    lo_y, hi_y = sorted((a.y, b.y))
    return box(lo_x - LANE_HALF, lo_y - LANE_HALF, hi_x + LANE_HALF, hi_y + LANE_HALF)


def _clip(area: BaseGeometry, band: Polygon) -> Polygon | None:
    """The band inside the room; the biggest piece if it falls apart."""
    cut = band.intersection(area)
    pieces = [g for g in getattr(cut, "geoms", [cut]) if isinstance(g, Polygon)]
    return max(pieces, key=lambda p: p.area) if pieces else None
