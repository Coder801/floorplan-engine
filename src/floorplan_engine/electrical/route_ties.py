"""Among routes of equal cost, the one beside the cables of its own line (decision 2026-11-28).

The search (routing.Grid.search) finds the cheapest route; often several routes cost exactly the
same (a Z with its middle piece anywhere between two turns). Of those the search keeps the one it
reached first. Here the choice among them is made on purpose, in this order: the route that
passes over no other point (a ceiling light, a box), then the one that runs on fewer cells of
routed lines of other groups (crosses fewer of them), then the one that runs on more cells of the
routed lines of its own group on the same plane. So the cables of one line lie in the same cells
and bundles.py makes them one bundle with one row of fixings (mounting.plan_fixings).

Since 2026-12-10 cables of different groups that run side by side lie together too: a step along
a routed line of another group of the same circuit (Run.lay: power with power, low voltage
apart) counts as a cell of the own group (ALONG), so parallel cables make one bundle up to the
turn; a step across it is still a cell of another line (OTHER), so crossings stay as few as
before. Since 2026-12-14 lines to lights lie along too (lights and sockets of different groups
make one stack on the pads, docs/mounting.md); the lines of a group with a heavy load and, since
2026-12-21, the 12 V LED lines take no part: they go on their own and do not draw other cables
(Laid.add share; an LED line also counts as a group of its own, wiring_routes._tie_group). The
cost of no route changes, so a route never gets longer for a stack, on any common piece.

It is a tie-breaker only and changes no cost: the cells the route may take are those of the
cheapest routes the search already found (tight steps: the cost of the step's start plus the step
equals the cost of its end, within TIE_TOL for float rounding), and the choice among them is a
separate, lexicographic score (integers, cells weighted by FIXTURE, OTHER and OWN), not added to
the cost. The search itself and its cache (route_search.search_memo) do not change; only the path
taken back from the target. Where no score differs, the path is the one the search kept.

Only at right angles: at any angle (economy) the path is pulled tight (routing.Grid.pull) and
slanted pieces are not bundled, so the cells do not matter there.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from floorplan_engine.electrical.route_grid import (
    APART_COST,
    DIRS,
    OVER_COST,
    OVER_REACH,
    STEP,
    TURN_COST,
    Grid,
)
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring_model import Route
from floorplan_engine.model.geometry import Vec

# mm per step: costs closer than this are equal (float rounding). Every real cost of the search is
# a sum of steps (STEP × weight), turns, band cells and APART_COST, all far above a micrometre
TIE_TOL = 1e-6
OWN = -1  # a cell of a routed line of the same group on the same plane
ALONG = OWN  # a step along a sharing line of another group of the same circuit (2026-12-10)
OTHER = 10**6  # a cell of a routed line of another group, not shared with the own group
FIXTURE = 10**12  # a cell over another point (a ceiling light, a box)
FIXTURE_REACH = OVER_REACH  # mm: cells with the centre this close to a point lie over it

Path = tuple[Vec, ...]


@dataclass
class Laid:
    """Routes laid so far in a routing round, in order: plane, group and path of each, the
    circuit it is laid with (Run.lay) and whether other groups' cables may lie along it (share:
    not a line of a group with a heavy load, not a 12 V LED line); their cells are counted once
    per grid."""

    runs: list[tuple[Route, str, Path]] = field(default_factory=list)
    lays: list[tuple[str, bool]] = field(default_factory=list)
    _cells: dict[tuple[float, float, int, int, int], frozenset[int]] = field(
        default_factory=dict, repr=False
    )
    _axes: dict[tuple[float, float, int, int, int], tuple[frozenset[int], frozenset[int]]] = field(
        default_factory=dict, repr=False
    )

    def add(
        self, plane: Route, group: str, path: Sequence[Vec], lay: str = "", share: bool = False
    ) -> None:
        self.runs.append((plane, group, tuple(path)))
        self.lays.append((lay, share))

    def ties(
        self,
        plane: Route,
        group: str,
        fixtures: Sequence[Vec] = (),
        lay: str = "",
        share: bool = False,
        skip: int = -1,
    ) -> Ties:
        """How a route of the group on the plane chooses among equal costs: by the routes laid
        until now and the points it must not pass over; with share, along the sharing lines of
        other groups of its circuit lay too. skip is the line's own route when it chooses again
        after all lines are laid (wiring_routes._retie)."""
        return Ties(self, len(self.runs), plane, group, tuple(fixtures), lay, share, skip)

    def move(self, k: int, path: Sequence[Vec]) -> None:
        """The k-th route took another path of the same cost (wiring_routes._retie)."""
        plane, group, _ = self.runs[k]
        self.runs[k] = (plane, group, tuple(path))
        for memo in (self._cells, self._axes):
            for key in [key for key in memo if key[-1] == k]:
                del memo[key]

    def cells(self, grid: Grid, k: int) -> frozenset[int]:
        key = (grid.x0, grid.y0, grid.nx, grid.ny, k)
        if key not in self._cells:
            self._cells[key] = cells_on(grid, self.runs[k][2])
        return self._cells[key]

    def axes(self, grid: Grid, k: int) -> tuple[frozenset[int], frozenset[int]]:
        """Cells of the route's pieces along x and along y (axis_cells)."""
        key = (grid.x0, grid.y0, grid.nx, grid.ny, k)
        if key not in self._axes:
            self._axes[key] = axis_cells(grid, self.runs[k][2])
        return self._axes[key]


