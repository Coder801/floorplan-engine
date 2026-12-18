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
- a box on the ceiling (floor) takes its cables from one side through a lead, and its cables
  to one wall run as one line (decisions 2026-11-18, 2026-12-14): box_leads.one_side, after the
  search;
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
  towards the line (box_leads.axis_leads);
- a drop never crosses an opening (detours.py, Context.drop): to a point under a window the
  cable goes down beside the window and turns at 90° along the wall to the point; the route on
  the ceiling ends at the drop, the turn is part of the rise (_turn).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical import trace
from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.axes import snap_path
from floorplan_engine.electrical.box_leads import Way, one_side, with_path
from floorplan_engine.electrical.boxes import anchor_end
from floorplan_engine.electrical.detours import turn_mm
from floorplan_engine.electrical.route_bands import Crossing, crossings, room_area
from floorplan_engine.electrical.route_grid import fit_path, is_ortho, length
from floorplan_engine.electrical.route_search import WALL_HOLE_SHARE, End
from floorplan_engine.electrical.route_ties import Laid, Ties
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring_context import END_ALLOWANCE, Context, Link
from floorplan_engine.electrical.wiring_model import Circuit, JunctionBox, Route, Run
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import WireEdit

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
        manual[rid] = with_path(r, path)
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
    found: dict[int, tuple[Run, Way | None]] = {}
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
    ways = [found[k][1] for k, _ in todo]  # each run's router and target, for one_side
    if beside is None:
        runs = one_side(ctx, boxes, runs, ways)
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
        out.append(r if path == r.path else with_path(r, path))
    return out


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
    found: dict[int, tuple[Run, Way | None]],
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


def _mid(c: Crossing) -> Vec:
    """The middle of a crossing of a wall or an opening band: where its hole is."""
    return (c[0] + c[1]) * 0.5


def _same_holes(old: Sequence[Vec], new: Sequence[Vec], bands: Sequence[Polygon]) -> bool:
    """Both routes cross the walls and openings at the same places, within 1 mm."""
    a, b = crossings(old, bands), crossings(new, bands)
    return len(a) == len(b) and all(
        (_mid(p) - _mid(q)).length() <= 1.0 for p, q in zip(a, b, strict=True)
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
        for c in crossings(path, bands):
            if all((_mid(h) - _mid(c)).length() >= WALL_HOLE_SHARE for h, _ in made):
                made.append((c, ln.source))
