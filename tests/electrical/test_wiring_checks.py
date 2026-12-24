"""Mounting rules on the finished wiring: each rule passes on what the build
gives and catches the same wiring broken by hand."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from shapely.geometry import box as shapely_box

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_checks import (
    across_violations,
    apart_violations,
    box_violations,
    chase_violations,
    hole_violations,
    hook_findings,
    jog_findings,
    jog_warnings,
    over_findings,
    shape_warnings,
    wall_violations,
    wet_violations,
    wiring_violations,
)
from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
from floorplan_engine.model.geometry import Contour, Vec, room_geometries
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_flat, make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec, two_rooms_with_door


def _built(plan: Plan, elec: Electrical) -> tuple[dict[str, Contour], Wiring]:
    issues, contours = validate_plan(plan)
    assert not issues
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return contours, wiring


def _beyond() -> Electrical:
    """Panel in room a and a socket in b facing it (y 300), away from the door at y 1200…2000."""
    socket = {"id": "s1", "room": "b", "type": "socket", "wall": "w3", "offset": 2700}
    return Electrical.model_validate(
        {
            "points": [{**socket, "height": 300, "group": "QF1"}],
            "board": {"room": "a", "wall": "w1", "offset": 300, "height": 1700},
        }
    )


@pytest.mark.parametrize("path", ["right", "axes"])
def test_the_built_wiring_obeys_every_rule(path: str) -> None:
    plan = make_plan(RECT, [DOOR])
    elec = base_elec().model_copy(update={"path": path})
    contours, wiring = _built(plan, elec)
    assert wiring.runs and wiring.boxes
    assert bool(wiring.laned) == (path == "axes")
    assert wiring_violations(plan, contours, elec, wiring) == []


@pytest.mark.parametrize("partition", [{"bearing": True}, {"thickness": 400}])
def test_route_through_a_bearing_or_thick_wall_body(partition: dict[str, Any]) -> None:
    """The build goes through the door; the same line forced straight through the wall is caught."""
    plan = two_rooms_with_door(**partition)
    contours, wiring = _built(plan, _beyond())
    geoms = room_geometries(plan, contours)
    assert wall_violations(geoms, wiring) == []
    (run,) = wiring.runs
    straight = (run.path[0], Vec(run.path[0].x, 300), Vec(run.path[-1].x, 300), run.path[-1])
    broken = replace(wiring, runs=(replace(run, path=straight),))
    (v,) = wall_violations(geoms, broken)
    assert v.rule == "wall" and v.id == run.id
    why = "несущую" if "bearing" in partition else "толстую"
    assert why in v.message and "не через проём" in v.message


def test_route_out_through_an_outer_wall() -> None:
    plan = make_plan(RECT, [DOOR])
    contours, wiring = _built(plan, base_elec())
    run = wiring.runs[0]
    out = (run.path[0], Vec(-1000, run.path[0].y), Vec(-1000, run.path[-1].y), run.path[-1])
    broken = replace(wiring, runs=(replace(run, path=out), *wiring.runs[1:]))
    found = wall_violations(room_geometries(plan, contours), broken)
    assert found and {v.id for v in found} == {run.id}
    assert "наружную" in found[0].message


def test_partition_crossing_needs_its_hole() -> None:
    """A drillable partition only where a hole is recorded."""
    plan = two_rooms_with_door()
    contours, wiring = _built(plan, _beyond())
    geoms = room_geometries(plan, contours)
    assert [h.passage[:5] for h in wiring.holes] == ["wall:"]
    assert hole_violations(geoms, wiring) == []
    (v,) = hole_violations(geoms, replace(wiring, holes=()))
    assert v.rule == "hole" and "перегородку" in v.message


def test_ceiling_route_past_a_door_needs_its_hole() -> None:
    """On the ceiling a door lower than the ceiling is a hole above it."""
    plan = two_rooms_with_door()
    pts = [
        {"id": "s1", "room": "b", "type": "socket", "wall": "w3", "offset": 1600,
         "height": 300, "group": "QF1"}
    ]  # fmt: skip
    board = {"room": "a", "wall": "w1", "offset": 1600, "height": 1700}  # facing the door
    contours, wiring = _built(plan, Electrical.model_validate({"points": pts, "board": board}))
    geoms = room_geometries(plan, contours)
    assert [h.passage for h in wiring.holes] == ["a_door_1"]
    assert hole_violations(geoms, wiring) == []
    (v,) = hole_violations(geoms, replace(wiring, holes=()))
    assert "над проёмом a_door_1" in v.message


def test_box_on_a_foreign_line() -> None:
    plan = make_plan(RECT, [DOOR])
    _, wiring = _built(plan, base_elec().model_copy(update={"path": "right"}))
    assert box_violations(wiring) == []
    box = wiring.boxes[0]
    k, other = next(
        (k, r)
        for k, r in enumerate(wiring.runs)
        if r.route == box.route and box.id not in (r.source, r.target) and r.source == "board"
    )
    at = box.anchor.pos
    over = (other.path[0], Vec(other.path[0].x, at.y), Vec(at.x + 600, at.y), other.path[-1])
    runs = list(wiring.runs)
    runs[k] = replace(other, path=over)
    (v,) = box_violations(replace(wiring, runs=tuple(runs)))
    assert v.rule == "box" and v.id == box.id and other.id in v.message


def _line(rid: str, circuit: str, *pts: tuple[float, float], led: bool = False) -> Run:
    path = tuple(Vec(x, y) for x, y in pts)
    return Run(rid, "QF1", "m", False, "x", rid, path, 0.0, 0.0, 0.0, 0.0,
               circuit=circuit, led=led)  # type: ignore[arg-type]  # fmt: skip


POWER = _line("p", "power", (0, 1000), (3000, 1000))


@pytest.mark.parametrize(
    ("low", "rule"),
    [
        (((500, 1300), (2500, 1300)), None),  # APART and more beside the power line
        (((500, 1100), (2500, 1100)), "ближе 150 мм"),  # 100 mm beside it
        (((1500, 0), (1500, 2000)), None),  # across at 90°
        (((500, 500), (2500, 1500)), "под углом 27°"),  # across, slanted
    ],
)
def test_low_voltage_apart_from_power(
    low: tuple[tuple[float, float], ...], rule: str | None
) -> None:
    """Internet and TV no closer than APART beside power, across it at 90°."""
    wiring = Wiring(2700.0, False, (), (POWER, _line("d", "low", *low)))
    found = apart_violations(wiring)
    assert [v.message for v in found if rule is not None and rule in v.message] == [
        v.message for v in found
    ]
    assert bool(found) == (rule is not None)
    assert apart_violations(wiring, any_angle=True) == []  # the shortest path does not keep apart


def test_low_voltage_rule_skips_led_lines_and_the_own_ends() -> None:
    """A 12 V LED line lies with power; the approach to its own point may run beside power."""
    led = _line("led", "low", (500, 1100), (2500, 1100), led=True)
    end = _line("d", "low", (500, 1600), (2700, 1600), (2700, 1100), (2900, 1100))
    assert apart_violations(Wiring(2700.0, False, (), (POWER, led, end))) == []


@pytest.mark.parametrize(("beside", "allowed"), [(100, True), (150, True), (200, False)])
def test_low_voltage_may_run_a_short_stretch_beside_power(beside: int, allowed: bool) -> None:
    """Up to 150 mm of a line beside power is not a violation."""
    x = 1500
    dip = ((500, 1600), (x, 1600), (x, 1100), (x + beside, 1100), (x + beside, 1600), (2900, 1600))
    found = apart_violations(Wiring(2700.0, False, (), (POWER, _line("d", "low", *dip))))
    assert (found == []) == allowed


def _windowed() -> tuple[Plan, dict[str, Contour], Electrical, Wiring]:
    """A socket under a window on w3: the drop goes down beside it (detours.py)."""
    window = {"wall": "w3", "type": "window", "offset": 1000, "width": 1000, "sill": 900}
    plan = make_plan(RECT, [DOOR, window])
    elec = Electrical.model_validate(
        {
            "points": [
                {
                    "id": "s1",
                    "room": "r",
                    "type": "socket",
                    "wall": "w3",
                    "offset": 1500,
                    "height": 300,
                    "group": "QF1",
                }
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
        }
    )
    contours, wiring = _built(plan, elec)
    return plan, contours, elec, wiring


def test_drop_beside_a_window_reaches_the_point() -> None:
    plan, contours, elec, wiring = _windowed()
    geoms = room_geometries(plan, contours)
    (run,) = wiring.runs
    assert run.end_drop is not None  # beside the window, not through it
    assert chase_violations(geoms, elec.points, wiring) == []
    # Straight above the point, through the window (with the rise of the turn beside it)
    straight = replace(wiring, runs=(replace(run, end_drop=None),))
    found = chase_violations(geoms, elec.points, straight)
    assert {v.rule for v in found} == {"chase"}
    assert any("проходит через проём o2" in v.message for v in found)
    short = replace(run, rise_end_mm=run.rise_end_mm - 100)
    (v,) = chase_violations(geoms, elec.points, replace(wiring, runs=(short,)))
    assert "спуск к s1" in v.message and "до точки на высоте 300 мм" in v.message


def test_wet_rule_box_inside_a_wet_room_with_a_door() -> None:
    """The build puts the bathroom's box outside, by its door; the same box
    moved inside is a violation, and inside a wet room without a door into a dry room it is not."""
    plan = make_flat()
    socket = {"id": "s1", "room": "bath", "type": "socket", "wall": "w1", "offset": 1000,
              "height": 1100, "group": "QF1"}  # fmt: skip
    elec = Electrical.model_validate(
        {
            "points": [socket, {**socket, "id": "s2", "wall": "w2"}],
            "board": {"room": "kitchen", "wall": "w3", "offset": 1250, "height": 1700},
        }
    )
    contours, wiring = _built(plan, elec)
    geoms = room_geometries(plan, contours)
    assert wiring.boxes and wet_violations(geoms, wiring) == []
    inside = replace(wiring, boxes=tuple(replace(b, room="bath") for b in wiring.boxes))
    found = wet_violations(geoms, inside)
    assert [v.rule for v in found] == ["wet"] * len(wiring.boxes)
    assert "kitchen" in found[0].message
    data = plan.model_dump()
    data["rooms"][1]["wet"] = True  # the kitchen is wet too: no dry room to go to
    wet_flat = Plan.model_validate(data)
    assert wet_violations(room_geometries(wet_flat, contours), inside) == []


ROOM = shapely_box(0, 0, 4000, 3000)
# To a socket at x=2965 on the top wall by the 2950 grid column: a 15 mm jog 200 mm from the wall
JOG = ((300, 1500), (2950, 1500), (2950, 2800), (2965, 2800), (2965, 3000))


def test_jog_at_an_end_the_build_could_slide_back() -> None:
    """A jog next to the end piece with nothing holding it is a violation."""
    (v,) = jog_findings(Wiring(2700.0, False, (), (_line("w", "power", *JOG),), free=ROOM))
    assert (v.rule, v.id, v.warning) == ("jog", "w", False)
    assert "ступенька 15 мм" in v.message and "увести назад" in v.message
    straight = _line("w", "power", (300, 1500), (2965, 1500), (2965, 3000))
    assert jog_findings(Wiring(2700.0, False, (), (straight,), free=ROOM)) == []
    # The same jog at the start of the route
    back = _line("w", "power", *reversed(JOG))
    assert [v.warning for v in jog_findings(Wiring(2700.0, False, (), (back,), free=ROOM))] == [
        False
    ]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"lanes": ((Vec(2950, 0), Vec(2950, 3000)),)}, "линия оси"),  # the build keeps lanes
        ({"runs": (_line("o", "power", (2950, 2900), (2950, 1000)),)}, "общий участок с o"),
        ({"free": ROOM.difference(shapely_box(3000, 2500, 3200, 3000))}, "стена ближе"),
    ],
)
def test_jog_held_at_an_end_is_a_warning(change: dict[str, Any], why: str) -> None:
    """A jog the build may not slide (a lane line, a bundle, a wall) is listed, not a violation."""
    runs = (_line("w", "power", *JOG), *change.get("runs", ()))
    rest = {k: v for k, v in change.items() if k != "runs"}
    wiring = replace(Wiring(2700.0, False, (), runs, free=ROOM), **rest)
    (v,) = jog_findings(wiring)
    assert v.warning and why in v.message
    assert jog_warnings(wiring) == [v]


def test_low_voltage_jog_held_by_power_beside() -> None:
    """Internet and TV do not slide onto a line closer than APART to power, past its ends too."""
    power = _line("p", "power", (2990, 1000), (2990, 2600))
    wiring = Wiring(2700.0, False, (), (_line("d", "low", *JOG), power), free=ROOM)
    (v,) = jog_findings(wiring)
    assert v.warning and "рядом силовая" in v.message


def test_jog_in_the_middle_of_a_route_is_a_warning() -> None:
    """Two lanes or grid columns a few cm apart mid-route: not removed yet, only listed."""
    mid = ((300, 1000), (300, 1500), (1000, 1500), (1000, 1540), (2000, 1540), (2000, 3000))
    (v,) = jog_findings(Wiring(2700.0, False, (), (_line("w", "power", *mid),), free=ROOM))
    assert v.warning and "в середине трассы" in v.message


# A line along the room axes: its piece at y = 1450 continues the lane y = 1531 through an 81 mm
# step
LANE = (Vec(0, 1531), Vec(4000, 1531))
OFF = ((300, 600), (300, 1450), (1000, 1450), (1000, 1531), (3000, 1531), (3000, 2500))


def _laned(*runs: Run, free: Any = ROOM) -> Wiring:
    return Wiring(2700.0, False, (), runs, free=free, lanes=(LANE,), laned=frozenset({"w"}))


def test_jog_off_a_lane_the_build_could_align_is_a_violation() -> None:
    """Mid-route, a piece off the lanes continuing a lane piece that could go
    onto the lane's line (axes.align_path) is a violation."""
    (v,) = jog_findings(_laned(_line("w", "power", *OFF)))
    assert (v.rule, v.warning) == ("jog", False)
    assert "перенести на линию оси" in v.message
    # Not a line along the axes (to a ceiling light): only listed
    (w,) = jog_findings(replace(_laned(_line("w", "power", *OFF)), laned=frozenset()))
    assert w.warning and "не идёт по осям" in w.message


