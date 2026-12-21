"""Bundles of routes on one line (decision 2026-10-24): the route pieces along the axes, the
pieces of a line on which the set of cables does not change and the lanes of a bundle (each
cable offset by LANE_MM on the sheet, a bundle at most BAND_MM wide, shifted away from walls).
The lanes keep the order the cables need further on (decision 2026-11-17, side): of two cables
on a bundle, the one that leaves it to the left (looking along the bundle) lies to the left all
along it, so cables leaving the panel already lie in the order of their turns and do not cross.
Cables that never part (the same way to one drop) keep their order by the way they go, not by
the axis (decision 2026-11-18, _tie): the later line to the left, so they do not cross at a turn.
Stacks on the pads (decision 2026-12-14, docs/mounting.md): bare flat power cables (Run.stack)
lie flat one on another, up to STACK_MAX on one pad. A stack is one lane: in the order of the
lanes above (the order the cables leave the bundle), each stackable cable goes into the lane of
the cables just before it across the bundle if they are all stackable and with it there are no
more than stack_size of them anywhere along it, else into the next lane (lane_numbers, _laned):
as few pads as STACK_MAX allows, the cables split evenly between them (decision 2026-12-20: 5
cables are 3 + 2, not 4 + 1), and no more than SOCKET_STACK_MAX socket lines in a stack
(decision 2026-12-21). The order is taken from the end where the route with the least
number lies, so a stack keeps its cables through a turn. So neighbours lie together, a cable
that may not stack (in conduit, heavy, low voltage, no sizes) takes a lane of its own and breaks
the stack, and the cables past a full stack start the next one beside, at the same fixing
spot. A Bundle piece lists its stacks
(stacks): the cables of a lane there.
Shared conduits (decision 2026-12-15): on a plane laid in conduit the cables of one conduit take
one lane the same way; which cables share one is decided once for the whole route
(conduit_groups), because a cable cannot change conduits on the way. plane_lanes holds the
result for a plane, and everything that draws or counts lanes, conduits and fixings reads it.
Pure geometry, shared by the wiring drawing (lanes, length labels), the box placement
(box_spots.clear_boxes: a box keeps off the lanes of other lines), the fixings
(electrical/mounting.plan_fixings: the clips of a bundle go in one line, a pad per stack) and
the 3D scene."""

from __future__ import annotations

import functools
import itertools
import math
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.route_grid import CLEARANCE
from floorplan_engine.electrical.wiring_model import Route, Run
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet

_TOL = 1.0  # model mm: points on one line
# Cable lane step on the sheet (decision 2026-10-24: 0.7; 2026-12-21: 1.5): a lane is a stack on
# one pad or one cable, and each must read as a line of its own, with a gap the eye and the
# pointer see; at 0.7 the lanes of a big bundle merged into one thick line
LANE_MM = 1.5
BAND_MM = 14.0  # a bundle is no wider than this on the sheet: a big bundle gets a smaller step
STACK_MAX = 4  # flat cables lying one on another on one pad (2026-12-14: 3, 2026-12-20: 4)
# Socket lines (Run.socket, circuits, not cables) in one stack, at most (decision 2026-12-21:
# instead of a derating check); light lines fill the stack up to STACK_MAX
SOCKET_STACK_MAX = 2
WALL_CLEAR_MM = 0.4  # from the outermost bundle line to a wall on the sheet
_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)  # where to measure room to walls, fractions


@dataclass(frozen=True)
class Segment:
    """Straight route piece along an axis: axis "h" is horizontal (fixed = y), "v" is vertical
    (fixed = x); lo < hi are the end coordinates along the axis."""

    run: int
    index: int  # piece index in the route
    axis: str
    fixed: float
    lo: float
    hi: float


@dataclass(frozen=True)
class Bundle:
    """Line piece on which the set of cables does not change."""

    axis: str
    fixed: float
    lo: float
    hi: float
    runs: tuple[int, ...]
    band: tuple[float, float]  # offsets of the outermost lanes, model mm
    # The cables of each lane here, in lane order: a stack on one pad, or one cable (STACK_MAX)
    stacks: tuple[tuple[int, ...], ...] = ()

    @property
    def length(self) -> float:
        return self.hi - self.lo


