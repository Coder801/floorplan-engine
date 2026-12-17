"""3D wiring scene: routes by height, walls with openings, from the model."""

from __future__ import annotations

import itertools
from dataclasses import replace
from typing import Any

import pytest
from shapely.geometry import Polygon
from shapely.ops import unary_union

from floorplan_engine.electrical.frames import BOX_HALF_MM, POST_PITCH_MM
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.epd.scene3d import FLOOR_Z_MM, PITCH_MM, build_scene
from floorplan_engine.model.geometry import DOOR_TOP_MM, WINDOW_SILL_MM, Vec
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import (
    DOOR,
    RECT,
    base_elec,
    two_rooms_with_door,
    vertical_pair,
    wall_point,
)

WINDOW = {"wall": "w3", "type": "window", "offset": 1000, "width": 1200}


def _scene(cables: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], Any]:
    plan = make_plan(RECT, [DOOR, WINDOW])
    _, contours = validate_plan(plan)
    elec = base_elec(cables)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return build_scene(plan, contours, elec, wiring), wiring


def test_floors_carry_the_room_kind() -> None:
    scene, _ = _scene()
    assert scene["floors"]
    assert all(f["kind"] == "living" for f in scene["floors"])  # unknown names count as living


def test_wires_are_orthogonal_and_end_at_point_heights() -> None:
    scene, wiring = _scene()
    assert set(scene["wires"]) == {r.id for r in wiring.runs}
    for r in wiring.runs:
        pts = scene["wires"][r.id]["pts"]
        for a, b in itertools.pairwise(pts):
            assert sum(abs(a[i] - b[i]) > 0.5 for i in range(3)) == 1  # a piece along one axis
        # A drop into a mechanism's frame stops at the box top (frames.py), not its middle
        top = dict.fromkeys(dict(wiring.entries), BOX_HALF_MM)
        assert pts[0][2] == pytest.approx(2700 - r.rise_start_mm + top.get(r.source, 0.0))
        assert pts[-1][2] == pytest.approx(2700 - r.rise_end_mm + top.get(r.target, 0.0))
        assert max(p[2] for p in pts) == pytest.approx(2700)  # on the ceiling
    s1 = next(r for r in wiring.runs if r.target == "s1")
    assert scene["wires"][s1.id]["pts"][-1][2] == pytest.approx(300 + BOX_HALF_MM)  # socket box
    # A line's room is the target's room: the viewer filters 3D by it
    point_rooms = {pid: p["room"] for pid, p in scene["points"].items()}
    box_rooms = {bid: b["room"] for bid, b in scene["boxes"].items()}
    for r in wiring.runs:
        assert scene["wires"][r.id]["room"] == {**point_rooms, **box_rooms}[r.target]


def test_floor_route_runs_in_screed() -> None:
    scene, wiring = _scene(
        [
            {
                "id": "c1",
                "from": "board",
                "to": ["s2"],
                "group": "QF3",
                "cable": "3x2.5",
                "route": "floor",
            }
        ]
    )
    r = next(r for r in wiring.runs if r.target == "s2")
    pts = scene["wires"][r.id]["pts"]
    assert scene["wires"][r.id]["route"] == "floor"
    assert min(p[2] for p in pts) == pytest.approx(FLOOR_Z_MM)


def test_walls_have_lintel_and_sill_and_assumptions() -> None:
    """A lintel above a door; a window without a height has only a sill: the window goes up to
    the ceiling.
    """
    scene, _ = _scene()
    spans = sorted({tuple(w["z"]) for w in scene["walls"]})
    assert spans == sorted({(0.0, 2700), (DOOR_TOP_MM, 2700), (0.0, WINDOW_SILL_MM)})
    assert scene["assumed"] == {"ceiling": True, "openings": ["o1", "o2"]}
    assert all(len(w["normals"]) == 1 for w in scene["walls"])  # one room: no shared walls


def test_window_with_given_height_keeps_lintel() -> None:
    """A window height from room.yaml is used as is: there is wall above the window; it is not an
    assumption.
    """
    window = {**WINDOW, "sill": 700, "height": 1300}
    plan = make_plan(RECT, [DOOR, window])
    _, contours = validate_plan(plan)
    elec = base_elec(None)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    scene = build_scene(plan, contours, elec, wiring)
    spans = {tuple(w["z"]) for w in scene["walls"]}
    assert {(0.0, 700), (2000.0, 2700)} <= spans
    assert scene["assumed"]["openings"] == ["o1"]  # door only


