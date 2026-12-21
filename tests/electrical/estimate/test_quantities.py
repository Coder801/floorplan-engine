"""Electrical estimate quantities from the model, without prices."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from floorplan_engine.electrical.box_joints import box_joints
from floorplan_engine.electrical.estimate.items import LINES
from floorplan_engine.electrical.estimate.quantities import box_crimps, led_cable, quantities
from floorplan_engine.electrical.led_supply import led_loads, led_mark, section_for
from floorplan_engine.electrical.splices import Splice, back_box_joints
from floorplan_engine.electrical.wiring import RESERVE, box_wiring
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan, room_wiring
from tests.electrical.test_estimate import DOOR, ELEC, LED, RECT, _pt, _wiring


def test_quantities_from_model() -> None:
    wiring, elec = _wiring()
    q = quantities(wiring, elec)
    for mark, m in wiring.by_mark().items():
        assert q[f"cable.{mark}"] == pytest.approx(round(m * (1 + RESERVE), 1))
    assert q["socket_box"] == 4  # 2 + 1 sockets + a switch
    assert q["frame.1"] == 2 and q["frame.2"] == 1
    assert q["switch2"] == 1 and q["socket"] == 3
    boxes = len(wiring.boxes)
    assert sum(v for k, v in q.items() if k.startswith("junction_box.")) == boxes
    assert all(f"junction_box.{b.size}" in q for b in wiring.boxes)  # by size
    # A sleeve per joint (box_joints): L, N, PE in both boxes and key 1 of the two-key switch,
    # whose key 2 has no light (spare_key)
    assert boxes == 2 and q["crimp"] == 3 + 3 + 1
    assert q["crimp"] == sum(w.sleeves for w in box_joints(wiring, elec).values() if w)
    assert q["breaker"] == 2
    narrow, wide = wiring.chase_length(wide=False), wiring.chase_length(wide=True)
    assert narrow + wide == pytest.approx(wiring.chase_mm)
    assert q["work.chase"] == pytest.approx(round(narrow / 1000, 1))
    assert q.get("work.chase_wide", 0) == pytest.approx(round(wide / 1000, 1))
    assert "work.marking" not in q  # end marking is part of work.cable
    assert q["work.insulation_test"] == 2  # per power group
    # Per cable: the two-key switch's line is two 2x1.5 (decision 2026-12-18)
    cable_mm = sum(r.length_mm * r.cables for r in wiring.runs)
    assert q["work.cable"] == pytest.approx(round(cable_mm / 1000, 1))


def test_wet_boxes_and_wall_holes_in_estimate() -> None:
    data = make_plan(RECT, [DOOR]).model_dump()
    data["rooms"][0]["wet"] = True
    plan = Plan.model_validate(data)
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(ELEC)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    q = quantities(wiring, elec)
    ip = sum(v for k, v in q.items() if k.startswith("junction_box_ip."))
    assert ip == len(wiring.boxes) and not any(k.startswith("junction_box.") for k in q)
    assert q.get("work.cable_pass", 0) == sum(len(h.sleeves) for h in wiring.holes)
    assert "work.wall_hole" not in q and "work.wall_hole_large" not in q  # plumbing only


def test_rough_light_per_room_with_lights() -> None:
    wiring, elec = _wiring()
    keys = ("rough_holder", "rough_lamp", "rough_switch", "work.rough_light", "work.rough_switch")
    assert not set(keys) & set(quantities(wiring, elec))
    q = quantities(wiring, elec.model_copy(update={"rough_light": True}))
    assert [q[k] for k in keys] == [1] * 5  # one room


def test_rough_light_without_lights_is_not_in_the_estimate() -> None:
    wiring, elec = _wiring()
    sockets = [p for p in elec.points if p.type.value == "socket"]
    q = quantities(wiring, elec.model_copy(update={"rough_light": True, "points": sockets}))
    assert "rough_holder" not in q and "work.rough_switch" not in q


def _led_wiring(supply: str) -> tuple[Any, Electrical]:
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    points = [*ELEC["points"], LED]
    elec = Electrical.model_validate({**ELEC, "points": points, "led_supply": supply})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return wiring, elec


def test_led_supply_at_the_strip_is_fed_from_the_room_box() -> None:
    wiring, elec = _led_wiring("room")
    run = next(r for r in wiring.runs if r.target == "led1")
    assert run.source != "board" and run.mark == "3x1.5"
    q = quantities(wiring, elec)
    assert q["led_psu.100 Вт 24 В"] == q["work.led_psu"] == 1  # the default 5 m strip, 50 W
    assert "led_psu_din" not in q and "work.led_psu_din" not in q


def test_led_supply_in_the_panel_gives_a_low_voltage_line_of_its_own() -> None:
    wiring, elec = _led_wiring("board")
    run = next(r for r in wiring.runs if r.target == "led1")
    assert (run.source, run.circuit, run.group, run.led) == ("board", "low", "QF1", True)
    # The line goes by the voltage drop over the chain to the default 5 m strip
    (ld,) = led_loads(elec)
    assert run.mark == led_mark(section_for(ld, run.length_mm))
    q = quantities(wiring, elec)
    assert q["led_psu_din"] == q["work.led_psu_din"] == 1 and "led_psu" not in q
    assert q[f"cable.{run.mark}"] > 0
    assert q["work.board_install"] == 2  # the LED supplies box is a second panel
    assert q["work.insulation_test"] == 2  # the 12 V line is no power group of its own
    assert "led_psu_din" in LINES and "work.led_psu_din" in LINES  # items the estimate prices


def test_no_led_outputs_no_supplies() -> None:
    wiring, elec = _wiring()
    q = quantities(wiring, elec.model_copy(update={"led_supply": "board"}))
    assert not {"led_psu", "led_psu_din", "work.led_psu", "work.led_psu_din"} & set(q)


def test_before_plaster_leaves_no_chase_work() -> None:
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate({**ELEC, "plaster": "before"})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    q = quantities(wiring, elec)
    assert "work.chase" not in q and "work.chase_wide" not in q and q["work.cable"] > 0


def test_conduit_floor_always_ceiling_only_premium() -> None:
    """Conduit (docs/wiring-variants.md): on the floor always, the whole line; on the ceiling in
    premium, only the ceiling part; the diameter follows the cable cross-section."""
    from floorplan_engine.electrical.estimate.quantities import conduit_mm
    from floorplan_engine.electrical.mounting_conduits import conduit_diameter

    assert [conduit_diameter(m) for m in ("3x1.5", "3x2.5", "3x4", "5x10", "UTP")] == [
        20,
        20,
        25,
        32,
        20,
    ]
    wiring, elec = _wiring()
    run = wiring.runs[0]
    assert conduit_mm(run, "none") == 0  # ceiling: no conduit unless chosen
    assert conduit_mm(run, "ceiling") == run.plan_mm  # the ceiling part
    assert conduit_mm(run, "walls") == run.length_mm  # and the drops in the walls
    assert not any(k.startswith("conduit.") for k in quantities(wiring, elec))
    proper = quantities(wiring, elec.model_copy(update={"mode": "proper"}))
    assert any(k.startswith("conduit.") for k in proper) and proper["work.conduit"] > 0

    floor_elec = elec.model_copy(update={"route": "floor"})
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    floor = box_wiring(plan, contours, floor_elec)
    assert floor is not None and any(r.route == "floor" for r in floor.runs)
    q = quantities(floor, floor_elec)
    total = sum(v for k, v in q.items() if k.startswith("conduit."))
    # on the floor the whole line with margin; lighting runs on the ceiling (no conduit in
    # standard). Lines lying together share a conduit (2026-11-13): their stretch counts once
    from floorplan_engine.electrical.mounting_conduits import plan_conduits, source_conduits

    on_floor = [r for r in floor.runs if r.route == "floor"]
    shared = [*plan_conduits(floor, "none"), *source_conduits(floor, "none")]
    saved = sum(p.length * (len(p.runs) - 1) for p in shared)
    assert saved > 0
    expected = (sum(r.length_mm for r in on_floor) - saved) / 1000 * (1 + RESERVE)
    assert total == pytest.approx(expected, abs=0.3)


def test_floor_heating_zone_without_a_layout_buys_no_cable() -> None:
    """A zone with an empty heated area has no route: no section, no sensor, no work — the
    report already says why (a remark on the zone)."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    reg = _pt("t1", "thermostat", 2000, 1500, "QF5")
    whole = {"at": [0, 0], "size": [6000, 6000]}
    fh = [{"id": "fh1", "room": "r", "thermostat": "t1", "length": 20, "exclude": [whole]}]
    elec = Electrical.model_validate(
        {**ELEC, "points": [*ELEC["points"], reg], "floor_heating": fh}
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (zone,) = wiring.heating
    assert zone.route is None and zone.length == 20
    q = quantities(wiring, elec)
    assert not [k for k in q if "heating" in k]


def test_floor_heating_is_not_in_the_estimate_until_its_release() -> None:
    """Floor heating is held back (floor_heating.RELEASED, decision 2026-11-22): a zone is laid,
    but the estimate buys no section, sensor, conduit or laying work."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    reg = _pt("t1", "thermostat", 2000, 1500, "QF5")
    fh = [{"id": "fh1", "room": "r", "thermostat": "t1"}]
    elec = Electrical.model_validate(
        {**ELEC, "points": [*ELEC["points"], reg], "floor_heating": fh}
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None and wiring.heating
    q = quantities(wiring, elec)
    assert not [k for k in q if "heating" in k]


def test_boxes_keep_crimps_and_no_splice_work() -> None:
    """Through junction boxes: crimps by the box joints, no splice work."""
    wiring, elec = _wiring()
    q = quantities(wiring, elec)
    assert q["crimp"] == 7
    assert back_box_joints(wiring, elec) == {}
    assert "work.splice" not in q


def test_socket_loop_buys_no_clamps_and_no_splice_work() -> None:
    """Sockets in a loop (decision 2026-11-25): double terminals and jumpers, no joints — no
    sleeves, no splice work, whatever the studio's setting."""
    sockets = [_pt(f"s{k}", "socket", 600 + 1000 * k, 300, "QF2", count=2) for k in range(3)]
    wiring, elec = room_wiring(sockets, distribution="loop")
    assert not wiring.boxes and back_box_joints(wiring, elec) == {}
    splices: tuple[Splice, ...] = ("wago", "crimp")
    for splice in splices:
        q = quantities(wiring, elec, splice)
        assert not {"crimp", "work.splice", "work.splice_crimp"} & set(q)


def test_crimp_splice_leaves_box_crimps_as_they_are() -> None:
    """Light in a chain with sockets through boxes: box crimps as before; the switch joints are
    the work only, whatever the method."""
    points = [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1000, 1500], "group": "QF1"},
        {"id": "l2", "room": "r", "type": "downlight", "ceiling": [2000, 1500], "group": "QF1"},
        _pt("k1", "switch", 2500, 900, "QF1"),
        _pt("s1", "socket", 500, 300, "QF2"),
        _pt("s2", "socket", 1500, 300, "QF2"),
    ]
    wiring, elec = room_wiring(points, light_wiring="chain")
    assert wiring.boxes
    q = quantities(wiring, elec, "crimp")
    assert q["crimp"] == 3 * len(wiring.boxes) == quantities(wiring, elec, "wago")["crimp"]
    assert q["work.junction_box"] == len(wiring.boxes) and q["work.splice_crimp"] == 1


