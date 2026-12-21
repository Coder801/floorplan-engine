"""LED outputs by calculation (electrical/led_supply.py): strips by output, the strip class, the
default strip, the supply by power and place, the feed, the low-voltage line by the voltage drop
over the chain; the LED box under the panel."""

from __future__ import annotations

from typing import Any

import pytest

from floorplan_engine.electrical import wiring as wiring_module
from floorplan_engine.electrical.estimate import build_estimate
from floorplan_engine.electrical.estimate.quantities import quantities
from floorplan_engine.electrical.led_supply import (
    DROP_MAX,
    LED_LENGTH_MAX,
    LED_LENGTH_PER_A,
    SECTIONS,
    STRIP_DEFAULT_M,
    STRIP_DROP_AT_FEED,
    drop,
    led_line,
    led_lines,
    led_loads,
    length_weight,
    long_strips,
    output_loads,
    section_for,
    supply_for,
)
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.epd.panel_data import panel_data
from floorplan_engine.model.led_catalog import STRIP_CLASSES
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan, studio_prices
from tests.electrical.test_estimate import DOOR, ELEC, RECT, _pt


def _elec(supply: str = "board", **extra: Any) -> Electrical:
    points = [
        *ELEC["points"],
        _pt("led1", "led_output", 500, 1500, "QF1"),
        _pt("led2", "led_output", 2500, 1500, "QF1", wall="w1"),
    ]
    return Electrical.model_validate({**ELEC, "points": points, "led_supply": supply, **extra})


def test_strip_goes_to_the_nearest_output_on_its_wall_others_to_the_first() -> None:
    strips = [
        {"id": "s_w1", "room": "r", "wall": "w1", "start": 2000, "end": 3000},  # led2's wall
        {"id": "s_w2", "room": "r", "wall": "w2", "start": 0, "end": 1500},  # no output there
    ]
    loads = {ld.point: ld for ld in led_loads(_elec(led_strips=strips))}
    assert loads["led2"].strips == ("s_w1",) and loads["led2"].metres == 1.0
    assert loads["led1"].strips == ("s_w2",) and loads["led1"].metres == 1.5
    assert not loads["led1"].metres_assumed


@pytest.mark.parametrize("supply", ["room", "board"])
def test_strip_longer_than_two_feed_lengths_is_long_in_either_mode(supply: str) -> None:
    top = 2 * STRIP_CLASSES["cob_24_10"].feed_m * 1000  # 10 m for a 24 V COB
    strips = [
        {"id": "s_max", "room": "r", "wall": "w2", "start": 0, "end": top},
        {"id": "s_long", "room": "r", "wall": "w4", "start": 0, "end": top + 100},
        {"id": "s_12", "room": "r", "wall": "w1", "start": 0, "end": 5100, "voltage": 12},
    ]
    found = long_strips(_elec(supply, led_strips=strips))
    assert [(k, s.id) for k, s in found] == [(1, "s_long"), (2, "s_12")]  # 12 V: 2 × 2.5 m


def test_output_without_a_strip_gets_the_default_five_metres() -> None:
    ld = led_loads(_elec())[0]
    assert ld.metres == STRIP_DEFAULT_M == 5.0 and ld.metres_assumed and ld.power_assumed
    (f,) = ld.feeds
    assert (f.strip, f.kind, f.kind_assumed, f.voltage) == (None, "cob_24_10", True, 24)
    assert ld.power == pytest.approx(5 * 10.0) and ld.voltage == 24
    assert ld.supply == 100  # 50 W loaded to 80 % at most: 62.5 W


def test_output_under_the_ceiling_gets_the_bright_cob() -> None:
    elec = _elec()
    points = [p.model_copy(update={"height": 2600}) if p.id == "led1" else p for p in elec.points]
    ld = led_loads(elec.model_copy(update={"points": points}))[0]
    assert ld.feeds[0].kind == "cob_24_15" and ld.power == 75.0


def test_output_power_from_the_source_beats_the_strip() -> None:
    elec = _elec()
    points = [p.model_copy(update={"power": 20.0}) if p.id == "led1" else p for p in elec.points]
    ld = led_loads(elec.model_copy(update={"points": points}))[0]
    assert (ld.power, ld.power_assumed, ld.supply) == (20.0, False, 30)


def test_strip_fields_from_the_source() -> None:
    strips = [
        {"id": "a", "room": "r", "wall": "w3", "start": 0, "end": 1000, "kind": "smd_24_5"},
        {"id": "b", "room": "r", "wall": "w3", "start": 2100, "end": 3000, "voltage": 12},
        {"id": "c", "room": "r", "wall": "w1", "start": 0, "end": 2000, "w_per_m": 12},
    ]
    loads = {ld.point: ld for ld in output_loads(_elec("room", led_strips=strips))}
    a, b = loads["led1"].feeds
    (c,) = loads["led2"].feeds
    assert (a.kind, a.kind_assumed, a.voltage, a.w_per_m, a.power) == (
        "smd_24_5", False, 24, 4.8, 4.8)  # fmt: skip
    assert (b.kind, b.kind_assumed, b.voltage) == ("cob_12_10", True, 12)
    assert (c.kind, c.w_per_m, c.w_assumed, c.power) == ("cob_24_10", 12, False, 24.0)
    assert loads["led1"].mixed and not loads["led2"].mixed  # 24 V and 12 V on one output


