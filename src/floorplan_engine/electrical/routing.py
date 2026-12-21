"""Cable routing on the plan: inside rooms, through door openings and, if the way round through
a door is long, through a wall that may be drilled.

The plan is split into a grid with step STEP. Cells inside rooms and in door openings are
free (at least CLEARANCE from walls), windows are blocked. The path is the shortest on the grid
with a TURN_COST penalty per turn, so a route goes in straight runs at 90°. The path is computed
once from a source (panel, box) to all its targets at once.

Walls (decision 2026-11-11): a wall between two rooms of the flat that is not load-bearing and no
thicker than WALL_DRILL_MAX (or explicitly `partition: true`) may be drilled (drillable_walls).
So may a partition inside one room (decision 2026-11-24): a wall with the same room on both
sides, such as the partition of an entrance hall that is part of the kitchen-living room, by the
same rule; the box it ends at (thicker than WALL_DRILL_MAX, or with nothing of the flat behind)
stays solid. A short one, no longer than LEDGE_MAX (decision 2026-12-20, route_bands.ledge: the
end of a bathroom wall sticking into the kitchen-living room), is a ledge and stays solid too: the
room goes on past its free end, so the cables go round it rather than through one hole (on the
lanes round it, axes.round_ledges). A wall marked `partition: true` is never a ledge.
Its band plus CLEARANCE on each side is open, a pass across it costs about WALL_PASS_COST
whatever the thickness (spread over the cells across the band); running along a wall inside its
band costs several times the cable and is not worth it. Load-bearing walls, outer walls and thick
walls (shafts, pylons, boxes) are never crossed: a room behind one is reached only through an
opening.

Openings cost like a wall on the ceiling (decision 2026-11-23, ceiling_passes): a route on the
ceiling passes a door or an opening above it, through the same wall the estimate drills
(chases.wall_holes), so on the ceiling plane the strip of every door and opening whose top is
lower than the ceiling (below_ceiling; a door without a height is DOOR_TOP_MM) costs WALL_PASS_COST
too, as a drillable wall (less PASS_FAVOUR, half a grid step, so an exact tie goes through the
opening); a door and the opening of the neighbour at the same spot are one band (the cost is the
maximum per cell, not a sum). An opening up to the ceiling is free, and on the floor every
opening is free: there is no wall under a door. So a route takes the opening only when it is
shorter that way with the pass counted, otherwise it goes straight through a drillable wall.

A ready hole is free (decision 2026-11-23, holes): where a line of the build has already crossed a
band on the same plane and circuit (wiring_routes.route_runs routes lines one after another and
passes the crossings on), the cells of the band within WALL_HOLE_SHARE of that crossing cost a
residual per cell instead of the pass, so the next lines follow into the same hole, as the
estimate counts them (one hole for lines closer than WALL_HOLE_SHARE). The residual is
HOLE_CELL_COST for a hole made by a line of the same source (own) and twice that for any other
line's hole: it only decides ties, so that a route leaves the band at once instead of running
along it, and that cables of one box or flush box leave it together rather than split between two
holes at the same length.

Equal costs (decision 2026-11-28, Router.route pick, route_ties.py): among routes of the same
cost the one over no other point, crossing fewer lines of other groups and running on the cells of
the lines of its own group already routed on the plane, so they make one bundle. A separate
lexicographic score over the cheapest paths the search found, not a cost: no route gets dearer,
the search and its cache stay as they are. Only at right angles.

Any angle (any_angle: economy, docs/wiring-variants.md): the search goes in eight directions
without a turn penalty, then the path is pulled tight (pull): corners are cut where a straight
segment lies fully in the free area at least CLEARANCE from walls. The approach to a wall
point is as usual, perpendicular to the wall. This is only for ceiling and floor: on walls a
route is always vertical (chases in chases.py).

Jog at the drop (decision 2026-11-18, slide_jog): the grid runs on cell centres, so a point off
them, or one whose line passes a wall end within CLEARANCE, got a short sideways step right at
its wall — a zigzag where the elevations round every turn with the cable's radius. The step is
slid back along the route to the farthest spot from which the route runs on the point's line,
and disappears if the whole piece is clear. Since 2026-12-21 at both ends: a route out of a
ceiling light, a wall point or the panel off the cell centres had the same step at its start.

Hook at an end (decision 2026-12-21, slide_hook): for the same reason a route ran past the line of
a point off the cell centres by up to half a step and came back to it by a short end piece — a
bracket between two ceiling lights of one row laid on the grid row 20 mm beside them, a light
joined from the cell beyond it. The corner of the join (_join) cannot help: the overshoot is the
grid path's own piece. So after the search the piece before the end piece is moved onto the
point's line where it stays clear (as the jog), at both ends, before the jog is slid
(settle_ends); the point never moves. A box lead is added after that and kept as it is. At any
angle (economy) too, on the pieces of the pulled path that run along the axes: the pull keeps the
joins to the points, so their hooks and jogs were the same.

Length weight (decision 2026-11-23, Router weight): a step costs its length × weight, the
penalties (turn, pass, hole, apart) stay as they are. 1 for every line but a 12 V LED line from
the panel: its cross-section goes by the voltage drop over its length (led_supply.section_for), so
a metre of it weighs more (led_supply.length_weight) and the route takes a pass or a turn sooner
than a detour.

Low-voltage apart from power (decision 2026-11-13, apart_cells): an internet or TV cable keeps
APART from a power cable running the same way and crosses it at 90°. A step along a power piece
closer than APART costs APART_COST more, a step across it costs nothing extra, so the route goes
beside the power bundle and comes close only where there is no other way (a narrow corridor,
a socket block) or the way round is much longer (decision 2026-12-15: a metre beside power is worth
3.5 m of detour, so a cable does not go through a bathroom to avoid half a metre in the corridor):
the rule is a cost, not a ban. Within PANEL_FREE of the panel (decision
2026-11-18, calm) neither applies: all cables leave the panel together, so there the route goes
the short way, beside power or across it at any spot. Only for routes at right angles: at any
angle there is no "the same way".

Room axes (path "axes", decision 2026-12-18, axes.py, Router lanes): in a room with axes a ceiling
cell off them costs OFF_LANE_COST more, so the route keeps to the box line and the axes even when
longer and leaves them only where they do not reach; there is always a route. The jog at the drop
is not slid in the search then: the pieces are put onto the axis lines afterwards
(axes.snap_path), and only then is the jog slid (decision 2026-12-21, wiring_routes._on_lanes):
what is not on an axis does not stay on a grid column. The piece before the jog moves onto the
line of the route's end only as far as it runs off the lane lines (axes.on_lane), so the jog
disappears when that piece is clear or goes to where it meets its lane; a piece on a lane line
stays there (a point a few cm off a lane approached along the lane keeps its step). A step in the
middle between a lane piece and a piece off the lanes that continues it goes too, after internet
and TV are routed (decision 2026-12-21, axes.align_path, wiring_routes.align_runs): the off-lane
piece is put onto the lane's line; the costs here do not change.

The bands are in route_bands.py, the grid, its searches and the path helpers in route_grid.py, the
search inputs, the band and hole costs and the memo of searches in route_search.py; here the
router and its debug trace.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import shapely
from shapely.geometry import Point, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical import trace
from floorplan_engine.electrical.route_bands import Crossing, opening_strip
from floorplan_engine.electrical.route_grid import (
    APART,
    CLEARANCE,
    Grid,
    fit_path,
    settle_ends,
    simplify,
)
from floorplan_engine.electrical.route_search import End, Lanes, SearchInputs, search
from floorplan_engine.model.geometry import Vec

# Re-exported: drawing/ and epd/ import them from here
__all__ = ["CLEARANCE", "fit_path", "opening_strip"]

# Choice of the grid path among the cheapest ones to a target cell (Router.route, route_ties)
Pick = Callable[["Router", int], list[Vec]]


def _join(node: Vec, cell: Vec, vertical_wall: bool) -> list[Vec]:
    """From the connection point to the cell centre in two pieces at 90°: away from the wall
    first.
    """
    if abs(node.x - cell.x) < 1e-6 or abs(node.y - cell.y) < 1e-6:
        return [node]
    corner = Vec(cell.x, node.y) if vertical_wall else Vec(node.x, cell.y)
    return [node, corner]


class Router:
    """Routes from one source to many targets in a given area. any_angle allows any angle
    (economy): the shortest path is pulled tight instead of running at 90°. walls are bands of
    drillable walls (drillable_walls) and passes the strips of openings lower than the ceiling
    (ceiling_passes, only for a router of the ceiling plane): open, but a pass costs
    WALL_PASS_COST per cell; the pull stays in the area itself, so it does not cut through a wall
    where the search did not. holes are crossings of lines already routed on this plane and
    circuit (crossings): the band within WALL_HOLE_SHARE of each is free; own are those of them
    made by lines of the same source, cheaper by the tie-break (HOLE_CELL_COST). beside are the
    routes of power cables a low-voltage route keeps APART from (apart_cells), except within
    PANEL_FREE of calm (the panel); at any angle they are not looked at. weight is the cost of a
    millimetre of route (1; more for a 12 V LED line, weighted). lanes are the room axes of the
    ceiling (path "axes", decision 2026-12-18, axes.py): a cell of such a room off them costs
    OFF_LANE_COST more; only at right angles. over are the ceiling points the route does not pass
    over (decision 2026-12-21): a cell over one costs OVER_COST more, at any angle the pull does not
    cut over one either."""

    def __init__(
        self,
        area: BaseGeometry,
        source: End,
        any_angle: bool = False,
        walls: Sequence[Polygon] = (),
        beside: Sequence[Sequence[Vec]] = (),
        calm: Vec | None = None,
        passes: Sequence[Polygon] = (),
        holes: Sequence[Crossing] = (),
        own: Sequence[Crossing] = (),
        weight: float = 1.0,
        lanes: Lanes | None = None,
        over: Sequence[Vec] = (),
    ) -> None:
        self.area = area
        # Only the points in the area count: a search in one room does not change (nor run
        # again, route_search.search_memo) when a light or a box elsewhere moves
        self.over = tuple(p for p in over if area.covers(Point(p.x, p.y)))
        self.weight = weight
        self.lanes = None if any_angle else lanes
        self.walls = tuple(walls)
        self.passes = tuple(passes)
        self.holes = tuple(holes)
        self.own = tuple(c for c in own if c in self.holes)
        self.source = source
        self.any_angle = any_angle
        self.beside = () if any_angle else tuple(tuple(path) for path in beside)
        self.calm = calm if self.beside else None
        inputs = SearchInputs(
            area,
            source,
            any_angle,
            self.walls,
            self.beside,
            self.calm,
            self.passes,
            self.holes,
            self.own,
            weight,
            self.lanes,
            self.over,
        )
        self.grid, self.start, self.prev, self.dist = search(inputs)

    @property
    def bands(self) -> tuple[Polygon, ...]:
        """What a route pays to cross: drillable walls and, on the ceiling, openings."""
        return (*self.walls, *self.passes)

    def apart_from(self, beside: Sequence[Sequence[Vec]], calm: Vec | None = None) -> Router:
        """The same router for a low-voltage cable that keeps APART from the given power
        routes, but not within PANEL_FREE of calm (the panel); itself when there is nothing to
        keep from (or at any angle)."""
        if not beside or self.any_angle:
            return self
        return Router(
            self.area,
            self.source,
            self.any_angle,
            self.walls,
            beside,
            calm,
            self.passes,
            self.holes,
            self.own,
            self.weight,
            self.lanes,
            self.over,
        )

    def with_holes(self, holes: Sequence[Crossing], own: Sequence[Crossing] = ()) -> Router:
        """The same router with these ready holes (own: those made by lines of its source); itself
        when it has no bands to open or already has them."""
        holes, own = tuple(holes), tuple(c for c in own if c in holes)
        if not self.bands or (holes, own) == (self.holes, self.own):
            return self
        return Router(
            self.area,
            self.source,
            self.any_angle,
            self.walls,
            self.beside,
            self.calm,
            self.passes,
            holes,
            own,
            self.weight,
            self.lanes,
            self.over,
        )

    def rebased(self, source: End, beside: Sequence[Sequence[Vec]] = ()) -> Router:
        """The same area, bands and holes from another source, kept APART from beside (box leads,
        box_leads._via_lead) instead of its own; itself when nothing changes."""
        if source == self.source and not beside and not self.beside:
            return self
        return Router(
            self.area,
            source,
            self.any_angle,
            self.walls,
            beside,
            None,
            self.passes,
            self.holes,
            self.own,
            self.weight,
            self.lanes,
            self.over,
        )

    def with_over(self, over: Sequence[Vec]) -> Router:
        """The same router kept off these points too (decision 2026-12-21: the ceiling boxes a
        line passed over, wiring_routes._off_boxes); itself when it already is."""
        extra = tuple(p for p in over if p not in self.over and self.area.covers(Point(p.x, p.y)))
        if not extra:
            return self
        return Router(
            self.area,
            self.source,
            self.any_angle,
            self.walls,
            self.beside,
            self.calm,
            self.passes,
            self.holes,
            self.own,
            self.weight,
            self.lanes,
            (*self.over, *extra),
        )

    def weighted(self, weight: float) -> Router:
        """The same router with a millimetre of route costing weight; itself if it already
        does."""
        if weight == self.weight:
            return self
        return Router(
            self.area,
            self.source,
            self.any_angle,
            self.walls,
            self.beside,
            self.calm,
            self.passes,
            self.holes,
            self.own,
            weight,
            self.lanes,
            self.over,
        )

    def cost(self, node: Vec) -> float:
        """Route cost to the point (with turns); infinity if unreachable."""
        cell = self.grid.nearest_free(node, open_only=True)
        costs = [self.dist[s] for s in range(cell * 4, cell * 4 + 4) if s in self.dist]
        return min(costs, default=float("inf"))

    def route(
        self,
        target: End,
        before: Sequence[Vec] = (),
        after: Sequence[Vec] = (),
        pick: Pick | None = None,
    ) -> list[Vec]:
        """The route to target; before and after are straight pieces added at its ends (the lead
        out of a box, box_leads.one_side), kept in the route and its trace. pick chooses the
        cells among the routes of equal cost (route_ties.Ties: beside the own group's cables,
        decision 2026-11-28); only at right angles, the search and its cost stay the same."""
        cell = self.grid.nearest_free(target.node, open_only=True)
        if pick is not None and not self.any_angle:
            cells = pick(self, cell)
        else:
            cells = self.grid.path(self.prev, self.dist, cell)
        middle = self.grid.pull(cells) if self.any_angle else cells
        head = _join(self.source.node, middle[0], self.source.vertical_wall)
        tail = list(reversed(_join(target.node, middle[-1], target.vertical_wall)))
        out = simplify([*head, *middle, *tail])
        # The hooks at the ends taken off and the jogs slid back (settle_ends), at any angle too
        # (its pieces along the axes; decision 2026-12-21). The leads before and after stay as
        # given: not slid; along the room axes the route keeps to its lanes, is put onto their
        # lines afterwards (axes.snap_path) and slid there, off the lane lines only
        # (wiring_routes._on_lanes)
        if self.lanes is None:
            out = settle_ends(out, self.grid)
        out = simplify([*before, *out, *after])
        if trace.on():
            trace.emit(
                RouteTrace(
                    self.area,
                    self.walls,
                    self.grid,
                    self.start,
                    cell,
                    self.dist,
                    self.source.node,
                    target.node,
                    tuple(cells),
                    tuple(out),
                    self.cost(target.node),
                    self.any_angle,
                    self.passes,
                    self.holes,
                    self.own,
                )
            )
        return out


@dataclass(frozen=True)
class RouteTrace:
    """One routed line for the debug trace (trace.py): the router's area and grid, the search
    costs from its source, the grid path before pull and the final route. Shared with the router,
    not copied: read only."""

    area: BaseGeometry
    walls: tuple[Polygon, ...]
    grid: Grid
    start: int  # source cell
    target: int  # target cell
    dist: dict[int, float]  # search cost of each state (cell · 4 + direction)
    source: Vec
    end: Vec
    cells: tuple[Vec, ...]  # cell centres of the found path, before pull and the end joins
    path: tuple[Vec, ...]  # the route as returned
    cost: float  # search cost to the target, mm of cable × weight with turn and wall penalties
    any_angle: bool
    passes: tuple[Polygon, ...] = ()  # openings lower than the ceiling (a ceiling router)
    holes: tuple[Crossing, ...] = ()  # ready holes the router saw
    own: tuple[Crossing, ...] = ()  # those of them made by lines of the same source

    def cell_cost(self, idx: int) -> float:
        """Cheapest search cost to the cell over its directions; infinity if unreached."""
        return min(
            (self.dist[s] for s in range(idx * 4, idx * 4 + 4) if s in self.dist),
            default=float("inf"),
        )

    @property
    def wall_cells(self) -> int:
        """Path cells in the band of a drillable wall: more than 0 means the route goes through
        a wall (paid or through a ready hole)."""
        return self._in_band(self.walls)

    @property
    def pass_cells(self) -> int:
        """Path cells in the band of an opening lower than the ceiling: the route passes above a
        door or an opening."""
        return self._in_band(self.passes)

    @property
    def hole_cells(self) -> int:
        """Path cells in a band at a ready hole: the route followed a line routed before."""
        return sum(1 for c in self.cells if self.grid.index(c) in self.grid.opened)

    def _in_band(self, strips: Sequence[Polygon]) -> int:
        if not strips or not self.cells:
            return 0
        zone = shapely.unary_union(list(strips)).buffer(CLEARANCE)
        hit = shapely.contains_xy(zone, [c.x for c in self.cells], [c.y for c in self.cells])
        return int(sum(bool(h) for h in hit))


def beside_mm(path: Sequence[Vec], others: Sequence[Sequence[Vec]]) -> float:
    """How much of a route at right angles runs the same way as the other routes closer than
    APART, mm: what a low-voltage cable could not keep apart from power."""
    total = 0.0
    spans: dict[bool, list[tuple[float, float, float]]] = {True: [], False: []}
    for other in others:
        for a, b in itertools.pairwise(other):
            if abs(a.y - b.y) <= 0.5 < abs(a.x - b.x):
                spans[True].append((a.y, min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) <= 0.5 < abs(a.y - b.y):
                spans[False].append((a.x, min(a.y, b.y), max(a.y, b.y)))
    for a, b in itertools.pairwise(path):
        horizontal = abs(a.y - b.y) <= 0.5 < abs(a.x - b.x)
        if not horizontal and not (abs(a.x - b.x) <= 0.5 < abs(a.y - b.y)):
            continue
        fixed = a.y if horizontal else a.x
        lo, hi = (min(a.x, b.x), max(a.x, b.x)) if horizontal else (min(a.y, b.y), max(a.y, b.y))
        near = sorted(
            (max(lo, s_lo), min(hi, s_hi))
            for s_fixed, s_lo, s_hi in spans[horizontal]
            if abs(s_fixed - fixed) < APART - 1e-6 and min(hi, s_hi) > max(lo, s_lo)
        )
        end = lo
        for s_lo, s_hi in near:
            total += max(s_hi - max(s_lo, end), 0.0)
            end = max(end, s_hi)
    return total
