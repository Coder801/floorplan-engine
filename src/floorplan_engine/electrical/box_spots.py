"""Where a junction box stands and when it moves.

- with the path "axes" (decision 2026-12-18, axes.py) a box for a ceiling route stands beside
  the box line of its room (in an open-plan room, of the zone of most of its points, inside that
  zone: _zone_axes), off the lanes, nearest to the centre of its points along the line; moved
  off passing lines (clear_boxes) it stays beside the line, in its zone;
- a box for a ceiling route is always on the ceiling, at least routing.CLEARANCE from walls,
  at the centre of its points: among spots where the route branches to the points around
  walls (boxes.branch_reach) are nearly the shortest, the one closest to their middle (decision
  2026-11-01); for a floor group, on a wall at BOX_ABOVE_FLOOR from the floor where the path
  from the panel plus branches is smallest (box_spot);
- a box does not stand on lines that do not go into it (decision 2026-11-17, clear_boxes):
  after routing, a box whose square touches a passing line of its plane (with the bundle lanes
  as on the sheet) moves to the nearest spot by the rule above off those lines, and the lines
  are routed again; a box moved by hand, or with no such spot, stays, with a warning;
- manual edits (wiring.yaml, from the viewer, moved_boxes): a box is put at the given spot (on a
  wall, along its wall, at least BOX_CLEARANCE from corners; on the ceiling, inside the room),
  its lines without a manual route are routed again from the new spot. An edit whose id now
  means another box is not applied (edit_notes);
- the boxes of a wet room stand outside it (decision 2026-12-11, outside_spot, wet_rooms.py), in
  the dry room its door leads to: for a ceiling route on the ceiling of that room by the door, at
  most WET_BOX_REACH from the door span (decision 2026-12-14, boxes.place_ceiling_door_box); for
  a floor route on the wall with the door, else on a wall next to it at its corner, at
  BOX_ABOVE_FLOOR, at most WET_BOX_REACH from the door edge along the walls; off the point
  symbols of that room; a box of their own, not joined with that room's boxes. The box is in that
  room (JunctionBox.room: the sheets, elevations and the estimate show it where it stands), serves
  names the wet room. With no door into a dry room or no spot by it, inside as above (on the
  ceiling of the wet room for a ceiling route), IP44;
- boxes of a room in a row, not diagonally (decision 2026-12-21): a box near another box of its
  room stands on one plan axis with it when that is a small shift from its spot by the rule
  (boxes.pick_in_line); moving boxes off passing lines can part them again, so after it a box in
  line with none of its neighbours is put in line near where it stands, and the lines are routed
  again (_line_up);
- box size is the smallest for the final number of lines (sized, boxes.box_size: the feed, the
  branches, the feeds to the next boxes and the switches behind the door), 190×140 only as a
  last resort.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace

import shapely
from shapely.geometry import LineString, Point, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical import trace
from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.axes import RoomAxes, place_line_box
from floorplan_engine.electrical.boxes import (
    BOX_SIZE_MM,
    LINE_UP_REACH,
    LINE_UP_SHIFT,
    box_size,
    box_square,
    branch_reach,
    in_line,
    moved_anchor,
    place_box,
    place_ceiling_box,
    place_ceiling_door_box,
    place_door_box,
)
from floorplan_engine.electrical.bundles import lane_paths
from floorplan_engine.electrical.route_bands import room_area
from floorplan_engine.electrical.wet_rooms import wet_exits
from floorplan_engine.electrical.wiring_context import Context, Link
from floorplan_engine.electrical.wiring_model import JunctionBox, Route, Run, cable_count
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.schema import ElectricalPoint, WiringEdits
from floorplan_engine.model.zones import place_of

# A box keeps off lines that do not go into it (decision 2026-11-17, clear_boxes): at most this
# many rounds of moving boxes and routing again; a line closer than BOX_LINE_CLEAR_MM on the sheet
# counts as touching
BOX_CLEAR_ROUNDS = 3
BOX_LINE_CLEAR_MM = 0.3
# Tries to put the boxes of a room in a row after moving them off passing lines (_line_up):
# each one routes all lines again
LINE_UP_ROUNDS = 3
# The white box square does not cover point symbols either (2026-11-18): a symbol is kept off as
# its outline (anchors.SYMBOL_DEPTH) widened by POINT_MARK_MM for its number beside it; a wall
# symbol is at least POINT_HALF_MM wide on each side of its axis
POINT_MARK_MM = 1.5
POINT_HALF_MM = 2.0
# mm: the box of a wet room outside stands at most this far from its door: on the ceiling from
# the door span, on a wall (a floor route) from the door edge along the walls
WET_BOX_REACH = 1000.0

Reroute = Callable[[Sequence[JunctionBox], Sequence[Link]], list[Run]]


def box_spot(
    ctx: Context,
    room: str,
    part: Sequence[ElectricalPoint],
    boxes: Sequence[JunctionBox],
    route: Route,
    avoid: BaseGeometry | None = None,
    own: str = "",
) -> Anchor | None:
    """Box spot for the points of a zone: on the ceiling at the centre of the points for a ceiling
    route (with the path "axes", beside the box line of the room: axes.place_line_box), on a
    wall for a floor route; off avoid (other lines, clear_boxes). own is the box being moved:
    its old spot does not count as taken."""
    g = ctx.geoms[room]
    taken = [b.anchor.node for b in boxes if b.room == room and b.id != own]
    targets = [ctx.anchors[p.id] for p in part]
    if not targets:
        return None
    ax = _zone_axes(ctx, room, part) if route == "ceiling" else None
    if ax is not None:  # beside the box line of its zone (decision 2026-12-18, axes.py)
        nodes = [t.node for t in targets]
        size = sheet(BOX_SIZE_MM)
        lights = ctx.over_points("ceiling")  # the lead not over a ceiling point (2026-12-21)
        clear = sheet(BOX_LINE_CLEAR_MM)
        return place_line_box(g, ax, nodes, taken, size, avoid, clear, lights)
    reach = branch_reach(g, targets, ctx.any_angle)
    if route == "floor":
        return place_box(g, ctx.from_source("board", "floor"), reach, taken, avoid)
    return place_ceiling_box(g, reach, targets, taken, sheet(BOX_SIZE_MM), avoid)


def _zone_axes(ctx: Context, room: str, part: Sequence[ElectricalPoint]) -> RoomAxes | None:
    """The axes a box of these points stands by (path "axes"): of the room, or in an open-plan
    room of the zone most of the points are in (model/zones.place_of; a tie — the zone first in
    room.yaml), so the box stays in its zone (decision 2026-12-09); None when that has none."""
    found = ctx.axes.get(room, ())
    if len(found) == 1 and not found[0].zone:
        return found[0]
    votes = Counter(place_of(ctx.plan, p) for p in part)
    order = {ax.zone: k for k, ax in enumerate(found)}
    zone = min(votes, key=lambda z: (-votes[z], order.get(z, len(order)), z))
    return next((ax for ax in found if ax.zone == zone), None)


def outside_spot(
    ctx: Context,
    wet: str,
    part: Sequence[ElectricalPoint],
    boxes: Sequence[JunctionBox],
    route: Route,
    avoid: BaseGeometry | None = None,
    own: str = "",
) -> tuple[str, Anchor] | None:
    """Spot of a box for points of the wet room outside it (decision 2026-12-11), in the dry room
    beyond a door of the wet room (wet_rooms.wet_exits), off avoid and the point symbols of that
    room: for a ceiling route on its ceiling, within WET_BOX_REACH of the door span, nearest to
    the door (decision 2026-12-14, boxes.place_ceiling_door_box); for a floor route on the wall
    with the door, beside it, else on a wall next to it at its corner, within WET_BOX_REACH of the
    door edge along the walls (boxes.place_door_box; a door wall before a wall next to a door).
    Of several doors, the shortest way from the box through the door to the points (Manhattan,
    the door middle). Returns the room the box stands in and the spot; None when no door has a
    free spot. own is the box being moved: its old spot does not count as taken."""
    if not part:
        return None
    targets = [ctx.anchors[p.id].node for p in part]
    best: tuple[tuple[int, float, str, str], str, Anchor] | None = None
    for ex in wet_exits(ctx.geoms, wet):
        g = ctx.geoms[ex.room]
        seg = g.contour.segment(ex.wall)
        taken = [b.anchor.node for b in boxes if b.room == ex.room and b.id != own]
        marks = _point_marks(ctx, ex.room)
        keep_off = marks if avoid is None else shapely.unary_union([avoid, marks])
        door = seg.point_at((ex.span[0] + ex.span[1]) / 2)
        if route == "floor":
            found = place_door_box(g, seg, ex.span, WET_BOX_REACH, taken, keep_off)
        else:
            ends = (seg.point_at(ex.span[0]), seg.point_at(ex.span[1]))
            near = place_ceiling_door_box(g, ends, WET_BOX_REACH, [door], taken, keep_off)
            found = None if near is None else (0, *near)
        if found is None:
            continue
        rank, gap, spot = found
        way = gap + sum(abs(t.x - door.x) + abs(t.y - door.y) for t in targets)
        key = (rank, round(way, 3), ex.room, ex.wall)
        if best is None or key < best[0]:
            best = (key, ex.room, spot)
    return None if best is None else (best[1], best[2])


def sized(boxes: Sequence[JunctionBox], links: Sequence[Link]) -> list[JunctionBox]:
    """Box size by the final number of cable entries, including switches behind the door; a line
    of several cables (wiring_model.cable_count) takes an entry per cable."""
    lines = {
        b.id: 1 + sum(cable_count(ln.mark) for ln in links if ln.source == b.id) for b in boxes
    }
    return [replace(b, size=box_size(lines[b.id])) for b in boxes]


def moved_boxes(
    ctx: Context,
    boxes: Sequence[JunctionBox],
    links: Sequence[Link],
    edits: WiringEdits,
    edited: set[str],
    notes: list[tuple[str, str]],
) -> tuple[list[JunctionBox], list[Link]]:
    """Boxes go to the spots from wiring.yaml; the panel → box line leads to the new spot."""
    by_id = {b.id: b for b in boxes}
    out = list(boxes)
    moved: dict[str, Anchor] = {}
    for bid, e in sorted(edits.boxes.items()):
        b = by_id.get(bid)
        where = f"boxes.{bid}"
        if b is None or (b.room, b.group) != (e.room, e.group):
            now = "её нет" if b is None else f"это коробка {b.group} в {b.room}"
            notes.append(
                (where, f"коробка {e.group} в {e.room} не найдена ({now}) — не перенесена")
            )
            continue
        spot = moved_anchor(ctx.geoms[b.room], b.anchor, Vec(*e.at))
        if spot is None:
            notes.append((where, f"место {e.at} вне помещения {b.room} — коробка не перенесена"))
            continue
        moved[bid] = spot
        out[out.index(b)] = replace(b, anchor=spot)
        edited.add(f"box:{bid}")
    return out, _led_to(links, moved)


def _led_to(links: Sequence[Link], moved: dict[str, Anchor]) -> list[Link]:
    """The links into moved boxes lead to their new spots."""
    return [
        replace(ln, target_anchor=moved[ln.target]) if ln.target in moved else ln for ln in links
    ]


@dataclass(frozen=True)
class BoxMove:
    """A box moved off lines that pass by (clear_boxes), for the debug trace (trace.py)."""

    box: str
    before: Vec
    after: Vec
    avoid: BaseGeometry  # the passing lines, widened: what the box keeps off


def clear_boxes(
    ctx: Context,
    boxes: Sequence[JunctionBox],
    links: Sequence[Link],
    runs: Sequence[Run],
    route: Reroute,
    edited: set[str],
) -> tuple[list[JunctionBox], list[Link], list[Run], list[tuple[str, str]]]:
    """A box does not stand on lines that do not go into it (decision 2026-11-17): its square
    (boxes.box_square, as on the wiring sheet) touches only its own lines, the feed in and its
    branches. Lines of its plane (ceiling or floor) that pass by, with their bundle lanes as
    drawn (bundles.lane_paths), are checked after routing; a box on them gets the nearest
    spot by the usual rule among those off them (box_spot with avoid), and all lines are
    routed again, at most BOX_CLEAR_ROUNDS times (a moved box changes the lanes). A box moved
    by hand in wiring.yaml stays. A box with no free spot in a round is tried again in the next
    one (decision 2026-12-11): the boxes moved in it may have freed a spot. A box moved in a
    round keeps the next ones of that round off its new spot (BOX_SPACING). A box still on
    foreign lines stays where it is, with a warning (box id, what was done) for the report."""
    boxes, links, runs = list(boxes), list(links), list(runs)
    tried: set[str] = set()  # boxes with no free spot left in the last round
    for _ in range(BOX_CLEAR_ROUNDS):
        hits = _foreign_hits(ctx, boxes, runs)
        tried = set()
        moved: dict[str, tuple[str, Anchor]] = {}
        now = list(boxes)  # with the spots moved in this round: two boxes never take one spot
        for k, b in enumerate(boxes):
            if b.id not in hits or f"box:{b.id}" in edited or b.id in tried:
                continue
            spot = _new_spot(ctx, b, _box_targets(ctx, b, links), now, hits[b.id])
            if spot is None:
                tried.add(b.id)
                continue
            moved[b.id] = spot
            now[k] = replace(b, room=spot[0], anchor=spot[1])
        if not moved:
            break
        if trace.on():
            for b in boxes:
                if b.id in moved:
                    trace.emit(BoxMove(b.id, b.anchor.node, moved[b.id][1].node, hits[b.id]))
        boxes = [
            replace(b, room=moved[b.id][0], anchor=moved[b.id][1]) if b.id in moved else b
            for b in boxes
        ]
        links = _led_to(links, {bid: spot for bid, (_, spot) in moved.items()})
        runs = route(boxes, links)
    boxes, links, runs = _line_up(ctx, boxes, links, runs, route, edited)
    left = _foreign_hits(ctx, boxes, runs)
    return boxes, links, runs, _stay_notes(boxes, left, edited, tried)


def _mates(b: JunctionBox, boxes: Sequence[JunctionBox]) -> list[JunctionBox]:
    """The boxes b should stand in line with (_line_up): of its room, plane and wet room
    (JunctionBox.serves), at most LINE_UP_REACH from it."""
    p = b.anchor.node
    return [
        o
        for o in boxes
        if o.id != b.id
        and (o.room, o.route, o.serves) == (b.room, b.route, b.serves)
        and abs(o.anchor.node.x - p.x) + abs(o.anchor.node.y - p.y) <= LINE_UP_REACH
    ]


def _line_up(
    ctx: Context,
    boxes: list[JunctionBox],
    links: list[Link],
    runs: list[Run],
    route: Reroute,
    edited: set[str],
) -> tuple[list[JunctionBox], list[Link], list[Run]]:
    """Boxes of a room in a row (decision 2026-12-21): moving boxes off passing lines
    (clear_boxes) puts each in line with where its neighbours (_mates) stood, and they move too,
    so two boxes may end up diagonal. A box in line with none of them, not moved by hand and not
    on foreign lines, gets a spot in line by its rule near where it stands (_in_line_spot). The
    moved boxes are routed again at once; a spot then on foreign lines is not tried again (at
    most LINE_UP_ROUNDS tries), and when a box not moved is on them, all stay."""
    before = set(_foreign_hits(ctx, boxes, runs))
    skip = {b.id for b in boxes if f"box:{b.id}" in edited} | before
    banned: dict[str, list[Vec]] = {}
    for _ in range(LINE_UP_ROUNDS):
        now, moved = list(boxes), {}
        for k, b in enumerate(now):
            found = _mates(b, now)
            if b.id in skip or not found or in_line(b.anchor.node, [o.anchor.node for o in found]):
                continue
            spot = _in_line_spot(ctx, b, found, now, runs, links, banned.get(b.id, []))
            if spot is None:
                continue
            moved[b.id] = spot
            now[k] = replace(b, anchor=spot)
        if not moved:
            break
        now_links = _led_to(links, moved)
        now_runs = route(now, now_links)
        new = set(_foreign_hits(ctx, now, now_runs)) - before
        if not new:
            return now, now_links, now_runs
        if not new <= set(moved):  # a box not moved is now on foreign lines: which move did it
            break
        for bid in new:
            banned.setdefault(bid, []).append(moved[bid].node)
    return boxes, links, runs


def _in_line_spot(
    ctx: Context,
    b: JunctionBox,
    mates: Sequence[JunctionBox],
    boxes: Sequence[JunctionBox],
    runs: Sequence[Run],
    links: Sequence[Link],
    banned: Sequence[Vec],
) -> Anchor | None:
    """A spot for b in line with one of its neighbours (_line_up) by its rule, at most
    LINE_UP_SHIFT from where it stands along each plan axis, not a banned one: off all foreign
    lines first, else off all but those of the neighbours (they are routed again); None when
    neither gives a spot in line."""
    p = b.anchor.node
    near = box(p.x - LINE_UP_SHIFT, p.y - LINE_UP_SHIFT, p.x + LINE_UP_SHIFT, p.y + LINE_UP_SHIFT)
    far = room_area(ctx.geoms[b.room]).difference(near)
    far = shapely.unary_union([far, *(Point(v.x, v.y).buffer(1.0) for v in banned)])
    nodes = [o.anchor.node for o in mates]
    for spare in ((), {o.id for o in mates}):
        area = _foreign_hits(ctx, boxes, runs, b.id, spare)[b.id]
        avoid = shapely.unary_union([area, far])
        spot = _new_spot(ctx, b, _box_targets(ctx, b, links), boxes, avoid)
        if spot is not None and spot[0] == b.room and in_line(spot[1].node, nodes):
            return spot[1]
    return None


def _new_spot(
    ctx: Context,
    b: JunctionBox,
    part: Sequence[ElectricalPoint],
    boxes: Sequence[JunctionBox],
    avoid: BaseGeometry,
) -> tuple[str, Anchor] | None:
    """Spot off avoid by the rule of the box: a box of a wet room outside by its door
    (outside_spot), any other in its room (box_spot); with the room it stands in."""
    if b.serves:
        return outside_spot(ctx, b.serves, part, boxes, b.route, avoid, b.id)
    spot = box_spot(ctx, b.room, part, boxes, b.route, avoid, b.id)
    return None if spot is None else (b.room, spot)


def _stay_notes(
    boxes: Sequence[JunctionBox], left: dict[str, BaseGeometry], edited: set[str], tried: set[str]
) -> list[tuple[str, str]]:
    """Why each box still on foreign lines (left) was not moved off them: for the report."""
    notes: list[tuple[str, str]] = []
    for b in boxes:
        if b.id not in left:
            continue
        if f"box:{b.id}" in edited:
            why = "перенесена вручную в wiring.yaml — не сдвигается"
        elif b.id in tried:
            why = "в помещении нет места вне чужих трасс — оставлена"
        else:
            why = "после переноса на неё снова легли трассы — оставлена"
        notes.append(
            (b.id, f"коробка {b.label} ({b.group}, {b.room}) стоит на чужих трассах: {why}")
        )
    return notes


def _foreign_hits(
    ctx: Context,
    boxes: Sequence[JunctionBox],
    runs: Sequence[Run],
    keep: str = "",
    spare: Collection[str] = (),
) -> dict[str, BaseGeometry]:
    """Boxes whose square touches a line that does not go into them or a point symbol of its room
    (_point_marks) → those lines of its plane in its room as drawn (lanes), widened by
    BOX_LINE_CLEAR_MM, and the symbols: the area the box must keep off. The box keep gets its
    area even when it touches nothing, without the lines of the boxes spare (_line_up: they are
    routed again)."""
    paths, _ = lane_paths(runs, ctx.free)
    size = sheet(BOX_SIZE_MM)
    clear = sheet(BOX_LINE_CLEAR_MM)
    keys = [k for k in range(len(runs)) if len(paths[k]) > 1]
    bands = [LineString([p.as_tuple() for p in paths[k]]).buffer(clear) for k in keys]
    tree = shapely.STRtree(bands)
    out: dict[str, BaseGeometry] = {}
    ids = {b.id for b in boxes}
    for b in boxes:
        mine = _box_reach(b.id, runs, ids)  # a set chain behind the box is its own line too

        def foreign(i: int, b: JunctionBox = b, mine: set[str] = mine) -> bool:
            return _foreign(b, runs[keys[i]], mine)

        square = box_square(b.anchor, size)
        marks = _point_marks(ctx, b.room)
        if (
            b.id != keep
            and not square.intersects(marks)
            and not any(foreign(int(i)) for i in tree.query(square, predicate="intersects"))
        ):
            continue
        room = room_area(ctx.geoms[b.room])
        others = (
            {x for o in spare for x in _box_reach(o, runs, ids)} if b.id == keep else set[str]()
        )
        near = [
            bands[int(i)]
            for i in tree.query(room, predicate="intersects")
            if foreign(int(i))
            and not {runs[keys[int(i)]].source, runs[keys[int(i)]].target} & others
        ]
        area = shapely.unary_union([*near, marks])
        shapely.prepare(area)
        out[b.id] = area
    return out


def passing_lines(
    boxes: Sequence[JunctionBox], runs: Sequence[Run], free: BaseGeometry | None
) -> dict[str, tuple[str, ...]]:
    """Box id → the lines of its plane that do not go into it and touch its square, as drawn
    (bundle lanes, BOX_LINE_CLEAR_MM): what clear_boxes keeps a box off (decision 2026-11-17),
    on the finished wiring, for the rule checks (wiring_checks.box_violations). Point symbols are
    not counted: they need the anchors of the build."""
    paths, _ = lane_paths(runs, free)
    size, clear = sheet(BOX_SIZE_MM), sheet(BOX_LINE_CLEAR_MM)
    keys = [k for k in range(len(runs)) if len(paths[k]) > 1]
    bands = [LineString([p.as_tuple() for p in paths[k]]).buffer(clear) for k in keys]
    tree = shapely.STRtree(bands)
    ids = {b.id for b in boxes}
    out: dict[str, tuple[str, ...]] = {}
    for b in boxes:
        mine = _box_reach(b.id, runs, ids)
        square = box_square(b.anchor, size)
        hit = sorted(
            {
                runs[keys[int(i)]].id
                for i in tree.query(square, predicate="intersects")
                if _foreign(b, runs[keys[int(i)]], mine)
            }
        )
        if hit:
            out[b.id] = tuple(hit)
    return out


def _foreign(b: JunctionBox, r: Run, mine: set[str]) -> bool:
    """A line of the box's plane that does not go into it (mine: the box and what it feeds)."""
    return r.route == b.route and b.id != r.target and r.source not in mine