@pytest.mark.parametrize(
    ("free", "data", "why"),
    [
        (ROOM.difference(shapely_box(500, 1500, 900, 1700)), None, "стена ближе"),
        (ROOM, _line("d", "low", (300, 1650), (1200, 1650)), "слаботочная ближе"),
    ],
)
def test_jog_off_a_lane_held_is_a_warning(free: Any, data: Run | None, why: str) -> None:
    """A move a wall blocks, or one that would lie along internet or TV, keeps the step: listed."""
    runs = (_line("w", "power", *OFF), *([] if data is None else [data]))
    (v,) = jog_findings(_laned(*runs, free=free))
    assert v.warning and "в середине трассы" in v.message and why in v.message


# Two ceiling lights at y=2130 joined on the grid row 2150: a 20 mm hook at each light
BRACKET = ((1010, 2130), (1010, 2150), (3260, 2150), (3260, 2130))
# From the side into a light at (2965, 2130): past its line by 20 mm and back
HOOK = ((300, 1000), (300, 2150), (2965, 2150), (2965, 2130))


def test_hook_the_build_could_take_off() -> None:
    """A hook at an end with nothing holding it is a violation, a bracket
    between two lights on one line has one at each end."""
    bracket = Wiring(2700.0, False, (), (_line("w", "power", *BRACKET),), free=ROOM)
    assert [(v.rule, v.warning) for v in hook_findings(bracket)] == [("hook", False)] * 2
    (v,) = hook_findings(Wiring(2700.0, False, (), (_line("w", "power", *HOOK),), free=ROOM))
    assert not v.warning and "крючок 20 мм у (2965, 2130)" in v.message
    straight = _line("w", "power", (300, 1000), (300, 2130), (2965, 2130))
    assert hook_findings(Wiring(2700.0, False, (), (straight,), free=ROOM)) == []
    assert jog_findings(Wiring(2700.0, False, (), (_line("w", "power", *HOOK),), free=ROOM)) == []


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"lanes": ((Vec(0, 2150), Vec(4000, 2150)),)}, "линии оси"),
        ({"free": ROOM.difference(shapely_box(2000, 1900, 2100, 1990))}, "стена ближе"),
        ({"runs": (_line("p", "power", (500, 2200), (3500, 2200)),), "low": True}, "силовая"),
    ],
)
def test_hook_held_is_a_warning(change: dict[str, Any], why: str) -> None:
    """A hook the build may not take off (a lane line, a wall within CLEARANCE of the point's
    line — the approach to a wall point —, power beside internet or TV) is listed only."""
    run = _line("w", "low" if change.get("low") else "power", *HOOK)
    rest = {k: v for k, v in change.items() if k not in ("runs", "low")}
    wiring = replace(Wiring(2700.0, False, (), (run, *change.get("runs", ())), free=ROOM), **rest)
    (v,) = hook_findings(wiring)
    assert v.rule == "hook" and v.warning and why in v.message
    assert v in shape_warnings(wiring)


