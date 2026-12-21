"""Tests of electrical/wiring_routes.py: the routing order and the ready holes, internet apart
from power, manual routes."""

from __future__ import annotations

import itertools
from typing import Any

import pytest
from shapely.geometry import LineString

from floorplan_engine.electrical.route_search import WALL_HOLE_SHARE
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import (
    DOOR,
    RECT,
    base_elec,
    crossings_of,
    edited_wiring,
    two_rooms_with_door,
    wall_point,
    wiring_of,
)


def test_internet_runs_apart_from_power() -> None:
    """Decision 2026-11-13: the internet line leaves the panel with the power lines, then goes
    beside them no closer than 150 mm and comes close again only at its own end."""
    from floorplan_engine.electrical.route_grid import APART, is_ortho, length
    from floorplan_engine.electrical.routing import beside_mm

    w = wiring_of(make_plan(RECT, [DOOR]), base_elec())
    power = [r.path for r in w.runs if r.circuit == "power"]
    lan = next(r for r in w.runs if r.target == "d1")
    assert is_ortho(lan.path) and lan.plan_mm == pytest.approx(length(lan.path))
    assert beside_mm(lan.path, power) <= 2 * APART  # the first step from the panel and the last
    assert lan.id == "wire_9" and [r.id for r in w.runs] == [f"wire_{k}" for k in range(1, 10)]


def _two_lines_into_room_b(route: str | None = None) -> Any:
    """Panel in a at y 300 (facing the wall, the door at y 1200…2000 is a detour); s1 on the top
    wall of b far to the right, s2 on the right wall of b at y 1500, facing the door; each a
    direct line of its own group."""
    pts = [
        {"id": "s1", "room": "b", "type": "socket", "wall": "w2", "offset": 2700, "height": 300,
         "group": "QF1"},
        {"id": "s2", "room": "b", "type": "socket", "wall": "w3", "offset": 1500, "height": 300,
         "group": "QF2"},
    ]  # fmt: skip
    data: dict[str, Any] = {
        "points": pts,
        "board": {"room": "a", "wall": "w1", "offset": 300, "height": 1700},
        "path": "right",  # the rules of path "right" (axes by default since 2026-12-18)
    }
    if route is not None:
        data["cables"] = [
            {"id": f"c{k}", "from": "board", "to": [p["id"]], "group": p["group"],
             "cable": "3x2.5", "route": route}
            for k, p in enumerate(pts)
        ]  # fmt: skip
    return wiring_of(two_rooms_with_door(), Electrical.model_validate(data))


def test_lines_of_one_source_follow_into_one_hole() -> None:
    """Decision 2026-11-23: the far line (s1) pays a hole through the wall at the panel's height;
    the nearer s2, whose own way lay above the door (an opening lower than the ceiling costs the
    pass too), is as short through that ready hole and takes it: one hole in the estimate, none
    above the door."""
    w = _two_lines_into_room_b()
    by_target = {r.target: r for r in w.runs}
    at = {t: crossings_of(r) for t, r in by_target.items()}
    assert len(at["s1"]) == 1 and len(at["s2"]) == 1
    assert abs(at["s1"][0] - at["s2"][0]) < WALL_HOLE_SHARE
    assert not any(1200 <= y <= 2000 for ys in at.values() for y in ys)
    (hole,) = w.holes
    assert hole.passage.startswith("wall:0:ceiling:") and set(hole.runs) == set(by_target_ids(w))
    # Routed again, the same: the order within the panel is fixed, not by hash or dict order
    assert [r.path for r in _two_lines_into_room_b().runs] == [r.path for r in w.runs]
    assert [r.id for r in w.runs] == ["wire_1", "wire_2"]  # ids by link, whatever the order


def by_target_ids(w: Wiring) -> list[str]:
    return [r.id for r in w.runs]


def test_on_the_floor_the_opening_is_free() -> None:
    """The same two lines on the floor: under the door there is no wall, so the opening costs
    nothing and both lines go through it (the way round through the wall would pay a hole); no
    hole in the estimate."""
    w = _two_lines_into_room_b("floor")
    at = {r.target: crossings_of(r) for r in w.runs}
    assert all(1200 <= y <= 2000 for ys in at.values() for y in ys) and all(at.values())
    assert w.holes == ()


