"""Ceiling routes along the room axes (path "axes", decision 2026-12-18): the axes, the box line,
the boxes beside it with their cables out of one side, the routes on the lanes."""

from __future__ import annotations

import itertools
from typing import Any

import pytest
from shapely.geometry import LineString, Point
from shapely.geometry import box as shapely_box

from floorplan_engine.electrical.axes import (
    BOX_ROWS,
    Drop,
    align_path,
    on_lane,
    place_line_box,
    room_axes,
    settle_path,
    snap_path,
)
from floorplan_engine.electrical.boxes import BOX_SIZE_MM, box_square
from floorplan_engine.electrical.route_bands import room_area
from floorplan_engine.electrical.route_grid import CLEARANCE, STEP, Grid
from floorplan_engine.electrical.route_search import End, Lanes
from floorplan_engine.electrical.routing import Router
from floorplan_engine.electrical.wiring import _context
from floorplan_engine.electrical.wiring_context import Context
from floorplan_engine.model.geometry import Vec, room_geometries
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, HALL_ZONES, OPEN_PLAN, RECT, wall_point, wiring_of
from tests.electrical.test_routing import _v

# The room of RECT: x 0…4000, y 0…3000; w1 left, w2 top, w3 right, w4 bottom


def _plan() -> Plan:
    return make_plan(RECT, [DOOR])


def _elec(path: str) -> Electrical:
    """A light, its switch on the top wall, sockets on the right wall far apart and two sockets on
    the bottom wall 300 apart (one axis); the panel on the left wall."""
    points: list[dict[str, Any]] = [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000], "group": "QF1"},
        wall_point("k1", "switch", "w2", 2000, 900, "QF1"),
        wall_point("s1", "socket", "w3", 600, 300, "QF2"),
        wall_point("s2", "socket", "w3", 2400, 300, "QF2"),
        wall_point("s3", "socket", "w4", 1000, 300, "QF2"),
        wall_point("s4", "socket", "w4", 1300, 300, "QF2"),
    ]
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    return Electrical.model_validate({"path": path, "board": board, "points": points})


def _laned(r: Any, elec: Electrical) -> bool:
    ceiling = {p.id for p in elec.points if p.ceiling is not None}
    return r.route == "ceiling" and r.source not in ceiling and r.target not in ceiling


def _lines(runs: Any, elec: Electrical) -> set[tuple[str, int]]:
    """Distinct straight lines (axis, coordinate) of the lines not to lights."""
    out: set[tuple[str, int]] = set()
    for r in runs:
        if not _laned(r, elec):
            continue
        for a, b in itertools.pairwise(r.path):
            if abs(a.y - b.y) < 1e-6:
                out.add(("h", round(a.y)))
            elif abs(a.x - b.x) < 1e-6:
                out.add(("v", round(a.x)))
    return out


def _out_to_line(path: tuple[Vec, ...], node: Vec) -> bool:
    """The first piece out of the box at node runs square to the box line x = 2000 and reaches
    it (it may go on straight past it)."""
    first = path[1]
    toward = (first.x - node.x) * (2000 - node.x) > 0
    return first.y == node.y and toward and abs(first.x - node.x) >= abs(2000 - node.x) - 1e-6


def test_room_axes_box_line_is_the_most_crossed_axis() -> None:
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    drops = [
        Drop(Vec(0, 500), Vec(1, 0)),  # the panel, left wall
        Drop(Vec(2000, 3000), Vec(0, -1)),  # top wall
        Drop(Vec(4000, 600), Vec(-1, 0)),  # right wall
        Drop(Vec(4000, 2400), Vec(-1, 0)),
        Drop(Vec(2700, 0), Vec(0, 1)),  # bottom wall, 300 apart: one axis
        Drop(Vec(3000, 0), Vec(0, 1)),
    ]
    ax = room_axes(g, drops)
    assert ax is not None
    # Three horizontal axes cross the vertical one from the top wall: it is the box line
    assert ax.box_line.start.x == pytest.approx(2000) and not ax.box_line.horizontal
    assert sorted(round(a.start.y) for a in ax.axes) == [500, 600, 2400]
    # The bottom pair is parallel to the box line: no axis of its own, a strip along the wall
    # from the pair to the box line, on the first row of cells by the wall
    assert ax.strips == ((Vec(2000, 200), Vec(3000, 200)),)
    assert len(ax.lanes) == 5


