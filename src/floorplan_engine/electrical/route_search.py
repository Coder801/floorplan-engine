"""The search of a router (routing.Router): its inputs, the base grid of an area with the pass
penalties of its bands (drillable walls, openings lower than the ceiling) and the cells off the
room axes (Lanes), the ready holes, the cells beside power cables
(apart_cells), the cells over other ceiling points (Grid.over_cells) and the
memo of searches for one build (search_memo).
The rules behind the costs are in routing.py.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import TypeVar, cast

import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.route_bands import Crossing, across_axis
from floorplan_engine.electrical.route_grid import APART, CLEARANCE, OVER_REACH, STEP, Grid
from floorplan_engine.model.geometry import Vec

WALL_PASS_COST = 1000.0  # mm: one pass through a drillable wall weighs as this much cable
WALL_HOLE_SHARE = 300.0  # mm: lines crossing a wall closer than this share a hole (wall_holes)
# mm: an opening band costs this much less than a wall, half a grid step: at equal length a route
# takes the opening rather than a new hole in the wall; any longer way round still loses
PASS_FAVOUR = STEP / 2
# mm: a band cell at a ready hole of the same source; twice that at another line's hole. A
# tie-breaker only: the route leaves the band at once and follows the lines of its own source
HOLE_CELL_COST = 1.0
PANEL_FREE = 300.0  # mm: around the panel a low-voltage cable need not keep APART (2026-11-18)


@dataclass(frozen=True)
class End:
    """Route end: connection point and wall orientation (None for ceiling)."""

    node: Vec
    vertical_wall: bool


@dataclass(frozen=True)
class Lanes:
    """The room axes of the ceiling (axes.py): in rooms, the free cells whose
    centre is in no lane cost route_grid.OFF_LANE_COST more to enter (Grid.off)."""

    rooms: tuple[Polygon, ...]  # rooms with axes
    lanes: tuple[Polygon, ...]  # the axes, the box line and the strips by the walls, as bands

    def key(self) -> tuple[object, ...]:
        return (tuple(p.wkb for p in self.rooms), tuple(p.wkb for p in self.lanes))

    def off_cells(self, grid: Grid) -> frozenset[int]:
        """Free cells of the grid in the rooms and off every lane."""
        if not self.rooms:
            return frozenset()
        idx = [k for k, ok in enumerate(grid.free) if ok]
        xs = [grid.center(k).x for k in idx]
        ys = [grid.center(k).y for k in idx]
        inside = shapely.contains_xy(shapely.unary_union(list(self.rooms)), xs, ys)
        on = (
            shapely.contains_xy(shapely.unary_union(list(self.lanes)), xs, ys)
            if self.lanes
            else [False] * len(idx)
        )
        return frozenset(k for k, a, b in zip(idx, inside, on, strict=True) if a and not b)

    def beside_points(self, grid: Grid, points: Sequence[Vec]) -> frozenset[int]:
        """Free cells within a grid step of a lane that runs over one of the points: such a lane is
        a step wider on each side, so a route along it goes round the light on the next row of cells
        (Grid.over) without paying OFF_LANE_COST there."""
        spots = [Point(p.as_tuple()).buffer(OVER_REACH) for p in points]
        wide = [
            lane.buffer(STEP + 1.0) for lane in self.lanes if any(lane.intersects(s) for s in spots)
        ]
        if not wide:
            return frozenset()
        idx = [k for k, ok in enumerate(grid.free) if ok]
        xs = [grid.center(k).x for k in idx]
        ys = [grid.center(k).y for k in idx]
        hit = shapely.contains_xy(shapely.unary_union(wide), xs, ys)
        return frozenset(k for k, h in zip(idx, hit, strict=True) if h)


@dataclass(frozen=True)
class SearchInputs:
    """What a search depends on; equal inputs give the same search (search_memo)."""

    area: BaseGeometry
    source: End
    any_angle: bool
    walls: tuple[Polygon, ...]
    beside: tuple[tuple[Vec, ...], ...]
    calm: Vec | None
    passes: tuple[Polygon, ...]
    holes: tuple[Crossing, ...]
    own: tuple[Crossing, ...]
    weight: float = 1.0
    lanes: Lanes | None = None
    # Ceiling points the route does not pass over (Grid.over): every one
    # but the source's own; only at right angles
    over: tuple[Vec, ...] = ()

    def key(self) -> tuple[object, ...]:
        return (
            self.area.wkb,
            self.source.node.as_tuple(),
            self.source.vertical_wall,
            self.any_angle,
            tuple(w.wkb for w in self.walls),
            tuple(tuple(p.as_tuple() for p in path) for path in self.beside),
            None if self.calm is None else self.calm.as_tuple(),
            tuple(p.wkb for p in self.passes),
            tuple((a.as_tuple(), b.as_tuple()) for a, b in self.holes),
            tuple((a.as_tuple(), b.as_tuple()) for a, b in self.own),
            self.weight,
            None if self.lanes is None else self.lanes.key(),
            tuple(p.as_tuple() for p in self.over),
        )

    def grid_key(self) -> tuple[object, ...]:
        """What the base grid depends on: the area, its bands and the room axes, before holes and
        power beside."""
        return (
            self.area.wkb,
            tuple(w.wkb for w in self.walls),
            tuple(p.wkb for p in self.passes),
            None if self.lanes is None else self.lanes.key(),
        )


# A searched router: grid, start cell, state parents and costs. Read only after the search, so
# routers with the same inputs share it.
Search = tuple[Grid, int, dict[int, int], dict[int, float]]


@dataclass
class _Memo:
    """Searches by their inputs and base grids (free cells and band penalties) by area and bands:
    a search with new holes or power beside reuses the grid and only runs Dijkstra again."""

    searches: dict[tuple[object, ...], Search] = field(default_factory=dict)
    grids: dict[tuple[object, ...], Grid] = field(default_factory=dict)
    # Whole results by their inputs (remembered): the wiring of a build, frozen, shared as is
    results: dict[tuple[object, ...], object] = field(default_factory=dict)


_MEMO: ContextVar[_Memo | None] = ContextVar("routing_memo", default=None)

T = TypeVar("T")


@contextmanager
def search_memo() -> Iterator[None]:
    """Remember router searches by their exact inputs (area, source, angle, walls, openings,
    holes, power routes beside) until the block ends: one build routes the sheets, the estimate and
    the chosen variant many times, the comparison (variant_comparison) the chosen variant and its
    neighbours, and most of their routers are the same. Outside the block nothing
    is remembered, so a long-running service holds no searches between builds; a nested block uses
    the outer one."""
    if _MEMO.get() is not None:
        yield
        return
    token = _MEMO.set(_Memo())
    try:
        yield
    finally:
        _MEMO.reset(token)


def remembered(key: tuple[object, ...], make: Callable[[], T]) -> T:
    """make() once per key in the memo of the build (search_memo), else every time. For results
    nobody changes (frozen): every caller gets the same object. The key holds every input of
    make, the sheet scale included when the result depends on it."""
    memo = _MEMO.get()
    if memo is None:
        return make()
    if key not in memo.results:
        memo.results[key] = make()
    return cast(T, memo.results[key])


def search(inputs: SearchInputs) -> Search:
    """The search of a router with these inputs: from the memo of the build (search_memo) when it
    has one, else run now."""
    memo = _MEMO.get()
    if memo is None:
        return _searched(inputs)
    key = inputs.key()
    return memo.searches.get(key) or memo.searches.setdefault(key, _searched(inputs))


def _searched(inputs: SearchInputs) -> Search:
    base = _base_grid(inputs)
    grid = replace(base, penalty=None if base.penalty is None else dict(base.penalty))
    if inputs.holes and grid.penalty:
        grid.opened = _opened(grid, inputs.holes)
        for k in grid.opened:
            grid.penalty[k] = 2 * HOLE_CELL_COST
        if inputs.own:
            for k in _opened(grid, inputs.own):
                grid.penalty[k] = HOLE_CELL_COST
    if inputs.beside:
        grid.apart = apart_cells(grid, inputs.beside, inputs.calm)
    if inputs.over:
        grid.over = grid.over_cells(inputs.over)
        grid.over_points = inputs.over
        if grid.off and inputs.lanes is not None:
            grid.off = grid.off - inputs.lanes.beside_points(grid, inputs.over)
    start = grid.nearest_free(inputs.source.node, open_only=True)
    search = grid.search_any if inputs.any_angle else grid.search
    prev, dist = search(start, inputs.weight)
    return grid, start, prev, dist


def _base_grid(inputs: SearchInputs) -> Grid:
    """Grid of the area with its bands open and their pass penalties, shared by every search over
    the same area and bands (search_memo): read only, a search copies the penalties it changes."""
    memo = _MEMO.get()
    key = inputs.grid_key()
    if memo is not None and key in memo.grids:
        return memo.grids[key]
    if inputs.walls:
        grid = Grid.of(shapely.unary_union([inputs.area, *inputs.walls]))
        grid.inner = Grid.of(inputs.area).inner
    else:
        grid = Grid.of(inputs.area)
    if inputs.walls or inputs.passes:
        grid.penalty = _wall_penalty(grid, inputs.walls)
        for k, cost in _wall_penalty(grid, inputs.passes, WALL_PASS_COST - PASS_FAVOUR).items():
            grid.penalty[k] = max(grid.penalty.get(k, 0.0), cost)
        grid.bands = (*inputs.walls, *inputs.passes)
        grid.across = across_cells(grid, grid.bands)
        grid.square = near_cells(grid, grid.bands, STEP)  # read only by search_any
    if inputs.lanes is not None:
        grid.off = inputs.lanes.off_cells(grid)
    if memo is not None:
        memo.grids[key] = grid
    return grid


def across_cells(grid: Grid, bands: Sequence[Polygon]) -> dict[int, int]:
    """Free cells with the centre inside a band (a wall or an opening) and the axis across it
    there (route_bands.across_axis): 0 — x, 1 — y. A cell without an axis, or where the bands
    disagree (two walls meet), gets none."""
    out: dict[int, int] = {}
    mixed: set[int] = set()
    for band in bands:
        minx, miny, maxx, maxy = band.bounds
        idx = [
            k
            for k, ok in enumerate(grid.free)
            if ok and minx <= (c := grid.center(k)).x <= maxx and miny <= c.y <= maxy
        ]
        if not idx:
            continue
        xs = [grid.center(k).x for k in idx]
        ys = [grid.center(k).y for k in idx]
        for k, hit in zip(idx, shapely.contains_xy(band, xs, ys), strict=True):
            if not hit:
                continue
            axis = across_axis(band, grid.center(k))
            if axis is None or out.get(k, axis) != axis:
                mixed.add(k)
            else:
                out[k] = axis
    return {k: a for k, a in out.items() if k not in mixed}


def near_cells(grid: Grid, bands: Sequence[Polygon], reach: float) -> frozenset[int]:
    """Free cells with the centre within reach of one of the bands."""
    if not bands:
        return frozenset()
    idx = [k for k, ok in enumerate(grid.free) if ok]
    xs = [grid.center(k).x for k in idx]
    ys = [grid.center(k).y for k in idx]
    zone = shapely.unary_union(list(bands)).buffer(reach)
    hit = shapely.contains_xy(zone, xs, ys)
    return frozenset(k for k, h in zip(idx, hit, strict=True) if h)


def _wall_penalty(
    grid: Grid, walls: Sequence[Polygon], pass_cost: float = WALL_PASS_COST
) -> dict[int, float]:
    """Free cells in the band of a wall widened by CLEARANCE on each side: pass_cost spread over
    the cells across the band, so a pass costs about the same through any thickness. Where bands
    overlap (a door strip and the wall it sits in) the cost is the maximum, not a sum."""
    idx = [k for k, ok in enumerate(grid.free) if ok]
    xs = [grid.center(k).x for k in idx]
    ys = [grid.center(k).y for k in idx]
    out: dict[int, float] = {}
    for wall in walls:
        thickness = 2 * wall.area / wall.length  # a long thin band (or an L of two)
        cost = pass_cost * STEP / (thickness + 2 * CLEARANCE)
        inside = shapely.contains_xy(wall.buffer(CLEARANCE), xs, ys)
        for k, hit in zip(idx, inside, strict=True):
            if hit:
                out[k] = max(out.get(k, 0.0), cost)
    return out


def _opened(grid: Grid, holes: Sequence[Crossing]) -> frozenset[int]:
    """Band cells within WALL_HOLE_SHARE of a ready hole (the crossing piece of a routed line):
    free for the next lines, as the estimate counts them in the same hole."""
    if not holes:
        return frozenset()
    assert grid.penalty is not None
    idx = sorted(grid.penalty)
    zone = shapely.unary_union([LineString([a.as_tuple(), b.as_tuple()]) for a, b in holes]).buffer(
        WALL_HOLE_SHARE
    )
    xs = [grid.center(k).x for k in idx]
    ys = [grid.center(k).y for k in idx]
    hit = shapely.contains_xy(zone, xs, ys)
    return frozenset(k for k, h in zip(idx, hit, strict=True) if h)


def apart_cells(
    grid: Grid, paths: Sequence[Sequence[Vec]], calm: Vec | None = None
) -> tuple[frozenset[int], frozenset[int]]:
    """Free cells closer than APART to a piece of the routes: beside a piece along x (first set)
    and beside a piece along y (second). Slanted pieces are skipped; cells closer than
    PANEL_FREE to calm (the panel) are not in either set."""
    along_x: set[int] = set()
    along_y: set[int] = set()
    reach = APART - 1e-6

    def cells(lo_x: float, hi_x: float, lo_y: float, hi_y: float) -> list[int]:
        ix0 = max(math.ceil((lo_x - reach - grid.x0) / STEP), 0)
        ix1 = min(math.floor((hi_x + reach - grid.x0) / STEP), grid.nx - 1)
        iy0 = max(math.ceil((lo_y - reach - grid.y0) / STEP), 0)
        iy1 = min(math.floor((hi_y + reach - grid.y0) / STEP), grid.ny - 1)
        return [
            iy * grid.nx + ix
            for iy in range(iy0, iy1 + 1)
            for ix in range(ix0, ix1 + 1)
            if grid.free[iy * grid.nx + ix] and not near_panel(iy * grid.nx + ix)
        ]

    def near_panel(k: int) -> bool:
        if calm is None:
            return False
        c = grid.center(k)
        return math.hypot(c.x - calm.x, c.y - calm.y) < PANEL_FREE

    for path in paths:
        for a, b in itertools.pairwise(path):
            lo_x, hi_x = min(a.x, b.x), max(a.x, b.x)
            lo_y, hi_y = min(a.y, b.y), max(a.y, b.y)
            if hi_y - lo_y <= 0.5 < hi_x - lo_x:
                along_x.update(cells(lo_x, hi_x, lo_y, hi_y))
            elif hi_x - lo_x <= 0.5 < hi_y - lo_y:
                along_y.update(cells(lo_x, hi_x, lo_y, hi_y))
    return frozenset(along_x), frozenset(along_y)
