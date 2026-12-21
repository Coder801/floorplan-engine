"""What every part of the wiring shares: the context of a build (plan, connection points, panel,
routers from it), a link (a line of the topology before routing), the point kinds and the cable
allowances, and the small rules used by more than one part.

Line length = plan path + vertical from the connection point to the ceiling (or floor) at
both ends + tails: at the panel the cable runs down to the floor (the panel height, Context.tail),
at other connections END_ALLOWANCE. A chain of lights leaves a LIGHT_LOOP loop at each ceiling
light (light_chains.py, wiring_links.py).

A cable between two points is on the ceiling wherever a ceiling point is at either end
(between_plane); from a point to the route plane it rises to the ceiling or drops to the floor
(rise, rise_from). Two mechanisms of one frame (FRAME_SPAN along the wall at one height,
same_frame) are joined by a jumper that stays in the wall; so are two wall points on one
vertical (decision 2026-11-28, wall_jump: same wall, at most VERTICAL_JUMP_MAX apart along it,
any heights), the cable straight up or down the wall between them, not via the ceiling or the
floor. A chain visits its points by the plan distance (along the axes, as a route at right
angles runs; straight at any angle) plus the verticals of each link (decision 2026-11-28,
Context.nearest_chain): nearest first, then improved by 2-opt and moving single points on the
same costs, so a wall point, a drop from the ceiling and a climb back, goes to the tail of a
chain. With one_feed
(decision 2026-11-13) one cable of a group comes into a room and branches there; where every
panel line has its own breaker (premium panel, proper layout: lines.per_line) each box and each
switch keeps a panel line of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from shapely.geometry import Point, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.axes import RoomAxes, all_lanes
from floorplan_engine.electrical.detours import drop_offset, slant_offset
from floorplan_engine.electrical.panel import scheme_of
from floorplan_engine.electrical.route_bands import Crossing
from floorplan_engine.electrical.route_search import End, Lanes
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring_model import Circuit, Route
from floorplan_engine.model.geometry import RoomGeometry, Vec
from floorplan_engine.model.schema import Board, Electrical, ElectricalPoint, Plan, PointType

END_ALLOWANCE = 200.0  # mm: cable tail at every connection except the panel
LIGHT_LOOP = 600.0  # mm: cable loop at each ceiling light of a chain, 30 cm each way
SWITCH_TYPES = frozenset({PointType.SWITCH, PointType.PASS_SWITCH, PointType.CROSS_SWITCH})
# Lighting in a room goes through a box (decision 2026-10-21), unless in a chain (light_wiring)
LIGHT_TYPES = frozenset(
    {
        PointType.LIGHT,
        PointType.DOWNLIGHT,
        PointType.PENDANT,
        PointType.SCONCE,
        PointType.SWITCH,
        PointType.PASS_SWITCH,
        PointType.CROSS_SWITCH,
        PointType.LED_OUTPUT,
    }
)
LAMP_TYPES = LIGHT_TYPES - SWITCH_TYPES  # lights and LED outputs, without switches
FRAME_SPAN = 100.0  # mm along the wall: mechanisms this close at one height share a frame
CHAIN_GAIN = 1.0  # mm: a chain order is changed only for a cable shorter by more than this
# mm along the wall: two wall points this close sideways are on one vertical (decision
# 2026-11-28, wall_jump; assumption: within one chase, a box width)
VERTICAL_JUMP_MAX = 100.0


def one_feed(elec: Electrical) -> bool:
    """One cable of a group into a room, branching there; False where every line from the panel
    has its own breaker (premium panel or proper layout, as lines.per_line)."""
    return not (elec.mode == "proper" or scheme_of(elec) == "premium")


def group_route(elec: Electrical, group: str, pts: Sequence[ElectricalPoint]) -> Route:
    """Plane of a group's lines: its cable's route if it has one, else the shared electrical
    route (wiring variant); lighting (only ceiling lights and switches) runs on the ceiling even
    with a floor route, otherwise cable from the floor to a light would cross the room volume."""
    cable = next((c for c in elec.cables if c.group == group), None)
    floor = cable.route == "floor" if cable is not None else elec.route == "floor"
    lighting = any(p.ceiling is not None for p in pts) and all(
        p.ceiling is not None or p.type in SWITCH_TYPES for p in pts
    )
    return "floor" if floor and not lighting else "ceiling"


def same_frame(a: ElectricalPoint, b: ElectricalPoint) -> bool:
    """Two wall points side by side in one frame: the cable between them does not leave the wall."""
    if a.room != b.room or a.wall != b.wall or a.offset is None or b.offset is None:
        return False
    return a.height == b.height and abs(a.offset - b.offset) <= FRAME_SPAN


def wall_jump(a: ElectricalPoint, b: ElectricalPoint) -> float | None:
    """Two wall points on one vertical (decision 2026-11-28): same room and wall, at most
    VERTICAL_JUMP_MAX apart along it, at any heights; the cable between them goes straight up
    (down) the wall in the chase, not via the ceiling or the floor. Its vertical, mm (0 inside one
    frame, same_frame); None when the points are not on one vertical."""
    if a.room != b.room or a.wall != b.wall or a.wall is None:
        return None
    if a.offset is None or b.offset is None or a.height is None or b.height is None:
        return None
    if abs(a.offset - b.offset) > VERTICAL_JUMP_MAX:
        return None
    return 0.0 if same_frame(a, b) else abs(a.height - b.height)


def rise_from(height: float, ceiling: float, route: Route) -> float:
    """From a connection at height (mm from the floor) to the route plane: down to the floor or
    up to the ceiling."""
    return height if route == "floor" else max(ceiling - height, 0.0)


def rise(pt: ElectricalPoint, ceiling: float, route: Route) -> float:
    """From the connection point to the route plane, mm: up to the ceiling (a ceiling point
    gives 0) or down to the floor (a ceiling point gives the whole wall height)."""
    if pt.ceiling is not None:
        return ceiling if route == "floor" else 0.0
    assert pt.height is not None  # a wall point always has a height (validated)
    return rise_from(pt.height, ceiling, route)


def between_plane(route: Route, a: ElectricalPoint, b: ElectricalPoint) -> Route:
    """Plane of a cable from point to point: the ceiling if the route is there or either end is a
    ceiling point (no cable crosses the room volume, decision 2026-11-01), else the floor."""
    on_ceiling = route == "ceiling" or a.ceiling is not None or b.ceiling is not None
    return "ceiling" if on_ceiling else "floor"


@dataclass(frozen=True)
class Link:
    """A line of the topology before routing: from source to target, with what is known of its
    cable and vertical parts."""

    group: str
    mark: str
    mark_assumed: bool
    source: str
    target: str
    target_anchor: Anchor
    source_rise: float
    target_rise: float
    route: Route
    circuit: Circuit
    cross: bool = False  # box branch into a neighbouring room: a switch by the door outside
    ends: float | None = None  # cable at both ends, mm; None: END_ALLOWANCE and the source tail
    led: bool = False  # 12 V line from an LED supply in the panel
    wall: bool = False  # a jumper between mechanisms of one frame: straight along the wall
    jump: float = 0.0  # with wall: up (down) the wall between two points on one vertical, mm
    weight: float = (
        1.0  # cost of a millimetre of route (routing.Router weight): more for a LED line
    )


@dataclass(frozen=True)
class Context:
    """Shared by all groups: plan, connection points, panel and routes from it."""

    plan: Plan
    geoms: dict[str, RoomGeometry]
    anchors: dict[str, Anchor]
    board: Board
    board_end: End  # where the panel's cables start
    free: BaseGeometry  # the whole flat with openings, for branches to switches behind a door
    any_angle: bool = False  # ceiling and floor routes at any angle (routing.py)
    rooms: dict[str, str] = field(default_factory=dict)  # room of each point
    media: Board | None = None  # low-voltage cabinet (source "media")
    media_end: End | None = None
    walls: Sequence[Polygon] = ()  # drillable walls (route_bands.drillable_walls)
    passes: Sequence[Polygon] = ()  # openings lower than the ceiling (route_bands.ceiling_passes)
    points: dict[str, ElectricalPoint] = field(default_factory=dict)
    # Groups with a heavy load (loads.heavy_groups): their lines do not lie in a stack and draw
    # no other cables along them (decision 2026-12-14, wiring_routes._shares)
    heavy: frozenset[str] = frozenset()
    # Ceiling routes along the room axes (path "axes", decision 2026-12-18, axes.py): the axes of
    # each room with drops
    # each room with drops, one per zone of an open-plan room (model/zones.room_floors)
    axes: Mapping[str, tuple[RoomAxes, ...]] = field(default_factory=dict)
    # Routers from the panel and the cabinet by plane, without ready holes (from_source)
    routers: dict[tuple[str, Route, frozenset[str]], Router] = field(
        default_factory=dict, repr=False
    )
    lane_sets: dict[frozenset[str], Lanes | None] = field(default_factory=dict, repr=False)

    def bands(self, route: Route) -> tuple[Polygon, ...]:
        """What a route of the plane pays to cross: drillable walls on both planes, openings
        lower than the ceiling on the ceiling only (decision 2026-11-23)."""
        return (*self.walls, *self.passes) if route == "ceiling" else tuple(self.walls)

    def over_points(self, route: Route, skip: str = "") -> tuple[Vec, ...]:
        """The ceiling points a route of the plane does not pass over (decision 2026-12-21,
        Router over): on the ceiling, every ceiling point but skip (the route's source)."""
        if route != "ceiling":
            return ()
        return tuple(
            self.anchors[pid].node
            for pid, p in sorted(self.points.items())
            if p.ceiling is not None and pid != skip and pid in self.anchors
        )

    def flat_router(
        self,
        end: End,
        route: Route,
        holes: Sequence[Crossing] = (),
        rooms: frozenset[str] = frozenset(),
        skip: str = "",
    ) -> Router:
        """Router through the whole flat from the end on the plane: via openings and drillable
        walls, with the ready holes of the plane; along the axes of the rooms given (lanes_in);
        off the ceiling points but skip, the source's own (over_points)."""
        passes = self.passes if route == "ceiling" else ()
        lanes = self.lanes_in(route, rooms)
        over = self.over_points(route, skip)
        return Router(
            self.free,
            end,
            self.any_angle,
            self.walls,
            passes=passes,
            holes=holes,
            lanes=lanes,
            over=over,
        )

    def from_source(self, source: str, route: Route, rooms: frozenset[str] = frozenset()) -> Router:
        """Router from the panel ("board") or the low-voltage cabinet ("media") on the plane,
        without ready holes: the costs the topology is chosen by (what is nearest to the panel)
        and the first search of the lines from it; along the axes of the rooms given."""
        key = (source, route, rooms)
        if key not in self.routers:
            end = self.media_end if source == "media" else self.board_end
            assert end is not None  # "media" only with a cabinet (low_links.low_link)
            self.routers[key] = self.flat_router(end, route, rooms=rooms)
        return self.routers[key]

    def lanes_in(self, route: Route, rooms: frozenset[str]) -> Lanes | None:
        """The axes of these rooms for a search on the plane: only on the ceiling."""
        if route != "ceiling" or not rooms:
            return None
        if rooms not in self.lane_sets:
            self.lane_sets[rooms] = all_lanes({r: self.axes[r] for r in rooms if r in self.axes})
        return self.lane_sets[rooms]

    def axes_at(self, room: str, p: Vec) -> RoomAxes | None:
        """The axes of the room (of its zone) at p: the zone whose area holds it, else the
        nearest; None in a room without axes."""
        found = self.axes.get(room, ())
        if not found:
            return None
        at = Point(p.x, p.y)
        return min(found, key=lambda ax: (ax.area.distance(at), ax.zone))

    def laned(self, route: Route, source: str, target: str, comms: bool = False) -> bool:
        """A line goes along the room axes (decision 2026-12-18): with axes, on the ceiling, when
        neither end is a ceiling point (lines to lights and between them keep their rules) and it
        is not internet or TV (comms: they keep apart from power, wiring_routes.apart); a line
        between two points of one wall (a sconce chain) runs by its wall the old way too, not down
        to the box line and back."""
        if not self.axes or route != "ceiling" or comms:
            return False
        a, b = self.points.get(source), self.points.get(target)
        walls = [(p.room, p.wall) for p in (a, b) if p is not None and p.wall is not None]
        if len(walls) == 2 and walls[0] == walls[1]:  # both on one wall: by the wall
            return False
        return all(p is None or p.ceiling is None for p in (a, b))

    def lane_rooms(
        self,
        route: Route,
        source: str,
        target: str,
        boxes: Mapping[str, str],
        comms: bool = False,
    ) -> frozenset[str]:
        """The rooms whose axes a laned line keeps to: every room with axes, but the panel's (the
        cabinet's) room for a line out of it into another room: the panel's cables leave it the
        short way, as one bundle, and keep to the axes of the rooms they pass and come in."""
        if not self.laned(route, source, target, comms):
            return frozenset()
        if source not in ("board", "media"):
            return frozenset(self.axes)
        panel = self.media if source == "media" else self.board
        there = boxes.get(target) or self.rooms.get(target)
        if panel is None or there == panel.room:
            return frozenset(self.axes)
        return frozenset(r for r in self.axes if r != panel.room)

    def drop(
        self, pid: str, route: Route, paired: Collection[str] = ()
    ) -> tuple[Anchor, float, bool] | None:
        """Where the cable goes down to a wall point beside an opening or a wall light, or a wall
        light's own drop beside its axis (detours.py): the route end there, the wall offset of
        the drop and whether it goes into the point at 45° (a wall light's own); None when it
        goes straight above the point. paired: the points on one vertical with this one in a
        chain (wall_jump): the cable between them is on their axis already, so a wall light among
        them is no obstacle and a paired wall light keeps its drop on its axis."""
        p = self.points.get(pid)
        if p is None or p.offset is None:
            return None
        g = self.geoms[p.room]
        points = [q for q in self.points.values() if q.id not in paired]
        at = drop_offset(g, p, self.ceiling, route, points)
        slant = at is None and not paired
        if slant:
            at = slant_offset(g, p, self.ceiling, route, points)
            slant = at is not None
        a = self.anchors[pid]
        if at is None or a.wall_dir is None:
            return None
        spot = Anchor(a.pos + a.wall_dir * (at - p.offset), a.inward, a.wall_dir, a.depth)
        return spot, at, slant

    def tail(self, source: str) -> float:
        """Tail inside the panel or the cabinet down to the floor; END_ALLOWANCE elsewhere."""
        if source == "media" and self.media is not None:
            return self.media.height
        return self.board.height if source == "board" else END_ALLOWANCE

    def source_rise(self, route: Route, source: str = "board") -> float:
        """From the panel's (or the cabinet's) connection height to the route plane."""
        return rise_from(self.tail(source), self.ceiling, route)

    def nearest_chain(
        self,
        at: Vec,
        left: list[ElectricalPoint],
        route: Route = "ceiling",
        prev: ElectricalPoint | None = None,
    ) -> list[ElectricalPoint]:
        """The points in the order a cable from `at` (the point prev, or a box when None) visits
        them (decision 2026-11-28). A link costs the plan distance plus its verticals (chain_link):
        from each end to the link's plane (between_plane), nothing inside one frame (same_frame),
        so a wall point mid-chain pays the drop from the ceiling (the climb from the floor) and the
        way back. First the nearest not yet taken each time by that cost, equal costs by id; then
        the order is improved while one move makes the whole chain cheaper (_shorter): a piece
        turned round (2-opt) or one point moved elsewhere. So a wall point goes to the tail of a
        chain unless it is really on the way. The start stays where it is; `left` is emptied."""
        start = prev
        cost: dict[tuple[str | None, str], float] = {}

        def link(a: ElectricalPoint | None, b: ElectricalPoint) -> float:
            key = (None if a is None else a.id, b.id)
            if key not in cost:
                cost[key] = self.chain_link(route, at, a, b)
            return cost[key]

        out: list[ElectricalPoint] = []
        while left:
            here = prev
            p = min(left, key=lambda q: (link(here, q), q.id))
            left.remove(p)
            out.append(p)
            prev = p

        def total(order: Sequence[ElectricalPoint]) -> float:
            return sum(link(a, b) for a, b in zip((start, *order), order, strict=False))

        return _shorter(out, total)

    def chain_link(
        self, route: Route, at: Vec, a: ElectricalPoint | None, b: ElectricalPoint
    ) -> float:
        """Cost of a chain link from a (from `at`, a box, when None) to b, mm: plan distance (along
        the axes; straight at any angle, as the route runs) and the verticals to the link's plane
        at both ends (a box's own rise is the same for every point and is left out); between two
        points on one vertical only the plan and the piece up the wall between them (wall_jump)."""
        here = at if a is None else self.anchors[a.id].node
        d = self.anchors[b.id].node - here
        plan = d.length() if self.any_angle else abs(d.x) + abs(d.y)  # as the route runs
        if a is not None and (jump := wall_jump(a, b)) is not None:
            return plan + jump
        way = between_plane(route, a or b, b)
        up = 0.0 if a is None else rise(a, self.ceiling, way)
        return plan + up + rise(b, self.ceiling, way)

    @property
    def ceiling(self) -> float:
        return self.plan.ceiling_height


def _shorter(
    order: list[ElectricalPoint], total: Callable[[Sequence[ElectricalPoint]], float]
) -> list[ElectricalPoint]:
    """The chain order improved by the first move that makes it cheaper, again and again: a piece
    turned round (2-opt; the tail too, the chain is open) or one point moved to another place.
    Moves are tried in a fixed order and taken only when cheaper by more than CHAIN_GAIN, so the
    result is the same every time and a tie keeps the order it had."""
    best, cost = list(order), total(order)
    n = len(order)
    while n > 1:
        for cand in _moves(best):
            c = total(cand)
            if c < cost - CHAIN_GAIN:
                best, cost = cand, c
                break
        else:
            break
    return best


def _moves(order: list[ElectricalPoint]) -> Iterator[list[ElectricalPoint]]:
    n = len(order)
    for i in range(n - 1):
        for j in range(i + 1, n):
            yield order[:i] + order[i : j + 1][::-1] + order[j + 1 :]
    for i in range(n):
        rest = order[:i] + order[i + 1 :]
        for j in range(n):
            if j != i:
                yield [*rest[:j], order[i], *rest[j:]]