def test_room_without_square_drops_has_no_axes() -> None:
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    assert room_axes(g, [Drop(Vec(0, 500), Vec(0.6, 0.8))]) is None


def test_boxes_stand_beside_the_box_line_and_take_cables_from_one_side() -> None:
    elec = _elec("axes")
    w = wiring_of(_plan(), elec)
    assert len(w.boxes) == 2
    lanes = shapely_box(2000 - STEP / 2, 0, 2000 + STEP / 2, 3000)  # the box line's lane
    for b in w.boxes:
        node = b.anchor.node
        assert b.on_ceiling
        assert round(abs(node.x - 2000) / STEP) in BOX_ROWS
        assert not box_square(b.anchor, sheet(BOX_SIZE_MM)).intersects(lanes)
        # Every cable of the box, the feed too, leaves it towards the line: one lead, one bundle
        mine = [r for r in w.runs if b.id in (r.source, r.target)]
        assert len(mine) >= 3
        for r in mine:
            path = r.path if r.source == b.id else tuple(reversed(r.path))
            assert _out_to_line(path, node)


def test_lines_run_along_the_axes_and_make_fewer_lines() -> None:
    elec = _elec("axes")
    w = wiring_of(_plan(), elec)
    on_lanes = {("v", 2000), ("h", 500), ("h", 600), ("h", 2400), ("h", 200)}
    for r in w.runs:
        if not _laned(r, elec):
            continue
        # Between the ends (box leads, the turns into a drop) the route is on the lane lines
        for a, b in itertools.pairwise(r.path[1:-1]):
            key = ("h", round(a.y)) if abs(a.y - b.y) < 1e-6 else ("v", round(a.x))
            assert key in on_lanes, (r.id, r.path)
    s3 = next(r for r in w.runs if r.target == "s3")
    # Not the shortest way: along the box line down to the strip by the bottom wall
    assert Vec(2000, 200) in s3.path
    right = wiring_of(_plan(), _elec("right"))
    assert len(_lines(w.runs, elec)) < len(_lines(right.runs, elec))


def test_lines_to_lights_keep_their_rules() -> None:
    elec = _elec("axes")
    w = wiring_of(_plan(), elec)
    light = next(r for r in w.runs if r.target == "l1")
    box = next(b for b in w.boxes if b.id == light.source)
    assert _out_to_line(light.path, box.anchor.node)  # out of the box's one side
    # then off the lanes, the short way to the light
    assert not {Vec(2000, 500), Vec(2000, 2400)} & set(light.path)


def test_snap_path_puts_a_piece_onto_its_lane_line() -> None:
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    ax = room_axes(g, [Drop(Vec(0, 1531), Vec(1, 0))])
    assert ax is not None
    path = [Vec(3000, 2000), Vec(3000, 1550), Vec(400, 1550), Vec(400, 1300)]
    assert snap_path(path, {"r": (ax,)}) == (
        Vec(3000, 2000),
        Vec(3000, 1531),
        Vec(400, 1531),
        Vec(400, 1300),
    )
    # The ends stay: a piece at an end off the line is not moved
    end = [Vec(3000, 1550), Vec(400, 1550), Vec(400, 1300)]
    assert snap_path(end, {"r": (ax,)}) == tuple(end)


def _box_line_room() -> tuple[Any, Grid]:
    """RECT with one drop on the left wall: the box line y = 1531 across the room."""
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    ax = room_axes(g, [Drop(Vec(0, 1531), Vec(1, 0))])
    assert ax is not None
    return {"r": (ax,)}, Grid.of(room_area(g))


def test_settle_path_slides_the_jog_off_the_lanes() -> None:
    """Decision 2026-12-21: a lone drop off the cell centres reached off the lanes: the piece to it
    runs on its line from the lane on, no jog before the wall."""
    axes, grid = _box_line_room()
    path = _v((400, 1300), (400, 1531), (2950, 1531), (2950, 2850), (2965, 2850), (2965, 3000))
    assert settle_path(path, axes, grid) == tuple(
        _v((400, 1300), (400, 1531), (2965, 1531), (2965, 3000))
    )


def test_settle_path_keeps_a_lane_piece_on_its_line() -> None:
    """A point 29 mm off the box line approached along it: the lane piece stays, so its jog does."""
    axes, grid = _box_line_room()
    path = _v((400, 1300), (400, 1531), (3850, 1531), (3850, 1560), (4000, 1560))
    assert on_lane(Vec(3850, 1531), Vec(400, 1531), axes)
    assert not on_lane(Vec(3850, 1560), Vec(400, 1560), axes)  # beside the line, not on it
    assert settle_path(path, axes, grid) == tuple(path)


