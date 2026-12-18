"""Cables out of a junction box on the ceiling (floor) through its lead, after the line search.

- a box with 2 to ONE_SIDE_MAX cables takes them all from one side (decision 2026-11-18,
  one_side): they leave it together, straight, for BOX_LEAD_MM and part only there, so the
  cables lie evenly; a box with more cables takes from one side the cables to the points of one
  wall (decision 2026-12-14, _bundles), the others keep their routes;
- cables of one box to the points of one wall run as one line (decision 2026-12-14, _share): the
  next cable follows the routes of the ones before it from the lead and turns off to its point
  where that costs at most BUNDLE_SLACK more than its own way from the lead (_branch);
- along the room axes (path "axes", decision 2026-12-18, axes.py): every cable of a box beside a
  box line leaves it through one lead towards the line (axis_leads, _axis_side).

The lines themselves are searched in wiring_routes.route_runs; here each cable is searched
again from its router (Way) through the leads (_via_lead).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from shapely.geometry import LineString, Point

from floorplan_engine.electrical import trace
from floorplan_engine.electrical.axes import BOX_ROWS
from floorplan_engine.electrical.route_grid import STEP, TURN_COST, length, simplify
from floorplan_engine.electrical.route_search import End
from floorplan_engine.electrical.route_ties import Ties
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring_context import Context
from floorplan_engine.electrical.wiring_model import JunctionBox, Run
from floorplan_engine.model.geometry import Vec

# A box on the ceiling (floor) with this many cables or fewer takes them all from one side
# (decision 2026-11-18, one_side): they leave it together, straight, for BOX_LEAD_MM
ONE_SIDE_MAX = 3
BOX_LEAD_MM = 150.0
# mm: a cable to a point of a wall follows the cables of its box to that wall (decision
# 2026-12-14, _share) if that costs at most this much more than its own way: one turn
BUNDLE_SLACK = TURN_COST
# mm: a point of a wall this close to the box along the wall is on neither side of it (_bundles)
ABREAST_MM = 3 * STEP
SIDES = (Vec(1.0, 0.0), Vec(0.0, 1.0), Vec(-1.0, 0.0), Vec(0.0, -1.0))

# A routed line's router, its target end and its choice among equal routes (route_ties)
Way = tuple[Router, End, Ties | None]


def with_path(r: Run, path: tuple[Vec, ...]) -> Run:
    """The run along another path, its plan length with it."""
    return replace(r, path=path, plan_mm=length(path))


def axis_leads(ctx: Context, boxes: Sequence[JunctionBox]) -> dict[str, Vec]:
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


def one_side(
    ctx: Context,
    boxes: Sequence[JunctionBox],
    runs: Sequence[Run],
    ways: Sequence[Way | None],
) -> list[Run]:
    """A box on the ceiling (floor) with 2 to ONE_SIDE_MAX cables takes them all from one side
    (decision 2026-11-18): the cables run together, straight, BOX_LEAD_MM out of that side and
    part only there, so they lie evenly. A box with more cables takes so the cables from it to the
    points of one wall (decision 2026-12-14); its other cables keep their routes. The side is the
    one with the shortest cables in all, with its lead inside the room and no cable turning back
    over the box (_via_lead). A cable between two boxes of 2 to ONE_SIDE_MAX cables goes through
    both leads. A wall box needs none of it: its cables all come down from the top. Out of the
    lead the cables to one wall run as one line (_share). ways are each run's router, target end
    and choice among equal routes. A box beside a box line (axis_leads, path "axes", decision
    2026-12-18) takes every cable, whatever their number, from the side facing the line through
    its lead there (_axis_side)."""
    walls = _walls_of(ctx)
    on_axis = axis_leads(ctx, boxes)
    out = list(runs)
    nodes = {b.id: b.anchor.node for b in boxes}
    leads: dict[str, Vec] = {}  # boxes whose every cable takes the side: the lead in front of it
    for b in boxes:
        if not b.on_ceiling:
            continue
        mine = [k for k, r in enumerate(out) if b.id in (r.source, r.target)]
        lead = on_axis.get(b.id)
        if lead is not None:
            leads[b.id] = lead
            _axis_side(mine, out, ways, nodes, leads)
            continue
        whole = 2 <= len(mine) <= ONE_SIDE_MAX
        bundles = [mine] if whole else _wall_bundles(b, mine, out, ways, walls)
        for ks in bundles:
            if any(ways[k] is None for k in ks):
                continue
            best = _best_side(b, ks, out, ways, walls, nodes, leads)
            if best is None:
                continue
            side_lead, paths, vias = best
            if whole:
                leads[b.id] = side_lead
            for k, path in paths.items():
                if trace.on():  # the search out of the lead, for trace
                    with trace.scope(line=out[k].id, group=out[k].group, stage="one_side"):
                        vias[k].path()
                out[k] = with_path(out[k], path)
    return out


def _best_side(
    box: JunctionBox,
    ks: Sequence[int],
    runs: Sequence[Run],
    ways: Sequence[Way | None],
    walls: dict[str, tuple[str, str]],
    nodes: dict[str, Vec],
    leads: dict[str, Vec],
) -> tuple[Vec, dict[int, tuple[Vec, ...]], dict[int, _Via]] | None:
    """The side of the box its cables ks leave by (one_side): the lead, the cables' routes and
    their searches through it; of the sides the one with the shortest routes in all, each cable
    alone to a wall of another counted BUNDLE_SLACK longer. None if no side lets them all go."""
    best: tuple[float, Vec, dict[int, tuple[Vec, ...]], dict[int, _Via]] | None = None
    for side in SIDES:
        here = {**leads, box.id: box.anchor.node + side * BOX_LEAD_MM}
        vias = _vias(ks, runs, ways, nodes, here)
        if vias is None:
            continue
        paths, alone = _share(box, here[box.id], runs, ways, walls, vias)
        total = sum(length(p) for p in paths.values()) + alone * BUNDLE_SLACK
        if best is None or total < best[0] - 1e-6:
            best = (total, here[box.id], paths, vias)
    return None if best is None else best[1:]


def _axis_side(
    mine: Sequence[int],
    out: list[Run],
    ways: Sequence[Way | None],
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
        out[k] = with_path(out[k], path)


def _wall_bundles(
    box: JunctionBox,
    mine: Sequence[int],
    runs: Sequence[Run],
    ways: Sequence[Way | None],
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
    ways: Sequence[Way | None],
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
    ways: Sequence[Way | None],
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
    ways: Sequence[Way | None],
    walls: dict[str, tuple[str, str]],
    vias: dict[int, _Via],
) -> tuple[dict[int, tuple[Vec, ...]], int]:
    """Routes of the cables out of the lead (decision 2026-12-14) and how many cables to a wall
    of another cable go alone: the cables from the box to the points of one wall run as one line
    (_one_line). Not at any angle (economy): slanted pieces are not bundled."""
    paths = {k: v.path() for k, v in vias.items()}
    alone = 0
    if any(v.router.any_angle for v in vias.values()):
        return paths, alone  # at any angle (economy) the cables are not bundled (route_ties)
    for ks in _bundles(box.id, box.anchor.node, sorted(paths), runs, ways, walls):
        if len(ks) < 2:
            continue
        laid, single = _one_line(ks, lead, ways, paths)
        paths |= laid
        alone += single
    return paths, alone


def _one_line(
    ks: Sequence[int],
    lead: Vec,
    ways: Sequence[Way | None],
    paths: dict[int, tuple[Vec, ...]],
) -> tuple[dict[int, tuple[Vec, ...]], int]:
    """The cables ks to one wall as one line out of the lead, and how many of them go alone. One
    of them goes its own way (the trunk); each next one, the farthest first, follows the routes
    laid before it and turns off to its point at the spot farthest along them where its route
    costs at most BUNDLE_SLACK more than its own way from the lead (_branch); else it goes alone.
    The trunk is the cable with the shortest routes in all, each cable alone counted BUNDLE_SLACK
    longer: of equal lengths the one where the cables run together."""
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
    return best[1], best[2]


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
    ties: Ties | None

    def path(self) -> tuple[Vec, ...]:
        return tuple(self.router.route(self.to, self.before, self.after, self.ties))


def _via_lead(
    start: tuple[Vec, Vec] | None,
    end: tuple[Vec, Vec] | None,
    router: Router,
    target: End,
    ties: Ties | None,
) -> _Via | None:
    """A cable through the leads of its boxes (one_side): start is (box, lead) when it leaves a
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
