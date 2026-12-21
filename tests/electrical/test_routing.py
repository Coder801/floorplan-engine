"""Route: polyline simplification and axis length; grid search (cost and pruning); the jog at a
route's end slid back; openings and ready holes as bands (decision 2026-11-23); the search memo
of a build."""

from __future__ import annotations

import itertools
import math

import pytest
import shapely
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.route_bands import (
    crossings,
)
from floorplan_engine.electrical.route_grid import APART, STEP, Grid, length
from floorplan_engine.electrical.route_search import (
    HOLE_CELL_COST,
    PANEL_FREE,
    PASS_FAVOUR,
    WALL_HOLE_SHARE,
    WALL_PASS_COST,
    End,
    apart_cells,
    search_memo,
)
from floorplan_engine.electrical.routing import Router, beside_mm
from floorplan_engine.model.geometry import Vec


def _v(*pts: tuple[float, float]) -> list[Vec]:
    return [Vec(x, y) for x, y in pts]


def test_move_end_keeps_right_angles() -> None:
    from floorplan_engine.electrical.route_grid import move_end

    u = _v((0, 0), (0, 1000), (2000, 1000), (2000, 0))
    # Across the first piece: the neighbouring vertex follows, the piece stays vertical
    assert move_end(u, True, Vec(200, 0)) == _v((200, 0), (200, 1000), (2000, 1000), (2000, 0))
    # A single-piece route gets a bend
    assert move_end(_v((0, 0), (1000, 0)), False, Vec(1000, 300)) == _v(
        (0, 0), (0, 300), (1000, 300)
    )


def test_fit_path_snaps_ends_to_nodes() -> None:
    from floorplan_engine.electrical.route_grid import fit_path

    path = _v((0, 0), (0, 1000), (2000, 1000))
    assert fit_path(path, Vec(0.3, 0), Vec(2000, 1000)) == _v((0.3, 0), (0, 1000), (2000, 1000))
    assert fit_path(path, Vec(0, 0), Vec(2000, 1500)) == _v((0, 0), (0, 1500), (2000, 1500))


def test_low_voltage_route_keeps_apart_from_power_and_crosses_at_right_angle() -> None:
    """Decision 2026-11-13: beside a power cable no closer than APART, across it at 90°."""
    area = box(0, 0, 4000, 3000)
    power = _v((250, 1550), (3750, 1550))  # across the room, along x
    plain = Router(area, End(Vec(250, 1550), False))
    same = plain.route(End(Vec(3750, 1550), False))
    assert beside_mm(same, [power]) == pytest.approx(3500)  # the shortest way lies on the cable
    apart = plain.apart_from([power])
    assert apart is not plain and plain.apart_from([]) is plain
    moved = apart.route(End(Vec(3750, 1550), False))
    # only the ends, which are on the cable itself, stay close
    assert beside_mm(moved, [power]) <= 2 * APART
    assert any(abs(p.y - 1550) >= APART for p in moved)
    across = apart.route(End(Vec(250, 2750), False))  # straight across the power cable
    assert length(across) == pytest.approx(1200) and beside_mm(across, [power]) == 0
    assert (
        Router(area, End(Vec(250, 1550), False), any_angle=True).apart_from([power]).grid.apart
        is None
    )


def test_low_voltage_route_passes_a_short_stretch_beside_power_rather_than_a_long_detour() -> None:
    """Decision 2026-12-15: half a metre beside power is cheaper than going round by 4 m."""
    # two ways from left to right: straight through a narrow neck, or round the block below it
    area = box(0, 0, 4000, 3400).difference(box(1700, 800, 2300, 2900))
    power = _v((1650, 3150), (2350, 3150))  # fills the neck above the block
    router = Router(area, End(Vec(250, 3150), False)).apart_from([power])
    path = router.route(End(Vec(3750, 3150), False))
    assert length(path) < 4000
    assert 0 < beside_mm(path, [power]) <= 1000


def test_apart_cells_by_direction() -> None:
    grid = Grid.of(box(0, 0, 2000, 2000))
    along_x, along_y = apart_cells(grid, [_v((250, 1050), (1550, 1050), (1550, 250))])
    ys = {grid.center(k).y for k in along_x}
    assert ys == {950.0, 1050.0, 1150.0}  # the row of the cable and one row each side
    xs = {grid.center(k).x for k in along_y}
    assert xs == {1450.0, 1550.0, 1650.0}
    assert apart_cells(grid, [_v((250, 250), (1750, 1750))]) == (frozenset(), frozenset())