def _point_marks(ctx: Context, room: str) -> BaseGeometry:
    """Point symbols of a room as drawn, with room for their numbers: a box keeps off them
    (_foreign_hits), its white square would hide them."""
    pad = sheet(POINT_MARK_MM)
    marks: list[BaseGeometry] = []
    for pid, a in sorted(ctx.anchors.items()):
        if ctx.rooms.get(pid) != room:
            continue
        if a.inward is None:
            marks.append(Point(a.pos.as_tuple()).buffer(a.depth + pad))
        else:
            half = max(a.depth / 2, sheet(POINT_HALF_MM))
            marks.append(LineString([a.pos.as_tuple(), a.node.as_tuple()]).buffer(half + pad))
    return shapely.unary_union(marks)


def _box_reach(box: str, lines: Sequence[Link] | Sequence[Run], boxes: set[str]) -> set[str]:
    """The box and the points it feeds: its branches and the lights of a set chain behind
    them (a chain line always comes after the line to its source)."""
    reach = {box}
    for ln in lines:
        if ln.source in reach and ln.target not in boxes:
            reach.add(ln.target)
    return reach


def _box_targets(ctx: Context, b: JunctionBox, links: Sequence[Link]) -> list[ElectricalPoint]:
    """Points a box feeds: its branches and the lights of a set chain behind them."""
    reach = _box_reach(b.id, links, {ln.target for ln in links if ln.target not in ctx.points})
    return [ctx.points[ln.target] for ln in links if ln.target in reach and ln.target in ctx.points]
