"""Wall elevations (elevations.py, drawing/elevations.py) on a synthetic room."""

from __future__ import annotations

import itertools
import math
from dataclasses import replace

import pytest

from floorplan_engine.drawing.elevations import elevation_panel, spread
from floorplan_engine.electrical.elevation_views import (
    WallElevation,
    WaterView,
    electrical_walls,
    plumbing_walls,
)
from floorplan_engine.electrical.elevations import elevation_data, wall_elevations
from floorplan_engine.electrical.frames import BOX_HALF_MM
from floorplan_engine.electrical.mounting_conduits import source_conduits
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import DOOR_TOP_MM
from floorplan_engine.model.schema import CableChannel, Electrical, Plan
from floorplan_engine.validation.electrical import validate_electrical
from floorplan_engine.validation.issues import Severity, parse_model
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import vertical_pair

WALLS = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
DOOR = {"wall": "w1", "type": "door", "offset": 300, "width": 800}


def _elec(points: list[dict[str, object]]) -> Electrical:
    data = {
        "points": points,
        "board": {"room": "r", "wall": "w1", "offset": 2000, "height": 1700},
    }
    elec, issues = parse_model(Electrical, data, "e.yaml")
    assert elec is not None, issues
    return elec


SOCKETS = {"room": "r", "wall": "w2", "type": "socket", "group": "QF1"}


def test_cable_channel_stands_between_its_heights() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}]).model_copy(
        update={
            "cable_channels": [
                CableChannel(id="tv", room="r", wall="w2", offset=1500, entry=400, exit=1100)
            ]
        }
    )
    wiring = box_wiring(plan, contours, elec)
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    channel = next(c for c in w2.chases if c.x == 1500)
    assert (channel.y0, channel.y1, channel.wide) == (400, 1100, True)


def test_before_plaster_draws_no_chases() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "s1", "offset": 1000, "height": 300, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
        ]
    ).model_copy(update={"plaster": "before"})
    wiring = box_wiring(plan, contours, elec)
    assert all(not e.chases for e in wall_elevations(plan, contours, elec, wiring))


def test_walls_with_electrics_only_and_their_content() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "s1", "offset": 1000, "height": 300, "count": 2, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
            {"id": "l1", "room": "r", "ceiling": [1500, 2000], "type": "downlight", "group": "QF2"},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    walls = {e.wall: e for e in wall_elevations(plan, contours, elec, wiring)}
    assert set(walls) >= {"w1", "w2"} and "w3" not in walls  # nothing on w3
    w2 = walls["w2"]
    assert [(p.id, p.x, p.y, p.posts) for p in w2.points] == [
        ("s1", 1000, 300, 2),
        ("s2", 2500, 300, 1),
    ]
    assert w2.points[0].number < w2.points[1].number  # numbers as on the electrical sheet
    # Drops to sockets: chases from the ceiling down to the points
    assert w2.chases and all(c.y1 == w2.height for c in w2.chases)
    assert min(c.y0 for c in w2.chases) <= 300
    w1 = walls["w1"]
    assert w1.board is not None and w1.board.y == 1700
    (door,) = w1.openings
    assert (door.x0, door.x1, door.y1, door.assumed) == (300, 1100, DOOR_TOP_MM, True)
    assert {1000, 2500} <= set(w2.offsets()) and 300 in w2.heights()
    # A wall box with a mark below the ceiling
    assert all(b.y == w2.height - 200 for b in w2.boxes)


def test_electrical_and_plumbing_walls_keep_only_their_own() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    wiring = box_wiring(plan, contours, elec)
    sink = WaterView("f1", 1, "cold", 500, 600, 15, False)
    water = {("r", "w2"): [sink], ("r", "w3"): [replace(sink, kind="hot")]}
    walls = wall_elevations(plan, contours, elec, wiring, water=water)
    electrical = {e.wall: e for e in electrical_walls(walls)}
    plumbing = {e.wall: e for e in plumbing_walls(walls)}
    # w3 has only water: no electrical elevation; w1 only the panel: no plumbing one
    assert "w3" not in electrical and {"w1", "w2"} <= set(electrical)
    assert set(plumbing) == {"w2", "w3"}
    assert all(not e.water for e in electrical.values())
    w2 = plumbing["w2"]
    assert w2.water == (sink,) and w2.openings == electrical["w2"].openings
    assert not (w2.points or w2.boxes or w2.chases or w2.cables or w2.fixings or w2.back)
    assert w2.board is None and not w2.electrical and electrical["w2"].electrical