def test_apart_cells_skip_the_panel_zone() -> None:
    """Decision 2026-11-18: within PANEL_FREE of the panel a low-voltage cable need not keep
    APART from power: all cables leave the panel together."""
    grid = Grid.of(box(0, 0, 2000, 2000))
    power = [_v((250, 1050), (1750, 1050))]
    panel = Vec(250, 1050)
    along_x, _ = apart_cells(grid, power, panel)
    every = apart_cells(grid, power)[0]
    near = {k for k in every if (grid.center(k) - panel).length() < PANEL_FREE}
    assert near and not near & along_x
    assert min((grid.center(k) - panel).length() for k in along_x) >= PANEL_FREE


def test_beside_mm_counts_overlap_once() -> None:
    path = _v((0, 100), (1000, 100))
    others = [_v((0, 0), (600, 0)), _v((400, 200), (800, 200)), _v((900, 300), (1000, 300))]
    assert beside_mm(path, others) == pytest.approx(800)  # 0–600 and 400–800 overlap; 300 is far
    assert beside_mm(_v((500, -500), (500, 500)), others) == 0  # across


def test_search_memo_shares_searches_with_the_same_inputs() -> None:
    area, source = box(0, 0, 3000, 2000), End(Vec(250, 1550), False)
    target = End(Vec(2800, 300), False)
    with search_memo():
        a, b = Router(area, source), Router(area, source)
        other = Router(area, source, any_angle=True)
        with search_memo():  # a nested block uses the outer memo
            c = Router(area, source)
    assert a.dist is b.dist is c.dist
    assert other.dist is not a.dist
    assert a.route(target) == Router(area, source).route(target)


def test_search_memo_forgets_after_the_block() -> None:
    area, source = box(0, 0, 3000, 2000), End(Vec(250, 1550), False)
    with search_memo():
        inside = Router(area, source)
    assert Router(area, source).dist is not inside.dist
    assert Router(area, source).dist is not Router(area, source).dist


def test_route_is_traced_only_while_recording() -> None:
    """Router.route gives the same path with and without recording; recording keeps the search:
    the grid path, the final route and its cost."""
    from floorplan_engine.electrical import trace
    from floorplan_engine.electrical.routing import RouteTrace

    router = Router(box(0, 0, 3000, 2000), End(Vec(150, 150), False))
    target = End(Vec(2800, 1800), False)
    plain = router.route(target)
    with trace.recording() as events, trace.scope(line="wire_7"):
        traced = router.route(target)
    assert traced == plain
    [event] = events
    assert event.labels["line"] == "wire_7"
    found = event.payload
    assert isinstance(found, RouteTrace)
    assert list(found.path) == plain
    assert found.cost == router.cost(target.node)
    assert found.cell_cost(found.start) == 0.0
    assert found.cell_cost(found.target) == found.cost
    assert found.wall_cells == 0
    assert all(found.grid.index(c) in range(len(found.grid.free)) for c in found.cells)


def _two_rooms() -> tuple[BaseGeometry, list[Polygon], list[Polygon]]:
    """Rooms 0…3000 and 3100…6100 with a 100 partition at x 3000…3100 and a door at y 1200…2000:
    the free area, the drillable wall bands beside the door and the door strip, as
    free_area, drillable_walls and ceiling_passes give them."""
    door = box(3000, 1200, 3100, 2000)
    area = shapely.unary_union([box(0, 0, 3000, 3000), box(3100, 0, 6100, 3000), door])
    walls = [box(3000, 0, 3100, 1199), box(3000, 2001, 3100, 3000)]
    return area, walls, [door]


def test_opening_costs_like_a_wall_on_the_ceiling_and_is_free_on_the_floor() -> None:
    """Decision 2026-11-23: on the ceiling plane the strip of a door lower than the ceiling is a
    band that costs the pass; the floor router (no passes) crosses it for nothing."""
    area, walls, passes = _two_rooms()
    source, target = End(Vec(75, 1500), True), Vec(5000, 1500)
    floor = Router(area, source, walls=walls)
    ceiling = Router(area, source, walls=walls, passes=passes)
    assert floor.bands == tuple(walls) and ceiling.bands == (*walls, *passes)
    extra = ceiling.cost(target) - floor.cost(target)
    assert WALL_PASS_COST / 2 < extra < WALL_PASS_COST  # the band's cells across the door

    def in_door(router: Router) -> list[int]:
        return [
            k
            for k in (router.grid.penalty or {})
            if 3000 < router.grid.center(k).x < 3100 and 1200 < router.grid.center(k).y < 2000
        ]

    assert in_door(ceiling) and not in_door(floor)
    # A pass through the door and a pass through the wall cost the same, less PASS_FAVOUR
    through_wall = Router(area, End(Vec(75, 300), True), walls=walls, passes=passes).cost(
        Vec(5000, 300)
    )
    through_door = ceiling.cost(target)
    assert 0 < through_wall - through_door <= PASS_FAVOUR