def test_kind_and_voltage_must_agree() -> None:
    bad = {"id": "a", "room": "r", "wall": "w3", "start": 0, "end": 1000, "kind": "cob_12_10",
           "voltage": 24}  # fmt: skip
    with pytest.raises(ValueError, match="voltage 24 не совпадает с классом cob_12_10"):
        _elec(led_strips=[bad])


def test_supply_series_by_place_and_oversize() -> None:
    assert supply_for(10) == (15, False)
    assert supply_for(48) == (60, False)
    assert supply_for(200) == (150, True)
    assert supply_for(10, "room") == (20, False)
    assert supply_for(25, "room") == (35, False)
    assert supply_for(130, "room") == (150, True)


def test_every_output_gets_a_load_supplies_at_the_strip_without_a_panel() -> None:
    assert led_loads(_elec("room")) == []
    assert led_loads(_elec().model_copy(update={"board": None})) == []
    room = output_loads(_elec("room"))
    assert [(ld.point, ld.place) for ld in room] == [("led1", "room"), ("led2", "room")]
    assert room[0].supply == 100  # 50 W: 62.5 W needed, the sealed series has no 60+ below 100
    assert [ld.place for ld in output_loads(_elec())] == ["board", "board"]


LONG = [{"length": 12000}, {"length": 4000}, {"length": 12000}, {"length": 4000}]


def test_feed_one_end_both_ends_and_pieces_with_the_way_along_the_walls() -> None:
    strips = [
        {"id": "one", "room": "r", "wall": "w3", "start": 1000, "end": 2500},  # 1.5 m
        {"id": "both", "room": "r", "wall": "w3", "start": 3000, "end": 10000},  # 7 m
        {"id": "split", "room": "r", "wall": "w1", "start": 0, "end": 11000},  # 11 m
    ]
    elec = _elec("room", led_strips=strips)
    elec = elec.model_copy(update={"points": [p for p in elec.points if p.id != "led2"]})
    (ld,) = output_loads(elec, make_plan(LONG))
    one, both, split = ld.feeds
    # led1 on w3 at 500
    assert (one.feed, one.pieces, one.near, one.gap_mm, one.along_mm) == ("one", 1, "start",
                                                                          500, 0.0)  # fmt: skip
    assert one.strip_drop == pytest.approx(STRIP_DROP_AT_FEED * (1.5 / 5) ** 2)
    assert (both.feed, both.gap_mm, both.along_mm, both.tail_mm) == ("both", 2500, 7000, 9500)
    assert both.strip_drop == pytest.approx(STRIP_DROP_AT_FEED * (3.5 / 5) ** 2)
    # w1 is round the corner: from led1 (16500 of 32000 mm of walls) the w1 end (11000) is
    # 5500 mm away, its start 15500 the other way round
    assert (split.feed, split.pieces, split.near, split.gap_mm) == ("split", 2, "end", 5500)
    assert split.strip_drop == pytest.approx(STRIP_DROP_AT_FEED * (11 / 4 / 5) ** 2)
    # A 12 V strip has half the feed length: 3 m is fed from both ends
    s12 = {"id": "s12", "room": "r", "wall": "w3", "start": 1000, "end": 4000, "voltage": 12}
    (ld12,) = output_loads(elec.model_copy(update={"led_strips": [
        Electrical.model_validate({"led_strips": [s12]}).led_strips[0]]}))  # fmt: skip
    assert ld12.feeds[0].feed == "both" and ld12.voltage == 12


def test_line_at_the_strip_by_the_drop_over_the_chain() -> None:
    strips = [{"id": "far", "room": "r", "wall": "w3", "start": 1500, "end": 3000}]
    elec = _elec("room", led_strips=strips)
    (ld, _) = output_loads(elec, make_plan(RECT, [DOOR]))
    line = led_line(ld)
    (sl,) = line.strips
    assert line.length_mm == 0 and sl.length_mm == 1000  # led1 at 500, strip from 1500
    assert sl.cable_drop == pytest.approx(drop(1000, ld.current, line.section, 24))
    assert sl.drop <= DROP_MAX and line.ok and line.section == SECTIONS[0]
    assert led_lines(None, [ld])["led1"] == line  # a supply at the strip needs no wiring


