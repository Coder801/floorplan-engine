from __future__ import annotations

from typing import Any

from floorplan_engine.electrical.general_notes import general_notes
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.model.schema import Electrical
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec, wall_point


def _elec(**update: Any) -> Electrical:
    data = base_elec().model_dump(by_alias=True, exclude_unset=True)
    return Electrical.model_validate(data | update)


def test_notes_are_built_from_the_model() -> None:
    """Units, the default ceiling marked, heights the points use, cable types the code chose
    marked *, RCD by purpose, the sheets the set has and the norms line."""
    plan = make_plan(RECT, [DOOR])
    elec = base_elec()
    lines = general_notes(plan, elec, build_panel(plan, elec), points_sheet=True)
    assert lines == [
        "Размеры — в мм; высоты — от уровня чистого пола",
        "Высота потолка — 2700 мм (по умолчанию)",
        "Высота установки: розеток — 300 мм, выключателей — 900 мм; у каждой точки — «h=…» на "
        "листе «Электрика» и на листе «Точки»",
        "Кабель: освещение — 3x1.5*; розетки — 3x2.5* "
        "(* марки нет в проекте — принята по типу точек)",
        "Через УЗО или дифавтомат 30 мА: розетки",
        "Схема щита, автоматы и защита групп — лист «Щит»",
        "Монтаж — по ДБН В.2.5-23:2010 и ПУЭ",
    ]


def test_notes_take_model_cables_heights_and_language() -> None:
    """Cable types from the model are not marked, low-voltage cables without a group are listed;
    heights are a range; no panel and no "Points" sheet, no references to them; Ukrainian."""
    plan = make_plan(RECT, [DOOR]).model_copy(update={"language": "uk", "ceiling_height": 2600})
    points = [*base_elec().model_dump(by_alias=True)["points"]]
    points.append(wall_point("s4", "socket", "w3", 1500, 1100, "QF3"))
    cables = [
        {"id": "c1", "from": "board", "to": ["l1", "l2", "k1"], "group": "QF1", "cable": "3x1.5"},
        {"id": "c2", "from": "board", "to": ["s1"], "group": "QF2", "cable": "3x2.5"},
        {"id": "c3", "from": "board", "to": ["s2", "s3", "s4"], "group": "QF3", "cable": "3x2.5"},
        {"id": "c4", "from": "board", "to": ["d1"], "cable": "UTP cat.6"},
    ]
    elec = _elec(points=points, cables=cables)
    lines = general_notes(plan, elec, None, points_sheet=False)
    assert lines[1] == "Висота стелі — 2600 мм"
    assert lines[2] == (
        "Висота встановлення: розеток — 300–1100 мм, вимикачів — 900 мм; для кожної точки — "
        "«h=…» на аркуші «Електрика»"
    )
    assert lines[3] == "Кабель: слабкострумові лінії — UTP cat.6"  # no panel: groups unknown
    assert lines[-1] == "Монтаж — згідно з ДБН В.2.5-23:2010 і ПУЕ"
    assert not any("«Точки»" in line or "«Щит»" in line for line in lines)
    marks = general_notes(plan, elec, build_panel(plan, elec), points_sheet=False)[3]
    assert marks == (
        "Кабель: освітлення — 3x1.5; розетки — 3x2.5; слабкострумові лінії — UTP cat.6"
    )


def test_rcd_lists_the_groups_of_a_partly_protected_purpose() -> None:
    """A light group with an RCD from the model, another without: the purpose names its group."""
    plan = make_plan(RECT, [DOOR])
    points = [*base_elec().model_dump(by_alias=True)["points"]]
    points.append(
        {"id": "l3", "room": "r", "type": "downlight", "ceiling": [2000, 3000], "group": "QF4"}
    )
    elec = _elec(points=points, groups={"QF4": {"rcd": "10 мА"}})
    lines = general_notes(plan, elec, build_panel(plan, elec), points_sheet=True)
    assert "Через УЗО или дифавтомат 10 мА: освещение (QF4)" in lines
