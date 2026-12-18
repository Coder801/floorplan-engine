"""Mounting rules on the finished wiring (decision 2026-11-27): each rule passes on what the build
gives and catches the same wiring broken by hand."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_checks import (
    apart_violations,
    box_violations,
    chase_violations,
    hole_violations,
    wall_violations,
    wet_violations,
    wiring_violations,
)
from floorplan_engine.electrical.wiring_model import Run, Wiring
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


def test_the_built_wiring_obeys_every_rule() -> None:
    plan = make_plan(RECT, [DOOR])
    contours, wiring = _built(plan, base_elec())
    assert wiring.runs and wiring.boxes
    assert wiring_violations(plan, contours, base_elec(), wiring) == []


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
    """Decision 2026-11-11: a drillable partition only where a hole is recorded."""
    plan = two_rooms_with_door()
    contours, wiring = _built(plan, _beyond())
    geoms = room_geometries(plan, contours)
    assert [h.passage[:5] for h in wiring.holes] == ["wall:"]
    assert hole_violations(geoms, wiring) == []
    (v,) = hole_violations(geoms, replace(wiring, holes=()))
    assert v.rule == "hole" and "перегородку" in v.message


def test_ceiling_route_past_a_door_needs_its_hole() -> None:
    """On the ceiling a door lower than the ceiling is a hole above it (decision 2026-11-23)."""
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
    """Decision 2026-11-13: internet and TV no closer than APART beside power, across it at 90°."""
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
    """Decision 2026-12-15: up to 150 mm of a line beside power is not a violation."""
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
    """Decision 2026-12-11: the build puts the bathroom's box outside, by its door; the same box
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
