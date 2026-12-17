"""Tests of electrical/route_ties.py: among routes of equal cost the one beside the own group's
cables, off other lines and points (decision 2026-11-28)."""

from __future__ import annotations

import itertools

import pytest
from shapely.geometry import Polygon, box

from floorplan_engine.electrical.route_grid import STEP, TURN_COST
from floorplan_engine.electrical.route_search import End, search_memo
from floorplan_engine.electrical.route_ties import (
    Laid,
    cells_on,
    tied_cells,
)
from floorplan_engine.electrical.routing import Router
from floorplan_engine.model.geometry import Vec

# An open room 3000 × 2000: from a source at one corner of the cell grid to a target at the
# other the two L routes (one turn each) cost the same
ROOM = box(0, 0, 3000, 2000)
SOURCE = End(Vec(450, 450), False)
TARGET = End(Vec(2450, 1450), False)
LOW_L = (Vec(450, 450), Vec(2450, 450), Vec(2450, 1450))  # along y = 450 first
HIGH_L = (Vec(450, 450), Vec(450, 1450), Vec(2450, 1450))  # along x = 450 first


def _turns(path: list[Vec]) -> int:
    return sum(
        1
        for a, b, c in zip(path, path[1:], path[2:], strict=False)
        if (abs(a.x - b.x) < 1e-6) != (abs(b.x - c.x) < 1e-6)
    )


def _route(router: Router, laid: Laid | None = None, group: str = "QF1") -> list[Vec]:
    ties = None if laid is None else laid.ties("ceiling", group)
    return router.route(TARGET, pick=ties)


def test_both_ls_cost_the_same() -> None:
    router = Router(ROOM, SOURCE)
    assert router.cost(TARGET.node) == pytest.approx(3000 + TURN_COST)


@pytest.mark.parametrize("along", [LOW_L, HIGH_L])
def test_route_follows_a_routed_line_of_its_own_group(along: tuple[Vec, ...]) -> None:
    router = Router(ROOM, SOURCE)
    laid = Laid()
    laid.add("ceiling", "QF1", along)
    got = _route(router, laid)
    assert got == list(along)  # the same cells: one bundle
    assert _turns(got) == 1 and router.cost(TARGET.node) == pytest.approx(3000 + TURN_COST)


def test_line_of_another_group_does_not_attract() -> None:
    router = Router(ROOM, SOURCE)
    kept = _route(router)  # the search's own choice
    other = HIGH_L if kept == list(LOW_L) else LOW_L
    laid = Laid()
    laid.add("ceiling", "QF2", kept)
    got = _route(router, laid)
    assert got == list(other)  # off the other group's line at the same cost
    laid.add("ceiling", "QF2", other)  # both taken by others: the fewer cells of them
    assert _route(router, laid) in (list(LOW_L), list(HIGH_L))


def _other_l(router: Router) -> list[Vec]:
    """The L route the search did not keep: a line laid there draws the route only by ties."""
    kept = _route(router)
    return list(HIGH_L if kept == list(LOW_L) else LOW_L)


def test_a_parallel_line_of_another_group_of_the_circuit_attracts() -> None:
    """Decision 2026-12-10: cables of different groups side by side lie in one bundle."""
    router = Router(ROOM, SOURCE)
    other = _other_l(router)
    laid = Laid()
    laid.add("ceiling", "QF2", other, "power", True)
    assert router.route(TARGET, pick=laid.ties("ceiling", "QF1", (), "power", True)) == other


@pytest.mark.parametrize(
    ("lay", "share", "own_share"),
    [
        ("power", False, True),  # the laid line is of a heavy group (decision 2026-12-14)
        ("power", True, False),  # the routed line is of a heavy group
        ("low", True, True),  # another circuit
    ],
)
def test_a_heavy_line_or_another_circuit_does_not_attract(
    lay: str, share: bool, own_share: bool
) -> None:
    router = Router(ROOM, SOURCE)
    other = _other_l(router)
    laid = Laid()
    laid.add("ceiling", "QF2", other, lay, share)
    got = router.route(TARGET, pick=laid.ties("ceiling", "QF1", (), "power", own_share))
    assert got != other  # off the other line, as before