def test_box_crimps_without_a_joint_calculation_fall_back_to_lines() -> None:
    """A box whose cable type has no known cores (box_joints gives None): L, N, PE and one per
    key of each switch it feeds, as before the joints by core."""
    wiring, elec = _wiring()
    odd = tuple(replace(r, mark="ВВГ") if r.group == "QF1" else r for r in wiring.runs)
    wiring = replace(wiring, runs=odd)
    assert sorted(w is None for w in box_joints(wiring, elec).values()) == [False, True]
    assert box_crimps(wiring, elec) == (3 + 2) + 3


def test_cross_switch_is_a_mechanism_and_its_box_line_is_two_pairs() -> None:
    """Decision 2026-12-18: the cross switch is its own mechanism (cross_switch, a flush box and a
    frame like any switch); its line and the pass switches' from the box are two 2x1.5 each, in
    the estimate 2x1.5 twice the length, no 4- or 5-core cable; a sleeve per joint, the
    travellers included."""
    points = [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000], "group": "QF1"},
        _pt("a", "pass_switch", 2500, 900, "QF1", controls=["l1"]),
        _pt("c", "cross_switch", 1800, 900, "QF1", controls=["l1"]),
        _pt("b", "pass_switch", 600, 900, "QF1", controls=["l1"]),
    ]
    wiring, elec = room_wiring(points)
    q = quantities(wiring, elec)
    assert q["cross_switch"] == 1 and q["pass_switch"] == 2
    assert q["work.mechanism"] == 3 and q["frame.1"] == 3
    pairs = sum(r.length_mm for r in wiring.runs if r.target in ("a", "b", "c"))
    assert q["cable.2x1.5"] == pytest.approx(round(2 * pairs / 1000 * (1 + RESERVE), 1))
    assert not {k for k in q if k in ("cable.4x1.5", "cable.5x1.5", "cable.2x1.5+2x1.5")}
    (w,) = box_joints(wiring, elec).values()
    assert w is not None and q["crimp"] == w.sleeves == 8  # L N PE SW T1 T2 T1' T2'
    assert "cross_switch" in LINES


def test_led_line_from_the_panel_goes_on_to_the_strip() -> None:
    """With the supply in the panel the run ends at the output; the cable on to the strip is
    added to the same cable type and to its own work (led_quantities)."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    strip = {"id": "st", "room": "r", "wall": "w3", "start": 0, "end": 1000}
    elec = Electrical.model_validate(
        {**ELEC, "points": [*ELEC["points"], LED], "led_supply": "board", "led_strips": [strip]}
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    run = next(r for r in wiring.runs if r.led)
    assert led_cable(wiring) == {led_mark(section_for(wiring.led[0], run.length_mm)): 1.0}
    q = quantities(wiring, elec)
    assert q["work.led_cable"] == 1.0 and q["led_psu_din"] == 1 and "work.led_psu" not in q
    assert q["led_strip.cob_24_10"] == 1.0 and q["led_profile_cap"] == 2