@dataclass(frozen=True)
class Ties:
    """Choice among the cheapest routes of one line (routing.Router.route, pick): the first
    `upto` laid routes count, those of its plane only."""

    laid: Laid
    upto: int
    plane: Route
    group: str
    fixtures: tuple[Vec, ...]
    lay: str = ""
    share: bool = False
    skip: int = -1

    def __call__(self, router: Router, target: int) -> list[Vec]:
        grid = router.grid
        own: set[int] = set()
        other: set[int] = set()
        along: tuple[set[int], set[int]] = (set(), set())
        for k, (plane, group, _) in enumerate(self.laid.runs[: self.upto]):
            if plane != self.plane or k == self.skip:
                continue
            (own if group == self.group else other).update(self.laid.cells(grid, k))
            lay, share = self.laid.lays[k]
            if group != self.group and self.share and share and lay == self.lay:
                xs, ys = self.laid.axes(grid, k)
                along[0].update(xs)
                along[1].update(ys)
        over = set().union(*(_near(grid, p, FIXTURE_REACH, round_=True) for p in self.fixtures))
        score: dict[int, int] = {}
        for k in own:
            score[k] = OWN
        for k in other - own:
            score[k] = OTHER
        for k in over:
            score[k] = score.get(k, 0) + FIXTURE
        steps = {
            (c, axis): ALONG + (FIXTURE if c in over else 0)
            for axis in (0, 1)
            for c in along[axis] - own
        }
        cells = tied_cells(
            grid, router.prev, router.dist, target, score, STEP * router.weight, steps
        )
        return [grid.center(c) for c in cells]


