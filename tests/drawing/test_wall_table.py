"""The table of points beside a wall elevation (drawing/wall_table.py): a row
per point left to right, the axis of its own posts, its group and the cable of its line."""

from __future__ import annotations

from dataclasses import replace

from floorplan_engine.drawing.wall_table import point_rows, points_table, wall_links
from floorplan_engine.electrical.elevation_views import WallElevation
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_elevations import DOOR, WALLS, _elec


def _setup() -> tuple[WallElevation, Electrical, Wiring]:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    wall = {"room": "r", "wall": "w2"}
    elec = _elec(
        [
            {**wall, "id": "s2", "type": "socket", "offset": 2500, "height": 300, "count": 2,
             "group": "QF3"},
            {**wall, "id": "k1", "type": "switch", "offset": 1000, "height": 900, "group": "QF1"},
            {**wall, "id": "s1", "type": "socket", "offset": 1000, "height": 300, "group": "QF2",
             "note": "тумба"},
        ]
    )  # fmt: skip
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (e,) = [x for x in wall_elevations(plan, contours, elec, wiring) if x.wall == "w2"]
    return e, elec, wiring


def test_rows_left_to_right_with_group_and_cable() -> None:
    e, elec, wiring = _setup()
    links = wall_links(elec, wiring, "ru")
    rows = point_rows(e, links)
    assert [(r.what, round(r.x), round(r.y), r.group) for r in rows] == [
        ("Розетка: тумба", 1000, 300, "QF2"),
        ("Выключатель", 1000, 900, "QF1"),
        ("Розетка 2-постовая", 2500, 300, "QF3"),
    ]
    assert [r.cable for r in rows] == ["3×2,5", "3×1,5", "3×2,5"]


def test_table_columns_and_title() -> None:
    e, elec, wiring = _setup()
    links = wall_links(elec, wiring, "ru")
    table = points_table(e, links, "ru")
    assert table is not None
    assert table.title == "Точки — Комната, стена 1.B"
    assert [c.title for c in table.columns] == [
        "№", "Что", "От угла, мм", "Высота, мм", "Группа", "Кабель",
    ]  # fmt: skip
    assert len(table.rows) == 3


def test_a_point_without_a_line_and_a_wall_without_points() -> None:
    e, elec, _ = _setup()
    links = wall_links(elec, None, "uk")
    assert {r.cable for r in point_rows(e, links)} == {"—"}
    assert points_table(replace(e, points=()), links, "uk") is None