def segments(paths: Sequence[Sequence[Vec]]) -> list[Segment]:
    """Route pieces along the axes; slanted pieces (economy, routing.any_angle) are not bundled:
    lines from a box fan out to the points and do not share a lane."""
    out: list[Segment] = []
    for k, path in enumerate(paths):
        for i, (a, b) in enumerate(itertools.pairwise(path)):
            if abs(a.y - b.y) <= _TOL and abs(a.x - b.x) > _TOL:
                out.append(Segment(k, i, "h", round(a.y), min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) <= _TOL and abs(a.y - b.y) > _TOL:
                out.append(Segment(k, i, "v", round(a.x), min(a.y, b.y), max(a.y, b.y)))
    return out


def by_line(segs: Iterable[Segment]) -> dict[tuple[str, float], list[Segment]]:
    lines: dict[tuple[str, float], list[Segment]] = defaultdict(list)
    for s in segs:
        lines[(s.axis, s.fixed)].append(s)
    return lines


def bundles(
    segs: Sequence[Segment],
    offsets: Mapping[tuple[int, int], float],
    numbers: Mapping[tuple[int, int], int] | None = None,
) -> list[Bundle]:
    """Line pieces with a constant set of cables: cut points are the piece ends. numbers are the
    lanes of the pieces (lane_numbers): the cables of one lane are a stack; without them every
    cable is a stack of its own."""
    out: list[Bundle] = []
    for (axis, fixed), line in by_line(segs).items():
        cuts = sorted({c for s in line for c in (s.lo, s.hi)})
        for lo, hi in itertools.pairwise(cuts):
            here = [s for s in line if s.lo <= lo + _TOL and s.hi >= hi - _TOL]
            if not here or hi - lo <= _TOL:
                continue
            shifts = [offsets.get((s.run, s.index), 0.0) for s in here]
            runs = tuple(sorted({s.run for s in here}))
            out.append(
                Bundle(
                    axis, fixed, lo, hi, runs, (min(shifts), max(shifts)), _stacks(here, numbers)
                )
            )
    return out


def _stacks(
    here: Sequence[Segment], numbers: Mapping[tuple[int, int], int] | None
) -> tuple[tuple[int, ...], ...]:
    """The cables of a bundle piece by lane, in lane order (a lane: a stack)."""
    if numbers is None:
        return tuple((r,) for r in sorted({s.run for s in here}))
    by_lane: dict[int, set[int]] = defaultdict(set)
    for s in here:
        by_lane[numbers.get((s.run, s.index), 0)].add(s.run)
    return tuple(tuple(sorted(by_lane[n])) for n in sorted(by_lane))


RunFits = Callable[[Sequence[Run]], bool]  # whether the cables may lie in one conduit
Key = tuple[int, int]  # a route piece: (route, piece index)


@dataclass(frozen=True)
class PlaneLanes:
    """Which cables of a route plane lie together: the only place it is decided, for the sheets
    (lane_paths), the fixings (mounting_fixings.plan_fixings) and the conduits
    (mounting_conduits.plan_conduits, source_conduits)."""

    runs: tuple[int, ...]  # the lines of the plane, numbers in the wiring; the rest by these
    segs: tuple[Segment, ...]
    numbers: Mapping[Key, int]  # lane of each piece (lane_numbers)
    groups: Mapping[int, int]  # in conduit: the conduit of each line, along its whole route

    def bundles(self, offsets: Mapping[Key, float]) -> list[Bundle]:
        """The bundle pieces with their lanes; line numbers are those of the wiring."""
        return [
            replace(
                b,
                runs=tuple(self.runs[j] for j in b.runs),
                stacks=tuple(tuple(self.runs[j] for j in st) for st in b.stacks),
            )
            for b in bundles(self.segs, offsets, self.numbers)
        ]


@functools.lru_cache(maxsize=32)
def plane_lanes(runs: tuple[Run, ...], route: Route, fits: RunFits | None = None) -> PlaneLanes:
    """Lanes of the lines of a plane. fits: the plane is laid in conduit, the cables that may lie
    in one; None: bare cable, in stacks (Run.stack)."""
    idx = [k for k, r in enumerate(runs) if r.route == route]
    local = [runs[k].path for k in idx]
    segs = segments(local)
    orders = [_order(c, local) for line in by_line(segs).values() for c in _overlapping(line)]
    groups: dict[int, int] = {}
    if fits is not None:
        rises: dict[tuple[str, str], set[int]] = defaultdict(set)
        for j, k in enumerate(idx):
            if runs[k].rise_start_mm > 0 and runs[k].source in ("board", "media"):
                rises[(runs[k].source, runs[k].lay)].add(j)
        may = fits
        groups = conduit_groups(
            orders, lambda js: may([runs[idx[j]] for j in js]), list(rises.values())
        )
    # The cables each stackable line puts in a stack (a line of several cables, Run.cables)
    stack = {j: runs[k].cables for j, k in enumerate(idx) if fits is None and runs[k].stack}
    sockets = {j for j in stack if runs[idx[j]].socket}
    numbers: dict[Key, int] = {}
    for order in orders:
        numbers |= _laned(order, stack, groups, sockets)
    return PlaneLanes(tuple(idx), tuple(segs), numbers, groups)


def lane_paths(
    runs: Sequence[Run],
    free: BaseGeometry | None,
    fits: Mapping[Route, RunFits] | None = None,
) -> tuple[list[list[Vec]], list[Bundle]]:
    """Line paths with lane shifts and bundle pieces as on the wiring sheet, separately for
    ceiling and floor (line numbers in bundles index runs); free is the rooms and openings
    (Wiring.free), a bundle does not run onto walls. fits: the planes laid in conduit
    (mounting_conduits.plane_fits); without it every cable in conduit has a lane of its own."""
    paths: list[list[Vec]] = [list(r.path) for r in runs]
    plane_bundles: list[Bundle] = []
    routes: tuple[Route, ...] = ("ceiling", "floor")
    for route in routes:
        plane = plane_lanes(tuple(runs), route, (fits or {}).get(route))
        margin = max(sheet(WALL_CLEAR_MM), CLEARANCE)  # bundle also stays CLEARANCE from walls
        room = clearance(free, margin) if free is not None else None
        offsets = lanes(plane.segs, sheet(LANE_MM), sheet(BAND_MM), room, numbers=plane.numbers)
        for j, k in enumerate(plane.runs):
            path = runs[k].path
            paths[k] = offset_path(path, [offsets.get((j, i), 0.0) for i in range(len(path) - 1)])
        plane_bundles += plane.bundles(offsets)
    return paths, plane_bundles


# Room to walls on both sides of a line piece: (axis, coord, from, to) → (to −, to +), model mm
Room = Callable[[str, float, float, float], tuple[float, float]]


def clearance(free: BaseGeometry, margin: float) -> Room:
    """Room on both sides of a piece up to the edge of the free area (walls), minus margin: the
    smallest over several points along the piece; points outside the area do not count."""
    edge = free.boundary
    reach = 1e6

    def side(p: Point, d: tuple[float, float]) -> float:
        ray = LineString([(p.x, p.y), (p.x + d[0] * reach, p.y + d[1] * reach)])
        hit = ray.intersection(edge)
        return reach if hit.is_empty else p.distance(hit)

    def room(axis: str, fixed: float, lo: float, hi: float) -> tuple[float, float]:
        neg = pos = math.inf
        for t in _SAMPLES:
            v = lo + (hi - lo) * t
            p = Point(v, fixed) if axis == "h" else Point(fixed, v)
            if not free.contains(p):
                continue
            up, down = ((0.0, 1.0), (0.0, -1.0)) if axis == "h" else ((1.0, 0.0), (-1.0, 0.0))
            pos = min(pos, side(p, up) - margin)
            neg = min(neg, side(p, down) - margin)
        return max(neg, 0.0), max(pos, 0.0)

    return room


def lanes(
    segs: Sequence[Segment],
    pitch: float,
    band: float,
    room: Room | None = None,
    paths: Sequence[Sequence[Vec]] | None = None,
    numbers: Mapping[tuple[int, int], int] | None = None,
) -> dict[tuple[int, int], float]:
    """Offset of each piece from the line: (route, piece) → model mm, along +y for horizontal and
    +x for vertical. Lanes are computed per group of overlapping pieces of a line: overlapping
    ones go in different lanes (but the cables of a stack, numbers), step pitch, the whole group
    no wider than band. With paths (the routes the pieces are of) the lanes keep the order the
    cables need where they leave the bundle (side); without them, the first free lane; numbers,
    if given, are the lanes already found (lane_numbers). room is the space to walls: the bundle
    is symmetric about the line, but next to a wall it shifts away; if there is less space than
    the bundle needs, the step shrinks and the bundle takes the full width."""
    out: dict[tuple[int, int], float] = {}
    for line in by_line(segs).values():
        for cluster in _overlapping(line):
            if numbers is not None:
                lane_of = {(s.run, s.index): numbers[(s.run, s.index)] for s in cluster}
            elif paths is not None:
                lane_of = _laned(_order(cluster, paths), {}, {})
            else:
                lane_of = _first_free(cluster)
            count = max(lane_of.values()) + 1
            if count == 1:
                for key in lane_of:
                    out[key] = 0.0
                continue
            width = min(pitch * (count - 1), band)
            center = 0.0
            if room is not None:
                s0 = cluster[0]
                neg, pos = room(
                    s0.axis, s0.fixed, min(s.lo for s in cluster), max(s.hi for s in cluster)
                )
                if neg + pos < width:  # not enough room: smaller step, full width
                    width, center = neg + pos, (pos - neg) / 2
                else:  # next to a wall: shift away from it
                    center = min(max(0.0, width / 2 - neg), pos - width / 2)
            step = width / (count - 1)
            for key, n in lane_of.items():
                out[key] = center + (n - (count - 1) / 2) * step
    return out


def lane_numbers(
    segs: Sequence[Segment],
    paths: Sequence[Sequence[Vec]],
    stack: Mapping[int, int] | None = None,
    groups: Mapping[int, int] | None = None,
    sockets: Collection[int] = (),
) -> dict[Key, int]:
    """Lane of each piece, (route, piece) → number within its group of overlapping pieces of a
    line (from 0 on the − side): in the order the cables leave the bundle (_order); the lanes
    of routes in stack (Run.stack) hold stacks of up to STACK_MAX, of them up to
    SOCKET_STACK_MAX socket lines (sockets), the routes of one conduit (groups, conduit_groups)
    lie in one lane (_laned)."""
    out: dict[Key, int] = {}
    for line in by_line(segs).values():
        for cluster in _overlapping(line):
            out |= _laned(_order(cluster, paths), stack or {}, groups or {}, sockets)
    return out


def conduit_groups(
    orders: Sequence[Sequence[Segment]],
    fits: Callable[[Sequence[int]], bool],
    meets: Sequence[Collection[int]] = (),
) -> dict[int, int]:
    """The conduit of each route, one for its whole way (decision 2026-12-15): a cable cannot
    move from conduit to conduit, so unlike a stack the choice is made once, not per piece.
    orders are the pieces of each line of the plane across the bundle (_order); fits — whether
    the routes may lie in one conduit; meets — routes that also lie together off the plane (on
    the rise from the panel).

    The pieces with the most cables choose first (then the longer ones): there the cables go
    neighbour by neighbour, from the end with the least route number, each into the conduit of
    the neighbour if everywhere the conduit's cables meet they still fit and no other cable
    lies between them; else it starts the next. A cable that may not share breaks the row."""
    places: list[tuple[float, float, int, list[int]]] = []
    for n, order in enumerate(orders):
        cuts = sorted({c for s in order for c in (s.lo, s.hi)})
        for lo, hi in itertools.pairwise(cuts):
            here = [s.run for s in order if s.lo <= lo + _TOL and s.hi >= hi - _TOL]
            if hi - lo > _TOL and here:
                places.append((-len(here), lo - hi, n, here))
    together = [set(here) for *_, here in places] + [set(m) for m in meets]
    group: dict[int, int] = {}
    members: list[set[int]] = []

    def unbroken(inside: set[int]) -> bool:
        """No other cable lies between them anywhere on the way: they stay neighbours."""
        at = ([n for n, r in enumerate(here) if r in inside] for *_, here in places)
        return all(spots[-1] - spots[0] < len(spots) for spots in at if spots)

    def joins(run: int, g: int) -> bool:
        inside = members[g] | {run}
        met = [inside & at for at in together if run in at]
        return all(fits(sorted(m)) for m in met if len(m) > 1) and unbroken(inside)

    for *_, here in sorted(places, key=lambda p: p[:3]):
        row = here if here[0] <= here[-1] else here[::-1]
        for n, run in enumerate(row):
            if run in group or not fits([run]):
                continue
            near = (*row[max(n - 1, 0) : n], *row[n + 1 : n + 2])
            beside = [group[r] for r in near if r in group]
            found = next((g for g in beside if joins(run, g)), None)
            if found is None:
                found = len(members)
                members.append(set())
            group[run] = found
            members[found].add(run)
    return group


def _laned(
    order: Sequence[Segment],
    stack: Mapping[int, int],
    groups: Mapping[int, int],
    sockets: Collection[int] = (),
) -> dict[Key, int]:
    """Lanes of the pieces of one line, order from − to + across the bundle (_order): each piece
    goes one lane past the pieces before it that it overlaps, so pieces that do not overlap may
    share a lane and overlapping ones keep their order.

    Routes that lie together share a lane. In conduit, those of one conduit (groups, decision
    2026-12-15, _conduit_lanes). Bare, stacks (decision 2026-12-14): a piece goes into the lane
    of the pieces before it that it overlaps if it and they are all of routes in stack and with
    its cables there are at most stack_size at any spot (stack: route → its cables, a line of
    several cables counts each, decision 2026-12-18): stack_size of the most cables of its run of
    stackable neighbours (_stack_runs) lying side by side along it, so they share the pads
    evenly (decision 2026-12-20). A stack holds at most SOCKET_STACK_MAX socket lines (sockets:
    the routes of socket groups, a line counts once whatever its cables, decision 2026-12-21);
    the even split counts the pads the cap needs too (stack_size). The pieces are taken in
    order, greedily: a socket line that would be the third in the stack starts the next one,
    even if a light line further on could have taken its place, so where the order puts many
    socket lines together the split comes out uneven or with one pad more (4 sockets and
    3 lights in the order S S S S L L L: 2 + 4 + 1). The pieces are then taken from the end of the
    order where the route with the least number lies (the first and the last piece compared):
    the end does not depend on the direction of the axis, so a stack keeps its cables through a
    turn."""
    if groups and (lanes := _conduit_lanes(order, groups)) is not None:
        return lanes
    flip = any(s.run in stack for s in order) and order[-1].run < order[0].run
    seq = list(reversed(order)) if flip else list(order)
    runs = _stack_runs(seq, stack)
    lane_of: dict[tuple[int, int], int] = {}
    for n, s in enumerate(seq):
        over = [t for t in seq[:n] if min(s.hi, t.hi) - max(s.lo, t.lo) > _TOL]
        if not over:
            lane_of[(s.run, s.index)] = 0
            continue
        top = max(lane_of[(t.run, t.index)] for t in over)
        mates = [t for t in over if lane_of[(t.run, t.index)] == top]
        stacked = (
            s.run in stack
            and all(t.run in stack and t.run != s.run for t in mates)
            and _depth(mates, s.lo, s.hi, stack) + stack[s.run]
            <= stack_size(_depth(runs[n], s.lo, s.hi, stack), _sockets(runs[n], s, sockets))
            and (s.run not in sockets or _sockets(mates, s, sockets) < SOCKET_STACK_MAX)
        )
        lane_of[(s.run, s.index)] = top if stacked else top + 1
    if flip:  # back from − to +
        last = max(lane_of.values())
        lane_of = {key: last - n for key, n in lane_of.items()}
    return lane_of


def stack_size(cables: int, sockets: int = 0) -> int:
    """The most cables per pad where `cables` stackable cables lie side by side, `sockets` of
    them socket lines (decision 2026-12-20): as few pads as STACK_MAX and SOCKET_STACK_MAX
    allow (decision 2026-12-21), the cables split between them evenly, not greedily: 5 → 3 + 2
    (not 4 + 1), 6 → 3 + 3, 7 → 4 + 3, 9 → 3 + 3 + 3; 3 socket lines and a light — 2 + 2."""
    pads = max(math.ceil(cables / STACK_MAX), math.ceil(sockets / SOCKET_STACK_MAX), 1)
    if pads == 1:
        return STACK_MAX
    return math.ceil(cables / pads)


def _sockets(pieces: Sequence[Segment], s: Segment, sockets: Collection[int]) -> int:
    """The most socket lines among the pieces lying over one spot of s."""
    return _depth([t for t in pieces if t.run in sockets], s.lo, s.hi)


def _stack_runs(seq: Sequence[Segment], stack: Mapping[int, int]) -> list[list[Segment]]:
    """For each piece of seq, the run of stackable pieces next to each other in the order that it
    belongs to (a cable that may not stack breaks the run): its cables share the pads evenly
    (stack_size)."""
    out: list[list[Segment]] = []
    current: list[Segment] = []
    for s in seq:
        if s.run in stack:
            current.append(s)
            out.append(current)
        else:
            current = []
            out.append([])
    return out


def _conduit_lanes(order: Sequence[Segment], groups: Mapping[int, int]) -> dict[Key, int] | None:
    """Lanes with the overlapping pieces of one conduit in one lane, the others one past the
    other in the order across the bundle; None when no such lanes exist (a cable would have to
    lie on both sides of a conduit): then every cable has its own."""
    pairs = [
        (t, s, t.run != s.run and t.run in groups and groups.get(s.run) == groups[t.run])
        for n, s in enumerate(order)
        for t in order[:n]
        if min(s.hi, t.hi) - max(s.lo, t.lo) > _TOL
    ]
    lane: dict[Key, int] = {(s.run, s.index): 0 for s in order}
    for _ in range(2 * len(order) + 2):
        moved = False
        for t, s, together in pairs:
            a, b = (t.run, t.index), (s.run, s.index)
            if together and lane[a] != lane[b]:
                lane[a] = lane[b] = max(lane[a], lane[b])
            elif not together and lane[b] <= lane[a]:
                lane[b] = lane[a] + 1
            else:
                continue
            moved = True
        if not moved:
            return lane
    return None


def _depth(
    pieces: Sequence[Segment], lo: float, hi: float, weight: Mapping[int, int] | None = None
) -> int:
    """The most pieces lying over one spot of lo..hi (touching ends do not count); weight —
    how many each route's piece counts for (its cables), 1 by default."""
    w = weight or {}
    events = sorted(
        (x, d * w.get(s.run, 1))
        for s in pieces
        for x, d in ((max(s.lo, lo), 1), (min(s.hi, hi), -1))
        if min(s.hi, hi) - max(s.lo, lo) > _TOL
    )  # at one spot an end (−1) comes before a start (+1): touching pieces do not overlap
    most = here = 0
    for _, d in events:
        here += d
        most = max(most, here)
    return most


def _first_free(cluster: Sequence[Segment]) -> dict[tuple[int, int], int]:
    """Interval colouring: each piece in the first lane free at its start."""
    ends: list[float] = []  # end of the last piece in each lane
    lane_of: dict[tuple[int, int], int] = {}
    for s in cluster:
        free = next((n for n, end in enumerate(ends) if end <= s.lo + _TOL), None)
        if free is None:
            free = len(ends)
            ends.append(s.hi)
        else:
            ends[free] = s.hi
        lane_of[(s.run, s.index)] = free
    return lane_of


def _order(cluster: Sequence[Segment], paths: Sequence[Sequence[Vec]]) -> list[Segment]:
    """The pieces from − to + across the bundle, in the order the cables leave it."""

    def cmp(a: Segment, b: Segment) -> int:
        lo, hi = max(a.lo, b.lo), min(a.hi, b.hi)
        if hi - lo <= _TOL:
            return 0
        return side(paths, a, b, lo, hi) or _tie(paths, a, b)

    return sorted(cluster, key=functools.cmp_to_key(cmp))


def _tie(paths: Sequence[Sequence[Vec]], a: Segment, b: Segment) -> int:
    """Order of two pieces whose routes never part (the same way to one drop): the later line
    lies to the left of the way its route goes, so the order holds through every turn and the
    cables do not cross (by the axis it flipped at each turn the other way). 1 if a lies on the +
    side of the line, −1 if b, 0 for one route."""
    if a.run == b.run:
        return 0
    path = paths[a.run]
    way = path[a.index + 1] - path[a.index]
    normal = Vec(0.0, 1.0) if a.axis == "h" else Vec(1.0, 0.0)
    left_is_plus = way.left().dot(normal) > 0
    return 1 if (a.run > b.run) == left_is_plus else -1


def side(paths: Sequence[Sequence[Vec]], a: Segment, b: Segment, lo: float, hi: float) -> int:
    """Which of two pieces lies on the + side of their line on their common stretch lo..hi: 1 if
    a, −1 if b, 0 if their routes never part to different sides. The routes are followed from the
    stretch both ways until they part (a route ending counts as going straight on): the one that
    turns to the left of the way it was going lies to the left all along their common way, the
    whole bundle included. If the two ends disagree (the cables cross anyway) the end ahead (+
    along the axis) decides."""
    along = Vec(1.0, 0.0) if a.axis == "h" else Vec(0.0, 1.0)
    normal = Vec(0.0, 1.0) if a.axis == "h" else Vec(1.0, 0.0)
    for d, end in ((along, hi), (along * -1.0, lo)):
        start = Vec(end, a.fixed) if a.axis == "h" else Vec(a.fixed, end)
        left = _parting(_walk(paths, a, d, start), _walk(paths, b, d, start), d)
        if left:
            return left if d.cross(normal) > 0 else -left
    return 0


def _walk(paths: Sequence[Sequence[Vec]], s: Segment, d: Vec, start: Vec) -> list[Vec]:
    """The route of piece s from start on its line onward in direction d: start, then the
    vertices past it."""
    path = paths[s.run]
    a, b = path[s.index], path[s.index + 1]
    if (b - a).dot(d) > 0:
        return [start, *path[s.index + 1 :]]
    return [start, *reversed(path[: s.index + 1])]


def _parting(wa: Sequence[Vec], wb: Sequence[Vec], d: Vec) -> int:
    """Two routes from one point in direction d, followed while they go together: 1 if route a
    then goes to the left of route b, −1 if to the right, 0 if they never part."""
    i = j = 0
    at, heading = wa[0], d
    for _ in range(len(wa) + len(wb)):
        da = _next(wa, i, at)
        db = _next(wb, j, at)
        if da is None or db is None or (da[0] - db[0]).length() > 1e-6:
            ta = heading.cross(da[0]) if da is not None else 0.0
            tb = heading.cross(db[0]) if db is not None else 0.0
            return (ta > tb + 1e-6) - (tb > ta + 1e-6)
        step = min(da[1], db[1])
        at, heading = at + da[0] * step, da[0]
        while i + 1 < len(wa) and (wa[i + 1] - at).length() <= _TOL:
            i += 1
        while j + 1 < len(wb) and (wb[j + 1] - at).length() <= _TOL:
            j += 1
    return 0


def _next(walk: Sequence[Vec], i: int, at: Vec) -> tuple[Vec, float] | None:
    """Direction (unit) and length from at to the next vertex of the walk past index i; None at
    the end of the route."""
    for p in walk[i + 1 :]:
        v = p - at
        n = v.length()
        if n > _TOL:
            return v * (1 / n), n
    return None


def _overlapping(line: Sequence[Segment]) -> list[list[Segment]]:
    """Line pieces in groups: in a group each overlaps at least one other (touching does not
    count).
    """
    groups: list[list[Segment]] = []
    reach = -math.inf
    for s in sorted(line, key=lambda s: (s.lo, s.hi, s.run)):
        if s.lo < reach - _TOL:
            groups[-1].append(s)
            reach = max(reach, s.hi)
        else:
            groups.append([s])
            reach = s.hi
    return groups


def offset_path(path: Sequence[Vec], shifts: Sequence[float]) -> list[Vec]:
    """Route with each piece shifted into its lane; a vertex between horizontal and vertical is the
    intersection of the shifted pieces, the ends move across their own piece."""
    if len(path) < 2:
        return list(path)

    def normal(i: int) -> Vec:
        a, b = path[i], path[i + 1]
        return Vec(0.0, 1.0) if abs(a.y - b.y) <= _TOL else Vec(1.0, 0.0)

    out = [path[0] + normal(0) * shifts[0]]
    for i in range(1, len(path) - 1):
        n_in, n_out = normal(i - 1), normal(i)
        p = path[i]
        if n_in == n_out:
            out.append(p + n_out * shifts[i])
        else:
            out.append(p + n_in * shifts[i - 1] + n_out * shifts[i])
    out.append(path[-1] + normal(len(path) - 2) * shifts[-1])
    return out
