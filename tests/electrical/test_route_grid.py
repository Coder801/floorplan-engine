"""Route grid: searches, pull, path helpers (simplify, move_end, slide_jog, slide_hook)."""

from __future__ import annotations

import pytest
from shapely.geometry import box

from floorplan_engine.electrical.route_grid import (
    STEP,
    Grid,
    alongside,
    length,
    settle_ends,
    simplify,
    slide_hook,
    slide_jog,
)
from floorplan_engine.model.geometry import Vec
from tests.electrical.test_routing import _v


def _square_grid() -> Grid:
    return Grid.of(box(0, 0, 3000, 3000))


@pytest.mark.parametrize("path", [[], _v((1, 2))])
def test_simplify_short_paths_unchanged(path: list[Vec]) -> None:
    assert simplify(path) == path


def test_simplify_drops_repeated_points() -> None:
    assert simplify(_v((0, 0), (0, 0), (100, 0), (100, 0))) == _v((0, 0), (100, 0))


def test_simplify_drops_a_turn_back_over_the_last_pieces() -> None:
    """A point back on the line of the last piece replaces it, and so on down the path: no
    spike and no overshoot left by a jog slid onto the next turn (slide_jog)."""
    path = _v((0, 0), (0, 100), (50, 100), (0, 100), (0, 80))
    assert simplify(path) == _v((0, 0), (0, 80))


def test_simplify_drops_points_on_straight_line() -> None:
    path = _v((0, 0), (100, 0), (200, 0), (200, 100), (200, 300))
    assert simplify(path) == _v((0, 0), (200, 0), (200, 300))


def test_simplify_keeps_corners() -> None:
    path = _v((0, 0), (100, 0), (100, 100), (200, 100))
    assert simplify(path) == path


def test_simplify_tolerates_float_noise() -> None:
    path = _v((0, 0), (100, 1e-9), (200, 0))
    assert simplify(path) == _v((0, 0), (200, 0))


def test_simplify_keeps_diagonal_points() -> None:
    path = _v((0, 0), (100, 100), (200, 200))
    assert simplify(path) == path


@pytest.mark.parametrize(
    ("path", "mm"),
    [
        ([], 0),
        (_v((5, 5)), 0),
        (_v((0, 0), (300, 0)), 300),
        (_v((0, 0), (300, 0), (300, -200)), 500),
        (_v((0, 0), (300, 400)), 500),  # a slanted piece (economy) counts by the hypotenuse
        (_v((0, 0), (100, 0), (0, 0)), 200),
    ],
)
def test_length_along_segments(path: list[Vec], mm: float) -> None:
    assert length(path) == pytest.approx(mm)


def test_penalty_makes_path_go_around() -> None:
    """An extra cell cost (plumbing: a partition) makes the path go around; without it, straight
    through.
    """
    from shapely.geometry import box as rect

    from floorplan_engine.electrical.route_grid import Grid
    from floorplan_engine.model.geometry import Vec

    grid = Grid.of(rect(0, 0, 3000, 1500))
    start = grid.nearest_free(Vec(400, 400))
    goal = grid.nearest_free(Vec(2600, 400))
    prev, dist = grid.search(start)
    straight = grid.path(prev, dist, goal)
    assert all(abs(p.y - straight[0].y) < 1e-6 for p in straight)
    wall = {
        k
        for k in range(len(grid.free))
        if abs(grid.center(k).x - 1500) < STEP and grid.center(k).y < 1000
    }
    grid.penalty = dict.fromkeys(wall, 10_000.0)
    prev, dist = grid.search(start)
    around = grid.path(prev, dist, goal)
    assert max(p.y for p in around) > 1000


def test_slide_jog_removes_a_jog_to_a_point_off_the_cell_centres() -> None:
    """A socket at x=3965 by the 3950 column: the route drops on the point's own line."""
    grid = Grid.of(box(0, 0, 5000, 3000))
    path = _v((300, 2650), (3950, 2650), (3950, 250), (3965, 250), (3965, 60))
    assert slide_jog(path, grid) == _v((300, 2650), (3965, 2650), (3965, 60))