def test_points_at_one_spot_share_a_frame_with_low_voltage_last() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "int", "room": "r", "wall": "w2", "offset": 1000, "height": 300, "type": "data"},
            {"id": "s1", "offset": 1000, "height": 300, "count": 3, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    by_id = {p.id: p for p in w2.points}
    # One block of 4 posts centred on the offset: sockets on the left, INT on the right
    assert (by_id["s1"].slot, by_id["s1"].frame) == (-0.5, 4)
    assert (by_id["int"].slot, by_id["int"].frame) == (1.5, 4)
    assert (by_id["s2"].slot, by_id["s2"].frame) == (0.0, 1)
    assert by_id["int"].x == by_id["s1"].x == 1000
    data = {e["key"]: e for e in elevation_data(plan, contours, elec, wiring, {})}
    points = {p["id"]: p for p in data["elevation:r.w2"]["points"]}
    assert (points["int"]["slot"], points["int"]["block"]) == (1.5, 4)
    assert "slot" not in points["s2"]


def test_spread_keeps_order_gap_and_bounds() -> None:
    assert spread([0, 1, 2], 2.0, 0, 100) == [0, 2, 4]
    assert spread([10, 30], 2.0, 0, 100) == [10, 30]  # far apart: in their own places
    out = spread([98, 99, 100], 2.0, 0, 100)
    assert out == [96, 98, 100]  # at the edge: shifted back, not past the boundary


def test_point_above_ceiling_extends_view_and_warns() -> None:
    plan = make_plan(WALLS)
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "hi", "offset": 1000, "height": 2900, **SOCKETS}])
    (e,) = [x for x in wall_elevations(plan, contours, elec, None) if x.wall == "w2"]
    assert e.height == 2700 and e.top > 2900 and e.above_ceiling() == ["hi"]
    warn = [i for i in validate_electrical(elec, plan, contours) if "выше потолка" in i.message]
    assert len(warn) == 1 and warn[0].severity is Severity.WARNING
    assert "по умолчанию" in warn[0].message


def test_panel_size_follows_scale() -> None:
    plan = make_plan(WALLS)
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    (e,) = [x for x in wall_elevations(plan, contours, elec, None) if x.wall == "w2"]
    small, big = elevation_panel(e, 100, "ru"), elevation_panel(e, 50, "ru")
    assert big.width > small.width and big.height > small.height
    assert big.width >= 4000 / 50  # wall at scale


def test_behind_names_neighbour_and_its_wall() -> None:
    """A shared partition has two elevations, each naming the other side; an exterior wall has
    none.
    """
    from typing import Any

    from floorplan_engine.model.geometry import room_geometries
    from floorplan_engine.model.schema import Plan
    from floorplan_engine.model.wall_names import Behind, behind

    def room(rid: str, x: float) -> dict[str, Any]:
        walls = [{"id": f"w{k + 1}", "length": n} for k, n in enumerate((3000, 4000, 3000, 4000))]
        return {"id": rid, "name": rid.upper(), "origin": [x, 0], "walls": walls}

    plan = Plan.model_validate(
        {
            "name": "т",
            "default_wall_thickness": 100,
            "source": "text",
            "rooms": [room("a", 0), room("b", 4100)],
        }
    )
    _, contours = validate_plan(plan)
    geoms = room_geometries(plan, contours)
    a, b = geoms
    # The right wall of a (w3) is the left wall of b (w1)
    assert behind(a, a.contour.segments[2], geoms) == (Behind("b", "B", "w1"),)
    assert behind(b, b.contour.segments[0], geoms) == (Behind("a", "A", "w3"),)
    assert behind(a, a.contour.segments[0], geoms) == ()


def test_elevation_side_line() -> None:

    from floorplan_engine.drawing.elevations import _side

    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    w2 = next(e for e in wall_elevations(plan, contours, elec, None) if e.wall == "w2")
    assert _side(w2, "ru") == "вид изнутри · за стеной: вне квартиры"
    neighbours = replace(w2, behind=(("Кухня, коридор", "2.B"), ("Спальня", None)))
    assert _side(neighbours, "ru") == "вид изнутри · за стеной: Кухня, коридор (2.B); Спальня"