def test_section_by_voltage_drop() -> None:
    assert drop(15000, 6.0, 1.5, 12) == pytest.approx(2 * 15 * 6 * 0.0175 / 1.5 / 12)
    assert drop(15000, 6.0, 1.5) == pytest.approx(2 * 15 * 6 * 0.0175 / 1.5 / 24)
    ld = led_loads(_elec())[0]
    assert section_for(ld, 3000) == 0.75
    s = section_for(ld, 40000)
    assert s > 0.75 and led_line(ld, 40000).ok
    assert section_for(ld, 10**6) == SECTIONS[-1]  # nothing is enough: the largest
    assert not led_line(ld, 10**6).ok


def _plan_and_wiring(elec: Electrical) -> tuple[Any, Any]:
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return plan, wiring


def test_led_box_under_the_panel_with_a_supply_per_output() -> None:
    elec = _elec()
    plan, wiring = _plan_and_wiring(elec)
    panel = build_panel(plan, elec)
    assert panel is not None and panel.led is not None
    led = panel.led
    assert [d.id for d in led.devices] == ["G1", "G2"]
    assert all(d.kind is DeviceKind.LED_PSU and d.label == "100 Вт 24 В" for d in led.devices)
    assert led.devices[0].model.modules == 4  # width by power
    assert [d.point for d in led.devices] == ["led1", "led2"]
    room = plan.rooms[0].name
    assert led.devices[0].title == f"Подсветка LED — {room}"  # no note: the default
    assert all(d not in panel.devices for d in led.devices)  # not in the main panel
    assert set(led.devices) <= set(panel.all_devices)
    assert any("5 м" in w.text["ru"] for w in panel.warnings)  # the default strip is a remark
    lines = led_lines(wiring, led.loads)
    assert set(lines) == {"led1", "led2"}
    run = next(r for r in wiring.runs if r.target == "led1")
    assert lines["led1"].mark == run.mark and lines["led1"].length_mm == run.length_mm


def test_led_line_is_titled_by_the_output_note_and_room() -> None:
    elec = _elec()
    points = [
        p.model_copy(update={"note": "подсветка шкафа"}) if p.id == "led1" else p
        for p in elec.points
    ]
    elec = elec.model_copy(update={"points": points})
    plan, _ = _plan_and_wiring(elec)
    panel = build_panel(plan, elec)
    assert panel is not None and panel.led is not None
    assert panel.led.devices[0].title == f"Подсветка шкафа — {plan.rooms[0].name}"


def test_supplies_at_the_strip_have_no_box() -> None:
    elec = _elec("room")
    plan, _ = _plan_and_wiring(elec)
    panel = build_panel(plan, elec)
    assert panel is not None and panel.led is None


def test_estimate_lists_supplies_by_power_and_the_box_enclosure() -> None:
    elec = _elec()
    plan, wiring = _plan_and_wiring(elec)
    panel = build_panel(plan, elec)
    assert panel is not None
    prices = studio_prices()
    est = build_estimate(wiring, elec, prices, "ru", panel)
    keys = [ln.key for ln in est.lines]
    assert "led_psu_din" not in keys  # replaced by the devices of the LED box
    psu = next(ln for ln in est.lines if ln.key == "led_psu_din.100 Вт 24 В")
    assert psu.qty == 2 and "100 Вт 24 В" in psu.name
    assert "led_enclosure" in keys
    assert quantities(wiring, elec)["work.board_install"] == 2


def test_panel_data_gives_the_viewer_the_led_box_and_its_lines() -> None:
    elec = _elec()
    plan, wiring = _plan_and_wiring(elec)
    panel = build_panel(plan, elec)
    assert panel is not None
    data = panel_data(panel, {}, "ЩР", "ru", wiring)
    led = data["led"]
    assert isinstance(led, dict)
    assert [d["id"] for d in led["devices"]] == ["G1", "G2"]
    line = led["lines"][0]
    assert line["point"] == "led1" and line["metres_assumed"] is True
    assert line["title"].startswith("Подсветка LED — ")
    assert line["cable"].startswith("2x") and line["length"] > 0 and "drop_ok" in line
    no_wiring = panel_data(panel, {}, "ЩР", "ru")["led"]
    assert isinstance(no_wiring, dict) and "cable" not in no_wiring["lines"][0]


def test_length_weight_grows_with_the_current_up_to_the_cap() -> None:
    assert length_weight(0.0) == 1.0
    assert length_weight(6.0) == pytest.approx(1 + 6 * LED_LENGTH_PER_A)
    assert length_weight(100.0) == LED_LENGTH_MAX


def test_only_the_12_v_lines_are_routed_with_the_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the weight off (1 for every line) the 230 V lines route exactly as with it on: only
    the LED lines may change."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec()
    weighted = box_wiring(plan, contours, elec)
    monkeypatch.setattr(wiring_module, "length_weight", lambda current: 1.0)
    plain = box_wiring(plan, contours, elec)
    assert weighted is not None and plain is not None
    power = [(r.id, r.path) for r in weighted.runs if not r.led]
    assert power == [(r.id, r.path) for r in plain.runs if not r.led]
    assert sum(r.led for r in weighted.runs) == 2
