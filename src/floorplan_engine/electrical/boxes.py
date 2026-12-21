"""Where a junction box goes: on the ceiling, at the centre of its points, at least
routing.CLEARANCE from walls (place_ceiling_box); for floor routes, on a wall (step BOX_STEP,
at least BOX_CLEARANCE from corners, place_box). Branch reach along the route
(branch_reach), box size by number of lines (box_size), splitting points into zones
(split_points, split_weighted; as few as the cap allows, merge_zones), moving a box after an
edit in the viewer (moved_anchor). A box
keeps off the lines that do not go into it (decision 2026-11-17): the placing functions take
`avoid`, the lanes of the other lines, and skip spots whose square (box_square) touches them. A
box of a wet room stands outside by its door: on the ceiling of the dry room (decision 2026-12-14,
place_ceiling_door_box), for a floor route on the wall with the door (decision 2026-12-11,
place_door_box)."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.route_bands import room_area
from floorplan_engine.electrical.route_grid import CLEARANCE, Grid
from floorplan_engine.electrical.route_search import End
from floorplan_engine.electrical.routing import Router
from floorplan_engine.model.geometry import RoomGeometry, Vec, WallSegment
from floorplan_engine.model.scale import sheet

BOX_STEP = 100.0  # mm: step for trying box spots along the wall
BOX_CLEARANCE = 150.0  # mm: from a corner and from an opening to the box
# mm: boxes of different groups in a room are at least this far apart along x or y (box_apart):
# in a row 200 mm apart, never diagonally next to each other (decision 2026-12-22: a cable out
# of one ran by the other's square)
BOX_SPACING = 200.0
# mm (Manhattan): boxes of a room this close stand in a row, not diagonally (decision 2026-12-21)
LINE_UP_REACH = 1200.0
LINE_UP_SHIFT = 500.0  # mm (Manhattan): a box is put in a row by a shift this small at most
BOX_SIZE_MM = 5.5  # box square side, sheet mm: "К123" at BOX_TEXT_MM fits inside (2026-11-28)
# Box sizes and how many lines (entries) to bring into each, at the low end of common
# practice (decision 2026-10-25); 190×140 only as a last resort
# The key is for the price list (junction_box.100x100), the name for the estimate and hints
BOX_SIZES: tuple[tuple[str, int], ...] = (("80", 3), ("100x100", 6), ("150x110", 8))
BOX_LARGE = ("190x140", 10)
BOX_ORDER = (*(k for k, _ in BOX_SIZES), BOX_LARGE[0])
BOX_TITLES = {"80": "80×80", "100x100": "100×100", "150x110": "150×110", "190x140": "190×140"}
# Outer size of the box, mm (width, height; every box is square-cornered, decision 2026-11-28):
# the viewer draws the box of the joint illustration in these proportions
BOX_MM = {"80": (80, 80), "100x100": (100, 100), "150x110": (150, 110), "190x140": (190, 140)}
BOX_BRANCHES = BOX_SIZES[-1][1] - 1  # branches per box: one line is the feed from the panel
# Ceiling spots whose branches are at most this fraction longer than the shortest count as
# equal; among them the box goes closest to the centre of its points
CENTER_SLACK = 0.1


def box_center(a: Anchor, size: float) -> Vec:
    """Centre of the box square of side size: on a wall half a side into the room."""
    return a.pos if a.inward is None else a.pos + a.inward * (size / 2)


def box_square(a: Anchor, size: float) -> Polygon:
    """The box square as drawn on the wiring sheet, model mm: along its wall (on the ceiling,
    along the axes)."""
    across, along = (a.inward, a.wall_dir) if a.inward is not None else (Vec(0, 1), Vec(1, 0))
    assert along is not None
    c, half = box_center(a, size), size / 2
    return Polygon(
        [
            (c + along * sx * half + across * sy * half).as_tuple()
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]
    )


def _clear(a: Anchor, avoid: BaseGeometry | None) -> bool:
    """The box square at a does not touch avoid (other lines' lanes)."""
    return avoid is None or not box_square(a, sheet(BOX_SIZE_MM)).intersects(avoid)


def _manhattan(a: Vec, b: Vec) -> float:
    return abs(a.x - b.x) + abs(a.y - b.y)


def box_apart(a: Vec, b: Vec) -> bool:
    """Two box spots far enough apart: BOX_SPACING along x or along y (decision 2026-12-22), so
    two boxes 100 mm apart on both axes, diagonally next to each other, are not."""
    return max(abs(a.x - b.x), abs(a.y - b.y)) >= BOX_SPACING - 1e-6


def in_line(p: Vec, others: Sequence[Vec]) -> bool:
    """p stands on one plan axis with one of the other boxes near it (same x or same y, at most
    LINE_UP_REACH away, decision 2026-12-21): boxes side by side in a row, not diagonally."""
    return any(
        (abs(p.x - t.x) < 1.0 or abs(p.y - t.y) < 1.0) and _manhattan(p, t) <= LINE_UP_REACH
        for t in others
    )


def pick_in_line(
    spots: Sequence[tuple[tuple[float, ...], Vec]], rank: Callable[[Vec], int]
) -> Vec | None:
    """The spot a box takes (decision 2026-12-21): the best by key, or of the spots at most
    LINE_UP_SHIFT from it (Manhattan) the one in line with a box near it, rank(p) < 2 (lower
    first), then by key: a small shift so two boxes do not stand diagonally, never away from
    the points. None when there are no spots."""
    if not spots:
        return None
    _, best = min(spots, key=lambda s: s[0])
    near = [(rank(p), k, p) for k, p in spots if _manhattan(p, best) <= LINE_UP_SHIFT]
    lined = [(r, k, p) for r, k, p in near if r < 2]
    return min(lined, key=lambda s: (s[0], s[1]))[2] if lined else best


def anchor_end(a: Anchor) -> End:
    return End(a.node, a.wall_is_vertical)


def _box_candidates(g: RoomGeometry, depth: float) -> list[Anchor]:
    out: list[Anchor] = []
    for seg in g.contour.segments:
        out += _wall_spots(g, seg, (), depth)
    return out


def _wall_spots(
    g: RoomGeometry, seg: WallSegment, keep_off: Sequence[tuple[float, float]], depth: float
) -> list[Anchor]:
    """Box spots on a wall every BOX_STEP, at least BOX_CLEARANCE from its corners, its openings
    and the spans keep_off (mm from the wall start)."""
    spans = [(o.offset, o.offset + o.width) for o in g.room.openings if o.wall == seg.id]
    spans += keep_off
    out: list[Anchor] = []
    offset = BOX_CLEARANCE
    while offset <= seg.length - BOX_CLEARANCE:
        if all(not (a - BOX_CLEARANCE < offset < b + BOX_CLEARANCE) for a, b in spans):
            out.append(Anchor(seg.point_at(offset), seg.inward, seg.direction, depth))
        offset += BOX_STEP
    return out


# Cost of branches from a box spot to its points: sum of route paths around walls
Reach = Callable[[Vec], float]


def branch_reach(g: RoomGeometry, targets: Sequence[Anchor], any_angle: bool = False) -> Reach:
    """Sum of paths from the spot to the points along the route inside the room (with turns), not in
    a straight line: a box will not end up behind a partition from its points."""
    area = room_area(g)
    routers = [Router(area, anchor_end(t), any_angle) for t in targets]
    return lambda p: sum(r.cost(p) for r in routers)


def place_box(
    g: RoomGeometry,
    board: Router,
    reach: Reach,
    taken: Sequence[Vec],
    avoid: BaseGeometry | None = None,
) -> Anchor | None:
    """Wall spot where the path from the panel plus the branches to the points is smallest;
    not on avoid."""
    best: tuple[float, Anchor] | None = None
    for cand in _box_candidates(g, sheet(BOX_SIZE_MM)):
        if not all(box_apart(cand.node, t) for t in taken):
            continue
        if not _clear(cand, avoid):
            continue
        cost = board.cost(cand.node) + reach(cand.node)
        if best is None or cost < best[0] - 1e-6:
            best = (cost, cand)
    return None if best is None else best[1]


def place_door_box(
    g: RoomGeometry,
    seg: WallSegment,
    door: tuple[float, float],
    reach: float,
    taken: Sequence[Vec],
    avoid: BaseGeometry | None = None,
) -> tuple[int, float, Anchor] | None:
    """Box beside the door span on wall seg (mm from the wall start), at most reach from the
    door edge along the walls, at least BOX_CLEARANCE from the door, the other openings and the
    corners and BOX_SPACING from the boxes taken, not on avoid. The wall with the door first
    (rank 0), the walls next to it at its corners only if it has no spot (rank 1); on them the
    spot nearest to the door along the walls (a tie: the wall before the door wall, then nearer
    to the wall start). Returns the rank, the distance from the door edge and the spot."""
    segs = g.contour.segments
    n = len(segs)
    prev, nxt = segs[(seg.index - 1) % n], segs[(seg.index + 1) % n]
    walls: list[
        tuple[int, int, WallSegment, Callable[[float], float], tuple[tuple[float, float], ...]]
    ]
    walls = [(0, 0, seg, lambda x: max(door[0] - x, x - door[1]), (door,))]
    if prev.id != seg.id:  # round the corner at the start of the door wall
        walls.append((1, 0, prev, lambda x: door[0] + prev.length - x, ()))
    if nxt.id not in (seg.id, prev.id):  # round the corner at its end
        walls.append((1, 1, nxt, lambda x: seg.length - door[1] + x, ()))
    best: tuple[tuple[int, float, int, float], Anchor] | None = None
    for rank, side, wall, gap_of, keep_off in walls:
        if best is not None and best[0][0] < rank:
            break  # the door wall has a spot
        for cand in _wall_spots(g, wall, keep_off, sheet(BOX_SIZE_MM)):
            offset = (cand.pos - wall.start).dot(wall.direction)
            gap = gap_of(offset)
            if gap > reach or not all(box_apart(cand.node, t) for t in taken):
                continue
            if not _clear(cand, avoid):
                continue
            key = (rank, gap, side, offset)
            if best is None or key < best[0]:
                best = (key, cand)
    return None if best is None else (best[0][0], best[0][1], best[1])


def place_ceiling_door_box(
    g: RoomGeometry,
    door: tuple[Vec, Vec],
    reach: float,
    targets: Sequence[Vec],
    taken: Sequence[Vec],
    avoid: BaseGeometry | None = None,
) -> tuple[float, Anchor] | None:
    """Ceiling box of a wet room in the dry room by its door (decision 2026-12-14): a spot on the
    ceiling of g (at least CLEARANCE from its walls) at most reach from the door span (its ends on
    the wall of g), BOX_SPACING from the boxes taken, not on avoid; the one nearest to the door,
    of equal ones the shortest way to the points (targets, Manhattan), then by x and y. Returns
    the distance from the door and the spot. A spot in line with a box already by this door (at
    most reach from it) is taken by a small shift (pick_in_line, decision 2026-12-21)."""
    a, b = door
    span = LineString([a.as_tuple(), b.as_tuple()])
    depth = sheet(BOX_SIZE_MM)
    near = [t for t in taken if span.distance(Point(t.x, t.y)) <= reach]
    spots: list[tuple[tuple[float, float, float, float], Vec]] = []
    for p in Grid.of(room_area(g)).free_points():
        gap = span.distance(Point(p.x, p.y))
        if gap > reach or not all(box_apart(p, t) for t in taken):
            continue
        if not _clear(Anchor(p, None, None, depth), avoid):
            continue
        way = round(sum(_manhattan(p, t) for t in targets), 3)
        spots.append(((round(gap, 3), way, p.x, p.y), p))
    found = pick_in_line(spots, lambda p: 0 if in_line(p, near) else 2)
    if found is None:
        return None
    return round(span.distance(Point(found.x, found.y)), 3), Anchor(found, None, None, depth)


def box_size(lines: int) -> str:
    """Box for the number of lines (feed + branches), at the low end of entries; 190×140 only if
    there are more lines than a 150×110 takes (in practice never: the group gets split)."""
    return next((name for name, cap in BOX_SIZES if lines <= cap), BOX_LARGE[0])


def split_points(points: Sequence[Vec], cap: int) -> list[list[int]]:
    """Points split into zones of at most cap each: halving (with the number of zones in mind) along
    the longer axis, so neighbouring points end up in one box."""
    idx = list(range(len(points)))

    def split(part: list[int]) -> list[list[int]]:
        if len(part) <= cap:
            return [part]
        k = math.ceil(len(part) / cap)
        xs = [points[i].x for i in part]
        ys = [points[i].y for i in part]
        axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
        part = sorted(part, key=lambda i: (points[i].x, points[i].y)[axis])
        cut = round(len(part) * (k // 2) / k)
        return split(part[:cut]) + split(part[cut:])

    return split(idx)


def split_weighted(points: Sequence[Vec], weights: Sequence[int], cap: int) -> list[list[int]]:
    """Items split into zones of at most cap in weight (the lines they take in a box): along the
    longer axis, at the widest gap of the cuts that keep the number of zones, else by weight in
    half. An item heavier than cap is a zone of its own (the caller splits it)."""

    def split(part: list[int]) -> list[list[int]]:
        total = sum(weights[i] for i in part)
        if total <= cap or len(part) == 1:
            return [part]
        k = math.ceil(total / cap)
        xs = [points[i].x for i in part]
        ys = [points[i].y for i in part]
        axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
        part = sorted(part, key=lambda i: (points[i].x, points[i].y)[axis])
        coord = [(points[i].x, points[i].y)[axis] for i in part]
        lo, hi = cap * (k // 2), cap * (k - k // 2)
        cuts, run = [], 0
        for c in range(1, len(part)):
            run += weights[part[c - 1]]
            if run <= lo and total - run <= hi:
                cuts.append(c)
        if cuts:  # the widest gap among the cuts that keep the number of zones
            cut = max(cuts, key=lambda c: (coord[c] - coord[c - 1], -c))
        else:  # by weight in half
            goal, run, cut = total * (k // 2) / k, 0, 0
            while cut < len(part) - 1 and run + weights[part[cut]] / 2 < goal:
                run += weights[part[cut]]
                cut += 1
            cut = max(cut, 1)
        return split(part[:cut]) + split(part[cut:])

    return split(list(range(len(points))))


def merge_zones(
    points: Sequence[Vec], weights: Sequence[int], zones: Sequence[Sequence[int]], cap: int
) -> list[list[int]]:
    """As few zones as the cap allows (decision 2026-12-18: as few boxes as possible, a box with
    one branch only when nothing else fits): while two zones together weigh at most cap, the
    two nearest (by the weighted centre of their items) become one; ties by zone order. The
    zones split_weighted cuts by geometry are not always the fewest ([2, 2, 6] at cap 6 gave
    three)."""
    out = [list(z) for z in zones]

    def centre(z: Sequence[int]) -> Vec:
        w = sum(max(weights[i], 1) for i in z)
        x = sum(points[i].x * max(weights[i], 1) for i in z) / w
        y = sum(points[i].y * max(weights[i], 1) for i in z) / w
        return Vec(x, y)

    while True:
        fits = [
            ((centre(out[a]) - centre(out[b])).length(), a, b)
            for a in range(len(out))
            for b in range(a + 1, len(out))
            if sum(weights[i] for i in out[a] + out[b]) <= cap
        ]
        if not fits:
            return out
        _, a, b = min(fits)
        out[a] = sorted(out[a] + out[b])
        del out[b]


def place_ceiling_box(
    g: RoomGeometry,
    reach: Reach,
    targets: Sequence[Anchor],
    taken: Sequence[Vec],
    depth: float,
    avoid: BaseGeometry | None = None,
) -> Anchor | None:
    """Ceiling box: a spot inside the room at least CLEARANCE from walls at the centre of its
    points.
    Among spots whose route branches to the points are at most CENTER_SLACK longer than the
    shortest, take the one closest to the middle of the points: the path from the panel does not
    choose the spot (one feed line does not pull the box towards the panel's wall); a spot in
    line with a box of the room taken is taken by a small shift (pick_in_line, decision
    2026-12-21). Spots whose square touches avoid are left out."""
    spots = [
        (reach(p), p)
        for p in Grid.of(room_area(g)).free_points()
        if all(box_apart(p, t) for t in taken) and _clear(Anchor(p, None, None, depth), avoid)
    ]
    if not spots:
        return None
    limit = min(c for c, _ in spots) * (1 + CENTER_SLACK) + 1e-6
    mid = Vec(
        sum(t.node.x for t in targets) / len(targets),
        sum(t.node.y for t in targets) / len(targets),
    )
    keyed = [(((p - mid).length(), c), p) for c, p in spots if c <= limit]
    best = pick_in_line(keyed, lambda p: 0 if in_line(p, taken) else 2)
    assert best is not None
    return Anchor(best, None, None, depth)


def box_wall(g: RoomGeometry, anchor: Anchor) -> WallSegment | None:
    """Wall the box stands on (symbol); None on the ceiling."""
    if anchor.wall_dir is None:
        return None
    for seg in g.contour.segments:
        v = anchor.pos - seg.start
        along = v.dot(seg.direction)
        if (
            seg.direction.dot(anchor.wall_dir) > 0.99
            and abs(seg.direction.cross(v)) < 1.0
            and -1.0 <= along <= seg.length + 1.0
        ):
            return seg
    return None


def moved_anchor(g: RoomGeometry, anchor: Anchor, at: Vec) -> Anchor | None:
    """New box spot: on a wall, the projection onto its wall, at least BOX_CLEARANCE from corners;
    on the ceiling, a point inside the room, and if it is closer than CLEARANCE to walls, the
    nearest spot at that distance. None if there is no room."""
    if anchor.inward is None:
        area = room_area(g)
        pt = Point(at.x, at.y)
        if not area.contains(pt):
            return None
        inner = area.buffer(-CLEARANCE, join_style="mitre")
        if not inner.is_empty and not inner.contains(pt):
            near = nearest_points(inner, pt)[0]
            at = Vec(near.x, near.y)
        return Anchor(at, None, None, anchor.depth)
    seg = box_wall(g, anchor)
    if seg is None or seg.length < 2 * BOX_CLEARANCE:
        return None
    offset = min(
        max((at - seg.start).dot(seg.direction), BOX_CLEARANCE), seg.length - BOX_CLEARANCE
    )
    return Anchor(seg.point_at(offset), seg.inward, seg.direction, anchor.depth)
