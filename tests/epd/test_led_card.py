"""Card of an LED strip (epd/led_card.py): class, length, power and current, feed, supply,
cable and the voltage drop over the chain, in either led_supply mode."""

from __future__ import annotations

from typing import Any

from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.epd.electrical_cards import electrical_cards
from floorplan_engine.epd.led_card import strip_cards
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan

RECT = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]


def _pt(pid: str, kind: str, offset: float, height: float, **extra: Any) -> dict[str, Any]:
    return {"id": pid, "room": "r", "type": kind, "wall": "w3", "offset": offset,
            "height": height, "group": "QF1", **extra}  # fmt: skip


def _elec(supply: str, **strip: Any) -> Electrical:
    return Electrical.model_validate(
        {
            "points": [
                _pt("sw", "switch", 300, 900, controls=["o1"]),
                _pt("o1", "led_output", 500, 2000),
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
            "led_supply": supply,
            "led_strips": [
                {"id": "s1", "room": "r", "wall": "w3", "start": 1000, "end": 2620, **strip}
            ],
        }
    )


def _rows(supply: str, **strip: Any) -> dict[str, str]:
    plan = make_plan(RECT)
    elec = _elec(supply, **strip)
    _, contours = validate_plan(plan)
    wiring = box_wiring(plan, contours, elec)
    info = electrical_cards(plan, elec, wiring)["led_strip:s1"]
    return dict(info.rows)


def test_card_at_the_strip_shows_the_whole_chain() -> None:
    rows = _rows("room")
    assert rows["Лента"] == "COB 24 В, 10 Вт/м (допущение)"
    assert rows["Длина / мощность / ток"] == "1,62 м · 16,2 Вт · 0,67 А"
    assert rows["Питание"] == "вывод № 2 · группа QF1 · выключатель № 1"
    assert rows["Блок питания"] == "35 Вт, 24 В · у ленты (в мебели, нише или люке) · загрузка 46 %"
    assert rows["Кабель к ленте"] == "2×0,75 · 0,5 м"  # from the output at 500 to 1000
    assert rows["Падение напряжения"].endswith("кабель 0,1 %, лента 0,3 %")
    assert rows["Подача"] == "с одного конца — ближнего к выводу (у начала стены)"
    assert rows["Профиль"] == "алюминиевый, 1,62 м"


def test_card_in_the_panel_mode_and_from_the_source() -> None:
    rows = _rows("board", kind="cob_24_15", w_per_m=12)
    assert rows["Лента"] == "COB 24 В, 12 Вт/м"  # numbers from the source: no assumption
    assert rows["Блок питания"].startswith("30 Вт, 24 В · в щите блоков LED")
    assert rows["Кабель к ленте"].startswith("2×")  # routed from the panel plus 0.5 m


def test_strip_without_an_output_has_no_supply() -> None:
    plan = make_plan(RECT)
    elec = Electrical.model_validate(
        {"led_strips": [{"id": "s1", "room": "r", "wall": "w1", "start": 0, "end": 12000}]}
    )
    rows = dict(strip_cards(plan, elec, None, {}, lambda r, w: w)["led_strip:s1"].rows)
    assert rows["Питание"] == "вывода LED в помещении нет — блок не считается"
    assert "Блок питания" not in rows
    assert rows["Подача"] == "кусками: 2, каждый с двух концов, своей линией от блока"


def test_supply_right_at_the_strip_has_no_cable_length() -> None:
    rows = _rows("room", start=500)  # the strip starts at the output
    assert rows["Кабель к ленте"] == "2×0,75 · блок у самой ленты"