def test_hook_after_a_box_lead_is_a_warning() -> None:
    """The piece out of a box is its lead (box_leads.one_side): the build keeps it, and so the
    hook at the light after it."""
    lead = replace(
        _line("w", "power", (1010, 2000), (1010, 2150), (3260, 2150), (3260, 2130)),
        source="box_1",
    )
    box = JunctionBox("box_1", "К1", "r", "QF1", Anchor(Vec(1010, 2000), None, None, 0.0))
    (v,) = hook_findings(Wiring(2700.0, False, (box,), (lead,), free=ROOM))
    assert v.warning and "вывода коробки" in v.message
    # The lead itself away from the wall the point is on, then back towards it
    back = replace(_line("w", "power", (1010, 2000), (910, 2000), (910, 2500), (3940, 2500)),
                   source="box_1")  # fmt: skip
    (w,) = hook_findings(Wiring(2700.0, False, (box,), (back,), free=ROOM))
    assert w.warning and "вывод коробки" in w.message


# A light "l1" at (2000, 1500) fed from the panel; a line "w" of another group across the room
LIGHT = _line("l1", "power", (300, 300), (2000, 300), (2000, 1500))
ACROSS = ((300, 1500), (3700, 1500))


def _over(*runs: Run, free: Any = ROOM) -> Wiring:
    return Wiring(2700.0, False, (), (LIGHT, *runs), free=free)


