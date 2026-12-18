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
from shapely.geometry.base import BaseGeometry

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
# mm: one grid step beside a power cable closer than APART weighs this much (decision 2026-12-15:
# 350, not 3000, so a short stretch beside power is not bought off by a detour through other rooms)
APART_COST = 350.0
JOG_MAX = 2 * STEP  # mm: a sideways step at a route's end this short is slid back (slide_jog)
# mm: a step into a ceiling cell off the room axes (decision 2026-12-18, axes.py) costs this much
# more, a metre off them weighs six: the route keeps to the axes even when they are several
# times longer, but does not go round through other rooms to avoid a short piece off them
# (picked on two projects: 50 steps sent the panel's lines through third rooms)
OFF_LANE_COST = 5 * STEP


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
    # Cells of rooms with axes off the axes (decision 2026-12-18, axes.py): a step into one costs
    # OFF_LANE_COST more; the route ends are found as before (nearest_free)
    off: frozenset[int] = field(default_factory=frozenset)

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
                ns = nxt * 4
                c = cost + (diagonal if dx and dy else straight)
                if self.penalty is not None:
                    c += self.penalty.get(nxt, 0.0)
                if c < dist.get(ns, float("inf")):
                    dist[ns] = c
                    prev[ns] = state
                    heapq.heappush(heap, (c, ns))
        return prev, dist

    def pull(self, cells: Sequence[Vec]) -> list[Vec]:
        """Pull the cell path tight: from each vertex go to the farthest one that a straight segment
        can reach without leaving the band at least CLEARANCE from walls."""
        if self.inner is None or len(cells) <= 2:
            return list(cells)
        out = [cells[0]]
        i = 0
        while i < len(cells) - 1:
            j = len(cells) - 1
            while j > i + 1:
                seg = shapely.LineString([cells[i].as_tuple(), cells[j].as_tuple()])
                if self.inner.covers(seg):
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
                if not self.free[nxt]:
                    continue
                c = cost + straight + (TURN_COST if nd != d else 0.0)
                if self.penalty is not None:
                    c += self.penalty.get(nxt, 0.0)
                if nxt in self.off:
                    c += OFF_LANE_COST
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
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (abs(a.x - b.x) < 1e-6 and abs(b.x - p.x) < 1e-6) or (
                abs(a.y - b.y) < 1e-6 and abs(b.y - p.y) < 1e-6
            ):
                out[-1] = p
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


def slide_jog(path: Sequence[Vec], grid: Grid) -> list[Vec]:
    """Move the short jog at the target end of a route back from the point as far as the free
    area allows.

    The search runs on cell centres; a point off them (a socket at x=3965 by a 3950 column) or a
    point the route cannot run straight to (a wall end within CLEARANCE of its line) is joined by
    a short jog (at most JOG_MAX) right at the wall: on the elevations, where every turn is
    rounded with the cable's radius, it is a zigzag at the drop. Here the piece before the jog is
    slid over to the point's line: the jog goes to the farthest spot of that piece from which the
    route runs on the point's line within the area at least CLEARANCE from walls (Grid.inner),
    and if the whole piece fits it disappears. The length stays the same, the turns do not grow.
    A low-voltage route does not slide onto cells beside power (Grid.apart). Only the target end
    and only a short jog: a long piece there is a run of its own, often in a bundle."""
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
    span = back.length()
    u = back * (1 / span)
    tries = [span, *(k * STEP for k in range(math.floor((span - 1e-6) / STEP), 0, -1))]
    for s in tries:
        j1 = a + u * s
        j2 = j1 - jog
        if _clear(grid, j1, j2) and _clear(grid, j2, b):
            return list(reversed(simplify([node, j2, j1, *pts[3:]])))
    return list(path)


def _axis(d: Vec) -> str | None:
    """Axis of a piece: "h" or "v", None for a slanted or zero piece."""
    if abs(d.y) <= 1e-6 < abs(d.x):
        return "h"
    if abs(d.x) <= 1e-6 < abs(d.y):
        return "v"
    return None


def _clear(grid: Grid, a: Vec, b: Vec) -> bool:
    """A straight piece within the area at least CLEARANCE from walls and, for a low-voltage
    route, not along a power cable closer than APART."""
    if (b - a).length() <= 1e-6:
        return True
    assert grid.inner is not None
    if not grid.inner.covers(shapely.LineString([a.as_tuple(), b.as_tuple()])):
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