def test_tie_goes_through_the_opening_not_a_new_hole() -> None:
    """A target reachable through the door and through the wall at the same length: the opening
    wins by PASS_FAVOUR."""
    area, walls, passes = _two_rooms()
    router = Router(area, End(Vec(75, 1500), True), walls=walls, passes=passes)
    path = router.route(End(Vec(6025, 500), True))
    crossed = [a.y for a, b in itertools.pairwise(path) if a.x < 3000 < 3100 < b.x]
    assert crossed and all(1200 <= y <= 2000 for y in crossed)


def test_ready_hole_makes_the_band_free_within_share() -> None:
    """A line routed before crossed the wall at y 300: the next line through the same spot pays
    HOLE_CELL_COST per cell instead of the pass; a hole farther than WALL_HOLE_SHARE changes
    nothing."""
    area, walls, passes = _two_rooms()
    source, target = End(Vec(75, 300), True), Vec(5000, 300)
    paid = Router(area, source, walls=walls, passes=passes)
    free = Router(
        area, source, walls=walls, passes=passes, holes=[(Vec(3000, 300), Vec(3100, 300))]
    )
    far = Router(area, source, walls=walls, passes=passes, holes=[(Vec(3000, 900), Vec(3100, 900))])
    saved = paid.cost(target) - free.cost(target)
    assert WALL_PASS_COST / 2 < saved < WALL_PASS_COST
    assert far.cost(target) == paid.cost(target)
    assert free.grid.opened and all(
        math.hypot(free.grid.center(k).x - 3050, free.grid.center(k).y - 300)
        < WALL_HOLE_SHARE + STEP
        for k in free.grid.opened
    )
    # Another line's hole: twice the residual of an own one (the tie-break), still no pass
    assert all(free.grid.penalty[k] == 2 * HOLE_CELL_COST for k in free.grid.opened)  # type: ignore[index]
    # A target the door and the hole reach at the same length now goes through the hole
    through_hole = free.route(End(Vec(5000, 1500), False))
    crossed = [a.y for a, b in itertools.pairwise(through_hole) if a.x < 3000 < 3100 < b.x]
    assert len(crossed) == 1 and abs(crossed[0] - 300) < STEP


def test_tie_between_two_ready_holes_goes_through_the_own_one() -> None:
    """A target as near through a hole another line made (the door) as through a hole of the same
    source (the wall): the own hole wins, so the cables of one source leave it together."""
    area, walls, passes = _two_rooms()
    # From the top wall of a to the bottom wall of b: down, across and down again, the same
    # length and turns through the hole at y 600 and the one at y 1500; a new hole would pay
    source, target = End(Vec(1500, 2925), False), End(Vec(4500, 75), False)
    wall_hole, door_hole = (Vec(3000, 600), Vec(3100, 600)), (Vec(3000, 1500), Vec(3100, 1500))
    holes = [wall_hole, door_hole]

    def crossed(router: Router) -> float:
        (y,) = [a.y for a, b in itertools.pairwise(router.route(target)) if a.x < 3000 < 3100 < b.x]
        return y

    own_wall = Router(area, source, walls=walls, passes=passes, holes=holes, own=[wall_hole])
    own_door = Router(area, source, walls=walls, passes=passes, holes=holes, own=[door_hole])
    assert abs(crossed(own_wall) - 600) <= WALL_HOLE_SHARE  # anywhere in the hole's zone
    assert abs(crossed(own_door) - 1500) <= WALL_HOLE_SHARE
    assert own_wall.own == (wall_hole,) and own_door.cost(target.node) == own_wall.cost(target.node)
    # own that is not a hole is dropped; a different own is a different search
    assert Router(area, source, walls=walls, own=[wall_hole]).own == ()
    assert own_wall.dist is not own_door.dist


def test_with_holes_and_rebased_keep_the_bands() -> None:
    area, walls, passes = _two_rooms()
    plain = Router(area, End(Vec(75, 300), True))
    assert plain.with_holes([(Vec(3000, 300), Vec(3100, 300))]) is plain  # no bands to open
    router = Router(area, End(Vec(75, 300), True), walls=walls, passes=passes)
    assert router.with_holes(()) is router
    hole = (Vec(3000, 300), Vec(3100, 300))
    opened = router.with_holes([hole], [hole])
    assert opened is not router and opened.walls == router.walls and opened.passes == router.passes
    assert opened.with_holes(opened.holes, opened.own) is opened
    assert opened.with_holes(opened.holes) is not opened  # no longer its own hole
    moved = opened.rebased(End(Vec(500, 500), False))
    assert (moved.holes, moved.own) == (opened.holes, opened.own) and moved.bands == opened.bands
    assert moved.rebased(moved.source) is moved
    apart = opened.apart_from([[Vec(0, 0), Vec(1000, 0)]])
    assert (apart.holes, apart.own) == (opened.holes, opened.own)