def test_line_over_a_foreign_light_is_a_violation() -> None:
    """A ceiling line runs over a light that is not its own end, and a step
    aside is clear of walls: a violation; the light's own line and a line a step away pass."""
    (v,) = over_findings({"l1"}, _over(_line("w", "power", *ACROSS)))
    assert (v.rule, v.id, v.warning) == ("over", "w", False)
    assert "над l1 (2000, 1500)" in v.message and "обойти" in v.message
    aside = _line("w", "power", (300, 1600), (3700, 1600))
    assert over_findings({"l1"}, _over(aside)) == []
    # Not a ceiling point (no id among the ceiling ones) or the line on the floor
    assert over_findings(set(), _over(_line("w", "power", *ACROSS))) == []
    floor = replace(_line("w", "power", *ACROSS), route="floor")
    assert over_findings({"l1"}, _over(floor)) == []


def test_line_over_a_light_in_a_daisy_chain_end_is_not_counted() -> None:
    """A chain line from the light to the next one starts at it: its own end, not over it."""
    chain = replace(_line("c", "power", (2000, 1500), (3000, 1500)), source="l1")
    assert over_findings({"l1"}, _over(chain)) == []


@pytest.mark.parametrize(
    ("free", "extra", "why"),
    [
        (shapely_box(0, 1300, 4000, 1700) | shapely_box(1900, 0, 2100, 1700), (), "стена ближе"),
        (ROOM, ("l2", (2000, 1600), "l3", (2000, 1400)), "другие потолочные точки"),
    ],
)
def test_line_over_a_light_held_is_a_warning(free: Any, extra: tuple[Any, ...], why: str) -> None:
    """A corridor too narrow for a step aside, or other lights on both sides: listed only."""
    others = [
        replace(_line(extra[k], "power", (300, 300), extra[k + 1]), target=extra[k])
        for k in range(0, len(extra), 2)
    ]
    wiring = _over(_line("w", "power", *ACROSS), *others, free=free)
    found = [v for v in over_findings({"l1", *extra[::2]}, wiring) if v.id == "w"]
    assert found and all(v.warning and why in v.message for v in found)


def test_route_along_a_partition_inside_it() -> None:
    """Through a wall only straight across: the line forced to run along the partition inside it
    is caught."""
    plan = two_rooms_with_door()
    contours, wiring = _built(plan, _beyond())
    geoms = room_geometries(plan, contours)
    assert across_violations(geoms, wiring) == []
    (run,) = wiring.runs
    along = (run.path[0], Vec(3050, 300), Vec(3050, 900), Vec(6040, 900), run.path[-1])
    (v,) = across_violations(geoms, replace(wiring, runs=(replace(run, path=along),)))
    assert v.rule == "across" and v.id == run.id and "только поперёк" in v.message
