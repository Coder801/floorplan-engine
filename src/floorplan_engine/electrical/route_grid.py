"""Search grid of the routes (routing.py): free cells of the area at least CLEARANCE from walls,
Dijkstra at right angles (turn penalty), in eight directions (any angle) and at 45° (sewer), the
pull at any angle, and the path helpers: simplify, move the end, slide the jog at the drop back,
fit a manual route to its ends, length.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.route_bands import along_band
from floorplan_engine.model.geometry import Vec

STEP = 100.0  # mm: grid step
CLEARANCE = 150.0  # mm: clearance from walls (rule 2026-10-24), except the approach to a point
# on a wall and the pass through an opening
TURN_COST = 400.0  # mm: turn penalty
DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))
DIAGONALS = ((1, 1), (-1, 1), (-1, -1), (1, -1))
# Eight directions around the circle: neighbours differ by 45° (sewer uses search45)
DIRS8 = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))
BEND_COST = TURN_COST / 2  # mm: penalty for a 45° bend
APART = 150.0  # mm: a low-voltage cable runs no closer than this beside a power cable
# mm: one grid step beside a power cable closer than APART weighs this much (350, not 3000, so a
# short stretch beside power is not bought off by a detour through other rooms)
APART_COST = 350.0
JOG_MAX = 2 * STEP  # mm: a sideways step at a route's end this short is slid back (slide_jog)
# mm: a step into a ceiling cell off the room axes (axes.py) costs this much
# more, a metre off them weighs six: the route keeps to the axes even when they are several
# times longer, but does not go round through other rooms to avoid a short piece off them
# (picked on two projects: 50 steps sent the panel's lines through third rooms)
OFF_LANE_COST = 5 * STEP
# mm: a step into a ceiling cell over another point (a light of another line,
# its cut-out or mounting plate is there; wiring_checks.over_findings) costs this much more, as a
# pass through a wall: a step aside with two turns is cheaper than a light passed over
OVER_COST = 10 * STEP
# mm: cells with the centre this close to a point lie over it (route_ties.FIXTURE_REACH too)
OVER_REACH = 0.75 * STEP


@dataclass
class Grid:
    """Grid of free cells inside the area."""

    x0: float
    y0: float
    nx: int
    ny: int
    free: list[bool]
    inner: BaseGeometry | None = None  # area at least CLEARANCE from walls, for pull
    penalty: dict[int, float] | None = None  # extra cost to enter a cell, mm (wall bands, plumbing)
    mult: list[float] | None = None  # cost per mm of a step into the cell (sewer: cheaper by walls)
    tag: list[int] | None = None  # cell kind for pruning in the search (sewer, network)
    # Cells closer than APART to a power cable going along x and along y (apart_cells): a step
    # the same way there costs APART_COST more
    apart: tuple[frozenset[int], frozenset[int]] | None = None
    # Band cells at a ready hole (HOLE_CELL_COST instead of the pass): the route is free there
    opened: frozenset[int] = field(default_factory=frozenset)
    # Cells of rooms with axes off the axes (axes.py): a step into one costs
    # OFF_LANE_COST more; the route ends are found as before (nearest_free)
    off: frozenset[int] = field(default_factory=frozenset)
    # Cells over a ceiling point that is not the route's source (over_cells):
    # a step into one costs OVER_COST more; the points themselves, so the pieces slid after the
    # search (slide_jog, slide_hook) do not go back over them
    over: frozenset[int] = field(default_factory=frozenset)
    over_points: tuple[Vec, ...] = ()
    # Cells inside the band of a wall or an opening a route may cross (route_search.across_cells):
    # the one axis a step there may go along, 0 — x, 1 — y, across the wall. A cable goes through a
    # wall only straight across it, never along it inside its thickness
    across: dict[int, int] = field(default_factory=dict)
    bands: tuple[Polygon, ...] = ()  # those bands, so a piece slid after the search stays across
    # Free cells within STEP of such a band: no diagonal step there, it would cut the band slanted
    square: frozenset[int] = field(default_factory=frozenset)

    def along_wall(self, cell: int, nxt: int, dx: int, dy: int) -> bool:
        """A step from cell to nxt that does not go straight across a wall or an opening: off
        the axis across it at a band cell of either end (across), or diagonal next to a band
        (square)."""
        if dx and dy and (cell in self.square or nxt in self.square):
            return True
        if not self.across:
            return False
        for k in (cell, nxt):
            axis = self.across.get(k)
            if axis is not None and ((dx and dy) or (dy if axis == 0 else dx)):
                return True
        return False

    @classmethod
    def of(cls, area: BaseGeometry) -> Grid:
        inner = area.buffer(-CLEARANCE, join_style="mitre")
        minx, miny, maxx, maxy = area.bounds
        nx = int((maxx - minx) // STEP) + 2
        ny = int((maxy - miny) // STEP) + 2
        xs = minx + STEP / 2 + np.arange(nx) * STEP
        ys = miny + STEP / 2 + np.arange(ny) * STEP
        gx, gy = np.meshgrid(xs, ys)  # [iy, ix]
        mask = shapely.contains_xy(inner, gx.ravel(), gy.ravel())
        # Slightly wider than the band itself: a segment along cell edges must not go "through the
        # wall" by rounding
        shapely.prepare(near := inner.buffer(1.0))
        return cls(minx + STEP / 2, miny + STEP / 2, nx, ny, [bool(v) for v in mask], near)

    def free_points(self) -> list[Vec]:
        """Centres of free cells: spots inside the area at least CLEARANCE from walls."""
        return [self.center(k) for k, ok in enumerate(self.free) if ok]

    def index(self, p: Vec) -> int:
        """Cell index of a cell centre (center inverted)."""
        return round((p.y - self.y0) / STEP) * self.nx + round((p.x - self.x0) / STEP)

    def center(self, idx: int) -> Vec:
        iy, ix = divmod(idx, self.nx)
        return Vec(self.x0 + ix * STEP, self.y0 + iy * STEP)

    def nearest_free(self, p: Vec, open_only: bool = False) -> int:
        """Free cell nearest to the point; open_only: a cell without a penalty first (a route end
        is in the room, not in the band of a wall it stands on), any free one if there is none."""
        if open_only and self.penalty:
            penalty = self.penalty
            try:
                return self._nearest(p, lambda k: self.free[k] and k not in penalty)
            except ValueError:
                pass
        return self._nearest(p, lambda k: self.free[k])

    def _nearest(self, p: Vec, ok: Callable[[int], bool]) -> int:
        best, best_d = -1, float("inf")
        cx = round((p.x - self.x0) / STEP)
        cy = round((p.y - self.y0) / STEP)
        for r in range(max(self.nx, self.ny)):
            for iy in range(cy - r, cy + r + 1):
                for ix in range(cx - r, cx + r + 1):
                    if max(abs(ix - cx), abs(iy - cy)) != r:
                        continue
                    if 0 <= ix < self.nx and 0 <= iy < self.ny and ok(iy * self.nx + ix):
                        c = self.center(iy * self.nx + ix)
                        d = abs(c.x - p.x) + abs(c.y - p.y)
                        if d < best_d:
                            best, best_d = iy * self.nx + ix, d
            if best >= 0:
                return best
        raise ValueError("на плане нет свободного места для трассы")

    def search_any(
        self, start: int, weight: float = 1.0
    ) -> tuple[dict[int, int], dict[int, float]]:
        """Dijkstra in eight directions with no turn penalty (any_angle): the state is a cell
        (direction 0), as in search, so path and cost are shared. Diagonal steps only if both
        neighbouring cells are free: wall corners are not cut. A step costs its length × weight."""
        dist: dict[int, float] = {start * 4: 0.0}
        prev: dict[int, int] = {start * 4: -1}
        heap: list[tuple[float, int]] = [(0.0, start * 4)]
        diagonal, straight = STEP * math.sqrt(2) * weight, STEP * weight
        while heap:
            cost, state = heapq.heappop(heap)
            if cost > dist.get(state, float("inf")):
                continue
            iy, ix = divmod(state // 4, self.nx)
            for dx, dy in (*DIRS, *DIAGONALS):
                jx, jy = ix + dx, iy + dy
                if not (0 <= jx < self.nx and 0 <= jy < self.ny):
                    continue
                if not self.free[jy * self.nx + jx]:
                    continue
                side_a, side_b = self.free[iy * self.nx + jx], self.free[jy * self.nx + ix]
                if dx and dy and not (side_a and side_b):
                    continue
                nxt = jy * self.nx + jx
                if self.along_wall(iy * self.nx + ix, nxt, dx, dy):
                    continue
                ns = nxt * 4
                c = cost + (diagonal if dx and dy else straight)
                if self.penalty is not None:
                    c += self.penalty.get(nxt, 0.0)
                if nxt in self.over:
                    c += OVER_COST
                if c < dist.get(ns, float("inf")):
                    dist[ns] = c
                    prev[ns] = state
                    heapq.heappush(heap, (c, ns))
        return prev, dist

    def over_cells(self, points: Sequence[Vec]) -> frozenset[int]:
        """Free cells with the centre within OVER_REACH of one of the points along both axes: a
        route along a row or a column of cell centres passing a point closer than OVER_REACH
        across runs through one of them (the next centre along is at most half a step away)."""
        out: set[int] = set()
        for p in points:
            ix0 = max(math.ceil((p.x - OVER_REACH - self.x0) / STEP), 0)
            ix1 = min(math.floor((p.x + OVER_REACH - self.x0) / STEP), self.nx - 1)
            iy0 = max(math.ceil((p.y - OVER_REACH - self.y0) / STEP), 0)
            iy1 = min(math.floor((p.y + OVER_REACH - self.y0) / STEP), self.ny - 1)
            for iy in range(iy0, iy1 + 1):
                for ix in range(ix0, ix1 + 1):
                    k = iy * self.nx + ix
                    if self.free[k]:
                        out.add(k)
        return frozenset(out)

    def pull(self, cells: Sequence[Vec]) -> list[Vec]:
        """Pull the cell path tight: from each vertex go to the farthest one that a straight segment
        can reach without leaving the band at least CLEARANCE from walls, without going through a
        wall or an opening other than straight across it (route_bands.along_band: on the ceiling a
        door strip is in the area, there is wall above it) nor passing over a ceiling point of the
        search (Grid.over_points) but those at the path's ends."""
        if self.inner is None or len(cells) <= 2:
            return list(cells)
        spots = foreign_spots(self, cells)
        out = [cells[0]]
        i = 0
        while i < len(cells) - 1:
            j = len(cells) - 1
            while j > i + 1:
                seg = shapely.LineString([cells[i].as_tuple(), cells[j].as_tuple()])
                if (
                    self.inner.covers(seg)
                    and not along_band(cells[i], cells[j], self.bands)
                    and not any(seg.distance(s) < OVER_REACH for s in spots)
                ):
                    break
                j -= 1
            out.append(cells[j])
            i = j
        return out

    def search(self, start: int, weight: float = 1.0) -> tuple[dict[int, int], dict[int, float]]:
        """Dijkstra over states (cell, direction): state parents and costs. A step costs
        STEP × weight plus the turn and the cell penalties."""
        straight = STEP * weight
        dist: dict[int, float] = {}
        prev: dict[int, int] = {}
        heap: list[tuple[float, int]] = []
        for d in range(4):
            s = start * 4 + d
            dist[s] = 0.0
            prev[s] = -1
            heapq.heappush(heap, (0.0, s))
        while heap:
            cost, state = heapq.heappop(heap)
            if cost > dist.get(state, float("inf")):
                continue
            cell, d = divmod(state, 4)
            iy, ix = divmod(cell, self.nx)
            for nd, (dx, dy) in enumerate(DIRS):
                jx, jy = ix + dx, iy + dy
                if not (0 <= jx < self.nx and 0 <= jy < self.ny):
                    continue
                nxt = jy * self.nx + jx
                if not self.free[nxt] or self.along_wall(cell, nxt, dx, dy):
                    continue
                c = cost + straight + (TURN_COST if nd != d else 0.0)
                if self.penalty is not None:
                    c += self.penalty.get(nxt, 0.0)
                if nxt in self.off:
                    c += OFF_LANE_COST
                if nxt in self.over:
                    c += OVER_COST
                if self.apart is not None:
                    beside = self.apart[0 if dy == 0 else 1]
                    if nxt in beside or cell in beside:
                        c += APART_COST
                ns = nxt * 4 + nd
                if c < dist.get(ns, float("inf")):
                    dist[ns] = c
                    prev[ns] = state
                    heapq.heappush(heap, (c, ns))
        return prev, dist

    def search45(
        self,
        start: int,
        bend: float = BEND_COST,
        prune: Callable[[int, float], bool] | None = None,
        start_len: float = 0.0,
    ) -> tuple[dict[int, int], dict[int, float]]:
        """Dijkstra over states (cell, one of the eight directions DIRS8): per step the direction
        changes by at most 45° (a 45° bend, penalty bend); a 90° turn is two bends with a diagonal
        step between. Diagonal steps only if both neighbouring cells are free. The state is
        cell · 8 + direction (path(..., ndirs=8)).
        A step costs length × the cell's mult (1 without mult) plus penalty. prune(cell, length)
        makes a cell unavailable at that geometric path length from the start (start_len is what
        was already travelled to the start cell): sewer pipe that no longer fits in the screed
        there."""
        dist: dict[int, float] = {}
        prev: dict[int, int] = {}
        glen: dict[int, float] = {}
        heap: list[tuple[float, int]] = []
        for d in range(8):
            s = start * 8 + d
            dist[s] = 0.0
            prev[s] = -1
            glen[s] = start_len
            heapq.heappush(heap, (0.0, s))
        diagonal = STEP * math.sqrt(2)
        while heap:
            cost, state = heapq.heappop(heap)
            if cost > dist.get(state, float("inf")):
                continue
            cell, d = divmod(state, 8)
            iy, ix = divmod(cell, self.nx)
            for nd in ((d + 7) % 8, d, (d + 1) % 8):
                dx, dy = DIRS8[nd]
                jx, jy = ix + dx, iy + dy
                if not (0 <= jx < self.nx and 0 <= jy < self.ny):
                    continue
                nxt = jy * self.nx + jx
                if not self.free[nxt]:
                    continue
                if (
                    dx
                    and dy
                    and not (self.free[iy * self.nx + jx] and self.free[jy * self.nx + ix])
                ):
                    continue
                step = diagonal if dx and dy else STEP
                length = glen[state] + step
                if prune is not None and prune(nxt, length):
                    continue
                k = self.mult[nxt] if self.mult is not None else 1.0
                c = cost + step * k + (bend if nd != d else 0.0)
                if self.penalty is not None:
                    c += self.penalty.get(nxt, 0.0)
                ns = nxt * 8 + nd
                if c < dist.get(ns, float("inf")):
                    dist[ns] = c
                    prev[ns] = state
                    glen[ns] = length
                    heapq.heappush(heap, (c, ns))
        return prev, dist

    def path(
        self, prev: dict[int, int], dist: dict[int, float], target: int, ndirs: int = 4
    ) -> list[Vec]:
        states = [target * ndirs + d for d in range(ndirs) if target * ndirs + d in prev]
        if not states:
            raise ValueError("цель недостижима: помещение отрезано стенами без проёмов")
        state = min(states, key=lambda s: dist[s])
        cells = []
        while state != -1:
            cells.append(state // ndirs)
            state = prev[state]
        return [self.center(c) for c in reversed(cells)]


def simplify(path: Sequence[Vec]) -> list[Vec]:
    """No duplicates and no collinear points."""
    out: list[Vec] = []
    for p in path:
        if out and abs(p.x - out[-1].x) < 1e-6 and abs(p.y - out[-1].y) < 1e-6:
            continue
        # A point on the line of the last piece (going on or turning back over it) replaces the
        # last point; the piece left may in turn be on the line of the one before it
        while len(out) >= 2:
            a, b = out[-2], out[-1]
            if not (
                (abs(a.x - b.x) < 1e-6 and abs(b.x - p.x) < 1e-6)
                or (abs(a.y - b.y) < 1e-6 and abs(b.y - p.y) < 1e-6)
            ):
                break
            out.pop()
        # Back to where it began: two points stay, a route is never a single point
        if len(out) > 1 and abs(p.x - out[-1].x) < 1e-6 and abs(p.y - out[-1].y) < 1e-6:
            continue
        out.append(p)
    return out


def move_end(path: Sequence[Vec], at_start: bool, p: Vec) -> list[Vec]:
    """Move the end of an orthogonal route to point p keeping right angles: the neighbouring vertex
    shifts across the first piece; a single-piece route gets a bend."""
    pts = list(path) if at_start else list(reversed(path))
    a, b = pts[0], pts[1]
    horizontal = abs(a.y - b.y) <= abs(a.x - b.x)
    if len(pts) >= 3:
        pts[0] = p
        pts[1] = Vec(b.x, p.y) if horizontal else Vec(p.x, b.y)
    else:
        pts = [p, Vec(b.x, p.y) if horizontal else Vec(p.x, b.y), b]
    out = simplify(pts)
    return out if at_start else list(reversed(out))


def slide_jog(
    path: Sequence[Vec],
    grid: Grid,
    at_start: bool = False,
    fixed: Callable[[Vec, Vec], bool] | None = None,
) -> list[Vec]:
    """Move the short jog at the target end of a route (at_start: at the source end) back from
    the point as far as the free area allows.

    The search runs on cell centres; a point off them (a socket at x=3965 by a 3950 column) or a
    point the route cannot run straight to (a wall end within CLEARANCE of its line) is joined by
    a short jog (at most JOG_MAX) right at the wall: on the elevations, where every turn is
    rounded with the cable's radius, it is a zigzag at the drop. Here the piece before the jog is
    slid over to the point's line: the jog goes to the farthest spot of that piece from which the
    route runs on the point's line within the area at least CLEARANCE from walls (Grid.inner),
    and if the whole piece fits it disappears. The length does not grow (it shrinks when the
    route turned back past the jog), nor do the turns.
    A low-voltage route does not slide onto cells beside power (Grid.apart). Only a short jog
    right after the approach piece: a long piece there is a run of its own, often in a bundle.
    fixed(a, b) tells a stretch of the piece before the jog that may not move (one on a lane line of
    the room axes, axes.on_lane): the jog goes only as far as the piece runs off it."""
    if at_start:
        return list(reversed(slide_jog(list(reversed(path)), grid, False, fixed)))
    pts = list(reversed(path))
    if grid.inner is None or len(pts) < 4:
        return list(path)
    node, b, a, p1 = pts[0], pts[1], pts[2], pts[3]
    approach, jog, back = b - node, a - b, p1 - a
    if not (_axis(approach) and _axis(jog) and _axis(back)):
        return list(path)
    if _axis(approach) != _axis(back) or _axis(jog) == _axis(back):
        return list(path)
    if approach.dot(back) <= 0 or jog.length() > JOG_MAX + 1e-6:
        return list(path)
    spots = foreign_spots(grid, path)
    span = back.length()
    u = back * (1 / span)
    tries = [span, *(k * STEP for k in range(math.floor((span - 1e-6) / STEP), 0, -1))]
    for s in tries:
        j1 = a + u * s
        j2 = j1 - jog
        if fixed is not None and fixed(a, j1):
            continue
        if _clear(grid, j1, j2, spots) and _clear(grid, j2, b, spots):
            return list(reversed(simplify([node, j2, j1, *pts[3:]])))
    return list(path)


def slide_hook(
    path: Sequence[Vec],
    grid: Grid,
    at_start: bool = False,
    fixed: Callable[[Vec, Vec], bool] | None = None,
) -> list[Vec]:
    """Take the hook off the target end of a route (at_start: off the source end): the route runs
    past the point's line, turns and comes back to it by a short end piece (at most STEP),
    antiparallel to the piece before the turn — a bracket between two ceiling lights at y=3130
    laid on the grid row 3150, a light joined from the cell centre beyond it. The search runs on
    cell centres, so its piece beside a point off them lies up to half a step off the point's line,
    and the join to the point (routing._join) comes back.
    Here the piece before the end piece is moved onto the point's line: the end piece disappears,
    the piece before that one shortens by as much, the point itself does not move. Only when the
    moved piece runs within the area at least CLEARANCE from walls and, for a low-voltage route,
    not along power (_clear, as slide_jog); a piece fixed(a, b) says may not move (one on a lane
    line of the room axes, axes.on_lane) holds the hook, so does a route whose other end would go
    back behind its point. The length shrinks by twice the end piece, the turns do not grow."""
    pts = list(reversed(path)) if at_start else list(path)
    spots = foreign_spots(grid, path)
    while len(pts) >= 4:
        a, b, c, d = pts[-4], pts[-3], pts[-2], pts[-1]
        ab, bc, cd = b - a, c - b, d - c
        if not (_axis(ab) and _axis(bc) and _axis(cd)):
            break
        if _axis(ab) != _axis(cd) or _axis(bc) == _axis(cd) or ab.dot(cd) >= 0:
            break
        if cd.length() > STEP + 1e-6 or grid.inner is None:
            break
        if fixed is not None and fixed(b, c):
            break
        b2 = b + cd
        past = ab.length() < cd.length() - 1e-6  # the piece before turns over: past its start
        if past and len(pts) == 4:
            break
        if not _clear(grid, b2, d, spots) or (past and not _clear(grid, a, b2, spots)):
            break
        pts = simplify([*pts[:-3], b2, d])
    return list(reversed(pts)) if at_start else pts


def settle_ends(
    path: Sequence[Vec], grid: Grid, fixed: Callable[[Vec, Vec], bool] | None = None
) -> list[Vec]:
    """Both ends of a route off the cell centres put right: the hook at each end taken off
    (slide_hook), then the jog slid back (slide_jog); fixed as there."""
    out = slide_hook(slide_hook(path, grid, fixed=fixed), grid, True, fixed)
    return slide_jog(slide_jog(out, grid, fixed=fixed), grid, True, fixed)


def _axis(d: Vec) -> str | None:
    """Axis of a piece: "h" or "v", None for a slanted or zero piece."""
    if abs(d.y) <= 1e-6 < abs(d.x):
        return "h"
    if abs(d.x) <= 1e-6 < abs(d.y):
        return "v"
    return None


def foreign_spots(grid: Grid, path: Sequence[Vec]) -> list[shapely.Point]:
    """The ceiling points of the search (Grid.over_points) but those at the route's ends."""
    if not path:
        return []
    ends = (path[0], path[-1])
    return [
        shapely.Point(p.as_tuple())
        for p in grid.over_points
        if all((p - e).length() > OVER_REACH for e in ends)
    ]


def _clear(grid: Grid, a: Vec, b: Vec, spots: Sequence[shapely.Point] = ()) -> bool:
    """A straight piece within the area at least CLEARANCE from walls, not along a wall or an
    opening inside its band (route_bands.along_band), not over a ceiling point
    of spots (closer than OVER_REACH) and, for a low-voltage route, not along a power cable
    closer than APART."""
    if (b - a).length() <= 1e-6:
        return True
    assert grid.inner is not None
    line = shapely.LineString([a.as_tuple(), b.as_tuple()])
    if not grid.inner.covers(line) or along_band(a, b, grid.bands):
        return False
    if any(line.distance(s) < OVER_REACH for s in spots):
        return False
    if grid.apart is None:
        return True
    near = grid.apart[0] if _axis(b - a) == "h" else grid.apart[1]
    n = max(1, math.ceil((b - a).length() / STEP))
    for k in range(n + 1):
        p = a + (b - a) * (k / n)
        ix = round((p.x - grid.x0) / STEP)
        iy = round((p.y - grid.y0) / STEP)
        if 0 <= ix < grid.nx and 0 <= iy < grid.ny and iy * grid.nx + ix in near:
            return False
    return True


def alongside(paths: Sequence[Sequence[Vec]], a: Vec, b: Vec) -> bool:
    """The straight piece a–b runs the same way as a piece of one of paths closer than APART (as
    the cells beside power of the search, apart_cells, past a piece's ends too): a power piece
    moved there after the search would lie along an internet or TV line (axes.align_path)."""
    piece = shapely.LineString([a.as_tuple(), b.as_tuple()])
    way = _axis(b - a)
    for path in paths:
        for c, d in itertools.pairwise(path):
            if way is None or _axis(d - c) != way:
                continue
            if piece.distance(shapely.LineString([c.as_tuple(), d.as_tuple()])) < APART - 1e-6:
                return True
    return False


def fit_path(path: Sequence[Vec], start: Vec, end: Vec, tol: float = 0.5) -> list[Vec]:
    """Manual route with its ends at the source and target nodes (if they moved)."""
    out = list(path)
    if abs(out[0].x - start.x) > tol or abs(out[0].y - start.y) > tol:
        out = move_end(out, True, start)
    else:
        out[0] = start
    if abs(out[-1].x - end.x) > tol or abs(out[-1].y - end.y) > tol:
        out = move_end(out, False, end)
    else:
        out[-1] = end
    return simplify(out)


def length(path: Sequence[Vec]) -> float:
    """Route length on the plan; pieces at any angle (the same for right angles)."""
    return sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in itertools.pairwise(path))


def is_ortho(path: Sequence[Vec], tol: float = 0.5) -> bool:
    """All pieces run along the axes (standard and premium)."""
    return all(abs(a.x - b.x) <= tol or abs(a.y - b.y) <= tol for a, b in itertools.pairwise(path))