def test_manual_wire_path_replaces_route() -> None:
    auto = wiring_of(make_plan(RECT, [DOOR]), base_elec())
    run = next(r for r in auto.runs if r.target == "s1")
    a, b = run.path[0], run.path[-1]
    # Detour through the room middle: right from the panel, up to 1500, to the socket
    path = [[a.x, a.y], [1500, a.y], [1500, b.y], [b.x, b.y]]
    w = edited_wiring({"wires": {run.id: {"from": "board", "to": "s1", "path": path}}})
    manual = next(r for r in w.runs if r.id == run.id)
    assert [v.as_tuple() for v in manual.path] == [tuple(p) for p in path]
    assert manual.plan_mm == pytest.approx(abs(1500 - a.x) + abs(b.y - a.y) + abs(b.x - 1500))
    assert w.edited == {f"wire:{run.id}"} and not w.edit_notes


def test_stale_wire_edit_is_ignored() -> None:
    w = edited_wiring(
        {"wires": {"wire_1": {"from": "box_9", "to": "s1", "path": [[0, 0], [0, 10]]}}}
    )
    assert not w.edited
    [(path, msg)] = w.edit_notes
    assert path == "wires.wire_1" and "не найдена" in msg


def test_diagonal_wire_edit_only_in_economy() -> None:
    """A slanted edit piece is not applied in standard (a warning) and is applied in economy
    (docs/wiring-variants.md)."""
    from floorplan_engine.model.schema import WiringEdits

    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    auto = wiring_of(plan, base_elec())
    run = next(r for r in auto.runs if r.target == "s1")
    a, b = run.path[0], run.path[-1]
    path = [[a.x, a.y], [1500, 1500], [b.x, b.y]]  # straight through the room middle
    edits = WiringEdits.model_validate(
        {"wires": {run.id: {"from": run.source, "to": "s1", "path": path}}}
    )
    standard = box_wiring(plan, contours, base_elec(), edits)
    assert standard is not None and not standard.edited
    [(where, msg)] = standard.edit_notes
    assert where == f"wires.{run.id}" and "кратчайшем пути" in msg
    economy_elec = base_elec().model_copy(update={"mode": "economy"})
    economy = box_wiring(plan, contours, economy_elec, edits)
    assert economy is not None and economy.edited == {f"wire:{run.id}"}


def test_economy_routes_shorter_at_any_angle() -> None:
    """Economy: on the ceiling along the shortest path at any angle, at least 150 mm from walls;
    standard at right angles. The economy variant uses no more cable."""

    from floorplan_engine.electrical.route_bands import free_area
    from floorplan_engine.electrical.route_grid import CLEARANCE, is_ortho
    from floorplan_engine.model.geometry import room_geometries

    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    standard = wiring_of(plan, base_elec())
    economy = wiring_of(plan, base_elec().model_copy(update={"mode": "economy"}))
    assert all(is_ortho(r.path) for r in standard.runs)
    assert any(not is_ortho(r.path) for r in economy.runs)  # has slanted pieces
    assert sum(r.plan_mm for r in economy.runs) < sum(r.plan_mm for r in standard.runs)
    # Cut pieces do not enter the band by the walls (except the approach to a point right at the
    # wall)
    inner = free_area(room_geometries(plan, contours)).buffer(-CLEARANCE + 2)
    for r in economy.runs:
        for p, q in itertools.pairwise(r.path[1:-1]):
            if abs(p.x - q.x) > 1 and abs(p.y - q.y) > 1:
                assert inner.covers(LineString([p.as_tuple(), q.as_tuple()]))


def _light_and_socket(power: float | None = None) -> Wiring:
    """A light on the ceiling (a chain from the panel: its line goes to the light) and a socket
    of another group by the same far corner; with power the socket is a heavy appliance."""
    sock = wall_point("s", "socket", "w2", 3000, 300, "QF2")
    if power is not None:
        sock |= {"power": power, "note": "духовка"}
    pts = [{"id": "l", "room": "r", "type": "downlight", "ceiling": [2600, 3000], "group": "QF1"}]
    elec = Electrical.model_validate(
        {
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1500},
            "points": [*pts, sock],
            "light_wiring": "chain",
            "path": "right",  # the rules of path "right" (axes by default since 2026-12-18)
        }
    )
    w: Wiring = wiring_of(make_plan(walls=RECT), elec)
    return w