def test_search_memo_shares_the_base_grid_between_hole_states() -> None:
    area, walls, passes = _two_rooms()
    source = End(Vec(75, 300), True)
    hole = [(Vec(3000, 300), Vec(3100, 300))]
    with search_memo():
        a = Router(area, source, walls=walls, passes=passes)
        b = Router(area, source, walls=walls, passes=passes, holes=hole)
        c = Router(area, source, walls=walls, passes=passes, holes=hole)
    assert a.dist is not b.dist and b.dist is c.dist
    assert a.grid.free is b.grid.free  # the same base grid, only the penalties differ
    assert a.grid.penalty is not b.grid.penalty


def test_weighted_route_drills_the_wall_instead_of_a_detour() -> None:
    """Decision 2026-11-23: a metre of a 12 V LED line weighs more (Router weight), the penalties
    do not. From (1500, 1000) to (3400, 1100) a 230 V route takes the door above (3000 mm, no
    pass; 2900 since 2026-12-21: the jog at the start, off the cell centres, is slid onto the
    source's line, slide_jog; 2700 since the hooks at the target, which the route passed by
    50 mm on both axes, are taken off, slide_hook); at weight 2 the detour costs more than the
    pass, and the route drills the wall (2100 since the hook of the source is taken off; one
    50 mm hook stays there: the piece moved onto the source's line would cross the wall band,
    outside the free area)."""
    area, walls, _ = _two_rooms()
    source, target = End(Vec(1500, 1000), False), End(Vec(3400, 1100), False)
    plain = Router(area, source, walls=walls)
    heavy = plain.weighted(2.0)
    assert plain.weighted(1.0) is plain and heavy.weighted(2.0) is heavy
    around, through = plain.route(target), heavy.route(target)
    assert length(around) == 2700 and max(p.y for p in around) > 1200  # through the door
    assert length(through) == 2100 and max(p.y for p in through) < 1200  # through the wall
    # The weight keeps the holes and the bands
    assert heavy.with_holes(crossings(through, heavy.bands)).weight == 2.0


def test_route_between_two_lights_off_the_grid_rows_is_straight() -> None:
    """Decision 2026-12-21 (route_grid.slide_hook): two ceiling lights at y=2130, the grid row at
    2150; the route no longer runs on the row with a 20 mm hook at each light."""
    router = Router(box(0, 0, 5000, 4000), End(Vec(1010, 2130), False))
    assert router.route(End(Vec(3260, 2130), False)) == _v((1010, 2130), (3260, 2130))
    # To a light on another row: an L on the lights' own lines, no hook at either end
    assert router.route(End(Vec(3260, 2730), False)) == _v((1010, 2130), (1010, 2730), (3260, 2730))
    # At any angle the pull keeps the joins to the points: the same bracket, taken off too
    economy = Router(box(0, 0, 5000, 4000), End(Vec(1010, 2130), False), any_angle=True)
    assert economy.route(End(Vec(3260, 2130), False)) == _v((1010, 2130), (3260, 2130))


@pytest.mark.parametrize("any_angle", [False, True])
def test_route_goes_round_a_ceiling_point_of_another_line(any_angle: bool) -> None:
    """Decision 2026-12-21: a cell over a point of over costs OVER_COST more, so a straight route
    across a light of another line steps aside rather than over it; at any angle the pull does
    not cut over it either. Points outside the router's area do not count."""
    from shapely.geometry import LineString, Point

    from floorplan_engine.electrical.route_grid import OVER_REACH

    area = box(0, 0, 4000, 3000)
    source, target = End(Vec(300, 1500), False), End(Vec(3700, 1500), False)
    light = Vec(2000, 1500)
    plain = Router(area, source, any_angle).route(target)
    assert LineString([p.as_tuple() for p in plain]).distance(Point(light.as_tuple())) < 1.0
    path = Router(area, source, any_angle, over=[light]).route(target)
    assert LineString([p.as_tuple() for p in path]).distance(Point(light.as_tuple())) >= OVER_REACH
    assert length(path) < length(plain) + 4 * STEP
    assert Router(area, source, any_angle, over=[Vec(9000, 1500)]).over == ()