def test_slide_jog_moves_the_jog_to_the_farthest_clear_spot() -> None:
    """A wall end within CLEARANCE of the point's line: the jog goes right past it, not at the
    wall the point is on."""
    room = box(0, 0, 5000, 3000).difference(box(1500, 2350, 2450, 2450))
    grid = Grid.of(room)
    path = _v((300, 2650), (2650, 2650), (2650, 250), (2450, 250), (2450, 60))
    assert slide_jog(path, grid) == _v(
        (300, 2650), (2650, 2650), (2650, 2150), (2450, 2150), (2450, 60)
    )


def test_slide_jog_keeps_a_long_piece_and_the_start() -> None:
    """A piece longer than JOG_MAX at the end is a run of its own; the start is not touched."""
    grid = Grid.of(box(0, 0, 5000, 3000))
    long_end = _v((300, 2650), (1000, 2650), (1000, 250), (1500, 250), (1500, 60))
    assert slide_jog(long_end, grid) == long_end
    jog_at_start = _v((1500, 60), (1500, 250), (1000, 250), (1000, 2650), (300, 2650))
    assert slide_jog(jog_at_start, grid) == jog_at_start


def test_search45_mult_makes_open_cells_expensive() -> None:
    """Step cost × the cell's mult: the middle costs more, so the path goes around the edge, not
    the diagonal.
    """
    grid = _square_grid()
    start = grid.nearest_free(Vec(200, 200))
    goal = grid.nearest_free(Vec(2800, 2800))
    _, plain = grid.search45(start)
    cheap = min(plain[goal * 8 + d] for d in range(8) if goal * 8 + d in plain)
    edge = {k for k in range(len(grid.free)) if min(grid.center(k).x, grid.center(k).y) < 300}
    edge |= {k for k in range(len(grid.free)) if max(grid.center(k).x, grid.center(k).y) > 2700}
    grid.mult = [1.0 if k in edge else 4.0 for k in range(len(grid.free))]
    prev, dist = grid.search45(start)
    path = grid.path(prev, dist, goal, ndirs=8)
    assert all(min(v.x, v.y) < 300 or max(v.x, v.y) > 2700 for v in path)
    assert min(dist[goal * 8 + d] for d in range(8) if goal * 8 + d in dist) > cheap