def test_back_side_points_mirrored_onto_this_wall() -> None:
    """The neighbour's socket on a shared partition appears on this side's elevation in its place:
    wall w3 of room a runs top to bottom, w1 of room b bottom to top, so an offset of 1000 from
    the bottom in b is 4000 − 1000 = 3000 from the top corner in a."""
    from typing import Any

    from floorplan_engine.model.schema import Plan

    def room(rid: str, x: float) -> dict[str, Any]:
        walls = [{"id": f"w{k + 1}", "length": n} for k, n in enumerate((4000, 3000, 4000, 3000))]
        return {"id": rid, "name": rid.upper(), "origin": [x, 0], "walls": walls}

    plan = Plan.model_validate(
        {
            "name": "т",
            "default_wall_thickness": 100,
            "source": "text",
            "rooms": [room("a", 0), room("b", 3100)],
        }
    )
    _, contours = validate_plan(plan)
    sock = {"type": "socket", "group": "QF1", "height": 300}
    elec, issues = parse_model(
        Electrical,
        {
            "points": [
                {"id": "a1", "room": "a", "wall": "w3", "offset": 500, **sock},
                {"id": "b1", "room": "b", "wall": "w1", "offset": 1000, **sock},
            ]
        },
        "e.yaml",
    )
    assert elec is not None, issues
    walls = {e.key: e for e in wall_elevations(plan, contours, elec, None)}
    (back,) = walls["a.w3"].back
    assert (back.id, back.x, back.y) == ("b1", 3000, 300)
    (mirror,) = walls["b.w1"].back
    assert (mirror.id, mirror.x) == ("a1", 3500)


def test_elevation_data_links_points_to_wiring() -> None:
    """Elevation as data for the viewer: points carry their number, group and where the wiring line
    comes from; object keys match the sheets (point:, box:, board:)."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "s1", "offset": 1000, "height": 300, "count": 2, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    walls = {e["key"]: e for e in elevation_data(plan, contours, elec, wiring, {"QF1": 0x112233})}
    w2 = walls["elevation:r.w2"]
    s1 = w2["points"][0]
    assert (s1["key"], s1["posts"], s1["group"], s1["color"]) == ("point:s1", 2, "QF1", "#112233")
    feeds = {r.target: r.source for r in wiring.runs}
    labels = {b.id: b.label for b in wiring.boxes}
    assert s1["from"] == labels.get(feeds["s1"], "ЩР")
    assert all(b["key"].startswith("box:") for b in w2["boxes"])
    assert walls["elevation:r.w1"]["board"]["key"] == "board:board"


def test_elevation_data_face_and_neighbours() -> None:
    """An elevation has its face on the plan and the neighbouring walls at the corners: the angle
    and
    what is on them (a wall without electrical items has openings only)."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    walls = {e["key"]: e for e in elevation_data(plan, contours, elec, None, {})}
    w2 = walls["elevation:r.w2"]
    assert w2["face"] == [[0.0, 3000.0], [4000.0, 3000.0]]
    left, right = w2["left"], w2["right"]
    assert (left["key"], left["turn"], left["length"]) == ("elevation:r.w1", 90, 3000)
    assert [o["kind"] for o in left["openings"]] == ["door"]
    assert left["points"] == []
    assert (right["key"], right["turn"]) == ("elevation:r.w3", 90)
    # A neighbour with electrical items lists its points and panel
    w1 = walls["elevation:r.w1"]
    assert [p["key"] for p in w1["right"]["points"]] == ["point:s1"]
    assert w1["left"]["key"] == "elevation:r.w4"
    assert "back" not in w1["right"]
    assert walls["elevation:r.w2"]["left"]["board"]["key"] == "board:board"


def test_door_shows_on_both_sides_with_its_hinge() -> None:
    def room(rid: str, x: float, inner: str, opening: dict[str, object]) -> dict[str, object]:
        walls = [
            {"id": f"w{k}", "length": 3000, **({"thickness": 100} if f"w{k}" == inner else {})}
            for k in range(1, 5)
        ]
        return {"id": rid, "name": rid, "origin": [x, 0], "walls": walls, "openings": [opening]}

    door = {"id": "a_door", "wall": "w3", "type": "door", "offset": 1000, "width": 800,
            "hinge": "start", "height": 2050}  # fmt: skip
    gap = {"id": "b_gap", "wall": "w1", "type": "opening", "offset": 1200, "width": 800}
    plan = Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 200,
            "source": "text",
            "rooms": [room("a", 0, "w3", door), room("b", 3100, "w1", gap)],
        }
    )
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {
                "id": "s1",
                "room": "a",
                "wall": "w3",
                "offset": 200,
                "height": 300,
                "type": "socket",
                "group": "QF1",
            },
            {
                "id": "s2",
                "room": "b",
                "wall": "w1",
                "offset": 200,
                "height": 300,
                "type": "socket",
                "group": "QF1",
            },
        ]
    ).model_copy(update={"board": None})
    wiring = box_wiring(plan, contours, elec)
    views = {(e.room, e.wall): e for e in wall_elevations(plan, contours, elec, wiring)}
    (near,) = views[("a", "w3")].openings
    (far,) = views[("b", "w1")].openings
    assert (near.kind, near.hinge) == ("door", "start")
    # From the other room the door is the same one, its hinges on the opposite side
    assert (far.kind, far.hinge) == ("door", "end")


