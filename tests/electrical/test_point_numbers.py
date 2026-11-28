"""Point numbers and the "Points" table (point_numbers.py)."""

from __future__ import annotations

from floorplan_engine.drawing.schedules import points_table
from floorplan_engine.electrical.point_numbers import (
    block_name,
    number_points,
    point_name,
    point_rows,
    ranges,
)
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.issues import parse_model
from tests.conftest import make_plan


def test_ranges() -> None:
    assert ranges([3, 1, 2, 7]) == "1–3, 7"
    assert ranges([4, 5]) == "4, 5"
    assert ranges([9]) == "9"


def _elec() -> Electrical:
    elec, _ = parse_model(
        Electrical,
        {
            "points": [
                {"id": "c1", "type": "light", "room": "r", "ceiling": [500, 500]},
                {
                    "id": "s2",
                    "type": "socket",
                    "room": "r",
                    "wall": "w3",
                    "offset": 100,
                    "height": 300,
                },
                {
                    "id": "s1",
                    "type": "socket",
                    "room": "r",
                    "wall": "w1",
                    "offset": 900,
                    "height": 300,
                },
                {
                    "id": "s0",
                    "type": "socket",
                    "room": "r",
                    "wall": "w1",
                    "offset": 100,
                    "height": 300,
                },
                {
                    "id": "k1",
                    "type": "switch",
                    "room": "r",
                    "wall": "w1",
                    "offset": 500,
                    "height": 900,
                    "note": "коридор",
                },
            ]
        },
        "e.yaml",
    )
    assert elec is not None
    return elec


def test_numbers_follow_walls_then_ceiling() -> None:
    plan = make_plan([{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}])
    n = number_points(plan, _elec())
    assert [k for k, _ in sorted(n.items(), key=lambda kv: kv[1])] == ["s0", "k1", "s1", "s2", "c1"]


def test_same_points_share_a_row() -> None:
    plan = make_plan([{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}])
    rows = point_rows(plan, _elec())
    sockets = next(r for r in rows if r.point_ids[0] == "s0")
    assert sockets.numbers == "1, 3, 4" and sockets.height == "300" and sockets.count == 3
    switch = next(r for r in rows if r.point_ids == ("k1",))
    assert switch.name.endswith(": коридор") and switch.numbers == "2"
    table = points_table(plan, _elec())
    assert table is not None and len(table.rows) == len(rows) == 3


def test_thermostat_is_named_in_the_points_table() -> None:
    elec, _ = parse_model(
        Electrical,
        {
            "points": [
                {"id": "t1", "type": "thermostat", "room": "r", "wall": "w1", "offset": 500,
                 "height": 1500, "note": "санузел"}
            ]
        },
        "e.yaml",
    )  # fmt: skip
    assert elec is not None
    assert point_name(elec.points[0], "ru") == "Регулятор тёплого пола: санузел"
    assert block_name(elec.points[0], "uk") == "Регулятор теплої підлоги"


def test_joints_split_rows_and_add_a_column() -> None:
    """Points of one kind and height with different flush box joints (decision 2026-11-25) are
    separate rows; the "Соединение" column appears only when some point has a joint."""
    plan = make_plan([{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}])
    cells = {"s0": "Wago 3×413, глуб. ≥60"}
    rows = point_rows(plan, _elec(), cells)
    joined = next(r for r in rows if r.point_ids == ("s0",))
    assert joined.splice == cells["s0"] and joined.count == 1
    rest = next(r for r in rows if "s1" in r.point_ids)
    assert rest.splice == "" and "s0" not in rest.point_ids and len(rows) == 4
    table = points_table(plan, _elec(), cells)
    assert table is not None and table.columns[-1].title == "Соединение"
    assert [row[-1] for row in table.rows] == [r.splice for r in rows]
    plain = points_table(plan, _elec())
    assert plain is not None and len(plain.columns) == 4


def test_fan_is_named_in_the_points_table() -> None:
    elec, _ = parse_model(
        Electrical,
        {
            "points": [
                {"id": "f1", "type": "fan", "room": "r", "wall": "w1", "offset": 500,
                 "height": 2400, "note": "витяжка"}
            ]
        },
        "e.yaml",
    )  # fmt: skip
    assert elec is not None
    assert point_name(elec.points[0], "ru") == "Вывод под вентиляцию: витяжка"
    assert block_name(elec.points[0], "uk") == "Вивід під вентиляцію"