def _clear_of(blocked: Any = None) -> Any:
    """clear(a, b) of align_path: inside RECT at least CLEARANCE from its walls, off blocked."""
    inner = shapely_box(0, 0, 4000, 3000).buffer(-CLEARANCE, join_style="mitre").buffer(1.0)
    if blocked is not None:
        inner = inner.difference(blocked)

    def clear(a: Vec, b: Vec) -> bool:
        return bool(inner.covers(LineString([a.as_tuple(), b.as_tuple()])))

    return clear


@pytest.mark.parametrize(
    ("path", "aligned"),
    [
        # The piece off the lanes before the step goes onto the box line y = 1531 it continues
        (
            ((300, 600), (300, 1450), (1000, 1450), (1000, 1531), (3000, 1531), (3000, 2500)),
            ((300, 600), (300, 1531), (3000, 1531), (3000, 2500)),
        ),
        # ... and the one after it, the end piece growing back to the line
        (
            ((300, 600), (300, 1531), (2000, 1531), (2000, 1600), (3000, 1600), (3000, 2500)),
            ((300, 600), (300, 1531), (3000, 1531), (3000, 2500)),
        ),
    ],
)
def test_align_path_puts_an_off_lane_piece_onto_the_lane_it_continues(
    path: tuple[tuple[float, float], ...], aligned: tuple[tuple[float, float], ...]
) -> None:
    """Decision 2026-12-21: a piece on a grid column beside a lane, joined to the lane piece by a
    short step mid-route, goes onto the lane's line, and the step disappears."""
    axes, _ = _box_line_room()
    assert align_path(_v(*path), axes, _clear_of()) == tuple(_v(*aligned))


def test_align_path_keeps_a_step_a_wall_blocks() -> None:
    """The piece on its new line would come closer than CLEARANCE to a wall (a column by the
    lane): it stays, with its step."""
    axes, _ = _box_line_room()
    path = _v((300, 600), (300, 1450), (1000, 1450), (1000, 1531), (3000, 1531), (3000, 2500))
    column = shapely_box(500, 1500, 900, 1700)
    assert align_path(path, axes, _clear_of(column)) == tuple(path)


@pytest.mark.parametrize(
    "path",
    [
        # The off-lane piece starts the route (a point, a box, the panel): it does not move
        ((300, 1450), (1000, 1450), (1000, 1531), (3000, 1531), (3000, 2500)),
        # ... nor at its end
        ((300, 600), (300, 1531), (2000, 1531), (2000, 1600), (3000, 1600)),
        # Two pieces off the lanes, or a step longer than a grid step: as they are
        ((300, 600), (300, 1400), (1000, 1400), (1000, 1450), (3000, 1450), (3000, 2500)),
        ((300, 600), (300, 1300), (1000, 1300), (1000, 1531), (3000, 1531), (3000, 2500)),
    ],
)
def test_align_path_never_moves_an_end(path: tuple[tuple[float, float], ...]) -> None:
    axes, _ = _box_line_room()
    assert align_path(_v(*path), axes, _clear_of()) == tuple(_v(*path))


def test_route_off_every_lane_is_still_found() -> None:
    """Where the axes do not reach the route leaves them at their cost: never an error."""
    area = shapely_box(0, 0, 3000, 3000)
    lanes = Lanes((area,), ())
    router = Router(area, End(Vec(500, 500), False), lanes=lanes)
    path = router.route(End(Vec(2500, 2500), False))
    assert path[0] == Vec(500, 500) and path[-1] == Vec(2500, 2500)
    plain = Router(area, End(Vec(500, 500), False))
    assert router.cost(Vec(2500, 2500)) > plain.cost(Vec(2500, 2500))


def test_door_gets_an_entry_up_to_the_nearest_lane() -> None:
    plan = _plan()  # the door on the top wall, x 1000…1900
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    ax = room_axes(g, [Drop(Vec(4000, 1500), Vec(-1, 0))])
    assert ax is not None and ax.box_line.horizontal
    assert ax.doors == ((Vec(1450, 3000), Vec(1450, 1500)),)
    # A lane through the door already: no entry of its own
    near = room_axes(g, [Drop(Vec(1950, 3000), Vec(0, -1))])
    assert near is not None and near.doors == ()