def test_a_line_chooses_again_without_its_own_route() -> None:
    """skip: a line re-chosen after all are laid (wiring_routes._retie) does not see itself, and
    a moved route counts by its new cells."""
    router = Router(ROOM, SOURCE)
    kept = _route(router)
    other = _other_l(router)
    laid = Laid()
    laid.add("ceiling", "QF1", kept, "power", True)  # the line itself
    laid.add("ceiling", "QF2", other, "power", True)  # a later parallel line
    ties = laid.ties("ceiling", "QF1", (), "power", True, skip=0)
    assert router.route(TARGET, pick=ties) == other
    laid.move(0, other)
    assert laid.cells(router.grid, 0) == laid.cells(router.grid, 1)


def test_a_line_of_another_plane_does_not_count() -> None:
    router = Router(ROOM, SOURCE)
    kept = _route(router)
    other = HIGH_L if kept == list(LOW_L) else LOW_L
    laid = Laid()
    laid.add("floor", "QF1", other)
    assert _route(router, laid) == kept


def test_route_does_not_pass_over_a_point() -> None:
    router = Router(ROOM, SOURCE)
    kept = _route(router)
    lamp = Vec(1450, 450) if kept == list(LOW_L) else Vec(450, 950)
    laid = Laid()
    laid.add("ceiling", "QF1", kept)  # own cables there, but a lamp on the way
    got = router.route(TARGET, pick=laid.ties("ceiling", "QF1", [lamp]))
    assert got != kept and _turns(got) == 1


def test_a_cheaper_route_is_never_given_up() -> None:
    """The own group's line takes a detour (three turns): the route keeps its single turn."""
    router = Router(ROOM, SOURCE)
    detour = (Vec(450, 450), Vec(1450, 450), Vec(1450, 1450), Vec(2450, 1450))
    laid = Laid()
    laid.add("ceiling", "QF1", (*detour[:2], Vec(1450, 950), Vec(950, 950), *detour[2:]))
    got = _route(router, laid)
    assert _turns(got) == 1


def test_no_score_keeps_the_search_path() -> None:
    """With nothing laid the path is the one the search kept, with bands and power beside."""
    wall = Polygon([(1400, 0), (1500, 0), (1500, 2000), (1400, 2000)])
    area = box(0, 0, 3000, 2000)
    beside = [(Vec(0, 950), Vec(3000, 950))]
    with search_memo():
        for router in (
            Router(area, SOURCE, walls=[wall]),
            Router(area, SOURCE, beside=beside),
            Router(area, SOURCE, weight=1.7),
        ):
            grid = router.grid
            for k in itertools.islice((k for k, ok in enumerate(grid.free) if ok), 0, None, 7):
                if not any(k * 4 + d in router.prev for d in range(4)):
                    continue
                want = grid.path(router.prev, router.dist, k)
                got = tied_cells(grid, router.prev, router.dist, k, {}, STEP * router.weight)
                assert [grid.center(c) for c in got] == want


def test_economy_ignores_the_choice() -> None:
    router = Router(ROOM, SOURCE, any_angle=True)
    laid = Laid()
    laid.add("ceiling", "QF1", LOW_L)
    assert router.route(TARGET, pick=laid.ties("ceiling", "QF1")) == router.route(TARGET)


def test_cells_on_a_line_between_two_rows_are_both_rows() -> None:
    grid = Router(ROOM, SOURCE).grid
    on_row = cells_on(grid, (Vec(450, 450), Vec(850, 450)))
    assert len(on_row) == 5
    between = cells_on(grid, (Vec(450, 500), Vec(850, 500)))
    assert len(between) == 10 and on_row < between
    slanted = cells_on(grid, (Vec(450, 450), Vec(850, 850)))
    assert grid.index(Vec(650, 650)) in slanted
