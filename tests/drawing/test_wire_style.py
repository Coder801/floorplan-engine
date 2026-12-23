"""Cable line looks of the "Graphite" sheets (drawing/wire_style.py, decision 2026-12-10)."""

from __future__ import annotations

from typing import Any

from floorplan_engine.drawing.layers import FLOOR_LINETYPE, LED_WIRE_LINETYPE, LOW_LINETYPE
from floorplan_engine.drawing.wire_style import SOLID, WireLook, family_look, run_look, run_looks
from floorplan_engine.electrical.colors import LED_FAMILY, LOW_VOLTAGE
from floorplan_engine.electrical.loads import Kind
from floorplan_engine.electrical.wiring_model import Run
from floorplan_engine.model.geometry import Vec


def _run(rid: str, group: str, **extra: Any) -> Run:
    path = (Vec(0, 0), Vec(1000, 0))
    return Run(rid, group, "3×1,5", False, "board", "p", path, 1000, 0, 0, 0, **extra)


FAMILIES = {"QF1": str(Kind.LIGHT), "QF2": str(Kind.SOCKETS), "QF3": str(Kind.HEAVY)}


def test_kind_is_told_by_weight_on_the_ceiling() -> None:
    looks = run_looks([_run("a", "QF1"), _run("b", "QF2"), _run("c", "QF3")], FAMILIES)
    assert looks == {
        "a": WireLook(SOLID, 25),
        "b": WireLook(SOLID, 30),
        "c": WireLook(SOLID, 40),
    }


def test_low_voltage_led_and_screed_have_their_patterns() -> None:
    assert run_look(_run("d", "", circuit="low"), FAMILIES) == WireLook(LOW_LINETYPE, 18)
    assert run_look(_run("e", "QF9"), FAMILIES) == WireLook(LOW_LINETYPE, 18)  # no group kind
    assert run_look(_run("f", "QF1", led=True), FAMILIES) == WireLook(LED_WIRE_LINETYPE, 25)
    assert run_look(_run("g", "QF2", route="floor"), FAMILIES) == WireLook(FLOOR_LINETYPE, 30)


def test_family_look_is_the_legend_sample() -> None:
    assert family_look(LOW_VOLTAGE).linetype == LOW_LINETYPE
    assert family_look(LED_FAMILY).linetype == LED_WIRE_LINETYPE
    assert family_look(str(Kind.HEAVY)) == WireLook(SOLID, 40)


def test_ceiling_looks_tell_the_kind_apart_and_keep_the_wiring_sheet() -> None:
    """Decision 2026-12-23: on a ceiling view the kinds are far apart, lighting fine dots (a
    weight alone did not tell it from sockets on a PNG), sockets a thick solid line, heavy lines
    a thick long dash, low voltage a dash, LED dash-dot-dot, in the screed dash-dot; the wiring
    sheet keeps its looks."""
    from floorplan_engine.drawing.layers import HEAVY_LINETYPE, LIGHT_LINETYPE
    from floorplan_engine.drawing.wire_style import ceiling_family_look, ceiling_look, ceiling_looks

    looks = ceiling_looks([_run("a", "QF1"), _run("b", "QF2"), _run("c", "QF3")], FAMILIES)
    assert looks == {
        "a": WireLook(LIGHT_LINETYPE, 25),
        "b": WireLook(SOLID, 50),
        "c": WireLook(HEAVY_LINETYPE, 70),
    }
    assert ceiling_look(_run("d", "", circuit="low"), FAMILIES).linetype == LOW_LINETYPE
    assert ceiling_family_look(LED_FAMILY).linetype == LED_WIRE_LINETYPE
    assert ceiling_look(_run("g", "QF2", route="floor"), FAMILIES) == WireLook(FLOOR_LINETYPE, 50)
    assert run_look(_run("c", "QF3"), FAMILIES) == WireLook(SOLID, 40)  # the wiring sheet