def test_panel_lines_leave_its_room_the_short_way_and_comms_keep_their_rules() -> None:
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    ax = room_axes(g, [Drop(Vec(4000, 1500), Vec(-1, 0))])
    assert ax is not None
    elec = _elec("axes")
    assert elec.board is not None
    ctx = Context(
        plan, {"r": g}, {}, elec.board, End(Vec(0, 500), True), shapely_box(0, 0, 1, 1),
        rooms={"s1": "r", "x1": "b"}, axes={"r": (ax,), "b": (ax,)},
    )  # fmt: skip
    assert ctx.lane_rooms("ceiling", "box_1", "s1", {}) == {"r", "b"}
    assert ctx.lane_rooms("ceiling", "board", "s1", {}) == {"r", "b"}  # into the panel's room
    assert ctx.lane_rooms("ceiling", "board", "x1", {}) == {"b"}  # out of it: not its axes
    assert ctx.lane_rooms("ceiling", "board", "box_2", {"box_2": "b"}) == {"b"}
    assert ctx.lane_rooms("floor", "box_1", "s1", {}) == frozenset()
    assert ctx.lane_rooms("ceiling", "board", "d1", {}, comms=True) == frozenset()


def _two_zones() -> tuple[Plan, Electrical]:
    """OPEN_PLAN (6000 × 3000) split into the hall (x < 3000) and the living room: each zone has
    a switch, a light and sockets of the same groups; the panel is in the hall."""
    data = make_plan(OPEN_PLAN).model_dump(exclude_unset=True)
    data["rooms"][0]["zones"] = HALL_ZONES
    points: list[dict[str, Any]] = [
        {**wall_point("k1", "switch", "w2", 1500, 900, "QF1"), "controls": ["c1"]},
        {"id": "c1", "room": "r", "type": "downlight", "ceiling": [1500, 1500], "group": "QF1"},
        wall_point("s1", "socket", "w1", 1000, 300, "QF2"),
        wall_point("s2", "socket", "w1", 2200, 300, "QF2"),
        {**wall_point("k2", "switch", "w3", 1500, 900, "QF1"), "controls": ["h1"]},
        {"id": "h1", "room": "r", "type": "downlight", "ceiling": [4500, 1500], "group": "QF1"},
        wall_point("s3", "socket", "w4", 1000, 300, "QF2"),
        wall_point("s4", "socket", "w4", 2200, 300, "QF2"),
        wall_point("s5", "socket", "w3", 2500, 300, "QF2"),
    ]
    board = {"room": "r", "wall": "w6", "offset": 2500, "height": 1700}
    elec = Electrical.model_validate({"path": "axes", "board": board, "points": points})
    return Plan.model_validate(data), elec


def test_open_plan_room_has_axes_and_boxes_per_zone() -> None:
    """Decision 2026-12-09 holds under the axes: each zone has its own axes and box line inside
    it, and a box of a zone's points stays in that zone, moved off other lines too."""
    plan, elec = _two_zones()
    _, contours = validate_plan(plan)
    hall, living = shapely_box(0, 0, 3000, 3000), shapely_box(3000, 0, 6000, 3000)
    axes = _context(plan, contours, elec).axes["r"]
    assert [a.zone for a in axes] == ["Коридор", "Зал"]
    assert axes[0].area.within(hall.buffer(1)) and axes[1].area.within(living.buffer(1))
    w = wiring_of(plan, elec)
    zone = {"k1": hall, "c1": hall, "s1": hall, "s2": hall}
    for b in w.boxes:
        mine = {r.target for r in w.runs if r.source == b.id} - {x.id for x in w.boxes}
        assert mine
        place = hall if mine <= set(zone) else living
        assert not mine & set(zone) or mine <= set(zone), (b.id, mine)  # one zone per box
        assert place.contains(Point(b.anchor.node.x, b.anchor.node.y)), (b.id, b.anchor.node)


def test_chain_of_one_wall_runs_by_its_wall() -> None:
    """Two sconces of the left wall in a chain, their axes across the box line x = 2000: the link
    between them runs by the wall the old way, not out to the box line and back (Context.laned)."""

    def link(path: str) -> Any:
        data = _elec(path).model_dump(exclude_unset=True)
        data["points"][1]["controls"] = ["l1", "sc", "sd"]
        data["points"] += [
            wall_point("sc", "sconce", "w1", 1000, 1700, "QF1"),
            wall_point("sd", "sconce", "w1", 2800, 1700, "QF1"),
        ]
        w = wiring_of(_plan(), Electrical.model_validate(data))
        return next(r for r in w.runs if {r.source, r.target} == {"sc", "sd"})

    axes = link("axes")
    assert max(v.x for v in axes.path) <= 2 * STEP + CLEARANCE  # by the left wall
    assert axes.path == link("right").path