def test_search45_prune_by_length_from_start() -> None:
    """prune(cell, length from start): beyond 1 m from the start, the middle is unavailable."""
    grid = _square_grid()
    start = grid.nearest_free(Vec(200, 200))

    def prune(cell: int, length: float) -> bool:
        c = grid.center(cell)
        middle = 500 < c.x < 2500 and 500 < c.y < 2500
        return middle and length > 1000

    _, dist = grid.search45(start, prune=prune, start_len=100.0)
    reached = {s // 8 for s in dist}
    far = grid.nearest_free(Vec(1500, 1500))  # ≈ 1.8 m straight: past the limit
    near = grid.nearest_free(Vec(700, 700))  # ≈ 0.7 m plus 100 to the start: within the limit
    assert far not in reached and near in reached


def test_grid_index_inverts_center() -> None:
    grid = Grid.of(box(0, 0, 1000, 700))
    assert all(grid.index(grid.center(k)) == k for k in range(len(grid.free)))


def test_slide_jog_at_the_start_of_a_route() -> None:
    """Decision 2026-12-21: a route out of a point off the cell centres (a ceiling light, the
    panel) runs on its line too."""
    grid = Grid.of(box(0, 0, 5000, 3000))
    path = _v((3965, 60), (3965, 250), (3950, 250), (3950, 2650), (300, 2650))
    assert slide_jog(path, grid) == path  # the target end has no jog
    assert slide_jog(path, grid, at_start=True) == _v((3965, 60), (3965, 2650), (300, 2650))


def test_slide_jog_does_not_move_a_fixed_stretch() -> None:
    """The jog goes only as far as the piece before it may move (a lane line from y=1000 on,
    axes.on_lane), to the farthest grid step before that."""
    grid = Grid.of(box(0, 0, 5000, 3000))
    path = _v((300, 2650), (3950, 2650), (3950, 250), (3965, 250), (3965, 60))

    def lane(a: Vec, b: Vec) -> bool:
        return max(a.y, b.y) > 1000

    assert slide_jog(path, grid, fixed=lane) == _v(
        (300, 2650), (3950, 2650), (3950, 950), (3965, 950), (3965, 60)
    )


def test_slide_jog_keeps_a_jog_a_wall_holds() -> None:
    """A wall end beside the point's line all along the piece: nowhere to slide, the jog stays."""
    room = box(0, 0, 5000, 3000).difference(box(4050, 0, 4100, 2900))
    grid = Grid.of(room)
    path = _v((300, 2650), (3950, 2650), (3950, 250), (3965, 250), (3965, 60))
    assert slide_jog(path, grid) == path


def test_alongside_is_the_same_way_closer_than_apart() -> None:
    """Decision 2026-12-21: a power piece moved after the search must not lie along internet or
    TV closer than APART; a crossing or a piece farther off is fine, past a piece's ends too."""
    data = [_v((0, 1000), (2000, 1000))]
    assert alongside(data, Vec(500, 1100), Vec(800, 1100))
    assert alongside(data, Vec(2050, 1100), Vec(2400, 1100))  # past its end, within APART
    assert not alongside(data, Vec(500, 1150), Vec(800, 1150))  # APART away
    assert not alongside(data, Vec(500, 800), Vec(500, 1200))  # across it


def test_slide_hook_puts_a_bracket_between_two_lights_on_their_line() -> None:
    """Decision 2026-12-21: two ceiling lights at y=2130 joined on the grid row 2150 — a 20 mm
    hook at each end; the piece goes onto the lights' line, one straight piece."""
    grid = Grid.of(box(0, 0, 5000, 4000))
    path = _v((1010, 2130), (1010, 2150), (3260, 2150), (3260, 2130))
    assert slide_hook(path, grid) == _v((1010, 2130), (3260, 2130))
    assert slide_hook(path, grid, at_start=True) == _v((1010, 2130), (3260, 2130))
    assert settle_ends(path, grid) == _v((1010, 2130), (3260, 2130))


def test_slide_hook_at_one_end_keeps_the_points() -> None:
    """A route coming past the light's line and back by 20 mm: the piece before goes onto the
    light's line, the piece before that one shortens; neither end moves."""
    grid = Grid.of(box(0, 0, 5000, 4000))
    path = _v((300, 1000), (300, 2150), (3965, 2150), (3965, 2130))
    out = slide_hook(path, grid)
    assert out == _v((300, 1000), (300, 2130), (3965, 2130))
    assert (out[0], out[-1]) == (path[0], path[-1])
    assert length(out) == pytest.approx(length(path) - 40)
    assert slide_hook(path, grid, at_start=True) == path  # the source end has no hook


@pytest.mark.parametrize(
    "path",
    [
        # The end piece longer than a grid step: a run of its own
        _v((300, 1000), (300, 2400), (3965, 2400), (3965, 2130)),
        # The same way, not back: an L with a jog, not a hook
        _v((300, 3000), (300, 2150), (3965, 2150), (3965, 2130)),
        # Back past the other end of the route: it would go behind that point
        _v((1010, 2140), (1010, 2150), (3260, 2150), (3260, 2130)),
    ],
)
def test_slide_hook_leaves_what_is_not_a_hook_it_may_take(path: list[Vec]) -> None:
    grid = Grid.of(box(0, 0, 5000, 4000))
    assert slide_hook(path, grid) == path


def test_slide_hook_keeps_a_hook_a_wall_holds() -> None:
    """A pillar within CLEARANCE of the light's line under the piece: the hook stays."""
    grid = Grid.of(box(0, 0, 5000, 4000).difference(box(2000, 1900, 2100, 1990)))
    path = _v((300, 1000), (300, 2150), (3965, 2150), (3965, 2130))
    assert slide_hook(path, grid) == path


def test_slide_hook_does_not_move_a_fixed_piece() -> None:
    """A piece on a lane line of the room axes (axes.on_lane) stays on it."""
    grid = Grid.of(box(0, 0, 5000, 4000))
    path = _v((300, 1000), (300, 2150), (3965, 2150), (3965, 2130))

    def lane(a: Vec, b: Vec) -> bool:
        return a.y == b.y == 2150

    assert slide_hook(path, grid, fixed=lane) == path
