"""Routes of the wiring lines: the search for every link, in rounds, and the rules on top of it.

- routes run at right angles around walls (the same path as on the sheet): on the ceiling,
  or for a group with route: floor in the floor screed; at least routing.CLEARANCE (150 mm)
  from walls, except the approach to a wall point and the pass through an opening; in
  economy at any angle;
- lines are routed one after another, in a fixed order (decision 2026-11-23, route_runs),
  because a line that crosses a wall or an opening band leaves a hole the next lines of its
  plane and circuit go through for free (routing.Router holes, within WALL_HOLE_SHARE);
- of routes of equal cost a line takes the one over no other ceiling point, crossing fewer lines
  of other groups and running on the cells of the lines of its own group routed before it on the
  plane (decision 2026-11-28, route_ties.py, _ties_of): the cables of one line lie together and
  make one bundle; the cost of no route changes. Not at any angle. Since 2026-12-10 a line also
  lies along the lines of other groups of its circuit (route_ties ALONG), since 2026-12-14 lines
  to lights too, except the lines of a group with a heavy load (_shares): parallel cables of
  different groups make one bundle, stacked on pads (bundles.lane_numbers), on any common piece;
- a 12 V LED line from the panel is searched with a heavier metre (Link.weight, routing.Router
  weight, decision 2026-11-23): it takes a pass or a turn sooner than a detour; the order of the
  lines is by the cost without the weight, so a 230 V line changes only when it goes into a hole
  the LED line made;
- a box on the ceiling (floor) with 2 to ONE_SIDE_MAX cables takes them all from one side
  (decision 2026-11-18, _one_side): they leave it together, straight, for BOX_LEAD_MM and part
  only there, so the cables lie evenly; a box with more cables takes from one side the cables to
  the points of one wall (decision 2026-12-14), the others keep their routes;
- cables of one box to the points of one wall run as one line (decision 2026-12-14, _share): the
  next cable follows the routes of the ones before it from the lead and turns off to its point
  where that costs at most BUNDLE_SLACK more than its own way from the lead;
- internet and TV apart from power (decision 2026-11-13, apart, route_search.apart_cells): on the
  ceiling and on the floor such a cable runs no closer than routing.APART (150 mm) beside a
  power cable and crosses it at 90°. It is routed after the power lines (with their manual
  routes), so it goes round them; it comes closer only where there is no other way (a socket
  block, a narrow corridor). Within route_search.PANEL_FREE (300 mm) of the panel neither the
  distance nor the 90° crossing applies (decision 2026-11-18). A 12 V LED line is not held
  apart; a manual route of the cable itself stays as drawn; at any angle (economy) the rule is
  not applied;
- manual edits (wiring.yaml, from the viewer, manual_runs): a line with a manual route follows
  it, its ends snapped to the source and target nodes at right angles. An edit whose id now
  means another line is not applied (edit_notes);
- along the room axes (path "axes", decision 2026-12-18, axes.py): a line on the ceiling without
  a ceiling point at either end, and not internet or TV, keeps to the axes of the rooms with them
  (Context.lane_rooms: not of the panel's room for a line out of it), its pieces are put onto the
  axis lines (_on_lanes), and every cable of a box beside a box line leaves it through one lead
  towards the line (_axis_leads, _axis_side);
- a drop never crosses an opening (detours.py, Context.drop): to a point under a window the
  cable goes down beside the window and turns at 90° along the wall to the point; the route on
  the ceiling ends at the drop, the turn is part of the rise (_turn).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical import trace
from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.axes import BOX_ROWS, snap_path
from floorplan_engine.electrical.boxes import anchor_end
from floorplan_engine.electrical.detours import turn_mm
from floorplan_engine.electrical.route_bands import Crossing, crossings, room_area
from floorplan_engine.electrical.route_grid import (
    STEP,
    TURN_COST,
    fit_path,
    is_ortho,
    length,
    simplify,
)
from floorplan_engine.electrical.route_search import WALL_HOLE_SHARE, End
from floorplan_engine.electrical.route_ties import Laid, Ties
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring_context import END_ALLOWANCE, Context, Link
from floorplan_engine.electrical.wiring_model import Circuit, JunctionBox, Route, Run
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import WireEdit

# A box on the ceiling (floor) with this many cables or fewer takes them all from one side
# (decision 2026-11-18, _one_side): they leave it together, straight, for BOX_LEAD_MM
ONE_SIDE_MAX = 3
BOX_LEAD_MM = 150.0
# mm: a cable to a point of a wall follows the cables of its box to that wall (decision
# 2026-12-14, _share) if that costs at most this much more than its own way: one turn
BUNDLE_SLACK = TURN_COST
# mm: a point of a wall this close to the box along the wall is on neither side of it (_bundles)
ABREAST_MM = 3 * STEP
SIDES = (Vec(1.0, 0.0), Vec(0.0, 1.0), Vec(-1.0, 0.0), Vec(0.0, -1.0))

# The route end beside an opening (a wall light), the wall offset of the drop, whether it goes
# into a wall light at 45° (its own drop, detours.slant_offset)
Drop = tuple[Anchor, float, bool]


def _comms(circuit: Circuit, led: bool) -> bool:
    """Internet and TV: low voltage, but not a 12 V LED line."""
    return circuit == "low" and not led


def _lay(ln: Link) -> Circuit:
    """Circuit the line is laid with (Run.lay): power with the 12 V LED lines, low voltage apart."""
    return "power" if ln.led else ln.circuit


def apart(
    ctx: Context,
    links: Sequence[Link],
    boxes: Sequence[JunctionBox],
    runs: Sequence[Run],
    edited: set[str],
) -> list[Run]:
    """Internet and TV lines routed again, apart from the final power routes (decision
    2026-11-13, route_search.apart_cells); a line with a manual route stays as it is."""
    power = [r for r in runs if r.circuit == "power"]
    if ctx.any_angle or not power or not any(_comms(r.circuit, r.led) for r in runs):
        return list(runs)
    again = {r.id: r for r in route_runs(ctx, links, boxes, power)}
    return [r if f"wire:{r.id}" in edited else again.get(r.id, r) for r in runs]


def manual_runs(
    runs: Sequence[Run],
    wires: dict[str, WireEdit],
    free: BaseGeometry,
    edited: set[str],
    notes: list[tuple[str, str]],
    any_angle: bool,
) -> list[Run]:
    """Lines with a manual route from wiring.yaml; ends at the source and target nodes. Slanted
    pieces only on the shortest path (any_angle); at right angles such an edit is not applied."""
    by_id = {r.id: r for r in runs}
    manual: dict[str, Run] = {}
    inside = free.buffer(1.0)
    for rid, e in sorted(wires.items()):
        r = by_id.get(rid)
        where = f"wires.{rid}"
        if r is None or (r.source, r.target) != (e.from_, e.to):
            now = "её нет" if r is None else f"это линия {r.source} → {r.target}"
            notes.append((where, f"линия {e.from_} → {e.to} не найдена ({now}) — автотрасса"))
            continue
        given = [Vec(*p) for p in e.path]
        if not any_angle and not is_ortho(given):
            notes.append(
                (where, "участок не по оси: под углом — только при кратчайшем пути — автотрасса")
            )
            continue
        path = tuple(fit_path(given, r.path[0], r.path[-1]))
        if not inside.covers(LineString([v.as_tuple() for v in path])):
            notes.append((where, "ручная трасса проходит сквозь стену"))
        manual[rid] = replace(r, path=path, plan_mm=length(path))
        edited.add(f"wire:{rid}")
    return [manual.get(r.id, r) for r in runs]


def route_runs(
    ctx: Context,
    links: Sequence[Link],
    boxes: Sequence[JunctionBox],
    beside: Sequence[Run] | None = None,
) -> list[Run]:
    """Line routes: from the panel through the whole flat, from a box or a socket of a daisy chain
    only inside its room. A wall point past an opening is reached where its drop goes down
    beside the opening (Context.drop); the turn to the point adds to the rise. With beside (the
    power lines already routed) only the internet and TV lines are routed, apart from the power
    routes of their plane (apart); the line ids are the same.

    Lines are routed one after another in a fixed order (decision 2026-11-23), because a line
    that crosses a wall or an opening band leaves a hole the next lines of its plane and circuit
    go through for free (routing.Router holes, within WALL_HOLE_SHARE): by source, the panel first,
    then the low-voltage cabinet, the boxes in their order, then the points of chains by id
    (_source_rank); within a source the farthest target first by the search cost with the holes
    made before the source began (not by its own lines: the order is fixed when the source
    starts), equal costs by line number. So the line that has to pay a new hole goes first and
    the nearer ones follow it into that hole; a line that already has a ready hole on its way is
    near, whatever it would have paid without it. At equal length a line prefers a hole made by
    its own source (Router own), so the cables of one box or flush box leave it together. The
    order changes only which line pays the pass, not the ids: wire_{k + 1} is the k-th link, as
    before. A router is searched again only when the holes of its plane and circuit have changed
    since its last line (_LineRouters.current); a hole within WALL_HOLE_SHARE of one already made
    is the same hole and changes nothing."""
    todo = [(k, ln) for k, ln in enumerate(links) if beside is None or _comms(ln.circuit, ln.led)]
    routers = _LineRouters(ctx, links, boxes, beside)
    laid = Laid()
    for r in beside or ():
        laid.add(r.route, r.group, r.path)
    fixtures = _fixtures(ctx, boxes)
    rank = _source_rank(boxes, {ln.source for _, ln in todo})

    def order(item: tuple[int, Link]) -> tuple[float, int]:
        k, ln = item
        return 0.0 if ln.wall else -routers.current(ln).cost(routers.target_of(ln)[0].node), k

    by_source: dict[str, list[tuple[int, Link]]] = {}
    for k, ln in todo:
        by_source.setdefault(ln.source, []).append((k, ln))
    found: dict[int, tuple[Run, tuple[Router, End, Ties | None] | None]] = {}
    placed: dict[int, _Placed] = {}  # routed lines in order, for _retie
    # Sorted when the source's turn comes: by the holes the sources before it made
    queue = (
        (k, ln)
        for src in sorted(by_source, key=rank.__getitem__)
        for k, ln in sorted(by_source[src], key=order)
    )
    for k, ln in queue:
        router = routers.current(ln)
        target, end = routers.target_of(ln)
        start = routers.drops.get((ln.source, ln.route)) if ln.source_rise > 0 else None
        path: tuple[Vec, ...]
        ties = None if ctx.any_angle else _ties_of(ctx, ln, laid, fixtures)
        if ln.wall:  # one frame: the cable does not leave the wall, no lane on the route grid
            path = (ctx.anchors[ln.source].node, ln.target_anchor.node)
        else:
            with trace.scope(
                line=f"wire_{k + 1}",
                group=ln.group,
                source=ln.source,
                target=ln.target,
                plane=ln.route,
                stage="main" if beside is None else "apart",
            ):
                path = tuple(router.weighted(ln.weight).route(target, pick=ties))
            routers.note_holes(ln, path, router.bands)
            placed[k] = _Placed(len(laid.runs), ln, router, target, start, end)
            laid.add(ln.route, ln.group, path, _lay(ln), _shares(ctx, ln))
        way = None if ln.wall else (router, target, ties)
        found[k] = (_run_of(ctx, k, ln, path, start, end), way)
    if not ctx.any_angle:
        _retie(ctx, laid, placed, found, fixtures)
    runs = [found[k][0] for k, _ in todo]
    ways = [found[k][1] for k, _ in todo]  # each run's router and target, for _one_side
    if beside is None:
        runs = _one_side(boxes, runs, ways, _walls_of(ctx), _axis_leads(ctx, boxes))
    return _on_lanes(ctx, runs)


def _on_lanes(ctx: Context, runs: Sequence[Run]) -> list[Run]:
    """The lines along the room axes with their pieces put onto the lane lines (axes.snap_path):
    one line, one bundle, whichever grid a search ran on."""
    if not ctx.axes:
        return list(runs)
    out: list[Run] = []
    for r in runs:
        if not ctx.laned(r.route, r.source, r.target, _comms(r.circuit, r.led)):
            out.append(r)
            continue
        path = snap_path(r.path, ctx.axes)
        out.append(r if path == r.path else replace(r, path=path, plan_mm=length(path)))
    return out


def _axis_leads(ctx: Context, boxes: Sequence[JunctionBox]) -> dict[str, Vec]:
    """Leads of the boxes beside a box line (path "axes", decision 2026-12-18, axes.py): from
    the box square to the line, where all its cables leave it; a box farther from the line (a
    wet room's box by its door) has none."""
    out: dict[str, Vec] = {}
    for b in boxes:
        ax = ctx.axes_at(b.room, b.anchor.node)
        if ax is None or not b.on_ceiling or b.route != "ceiling" or b.serves:
            continue
        lead = ax.lead(b.anchor.node)
        if 0 < (lead - b.anchor.node).length() <= max(BOX_ROWS) * STEP + 1e-6:
            out[b.id] = lead
    return out


def _walls_of(ctx: Context) -> dict[str, tuple[str, str]]:
    """Room and wall of each wall point: the cables of a box to one wall leave it together."""
    return {pid: (p.room, p.wall) for pid, p in ctx.points.items() if p.wall is not None}


@dataclass(frozen=True)
class _Placed:
    """A routed line for _retie: its index in Laid, the link, its router and ends."""

    laid: int
    ln: Link
    router: Router
    target: End
    start: Drop | None
    end: Drop | None


def _retie(
    ctx: Context,
    laid: Laid,
    placed: dict[int, _Placed],
    found: dict[int, tuple[Run, tuple[Router, End, Ties | None] | None]],
    fixtures: dict[str, Vec],
) -> None:
    """Every line chooses once more among its routes of equal cost, now seeing all the other
    lines, the later ones too (decision 2026-12-10): a line routed first could not know that a
    later parallel cable would come, so they could lie side by side a cell apart. The cost does
    not change; a new route is taken only if it crosses walls and openings at the same holes,
    since the later lines were routed through those (Router holes)."""
    for k, p in placed.items():
        old = laid.runs[p.laid][2]
        ties = _ties_of(ctx, p.ln, laid, fixtures, p.laid)
        path = tuple(p.router.weighted(p.ln.weight).route(p.target, pick=ties))
        if path == old or not _same_holes(old, path, p.router.bands):
            continue
        laid.move(p.laid, path)
        found[k] = (_run_of(ctx, k, p.ln, path, p.start, p.end), (p.router, p.target, ties))


def _same_holes(old: Sequence[Vec], new: Sequence[Vec], bands: Sequence[Polygon]) -> bool:
    """Both routes cross the walls and openings at the same places, within 1 mm."""
    a, b = crossings(old, bands), crossings(new, bands)
    return len(a) == len(b) and all(
        ((p + q) * 0.5 - (r + s) * 0.5).length() <= 1.0 for (p, q), (r, s) in zip(a, b, strict=True)
    )


def _fixtures(ctx: Context, boxes: Sequence[JunctionBox]) -> dict[str, Vec]:
    """Points on the ceiling a route of another line does not pass over at equal cost
    (route_ties): ceiling lights and the other ceiling points, boxes on the ceiling."""
    out = {pid: ctx.anchors[pid].node for pid, p in ctx.points.items() if p.ceiling is not None}
    return out | {b.id: b.anchor.node for b in boxes if b.on_ceiling}


def _ties_of(ctx: Context, ln: Link, laid: Laid, fixtures: dict[str, Vec], skip: int = -1) -> Ties:
    """The line's choice among equal routes (decision 2026-11-28): beside its group's cables on
    its plane, off other lines, and on the ceiling not over a point other than its own ends."""
    over = [] if ln.route != "ceiling" else [
        v for pid, v in sorted(fixtures.items()) if pid not in (ln.source, ln.target)
    ]  # fmt: skip
    return laid.ties(ln.route, ln.group, over, _lay(ln), _shares(ctx, ln), skip)


def _shares(ctx: Context, ln: Link) -> bool:
    """The line lies along the lines of other groups of its circuit and they along it (decision
    2026-12-10, route_ties ALONG): lights and sockets of different groups make one stack
    (decision 2026-12-14, lines to lights too); a line of a group with a heavy load
    (Context.heavy) goes on its own and draws no other cables."""
    return ln.group not in ctx.heavy


def _source_rank(boxes: Sequence[JunctionBox], sources: set[str]) -> dict[str, int]:
    """Routing order of the sources: the panel, the cabinet, the boxes, the points of chains."""
    rank = {"board": 0, "media": 1, **{b.id: 2 + k for k, b in enumerate(boxes)}}
    rest = sorted(sources - set(rank))
    return rank | {src: len(rank) + k for k, src in enumerate(rest)}


def _run_of(
    ctx: Context, k: int, ln: Link, path: tuple[Vec, ...], start: Drop | None, end: Drop | None
) -> Run:
    """The routed line: its path, the rises with the turns from the drops beside openings, the
    tails at both ends."""
    return Run(
        id=f"wire_{k + 1}",
        group=ln.group,
        mark=ln.mark,
        mark_assumed=ln.mark_assumed,
        source=ln.source,
        target=ln.target,
        path=path,
        plan_mm=length(path),
        rise_start_mm=ln.source_rise + _turn(ctx, ln.source, start),
        rise_end_mm=ln.target_rise + _turn(ctx, ln.target, end),
        ends_mm=END_ALLOWANCE + ctx.tail(ln.source) if ln.ends is None else ln.ends,
        route=ln.route,
        circuit=ln.circuit,
        end_drop=end[1] if end else None,
        start_drop=start[1] if start else None,
        end_slant=bool(end and end[2]),
        start_slant=bool(start and start[2]),
        led=ln.led,
        jump_mm=ln.jump,
    )


def _turn(ctx: Context, pid: str, spot: Drop | None) -> float:
    """What a drop beside the point adds to the straight one, mm (detours.turn_mm); 0 without
    one."""
    p = ctx.points.get(pid)
    if spot is None or p is None or p.offset is None:
        return 0.0
    return turn_mm(spot[1], p.offset, spot[2])


@dataclass
class _LineRouters:
    """Routers of the lines of one routing round, by source and plane: the panel and the cabinet
    through the whole flat, a box or a chain point inside its room (or through the flat via the
    openings for a branch behind a door), with the holes made so far on the plane and circuit."""

    ctx: Context
    links: Sequence[Link]
    boxes: Sequence[JunctionBox]
    beside: Sequence[Run] | None  # the power lines already routed: the apart stage
    drops: dict[tuple[str, Route], Drop] = field(init=False)
    routes: dict[str, Route] = field(init=False)  # plane of each source
    box_anchors: dict[str, Anchor] = field(init=False)
    box_rooms: dict[str, str] = field(init=False)
    beside_paths: dict[Route, list[tuple[Vec, ...]]] = field(init=False)
    # No holes, by source, plane, wide and the rooms whose axes it keeps to (Context.lane_rooms)
    plain: dict[tuple[str, Route, bool, frozenset[str]], Router] = field(default_factory=dict)
    opened: dict[tuple[str, Route, bool, frozenset[str], Circuit, int], Router] = field(
        default_factory=dict
    )
    holes: dict[tuple[Route, Circuit], list[tuple[Crossing, str]]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ctx, links = self.ctx, self.links
        self.routes = {ln.source: ln.route for ln in links}
        # A wall light on one vertical with a chain neighbour already has its own cable on its
        # axis (wall_jump): its drop from the ceiling stays straight, no 45° entry, and the
        # neighbour's drop may go there
        paired: dict[str, set[str]] = {}
        for ln in links:
            if ln.jump > 0:
                paired.setdefault(ln.source, set()).add(ln.target)
                paired.setdefault(ln.target, set()).add(ln.source)
        self.drops = {
            (pid, route): spot
            for ln in links
            for pid, route, rise in (
                (ln.source, ln.route, ln.source_rise),
                (ln.target, ln.route, ln.target_rise),
            )
            if rise > 0 and (spot := ctx.drop(pid, route, paired.get(pid, set()))) is not None
        }
        self.box_anchors = {b.id: b.anchor for b in self.boxes}
        self.box_rooms = {b.id: b.room for b in self.boxes}
        self.beside_paths = {"ceiling": [], "floor": []}
        for r in self.beside or ():
            self.beside_paths[r.route].append(r.path)

    def source_anchor(self, src: str) -> Anchor:
        spot = self.drops.get((src, self.routes[src]))
        return spot[0] if spot is not None else self.ctx.anchors[src]

    def router_of(
        self, src: str, plane: Route, wide: bool, laned: frozenset[str] = frozenset()
    ) -> Router:
        """Router of the source on the plane without ready holes: the panel and the cabinet
        through the whole flat; a box or a chain point inside its room, or through the whole flat
        via the openings for a branch to a switch behind a door and a light chain into the next
        room (wide); laned: along the axes of these rooms (Context.lane_rooms); in the apart
        stage, kept off the power routes of the plane."""
        key = (src, plane, wide, laned)
        if key in self.plain:
            return self.plain[key]
        ctx, box_anchors = self.ctx, self.box_anchors
        lanes = ctx.lanes_in(plane, laned)
        if src in ("board", "media"):
            router = ctx.from_source(src, plane, laned)
        elif wide:
            end = anchor_end(box_anchors.get(src) or self.source_anchor(src))
            router = ctx.flat_router(end, plane, rooms=laned)
        elif src in box_anchors:
            router = Router(room_area(ctx.geoms[self.box_rooms[src]]), anchor_end(box_anchors[src]),
                            ctx.any_angle, lanes=lanes)  # fmt: skip
        else:  # a daisy chain
            area = room_area(ctx.geoms[ctx.rooms[src]])
            router = Router(area, anchor_end(self.source_anchor(src)), ctx.any_angle, lanes=lanes)
        if self.beside is not None:
            # No APART within PANEL_FREE of the panel
            router = router.apart_from(self.beside_paths[plane], ctx.board_end.node)
        self.plain[key] = router
        return router

    def target_of(self, ln: Link) -> tuple[End, Drop | None]:
        end = self.drops.get((ln.target, ln.route)) if ln.target_rise > 0 else None
        return anchor_end(end[0] if end else ln.target_anchor), end

    def current(self, ln: Link) -> Router:
        """The line's router with the holes made so far on its plane and circuit; searched again
        only when they changed since the last line of this source."""
        wide = ln.source not in ("board", "media") and ln.cross
        comms = _comms(ln.circuit, ln.led)
        laned = self.ctx.lane_rooms(ln.route, ln.source, ln.target, self.box_rooms, comms)
        made = self.holes.setdefault((ln.route, _lay(ln)), [])
        key = (ln.source, ln.route, wide, laned, _lay(ln), len(made))
        router = self.opened.get(key)
        if router is None:
            own = [c for c, src in made if src == ln.source]
            plain = self.router_of(ln.source, ln.route, wide, laned)
            router = plain.with_holes([c for c, _ in made], own)
            self.opened[key] = router
        return router

    def note_holes(self, ln: Link, path: tuple[Vec, ...], bands: Sequence[Polygon]) -> None:
        """The bands the routed line crosses are holes for the next lines of its plane and
        circuit; one within WALL_HOLE_SHARE of a hole already made is the same hole."""
        made = self.holes[(ln.route, _lay(ln))]
        for a, b in crossings(path, bands):
            mid = (a + b) * 0.5
            if all(((c + d) * 0.5 - mid).length() >= WALL_HOLE_SHARE for (c, d), _ in made):
                made.append(((a, b), ln.source))


def _one_side(
    boxes: Sequence[JunctionBox],
    runs: Sequence[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    walls: dict[str, tuple[str, str]],
    axis_leads: Mapping[str, Vec] | None = None,
) -> list[Run]:
    """A box on the ceiling (floor) with 2 to ONE_SIDE_MAX cables takes them all from one side
    (decision 2026-11-18): the cables run together, straight, BOX_LEAD_MM out of that side and
    part only there, so they lie evenly. A box with more cables takes so the cables from it to the
    points of one wall (walls: room and wall of each wall point, decision 2026-12-14); its other
    cables keep their routes. The side is the one with the shortest cables in all, with its lead
    inside the room and no cable turning back over the box (_via_lead). A cable between two boxes
    of 2 to ONE_SIDE_MAX cables goes through both leads. A wall box needs none of it: its cables
    all come down from the top. Out of the lead the cables to one wall run as one line (_share).
    ways are each run's router, target end and choice among equal routes. A box beside a box line
    (axis_leads, path "axes", decision 2026-12-18) takes every cable, whatever their number,
    from the side facing the line through its lead there (_axis_side)."""
    out = list(runs)
    nodes = {b.id: b.anchor.node for b in boxes}
    leads: dict[str, Vec] = {}  # boxes whose every cable takes the side: the lead in front of it
    for b in boxes:
        if not b.on_ceiling:
            continue
        mine = [k for k, r in enumerate(out) if b.id in (r.source, r.target)]
        lead = (axis_leads or {}).get(b.id)
        if lead is not None:
            leads[b.id] = lead
            _axis_side(mine, out, ways, nodes, leads)
            continue
        whole = 2 <= len(mine) <= ONE_SIDE_MAX
        bundles = [mine] if whole else _wall_bundles(b, mine, out, ways, walls)
        for ks in bundles:
            if any(ways[k] is None for k in ks):
                continue
            best: tuple[float, Vec, dict[int, tuple[Vec, ...]], dict[int, _Via]] | None = None
            for side in SIDES:
                here = {**leads, b.id: b.anchor.node + side * BOX_LEAD_MM}
                vias = _vias(ks, out, ways, nodes, here)
                if vias is None:
                    continue
                paths, alone = _share(b, here[b.id], out, ways, walls, vias)
                total = sum(length(p) for p in paths.values()) + alone * BUNDLE_SLACK
                if best is None or total < best[0] - 1e-6:
                    best = (total, here[b.id], paths, vias)
            if best is None:
                continue
            if whole:
                leads[b.id] = best[1]
            for k, path in best[2].items():
                if trace.on():  # the search out of the lead, for trace
                    with trace.scope(line=out[k].id, group=out[k].group, stage="one_side"):
                        best[3][k].path()
                out[k] = replace(out[k], path=path, plan_mm=length(path))
    return out


def _axis_side(
    mine: Sequence[int],
    out: list[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    nodes: dict[str, Vec],
    leads: dict[str, Vec],
) -> None:
    """Every cable of a box beside the box line through its lead to the line (decision
    2026-12-18): one bundle leaves the box on the side facing the line and parts there along
    it; a cable that cannot go so (it would turn back over the box) keeps its route."""
    for k in mine:
        if ways[k] is None:
            continue
        vias = _vias([k], out, ways, nodes, leads)
        if vias is None:
            continue
        with trace.scope(line=out[k].id, group=out[k].group, stage="one_side"):
            path = vias[k].path()
        out[k] = replace(out[k], path=path, plan_mm=length(path))


def _wall_bundles(
    box: JunctionBox,
    mine: Sequence[int],
    runs: Sequence[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    walls: dict[str, tuple[str, str]],
) -> list[list[int]]:
    """The cables out of the box to the points of one wall on one side of the box along it
    (_bundles), two or more of them; none at any angle (economy)."""
    if any(w is not None and w[0].any_angle for w in (ways[k] for k in mine)):
        return []
    return [ks for ks in _bundles(box.id, box.anchor.node, mine, runs, ways, walls) if len(ks) > 1]


def _bundles(
    box: str,
    node: Vec,
    ks: Sequence[int],
    runs: Sequence[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    walls: dict[str, tuple[str, str]],
) -> list[list[int]]:
    """The cables out of the box split by the wall of their point and the side of the box along
    that wall (decision 2026-12-14): points of one wall above and below the box, or left and right
    of it, are two bundles; a point within ABREAST_MM of the box along the wall joins the bigger
    of them (the lower side on a tie). A cable to a point not on a wall is in none."""
    along: dict[tuple[str, str], list[tuple[float, int]]] = {}
    for k in ks:
        r, way = runs[k], ways[k]
        if r.source != box or r.target not in walls or way is None:
            continue
        end = way[1]
        d = end.node.y - node.y if end.vertical_wall else end.node.x - node.x
        along.setdefault(walls[r.target], []).append((d, k))
    out: list[list[int]] = []
    for wall in sorted(along):
        sides: dict[int, list[int]] = {-1: [], 1: []}
        for d, k in along[wall]:
            if abs(d) > ABREAST_MM:
                sides[1 if d > 0 else -1].append(k)
        side = 1 if len(sides[1]) > len(sides[-1]) else -1
        sides[side] += [k for d, k in along[wall] if abs(d) <= ABREAST_MM]
        out += [sorted(ks) for ks in sides.values() if ks]
    return out


def _vias(
    ks: Sequence[int],
    runs: Sequence[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    nodes: dict[str, Vec],
    here: dict[str, Vec],
) -> dict[int, _Via] | None:
    """The cables through the leads here (_via_lead); None if one of them cannot go so."""
    vias: dict[int, _Via] = {}
    for k in ks:
        way = ways[k]
        assert way is not None
        r = runs[k]
        start = (nodes[r.source], here[r.source]) if r.source in here else None
        end = (here[r.target], nodes[r.target]) if r.target in here else None
        via = _via_lead(start, end, *way)
        if via is None:
            return None
        vias[k] = via
    return vias


def _share(
    box: JunctionBox,
    lead: Vec,
    runs: Sequence[Run],
    ways: Sequence[tuple[Router, End, Ties | None] | None],
    walls: dict[str, tuple[str, str]],
    vias: dict[int, _Via],
) -> tuple[dict[int, tuple[Vec, ...]], int]:
    """Routes of the cables out of the lead (decision 2026-12-14) and how many cables to a wall
    of another cable go alone: the cables from the box to the points of one wall run as one line.
    One of them goes its own way (the trunk); each next one, the farthest first, follows the
    routes laid before it and turns off to its point at the spot farthest along them where its
    route costs at most BUNDLE_SLACK more than its own way from the lead (_branch); else it goes
    alone. The trunk is the cable with the shortest routes in all, each cable alone counted
    BUNDLE_SLACK longer: of equal lengths the one where the cables run together. Not at any
    angle (economy): slanted pieces are not bundled."""
    paths = {k: v.path() for k, v in vias.items()}
    alone = 0
    if any(v.router.any_angle for v in vias.values()):
        return paths, alone  # at any angle (economy) the cables are not bundled (route_ties)
    for ks in _bundles(box.id, box.anchor.node, sorted(paths), runs, ways, walls):
        if len(ks) < 2:
            continue
        back: dict[int, tuple[Router, float]] = {}  # each cable searched from its point
        for k in ks:
            way = ways[k]
            assert way is not None
            rev = way[0].rebased(way[1])
            back[k] = (rev, rev.cost(lead))
        best: tuple[float, dict[int, tuple[Vec, ...]], int] | None = None
        for trunk in ks:
            laid = {trunk: paths[trunk]}
            single = 0
            for k in sorted((k for k in ks if k != trunk), key=lambda k: (-back[k][1], k)):
                rev, own = back[k]
                way = ways[k]
                assert way is not None
                branch = _branch(list(laid.values()), rev, own, way[2])
                single += branch is None
                laid[k] = branch or paths[k]
            total = sum(length(p) for p in laid.values()) + single * BUNDLE_SLACK
            if best is None or total < best[0] - 1e-6:
                best = (total, laid, single)
        assert best is not None
        paths |= best[1]
        alone += best[2]
    return paths, alone


def _branch(
    laid: Sequence[tuple[Vec, ...]], rev: Router, own: float, ties: Ties | None
) -> tuple[Vec, ...] | None:
    """A cable along the routes laid (each box, lead, …, point) to the spot where it turns off to
    its point (rev: its router searched from the point, own: its cost from the lead): the spot on
    the grid past the lead with the cheapest route, of equal ones the farthest along, if it costs
    at most BUNDLE_SLACK more than own; the turn-off not back along the route nor over the box.
    None if no spot is so."""
    grid = rev.grid
    box = laid[0][0]
    best: tuple[float, float, tuple[Vec, ...]] | None = None
    for path in laid:
        along = 0.0  # from the box; the lead is BOX_LEAD_MM of it
        for i in range(len(path) - 2):  # up to the last cell before the point
            a, b = path[i], path[i + 1]
            span = (b - a).length()
            for n in range(int(span // STEP) + 1):
                p = a + (b - a) * (n * STEP / span) if span > 0 else a
                shared = along + (p - a).length() - BOX_LEAD_MM
                if shared <= 0 or (grid.center(grid.index(p)) - p).length() > 1.0:
                    continue
                cost = shared + rev.cost(p)
                if cost > own + BUNDLE_SLACK + 1e-6:
                    continue
                if best is not None and (-cost, shared) <= (-best[1], best[0]):
                    continue
                tail = list(reversed(rev.route(End(p, False), pick=ties)))
                raw = [*path[: i + 1], p, *tail]
                if _turns_back(raw) or _over(tail, box):
                    continue
                best = (shared, cost, tuple(simplify(raw)))
            along += span
    return best[2] if best is not None else None


def _turns_back(path: Sequence[Vec]) -> bool:
    """The route goes back along itself somewhere: two pieces in a row in opposite directions."""
    pts = [p for k, p in enumerate(path) if k == 0 or (p - path[k - 1]).length() > 1e-6]
    for a, b, c in zip(pts, pts[1:], pts[2:], strict=False):
        u, v = b - a, c - b
        lu, lv = u.length(), v.length()
        opposite = u.x * v.x + u.y * v.y < 0
        if opposite and abs(u.x * v.y - u.y * v.x) <= 1e-6 * lu * lv:
            return True
    return False


def _over(path: Sequence[Vec], box: Vec) -> bool:
    """The piece passes over the box (closer than half its lead)."""
    if len(path) < 2:
        return len(path) == 1 and (path[0] - box).length() < BOX_LEAD_MM / 2
    line = LineString([v.as_tuple() for v in path])
    return line.distance(Point(box.as_tuple())) < BOX_LEAD_MM / 2


@dataclass(frozen=True)
class _Via:
    """A route through box leads (_via_lead): the router, where it goes and the straight
    pieces from and into the boxes."""

    router: Router
    to: End
    before: tuple[Vec, ...]
    after: tuple[Vec, ...]
    ties: Ties | None = None

    def path(self) -> tuple[Vec, ...]:
        return tuple(self.router.route(self.to, self.before, self.after, self.ties))


def _via_lead(
    start: tuple[Vec, Vec] | None,
    end: tuple[Vec, Vec] | None,
    router: Router,
    target: End,
    ties: Ties | None = None,
) -> _Via | None:
    """A cable through the leads of its boxes (_one_side): start is (box, lead) when it leaves a
    box from a side, end is (lead, box) when it comes into one; otherwise the run's own router
    and target. A route that turns back over a box is tried again kept off the stubs (as low
    voltage off power); None if it still does, or if a lead is outside the router's area."""
    stubs = [s for s in (start, end) if s is not None]
    if not all(router.area.contains(Point(v.as_tuple())) for s in stubs for v in s):
        return None
    to = End(end[0], False) if end is not None else target
    boxes = ([Point(start[0].as_tuple())] if start else []) + (
        [Point(end[1].as_tuple())] if end else []
    )
    for beside in ((), tuple(stubs)):
        begin = End(start[1], False) if start is not None else router.source
        used = router.rebased(begin, beside)
        rest = used.route(to, pick=ties)
        line = (
            LineString([v.as_tuple() for v in rest]) if len(rest) > 1 else Point(rest[0].as_tuple())
        )
        if all(line.distance(p) >= BOX_LEAD_MM / 2 for p in boxes):
            return _Via(used, to, start[:1] if start else (), end[1:] if end else (), ties)
    return None