def test_zone_lanes_go_on_over_the_border() -> None:
    """Decision 2026-12-20: a lane line of one zone that reaches the border with the next zone (no
    wall there, x = 3000) goes on square into that zone up to its nearest lane, as from a door:
    the hall's axes (y 1000, 2200) up to the living room's box line (x 4500), and back."""
    plan, elec = _two_zones()
    _, contours = validate_plan(plan)
    hall, living = _context(plan, contours, elec).axes["r"]

    def rounded(doors: tuple[tuple[Vec, Vec], ...]) -> set[tuple[int, int, int, int]]:
        return {(round(a.x), round(a.y), round(b.x), round(b.y)) for a, b in doors}

    assert rounded(living.doors) == {(3000, 1000, 4500, 1000), (3000, 2200, 4500, 2200)}
    assert rounded(hall.doors) == {(3000, 800, 1500, 800), (3000, 2000, 1500, 2000)}


def test_lanes_go_round_a_ledge() -> None:
    """Decision 2026-12-20: a ledge (a wall inside one room no longer than LEDGE_MAX, here 600 at
    x 2950…3050 from the bottom wall) gets lanes along both faces, STRIP_OFFSET off them, and one
    round its free end; none past its end at the wall."""
    from floorplan_engine.electrical.axes import STRIP_OFFSET, round_ledges
    from floorplan_engine.electrical.route_bands import drillable_walls, ledges

    stub = {"thickness": 100}
    plan = make_plan(
        [
            {"length": 4000},
            {"length": 6000},
            {"length": 4000},
            {"length": 2950},
            {"length": 600, "turn": 270, **stub},
            {"length": 100, "turn": 270, **stub},
            {"length": 600, **stub},
            {"length": 2950},
        ]
    )
    _, contours = validate_plan(plan)
    geoms = list(room_geometries(plan, contours))
    solid = ledges(geoms)
    assert [tuple(round(v) for v in p.bounds) for p in solid] == [(2950, 0, 3050, 600)]
    assert drillable_walls(geoms) == []
    ax = room_axes(geoms[0], [Drop(Vec(0, 2000), Vec(1, 0))])
    assert ax is not None
    (out,) = round_ledges(geoms[0], [ax], solid)
    added = set(out.doors) - set(ax.doors)
    o = STRIP_OFFSET
    assert added == {
        (Vec(2950 - o, 0), Vec(2950 - o, 600 + o)),
        (Vec(3050 + o, 0), Vec(3050 + o, 600 + o)),
        (Vec(2950 - o, 600 + o), Vec(3050 + o, 600 + o)),
    }
    assert len(out.lanes) == len(ax.lanes) + 3


def test_place_line_box_stands_in_the_row_of_a_box_near_it() -> None:
    """Decision 2026-12-21: of the spots beside the box line, a box takes the row of a box near it
    (the same side of the line) by a small shift, not the diagonal spot nearest to its points."""
    plan = _plan()
    _, contours = validate_plan(plan)
    g = room_geometries(plan, contours)[0]
    drops = [
        Drop(Vec(0, 500), Vec(1, 0)),
        Drop(Vec(2000, 3000), Vec(0, -1)),  # the box line x = 2000
        Drop(Vec(4000, 600), Vec(-1, 0)),
        Drop(Vec(4000, 2400), Vec(-1, 0)),
    ]
    ax = room_axes(g, drops)
    assert ax is not None and ax.box_line.start.x == pytest.approx(2000)
    targets = [Vec(3940, 1700), Vec(3940, 1900)]  # on the right wall
    size = sheet(BOX_SIZE_MM)
    alone = place_line_box(g, ax, targets, [], size)
    assert alone is not None and alone.node.x > 2000  # on the side of its points
    mate = Vec(2 * 2000 - alone.node.x, alone.node.y - 400)  # across the line, 400 lower
    lined = place_line_box(g, ax, targets, [mate], size)
    assert lined is not None
    assert lined.node.x == mate.x and abs(lined.node.y - alone.node.y) <= 500
    far = Vec(mate.x, alone.node.y - 2000)  # beyond LINE_UP_REACH: no row to keep
    assert place_line_box(g, ax, targets, [far], size) == alone
