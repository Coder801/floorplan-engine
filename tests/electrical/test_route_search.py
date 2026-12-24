"""route_search: the memo of a build (search_memo, remembered), the bands of the base grid."""

from __future__ import annotations

import itertools
from dataclasses import replace

from shapely.geometry import box
from shapely.ops import unary_union

from floorplan_engine.electrical.route_grid import Grid
from floorplan_engine.electrical.route_search import (
    End,
    SearchInputs,
    _base_grid,
    remembered,
    search_memo,
)
from floorplan_engine.model.geometry import Vec


def test_remembered_makes_once_per_key_inside_memo() -> None:
    calls: list[str] = []

    def make(tag: str) -> list[str]:
        calls.append(tag)
        return [tag]

    with search_memo():
        a = remembered(("k", 1), lambda: make("a"))
        assert remembered(("k", 1), lambda: make("b")) is a
        assert remembered(("k", 2), lambda: make("c")) == ["c"]
        with search_memo():  # a nested block uses the outer memo
            assert remembered(("k", 1), lambda: make("d")) is a
    assert calls == ["a", "c"]


def test_remembered_outside_memo_makes_every_time() -> None:
    assert remembered(("k",), lambda: [1]) is not remembered(("k",), lambda: [1])


def _walled() -> tuple[Grid, int, int]:
    """Rooms 0…3000 and 3100…6100 with a 100 wall between them, bands set as a router does
    (_base_grid); the cells of room a above y 600 and of room b below y 2400 cost a fortune, so
    the cheapest way from (1500, 500) to (4500, 2500) would run up inside the wall."""
    wall = box(3000, 0, 3100, 3000)
    area = unary_union([box(0, 0, 3000, 3000), box(3100, 0, 6100, 3000)])
    inputs = SearchInputs(area, End(Vec(1500, 500), True), False, (wall,), (), None, (), (), ())
    grid = replace(_base_grid(inputs))
    grid.penalty = dict(grid.penalty or {})
    for k, ok in enumerate(grid.free):
        c = grid.center(k)
        if ok and ((c.x < 3000 and c.y > 600) or (c.x > 3100 and c.y < 2400)):
            grid.penalty[k] = grid.penalty.get(k, 0.0) + 1e6
    return grid, grid.nearest_free(Vec(1500, 500)), grid.nearest_free(Vec(4500, 2500))


def _inside_along(path: list[Vec]) -> bool:
    return any(
        3000 < a.x < 3100 and abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) > 1e-6
        for a, b in itertools.pairwise(path)
    )


def test_band_cells_let_a_step_only_across_the_wall() -> None:
    grid, start, end = _walled()
    assert grid.across and set(grid.across.values()) == {0}
    path = grid.path(*grid.search(start), end)
    assert not _inside_along(path)
    loose = replace(grid, across={})  # without the rule the search would run along the wall
    assert _inside_along(loose.path(*loose.search(start), end))


def test_no_diagonal_next_to_a_band() -> None:
    grid, _, _ = _walled()
    assert grid.square
    k = next(iter(grid.square))
    iy, ix = divmod(k, grid.nx)
    assert grid.along_wall(k, (iy + 1) * grid.nx + ix + 1, 1, 1)
    assert not grid.along_wall(k, iy * grid.nx + ix + 1, 1, 0) or k in grid.across