def _two_sockets(plaster: str) -> tuple[Plan, Electrical, list[WallElevation]]:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "s1", "offset": 1000, "height": 300, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
        ]
    ).model_copy(update={"plaster": plaster})
    wiring = box_wiring(plan, contours, elec)
    return plan, elec, list(wall_elevations(plan, contours, elec, wiring))


def test_drop_fixings_follow_the_wall_step_from_the_ceiling() -> None:
    """Fixings on a drop (decision 2026-11-11): first 50 mm under the ceiling, last 50 mm above
    the flush box, no closer together than the wall step (decision 2026-11-17)."""
    _, _, walls = _two_sockets("after")
    w2 = next(e for e in walls if e.wall == "w2")
    chase = next(c for c in w2.chases if c.y0 > 0)
    on = sorted(f.y for f in w2.fixings if f.x == chase.x)
    assert on and on[-1] == chase.y1 - 50 and on[0] == chase.y0 + 50
    assert min(b - a for a, b in itertools.pairwise(on)) >= 500 - 1e-6


def test_before_plaster_keeps_fixings_without_chases() -> None:
    _, _, walls = _two_sockets("before")
    w2 = next(e for e in walls if e.wall == "w2")
    assert not w2.chases and w2.fixings
    data_fixings = {(f.x, f.y) for f in w2.fixings}
    assert len(data_fixings) == len(w2.fixings)  # no duplicates