def _two_rooms(openings_a: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Walls of two 4000×3000 rooms side by side; the shared partition is a.w3 and b.w1."""
    from floorplan_engine.epd.scene3d import _walls
    from floorplan_engine.model.geometry import room_geometries
    from floorplan_engine.model.schema import Plan

    def room(rid: str, x: float) -> dict[str, Any]:
        walls = [{"id": f"w{k + 1}", "length": n} for k, n in enumerate((3000, 4000, 3000, 4000))]
        return {"id": rid, "name": rid, "origin": [x, 0], "walls": walls}

    plan = Plan.model_validate(
        {
            "name": "т",
            "default_wall_thickness": 100,
            "source": "text",
            "rooms": [{**room("a", 0), "openings": openings_a or []}, room("b", 4100)],
        }
    )
    _, contours = validate_plan(plan)
    return _walls(room_geometries(plan, contours), 2700)


def test_shared_partition_is_one_piece_with_both_normals() -> None:
    walls = _two_rooms()
    shared = [w for w in walls if len(w["normals"]) == 2]
    assert len(shared) == 1
    assert sorted(shared[0]["normals"]) == [[-1.0, 0.0], [1.0, 0.0]]


def test_all_pieces_of_a_shared_wall_share_normals() -> None:
    """A window in a partition described in only one room: the sill and lintel lie in the opening
    band, which the neighbour's body does not overlap, but it is the same wall, and the viewer cut
    must lower it entirely instead of leaving the sill at full height."""
    window = {
        "id": "o1",
        "wall": "w3",
        "type": "window",
        "offset": 1000,
        "width": 1200,
        "sill": 700,
        "height": 1300,
    }
    walls = _two_rooms([window])
    pieces = [w for w in walls if w["key"] in ("wall:a.w3", "wall:b.w1")]
    assert sorted(tuple(w["z"]) for w in pieces) == [(0.0, 700.0), (0.0, 2700), (2000.0, 2700)]
    assert all(sorted(w["normals"]) == [[-1.0, 0.0], [1.0, 0.0]] for w in pieces)
    others = [w for w in walls if w["key"] not in ("wall:a.w3", "wall:b.w1")]
    assert all(len(w["normals"]) == 1 for w in others)


def test_outer_wall_keeps_corner_at_partition() -> None:
    """The corner where a partition meets an exterior wall belongs to the exterior wall: in a cut
    view
    the partition is a low rim and the perimeter has no notch. The partition is only between the
    rooms (y 0…3000); the bottom exterior wall is solid from corner to corner."""
    walls = _two_rooms()
    partition = [w for w in walls if len(w["normals"]) == 2]
    ys = [y for w in partition for ring in w["polys"] for x, y in ring[0]]
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(3000)
    bottom = unary_union(
        [Polygon(ring[0]) for w in walls if w["key"].endswith(".w4") for ring in w["polys"]]
    )
    assert bottom.geom_type == "Polygon"  # no gap above the joint x 4000…4100
    assert bottom.bounds == pytest.approx((0, -100, 8100, 0))  # flat corners at w1 and b.w3


def test_corner_does_not_give_wall_a_foreign_normal() -> None:
    """A short wall (a 200 mm step) overlaps its neighbour by a corner square, a noticeable share of
    its area, but that is a joint, not a shared wall: a foreign (perpendicular) normal would make
    the cut hide the neighbouring wall when it is the far one."""
    from floorplan_engine.epd.scene3d import _walls
    from floorplan_engine.model.geometry import room_geometries

    jog = [
        {"length": 3000},
        {"length": 2000},
        {"length": 200, "turn": 270},
        {"length": 2000},
        {"length": 2800},
        {"length": 4000},
    ]
    plan = make_plan(jog)
    _, contours = validate_plan(plan)
    walls = _walls(room_geometries(plan, contours), 2700)
    assert all(len(w["normals"]) == 1 for w in walls)


def test_slab_covers_rooms_walls_and_openings_without_holes() -> None:
    plan = two_rooms_with_door()
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(
        {
            "points": [
                {"id": "s1", "room": "a", "type": "socket", "wall": "w1", "offset": 500,
                 "height": 300, "group": "QF1"},
            ],
            "board": {"room": "a", "wall": "w1", "offset": 1500, "height": 1500},
        }
    )  # fmt: skip
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    scene = build_scene(plan, contours, elec, wiring)
    assert len(scene["slab"]) == 1
    slab = Polygon(scene["slab"][0]).buffer(1)
    assert all(slab.covers(Polygon(f["rings"][0])) for f in scene["floors"])
    for wall in scene["walls"]:
        assert all(slab.covers(Polygon(p[0], p[1:])) for p in wall["polys"])


def test_wire_to_a_socket_under_a_window_turns_beside_it() -> None:
    """Down beside the window to the socket height, then along the wall to the socket."""
    window = {"wall": "w3", "type": "window", "offset": 300, "width": 1000, "sill": 700}
    plan = make_plan(RECT, [DOOR, {**window, "height": 2000}])
    _, contours = validate_plan(plan)
    elec = base_elec()
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    run = next(r for r in wiring.runs if r.target == "s2")  # w3 at 500, h 300
    assert run.end_drop == 200
    pts = build_scene(plan, contours, elec, wiring)["wires"][run.id]["pts"]
    *_, top, foot, socket = pts
    assert top[2] == 2700 and foot[2] == socket[2] == 300
    assert foot[:2] != socket[:2] and top[:2] == foot[:2]
    along = abs(foot[0] - socket[0]) + abs(foot[1] - socket[1])
    assert along == pytest.approx(300, abs=1)


def test_wire_to_a_sconce_goes_in_at_45_degrees_beside_its_axis() -> None:
    """Decision 2026-12-14: down SLANT_MM beside the sconce, stopping SLANT_MM above it, then
    straight into the box at 45°."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    sconce = {"id": "sc", "room": "r", "type": "sconce", "wall": "w3", "offset": 1500}
    elec = Electrical.model_validate(
        {
            "points": [{**sconce, "height": 1500, "group": "QF1"}],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
        }
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    run = next(r for r in wiring.runs if r.target == "sc")
    assert run.end_slant
    *_, top, foot, box = build_scene(plan, contours, elec, wiring)["wires"][run.id]["pts"]
    assert top[2] == 2700 and top[:2] == foot[:2]
    assert (foot[2], box[2]) == (1560, 1500)
    assert abs(foot[0] - box[0]) + abs(foot[1] - box[1]) == pytest.approx(60, abs=1)


def test_line_on_one_vertical_runs_up_the_wall_not_on_the_ceiling() -> None:
    plan, contours, elec = vertical_pair()
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    jumper = next(r for r in wiring.runs if r.jump_mm > 0)
    pts = build_scene(plan, contours, elec, wiring)["wires"][jumper.id]["pts"]
    assert pts[0][2] == pytest.approx(900) and pts[-1][2] == pytest.approx(1700)
    assert max(p[2] for p in pts) == pytest.approx(1700)  # never up to the ceiling


def test_cables_of_a_shared_conduit_run_as_one_line() -> None:
    """Decision 2026-12-15: 3D takes the lanes of the wiring sheet (wiring_lanes)."""
    plan = make_plan(RECT, [DOOR, WINDOW])
    _, contours = validate_plan(plan)
    elec = base_elec(None)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    first = wiring.runs[0]
    path = (Vec(20, 500), Vec(20, 1000), Vec(1350, 1000), Vec(1350, 1450))
    light = replace(first, route="ceiling", path=path, mark="3x1.5", circuit="power", heavy=False)
    trio = [replace(light, id=f"w{k}") for k in range(2)]
    trio.append(replace(trio[0], id="w2", heavy=True))

    wiring = replace(wiring, runs=tuple(trio), conduit="walls")
    wires = build_scene(plan, contours, elec, wiring)["wires"]
    a, b, heavy = (
        next(p[1] for p, q in itertools.pairwise(wires[w.id]["pts"]) if abs(p[0] - q[0]) > 1000)
        for w in trio
    )
    assert a == b
    assert abs(heavy - a) == pytest.approx(PITCH_MM)


def test_mechanisms_of_one_frame_stand_side_by_side() -> None:
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    data = base_elec().model_dump(mode="json", by_alias=True, exclude_none=True)
    data["points"] += [
        {**wall_point("k2", "switch", "w3", 1500, 900, "QF1"), "keys": 2},
        {**wall_point("s9", "socket", "w3", 1500, 900, "QF3"), "count": 2},
    ]
    elec = Electrical.model_validate(data)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    points = build_scene(plan, contours, elec, wiring)["points"]
    posts = points["k2"]["posts"] + points["s9"]["posts"]
    assert len(points["s9"]["posts"]) == 2
    for a, b in itertools.pairwise(posts):
        assert sum(abs(a[i] - b[i]) for i in range(3)) == pytest.approx(POST_PITCH_MM, abs=0.2)
    middle = [(posts[0][i] + posts[-1][i]) / 2 for i in range(3)]
    assert middle == pytest.approx(points["k2"]["pos"], abs=0.2)  # the frame is centred on it
    assert points["k2"]["keys"] == 2
    assert "keys" not in points["s9"]
    assert points["s1"]["posts"] == [points["s1"]["pos"]]
    assert "posts" not in points["l1"]  # a ceiling light has no frame