def _together_mm(w: Wiring) -> float:
    from floorplan_engine.electrical.bundles import bundles, segments

    return sum(b.length for b in bundles(segments([r.path for r in w.runs]), {}) if len(b.runs) > 1)


def test_light_and_socket_lines_lie_together_a_heavy_line_apart() -> None:
    """Decision 2026-12-14: a line to a light lies along a socket line of another group (one stack
    on the pads), at equal cost; a line of a group with a heavy load (from HEAVY_W) goes on its
    own and draws no other cable."""
    shared = _light_and_socket()
    assert {r.target for r in shared.runs} == {"l", "s"}
    assert _together_mm(shared) >= 3000
    heavy = _light_and_socket(3000)
    assert _together_mm(heavy) < 500


def test_a_led_line_neither_draws_nor_is_drawn_along_power_lines() -> None:
    """Decision 2026-12-21: a 12 V LED line never lies in a stack with power cables, so at equal
    cost it is not pulled along them (_shares) and counts apart from the 230 V lines of its
    group (_tie_group): no OWN attraction either way."""
    from dataclasses import replace

    from floorplan_engine.electrical.wiring import _context
    from floorplan_engine.electrical.wiring_context import Link
    from floorplan_engine.electrical.wiring_routes import _shares, _tie_group

    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    sock = wall_point("s", "socket", "w2", 3000, 300, "QF2")
    elec = Electrical.model_validate(
        {"board": {"room": "r", "wall": "w1", "offset": 500, "height": 1500}, "points": [sock]}
    )
    ctx = _context(plan, contours, elec)
    power = Link("QF2", "3x2.5", False, "board", "s", ctx.anchors["s"], 0, 0, "ceiling", "power")
    led = replace(power, mark="2x1.5", circuit="low", led=True)
    assert _shares(ctx, power) and not _shares(ctx, led)
    assert _tie_group("QF2", False) == "QF2" and _tie_group("QF2", True) != "QF2"


def test_align_runs_puts_a_line_onto_the_lane_it_continues() -> None:
    """Decision 2026-12-21: after internet and TV are routed, a line along the axes whose piece
    off the lanes continues a lane piece through a short step goes onto the lane's line; a manual
    route stays, and so does a step whose move would lie along internet beside it."""
    from dataclasses import replace

    from floorplan_engine.electrical.wiring import _context
    from floorplan_engine.electrical.wiring_model import Run
    from floorplan_engine.electrical.wiring_routes import align_runs
    from floorplan_engine.model.geometry import Vec
    from tests.electrical.test_axes import _elec, _plan

    plan = _plan()
    _, contours = validate_plan(plan)
    ctx = _context(plan, contours, _elec("axes"))
    line = ctx.axes["r"][0].box_line
    assert not line.horizontal
    x = line.start.x

    def run(rid: str, circuit: str, *pts: tuple[float, float]) -> Run:
        path = tuple(Vec(px, py) for px, py in pts)
        return Run(rid, "QF2", "m", False, "board", "s1", path, 0.0, 0.0, 0.0, 0.0,
                   circuit=circuit)  # type: ignore[arg-type]  # fmt: skip

    w = run("w", "power", (600, 300), (x - 81, 300), (x - 81, 1000), (x, 1000), (x, 2500),
            (3500, 2500))  # fmt: skip
    (out,) = align_runs(ctx, [w], set())
    assert out.path == tuple(Vec(*p) for p in ((600, 300), (x, 300), (x, 2500), (3500, 2500)))
    assert align_runs(ctx, [w], {"wire:w"}) == [w]  # a manual route (wiring.yaml)
    data = replace(run("d", "low", (x + 100, 300), (x + 100, 1200)), target="d1")
    assert align_runs(ctx, [w, data], set()) == [w, data]