def tied_cells(
    grid: Grid,
    prev: dict[int, int],
    dist: dict[int, float],
    target: int,
    score: dict[int, int],
    straight: float,
    steps: dict[tuple[int, int], int] | None = None,
) -> list[int]:
    """Cells of the route to the target cell among the cheapest ones of a search at right angles
    (Grid.search: states cell · 4 + direction) with the least sum of score over the cells it
    enters; steps overrides the score of a cell entered along an axis (0 along x, 1 along y);
    equal sums keep the search's own path (prev)."""
    steps = steps or {}

    def scored(v: int) -> int:
        cell, d = divmod(v, 4)
        key = (cell, 0 if DIRS[d][1] == 0 else 1)
        return steps[key] if key in steps else score.get(cell, 0)

    ends = [target * 4 + d for d in range(4) if target * 4 + d in prev]
    if not ends:
        raise ValueError("цель недостижима: помещение отрезано стенами без проёмов")
    kept = min(ends, key=lambda s: dist[s])
    ends = [s for s in ends if dist[s] <= dist[kept] + TIE_TOL]
    preds: dict[int, list[int]] = {}
    stack = list(ends)
    while stack:
        v = stack.pop()
        if v in preds:
            continue
        preds[v] = _tight(grid, prev, dist, v, straight)
        stack += [u for u in preds[v] if u not in preds]
    best: dict[int, int] = {}
    came: dict[int, int] = {}
    for v in sorted(preds, key=lambda s: (dist[s], s)):  # a tight step raises the cost: in order
        if not preds[v]:
            best[v], came[v] = 0, -1
            continue
        u = min(preds[v], key=lambda s: (best[s], s != prev[v], s))
        best[v], came[v] = best[u] + scored(v), u
    state = min(ends, key=lambda s: (best[s], s != kept, s))
    cells: list[int] = []
    while state != -1:
        cells.append(state // 4)
        state = came[state]
    return cells[::-1]


def _tight(
    grid: Grid, prev: dict[int, int], dist: dict[int, float], v: int, straight: float
) -> list[int]:
    """States the search could have come to v from at its cost: the step into v costs as in
    Grid.search (the same terms in the same order). The search's own parent is always one."""
    if prev.get(v, -1) == -1:
        return []
    cell, nd = divmod(v, 4)
    iy, ix = divmod(cell, grid.nx)
    dx, dy = DIRS[nd]
    jx, jy = ix - dx, iy - dy
    out: list[int] = []
    if 0 <= jx < grid.nx and 0 <= jy < grid.ny:
        back = jy * grid.nx + jx
        for d in range(4):
            u = back * 4 + d
            if u not in dist:
                continue
            c = dist[u] + straight + (TURN_COST if nd != d else 0.0)
            if grid.penalty is not None:
                c += grid.penalty.get(cell, 0.0)
            if cell in grid.over:
                c += OVER_COST
            if grid.apart is not None:
                beside = grid.apart[0 if dy == 0 else 1]
                if cell in beside or back in beside:
                    c += APART_COST
            if c <= dist[v] + TIE_TOL:
                out.append(u)
    if prev[v] not in out:
        out.append(prev[v])
    return out


def cells_on(grid: Grid, path: Sequence[Vec]) -> frozenset[int]:
    """Cells a route runs on: those with the centre within half a step of it across, so a route
    between two rows of cells (another grid's offset) is on both. A piece along an axis at once,
    a slanted one (a manual route) by points every half step."""
    out: set[int] = set()
    half = STEP / 2
    for a, b in itertools.pairwise(path):
        if abs(a.x - b.x) <= 1e-6 or abs(a.y - b.y) <= 1e-6:
            out |= _box(grid, min(a.x, b.x) - half, max(a.x, b.x) + half,
                        min(a.y, b.y) - half, max(a.y, b.y) + half)  # fmt: skip
            continue
        n = max(1, math.ceil((b - a).length() / half))
        for k in range(n + 1):
            out |= _near(grid, a + (b - a) * (k / n), half)
    return frozenset(out)


def axis_cells(grid: Grid, path: Sequence[Vec]) -> tuple[frozenset[int], frozenset[int]]:
    """Cells of the route's pieces along x and along y, as cells_on counts them; slanted pieces
    (a manual route) are along neither."""
    xs: set[int] = set()
    ys: set[int] = set()
    for a, b in itertools.pairwise(path):
        if abs(a.y - b.y) <= 1e-6 and abs(a.x - b.x) > 1e-6:
            xs |= cells_on(grid, (a, b))
        elif abs(a.x - b.x) <= 1e-6 and abs(a.y - b.y) > 1e-6:
            ys |= cells_on(grid, (a, b))
    return frozenset(xs), frozenset(ys)


def _box(grid: Grid, x0: float, x1: float, y0: float, y1: float) -> set[int]:
    """Cells with the centre inside the box, edges included."""
    ix0 = max(math.ceil((x0 - grid.x0) / STEP - 1e-9), 0)
    ix1 = min(math.floor((x1 - grid.x0) / STEP + 1e-9), grid.nx - 1)
    iy0 = max(math.ceil((y0 - grid.y0) / STEP - 1e-9), 0)
    iy1 = min(math.floor((y1 - grid.y0) / STEP + 1e-9), grid.ny - 1)
    return {iy * grid.nx + ix for iy in range(iy0, iy1 + 1) for ix in range(ix0, ix1 + 1)}


def _near(grid: Grid, p: Vec, reach: float, round_: bool = False) -> set[int]:
    """Cells with the centre within reach of p: along both axes, or in a circle (round_)."""
    out = _box(grid, p.x - reach, p.x + reach, p.y - reach, p.y + reach)
    if round_:
        out = {k for k in out if (grid.center(k) - p).length() <= reach + 1e-9}
    return out