def test_cables_run_from_the_ceiling_to_their_points_and_fixings_count_them() -> None:
    """A wall shows each cable from the ceiling down to its point (decision 2026-11-12); a drop
    fixing knows how many cables it holds in one line."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {"id": "s1", "offset": 1000, "height": 300, **SOCKETS},
            {"id": "s2", "offset": 2500, "height": 300, **SOCKETS},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    assert w2.cables
    ceiling = wiring.ceiling_height
    # Into the side of each socket (frames.py): at a frame edge, down to the box top
    entry = dict(wiring.entries)
    assert {entry["s1"], entry["s2"]} <= {1000 - 35.5, 1000 + 35.5, 2500 - 35.5, 2500 + 35.5}
    to_points = {(c.x, c.y0, c.y1) for c in w2.cables}
    top = 300 + BOX_HALF_MM
    assert {(entry["s1"], top, ceiling), (entry["s2"], top, ceiling)} <= to_points
    assert all(c.x in (entry["s1"], entry["s2"]) for c in w2.chases)
    assert all(f.count >= 1 for f in w2.fixings)
    data = next(
        d for d in elevation_data(plan, contours, elec, wiring, {}) if d["key"] == "elevation:r.w2"
    )
    assert data["cables"] and all(c["key"].startswith("wire:") for c in data["cables"])


def test_socket_under_a_window_is_reached_beside_it() -> None:
    """The cable cannot go down through a window: it drops beside it (OPENING_GAP from the
    edge) to the socket height and turns along the wall to the socket; the chase and the
    cable on the wall turn the same way, the turn is in the length."""
    window = {"wall": "w2", "type": "window", "offset": 800, "width": 1500, "sill": 700}
    window["height"] = 2000  # to the ceiling
    plan = make_plan(WALLS, [DOOR, window])
    _, contours = validate_plan(plan)
    elec = _elec([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    run = next(r for r in wiring.runs if r.target == "s1")
    assert run.end_drop == 700
    assert run.rise_end_mm == 2700 - 300 + 300  # down, then 300 mm along the wall
    chase = next(c for c in wiring.chases if "s1" in c.targets)
    assert (chase.offset, chase.bend, chase.length_mm) == (700, (1000, 300), 2700)
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    assert {(c.x, c.y0, c.y1, c.x1) for c in w2.chases} == {
        (700, 300, 2700, None),
        (700, 300, 300, 1000),
    }
    assert {(c.x, c.y0, c.y1, c.x1) for c in w2.cables} == {
        (700, 300, 2700, None),
        (700, 300, 300, 1000),
    }
    assert all(f.x == 700 and 300 < f.y < 2700 for f in w2.fixings)
    data = next(
        d for d in elevation_data(plan, contours, elec, wiring, {}) if d["key"] == "elevation:r.w2"
    )
    assert [c.get("x1") for c in data["chases"]].count(1000) == 1
    assert next(c for c in data["cables"] if "x1" in c)["x1"] == 1000


def test_turn_radii_bundle_inner_first_by_turn_side() -> None:
    """Cables turning at one corner bend as a bundle: the inner lane (nearest the side the turn
    goes to) is the reference, the next ones go out; a cable without sizes keeps no radius."""
    from floorplan_engine.electrical.elevation_items import turn_radii
    from floorplan_engine.electrical.elevation_views import CableView
    from floorplan_engine.electrical.mounting import BendSize, bundle_radii

    flat = BendSize(11.5, 115.0)
    turning = [
        CableView("a", "QF1", 300.0, 300.0, 300.0, 900.0),
        CableView("b", "QF1", 300.0, 300.0, 300.0, 900.0),
        CableView("c", "QF2", 300.0, 300.0, 300.0, 900.0),
    ]
    drop = CableView("a", "QF1", 300.0, 300.0, 2700.0)
    sizes = {"a": (True, flat), "b": (True, flat), "c": (True, None)}
    out = turn_radii([drop, *turning], sizes)
    assert out[0] == drop  # the drop itself has no radius
    r_inner, r_next = bundle_radii([flat, flat])
    # Turning right: the rightmost lane (last run) is inner; "c" has no sizes
    radius = {c.run: c.radius for c in out[1:]}
    assert radius == {"a": r_next, "b": r_inner, "c": None}
    # Turning left: the leftmost lane is inner
    left = [CableView(c.run, c.group, c.x, c.y0, c.y1, 0.0) for c in turning]
    radius = {c.run: c.radius for c in turn_radii(left, sizes)}
    assert radius == {"a": r_inner, "b": r_next, "c": None}


def test_turn_radii_of_a_shared_conduit() -> None:
    """Decision 2026-12-15: the cables of one conduit (CableView.lane) turn with one radius."""
    from floorplan_engine.electrical.elevation_items import turn_radii
    from floorplan_engine.electrical.elevation_views import CableView
    from floorplan_engine.electrical.mounting import BendSize, bundle_radii

    wide, one = BendSize(32.0, 130.0), BendSize(20.0, 80.0)
    turning = [
        CableView("a", "QF1", 300.0, 300.0, 300.0, 0.0, lane="a"),
        CableView("b", "QF1", 300.0, 300.0, 300.0, 0.0, lane="a"),
        CableView("c", "QF2", 300.0, 300.0, 300.0, 0.0),
    ]
    sizes = {"a": (True, wide), "b": (True, wide), "c": (True, one)}
    inner, outer = bundle_radii([wide, one])
    radius = {c.run: c.radius for c in turn_radii(turning, sizes)}
    assert radius == {"a": inner, "b": inner, "c": outer}


def test_cables_of_one_conduit_up_the_wall_are_one_lane() -> None:
    """Decision 2026-12-15: at the panel the cables that share a conduit carry its lane, the
    fixings there count the conduits, and the viewer gets the lane."""
    plan = make_plan(WALLS)
    _, contours = validate_plan(plan)
    sockets: list[dict[str, object]] = [
        {"id": f"s{k}", "room": "r", "wall": "w3", "type": "socket", "offset": 400 + 900 * k}
        | {"height": 300, "group": f"QF{k + 1}"}
        for k in range(3)
    ]
    elec = _elec(sockets).model_copy(update={"conduit": "walls", "route": "ceiling"})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (board, *_) = source_conduits(wiring, "walls")
    walls = wall_elevations(plan, contours, elec, wiring)
    assert len(board.runs) == 3
    wall = next(e for e in walls if e.board is not None)
    up = [c for c in wall.cables if c.run in board.runs and c.x == 2000]
    assert len(up) == 3 and {c.line for c in up} == {board.runs[0]}
    assert {f.count for f in wall.fixings if f.x == 2000} == {1}
    data = elevation_data(plan, contours, elec, wiring, {})
    lanes = [c["lane"] for d in data for c in d.get("cables", ()) if "lane" in c]
    assert lanes == [f"wire:{board.runs[0]}"] * 3


def test_thermostat_on_an_elevation_is_a_square_with_a_dial() -> None:
    """On a wall elevation a floor heating controller is neither a socket (circle) nor a switch
    (plain square): a square with a round dial inside."""
    from ezdxf.entities.lwpolyline import LWPolyline
    from ezdxf.filemanagement import new as ezdxf_new

    from floorplan_engine.model.geometry import Vec

    plan = make_plan(WALLS)
    _, contours = validate_plan(plan)
    wall = {"room": "r", "wall": "w2", "height": 1500, "group": "QF1"}

    def shapes(kind: str) -> tuple[int, int]:
        elec = _elec([{"id": "p1", "type": kind, "offset": 1000, **wall}])
        (e,) = [x for x in wall_elevations(plan, contours, elec, None) if x.wall == "w2"]
        doc = ezdxf_new()
        psp = doc.paperspace()
        elevation_panel(e, 50, "ru").draw(psp, Vec(0, 0))
        closed = [
            p
            for p in psp.query("LWPOLYLINE")
            if isinstance(p, LWPolyline) and p.closed and len(p) == 4
        ]
        return len(closed), len(psp.query("CIRCLE"))

    switch, socket, thermostat = shapes("switch"), shapes("socket"), shapes("thermostat")
    assert thermostat[0] == switch[0] and thermostat[1] == switch[1] + 1
    assert thermostat[0] > socket[0]
    data = wall_elevations(plan, contours, _elec([{"id": "p1", "type": "thermostat",
                                                   "offset": 1000, **wall}]), None)  # fmt: skip
    assert [p.type.value for e in data for p in e.points] == ["thermostat"]


# Left side of the room in two parts with no corner between them (turn 180): 3000 + 1000
SPLIT = [
    {"length": 3000, "turn": 180},
    {"length": 1000},
    {"length": 4000},
    {"length": 4000},
    {"length": 4000},
]


def test_surfaces_join_walls_without_a_corner() -> None:
    from floorplan_engine.model.wall_names import surfaces

    plan = make_plan(SPLIT)
    assert surfaces(plan.rooms[0]) == [[0, 1], [2], [3], [4]]
    # The walk starts mid-plane: the last wall and the first are one surface
    wrapped = make_plan([SPLIT[1], *SPLIT[2:], SPLIT[0]])
    assert surfaces(wrapped.rooms[0]) == [[1], [2], [3], [4, 0]]


def test_two_parts_in_one_plane_are_one_elevation() -> None:
    """Items of the second part move along by the length of the first; a corner splits walls."""
    plan = make_plan(SPLIT, [{"wall": "w2", "type": "door", "offset": 100, "width": 800}])
    _, contours = validate_plan(plan)
    sock = {"room": "r", "type": "socket", "group": "QF1", "height": 300}
    elec = _elec(
        [
            {"id": "s1", "wall": "w1", "offset": 1000, **sock},
            {"id": "s2", "wall": "w2", "offset": 500, **sock},
            {"id": "s3", "wall": "w3", "offset": 500, **sock},
        ]
    )
    walls = {e.key: e for e in wall_elevations(plan, contours, elec, None)}
    assert set(walls) == {"r.w1", "r.w3"}
    left = walls["r.w1"]
    assert (left.parts, left.length) == (("w1", "w2"), 4000)
    assert [(p.id, p.x) for p in left.points] == [("s1", 1000), ("s2", 3500)]
    assert left.board is not None and left.board.x == 2000
    (door,) = left.openings
    assert (door.x0, door.x1) == (3100, 3900)
    assert left.name is not None and (left.name.code, left.name.text) == (
        "1.A–B",
        "наружная, дверь",
    )
    assert walls["r.w3"].parts == ("w3",)

    data = {e["key"]: e for e in elevation_data(plan, contours, elec, None, {})}
    face = data["elevation:r.w1"]["face"]
    assert face[0][1] == 0 and face[1][1] == 4000  # the whole plane, both parts
    assert data["elevation:r.w1"]["right"]["key"] == "elevation:r.w3"
    assert data["elevation:r.w3"]["left"]["key"] == "elevation:r.w1"
    assert data["elevation:r.w3"]["left"]["length"] == 4000


def test_chase_views_vertical_part_and_turn_past_an_opening() -> None:
    """A chase on the elevation is its vertical part from the route plane (a cable channel:
    between its heights) and, past an opening, the turn along the wall at the bend height."""
    from floorplan_engine.electrical.elevation_items import chase_views
    from floorplan_engine.electrical.wiring_model import Chase

    # 1700 mm with a 600 mm turn: the drop itself is 1100 mm from the ceiling
    drop = Chase("point", "r", "w1", 1000, 1700, 3, bend=(1600, 1200))
    assert [(c.x, c.y0, c.y1, c.x1, c.wide, c.low) for c in chase_views(drop, 2700)] == [
        (1000, 1600, 2700, None, True, False),
        (1000, 1200, 1200, 1600, True, False),
    ]
    rise = Chase("point", "r", "w1", 500, 300, 1, route="floor", circuit="low")
    assert [(c.x, c.y0, c.y1, c.low) for c in chase_views(rise, 2700)] == [(500, 0, 300, True)]
    channel = Chase("channel", "r", "w1", 500, 800, 2, span=(300, 1100))
    assert [(c.y0, c.y1, c.x1) for c in chase_views(channel, 2700)] == [(300, 1100, None)]
    # Up from the floor into a sconce at 1300: up to 1240, then 45° into the box (2026-12-14)
    slant = Chase("point", "r", "w1", 1060, 1240 + 60 * math.sqrt(2), 1, route="floor",
                  bend=(1000, 1300), slant=True)  # fmt: skip
    views = [(c.x, round(c.y0), round(c.y1), c.x1) for c in chase_views(slant, 2700)]
    assert views == [(1060, 0, 1240, None), (1060, 1240, 1300, 1000)]


def test_cable_between_points_on_one_vertical_is_drawn_up_the_wall() -> None:
    """Decision 2026-11-28: from the top of the lower box to the bottom of the upper one."""
    plan, contours, elec = vertical_pair()
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    jumper = next(r for r in wiring.runs if r.jump_mm > 0)
    w3 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w3")
    mine = [c for c in w3.cables if c.run == jumper.id]
    assert len(mine) == 1
    assert (mine[0].y0, mine[0].y1) == (900 + BOX_HALF_MM, 1700 - BOX_HALF_MM)


def test_elevation_cables_and_boxes_are_drawn_as_on_the_wiring_sheet() -> None:
    """Graphite (2026-12-10): a cable down the wall in the wiring ink with its line's weight and
    pattern (low voltage a short dash), not in its group colour, on its plan cable layer: the
    viewer recolours W-CABLE-* for its theme."""
    from ezdxf.filemanagement import new as ezdxf_new

    from floorplan_engine.drawing.layers import LOW_LINETYPE, WIRE_INK, new_document
    from floorplan_engine.drawing.wire_style import run_looks
    from floorplan_engine.drawing.wiring import cable_layer
    from floorplan_engine.electrical.colors import group_families
    from floorplan_engine.electrical.panel import line_classes
    from floorplan_engine.model.geometry import Vec

    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(
        [
            {**SOCKETS, "id": "s1", "offset": 1000, "height": 300},
            {"id": "d1", "room": "r", "wall": "w2", "type": "data", "offset": 2500, "height": 300},
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (e,) = [x for x in wall_elevations(plan, contours, elec, wiring) if x.wall == "w2"]
    looks = run_looks(wiring.runs, group_families(elec))
    classes = line_classes(plan, elec)
    layers = {r.id: cable_layer(r, classes) for r in wiring.runs}
    psp = new_document().layouts.new("t")
    elevation_panel(e, 50, "ru", looks, layers).draw(psp, Vec(0, 0))
    cables = [ln for ln in psp.query("LINE") if ln.dxf.true_color == WIRE_INK]
    assert cables and all(ln.dxf.layer.startswith("W-CABLE-") for ln in cables)
    assert {ln.dxf.lineweight for ln in cables} == {30, 18}
    assert any(ln.dxf.linetype == LOW_LINETYPE for ln in cables)
    bare = ezdxf_new().paperspace()
    elevation_panel(e, 50, "ru").draw(bare, Vec(0, 0))  # without looks: thin and solid
    assert all(ln.dxf.linetype == "BYLAYER" for ln in bare.query("LINE"))


def test_sconce_over_a_block_slants_in_and_the_block_takes_the_cable_at_its_edge() -> None:
    """Decision 2026-12-14: no cable but its own within LIGHT_CLEAR of a sconce. The sconce's
    drop is SLANT_MM beside its axis, away from the block under it, and goes into the box at 45°
    (the diagonal in the length); the block takes its cables at the far outer edge; the chase,
    the cable on the wall and the .epd draw the 45° piece; the rule check finds nothing."""
    from floorplan_engine.electrical.detours import SLANT_MM
    from floorplan_engine.electrical.wiring_checks import chase_violations
    from floorplan_engine.model.geometry import room_geometries

    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    light = {"room": "r", "wall": "w2", "group": "QF2"}
    elec = _elec(
        [
            {"id": "sc", "type": "sconce", "offset": 2000, "height": 1300, **light},
            {"id": "s", "offset": 2000, "height": 700, "count": 3, **SOCKETS},
            {
                "id": "k",
                "type": "switch",
                "offset": 3000,  # by the door, not under the sconce
                "height": 900,
                "controls": ["sc"],
                **light,
            },
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    run = next(r for r in wiring.runs if r.target == "sc" and r.rise_end_mm > 0)
    assert (run.end_drop, run.end_slant) == (2000 + SLANT_MM, True)
    assert run.rise_end_mm == pytest.approx(2700 - 1300 - SLANT_MM + SLANT_MM * math.sqrt(2))
    entry = dict(wiring.entries)
    assert entry["s"] == 2000 - 106.5  # the left edge of the 3-post block
    chase = next(c for c in wiring.chases if "sc" in c.targets)
    assert (chase.offset, chase.bend, chase.slant) == (2060, (2000, 1300), True)
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    piece = (2060, 1360, 1300, 2000)
    assert {(c.x, c.y0, c.y1, c.x1) for c in w2.chases} >= {(2060, 1360, 2700, None), piece}
    assert piece in {(c.x, c.y0, c.y1, c.x1) for c in w2.cables}
    assert all(c.radius is None for c in w2.cables if c.x1 is not None)
    data = next(
        d for d in elevation_data(plan, contours, elec, wiring, {}) if d["key"] == "elevation:r.w2"
    )
    assert any(c.get("x1") == 2000 and c["y1"] == 1300 != c["y0"] for c in data["cables"])
    geoms = room_geometries(plan, contours)
    assert chase_violations(geoms, elec.points, wiring) == []
    # The block's drop on the sconce axis passes behind it
    on_axis = replace(wiring, entries=tuple((p, 2000.0) for p, _ in wiring.entries))
    found = chase_violations(geoms, elec.points, on_axis)
    assert found and all("проходит за бра sc" in v.message for v in found)


def test_bedside_frames_under_sconces_are_mirror_images() -> None:
    """Decision 2026-12-14: a frame under a sconce with the light's switch at one end and the
    sockets at the other takes each at its own outer edge; the sconce's cable comes along the
    light line, from the ceiling or up from its switch past it, and goes in at 45° from above."""
    from floorplan_engine.electrical.wiring_checks import chase_violations
    from floorplan_engine.model.geometry import room_geometries

    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    light = {"room": "r", "wall": "w2", "group": "QF2"}
    elec = _elec(
        [
            {"id": "sc1", "type": "sconce", "offset": 1200, "height": 1300, **light},
            {"id": "sc2", "type": "sconce", "offset": 2800, "height": 1300, **light},
            {"id": "s1", "offset": 1200, "height": 700, "count": 2, **SOCKETS},
            {
                "id": "k1",
                "type": "switch",
                "offset": 1200,
                "height": 700,
                "controls": ["sc1", "sc2"],
                **light,
            },
            {
                "id": "k2",
                "type": "switch",
                "offset": 2800,
                "height": 700,
                "controls": ["dl"],
                **light,
            },
            {"id": "s2", "offset": 2800, "height": 700, "count": 2, **SOCKETS},
            {
                "id": "dl",
                "room": "r",
                "type": "downlight",
                "ceiling": [1500, 1500],
                "group": "QF2",
            },
        ]
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    entry = dict(wiring.entries)
    half = 1.5 * 71  # a frame of three posts
    assert (entry["s1"], entry["k1"]) == (1200 - half, 1200 + half)  # sockets out, light in
    assert (entry["k2"], entry["s2"]) == (2800 - half, 2800 + half)
    # Over its switch: up the light line past the sconce, then in at 45°
    jump = next(r for r in wiring.runs if r.jump_mm > 0 and "sc1" in (r.source, r.target))
    assert jump.jump_entry == (1200 + half, "sc1")
    assert jump.jump_mm == pytest.approx(1300 + half - 700 + half * math.sqrt(2))
    # From the ceiling: down the light line of the other frame, in at 45°
    drop = next(r for r in wiring.runs if r.target == "sc2" and r.rise_end_mm > 0)
    assert (drop.end_drop, drop.end_slant) == (2800 - half, True)
    w2 = next(e for e in wall_elevations(plan, contours, elec, wiring) if e.wall == "w2")
    slants = {(c.x, c.y0, c.y1, c.x1) for c in w2.cables if c.x1 is not None}
    assert slants == {
        (1200 + half, 1300 + half, 1300, 1200),
        (2800 - half, 1300 + half, 1300, 2800),
    }
    pieces = {(c.x, c.y0, c.y1, c.x1) for c in w2.chases if c.x1 is not None}
    assert pieces == slants
    # The light line of the right frame goes on down to its switch, past the 45° piece
    light_line = next(c for c in w2.chases if c.x == 2800 - half and c.x1 is None)
    assert (light_line.y0, light_line.y1) == (700, 2700)
    geoms = room_geometries(plan, contours)
    assert chase_violations(geoms, elec.points, wiring) == []
