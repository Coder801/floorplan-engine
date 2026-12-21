"""Conduit sizes: by cable type, shared conduits by fill, pieces."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import pytest

from floorplan_engine.electrical.mounting_conduits import (
    cable_area,
    conduit_diameter,
    conduit_of,
    one_conduit,
    plan_conduits,
    plane_fits,
    shared_diameter,
    source_conduits,
    stackable,
    with_stacks,
)
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec


def test_conduit_diameter_by_section() -> None:
    marks = ("3x1.5", "3x2.5", "3x4", "5x10", "UTP")
    # a flat 3×1.5 is up to 11.5 mm wide: it takes a Ø20, not a Ø16 (studio data 2026-11-11)
    assert [conduit_diameter(m) for m in marks] == [20, 20, 25, 32, 20]


def test_conduit_of_the_cables_of_one_lane() -> None:
    assert conduit_of(["3x1.5"]) == 20 and conduit_of(["3x6"]) == 25 and conduit_of(["UTP"]) == 20
    assert conduit_of(["3x1.5", "3x1.5"]) == 25 and conduit_of(["3x2.5"] * 3) == 32


def test_shared_diameter_by_fill_matches_the_size_tables() -> None:
    """40 % of the inner cross-section (decision 2026-11-13) gives the sizes the studio named
    for one cable and for a chain pair, and at most three cables in a Ø32."""
    assert cable_area("3x1.5") == pytest.approx(math.pi / 4 * 5.5 * 11.5)
    assert cable_area("5x2.5") == pytest.approx(math.pi / 4 * 6.0 * 13.0 * 5 / 3)
    assert cable_area("UTP") is None and cable_area("3x10") is None
    for mark in ("3x1.5", "3x2.5", "3x4", "3x6"):
        assert shared_diameter([mark]) == conduit_diameter(mark)
    pairs = {("3x1.5", "3x1.5"): 25, ("3x1.5", "3x2.5"): 32, ("3x2.5", "3x2.5"): 32}
    assert all(shared_diameter(pair) == d for pair, d in pairs.items())
    assert shared_diameter(["3x4", "3x6"]) == 32
    assert shared_diameter(["3x1.5"] * 3) == 32 and shared_diameter(["3x2.5"] * 3) == 32
    assert shared_diameter(["3x1.5"] * 4) is None  # more than a Ø32 takes
    assert shared_diameter(["3x1.5", "UTP"]) is None and shared_diameter([]) is None


def _run(mark: str = "3x1.5", **kw: Any) -> Run:
    path = (Vec(0, 0), Vec(1000, 0))
    return Run("w1", "QF1", mark, False, "board", "p", path, 1000.0, 0.0, 0.0, 0.0, **kw)


def test_stackable_flat_bare_power_without_a_heavy_load() -> None:
    """Decision 2026-12-14: only a bare flat power cable on the ceiling goes in a stack."""
    assert stackable(_run(), "none")
    # 12 V LED: its own pad, not with power, not with another LED line (decision 2026-12-21)
    assert not stackable(_run(led=True, circuit="low", mark="2x1.5"), "none")
    assert not stackable(_run(heavy=True), "none")  # a heavy group
    assert not stackable(_run(), "ceiling")  # in conduit
    assert not stackable(_run(route="floor"), "none")  # the floor: always in conduit
    assert not stackable(_run(circuit="low", mark="UTP"), "none")  # internet, TV
    assert not stackable(_run(mark="3x10"), "none")  # no studio sizes: round or thick
    assert [r.stack for r in with_stacks([_run(), _run(mark="UTP")], (), "none")] == [True, False]
    (heavy,) = with_stacks([_run()], {"QF1"}, "none")
    assert heavy.heavy and not heavy.stack
    sockets = with_stacks([_run(), replace(_run(), group="QF2")], (), "none", {"QF2"})
    assert [r.socket for r in sockets] == [False, True] and all(r.stack for r in sockets)


def test_led_line_never_shares_a_conduit() -> None:
    """Decision 2026-12-21: a 12 V LED line has its own conduit, with power lines and with another
    LED line alike, though by the fill it would fit: like a heavy line, it shares with none."""
    thin, led = _run(), _run(led=True, circuit="low", mark="2x1.5")
    assert one_conduit([thin, thin]) and cable_area(led.mark) is not None
    assert not one_conduit([led]) and not one_conduit([thin, led]) and not one_conduit([led, led])


def test_one_conduit_up_to_three_light_and_socket_cables() -> None:
    """Decision 2026-12-15: up to three cables within the fill; a heavy line, internet and a
    cable without sizes go alone."""
    thin = _run()
    assert one_conduit([thin]) and one_conduit([thin, _run("3x2.5"), thin])
    assert not one_conduit([_run("2x1.5")] * 4)  # they would fit by the fill, but three is the most
    assert not one_conduit([_run("3x6")] * 3)  # over the fill of a Ø32
    led = _run(led=True, circuit="low", mark="2x1.5")
    for alone in (_run(heavy=True), _run("UTP", circuit="low"), _run("3x10"), led):
        assert not one_conduit([alone]) and not one_conduit([thin, alone])


def test_planes_in_conduit() -> None:
    assert set(plane_fits("none")) == {"floor"}
    assert set(plane_fits("ceiling")) == set(plane_fits("walls")) == {"ceiling", "floor"}


def test_rise_and_plan_have_the_same_conduits() -> None:
    """One source (bundles.plane_lanes): the conduits going up from the panel are those lying on
    the ceiling, a heavy line and internet each in its own."""
    way = (Vec(0, 0), Vec(1000, 0))
    base = Run("", "QF1", "3x2.5", False, "board", "p", way, 1000.0, 900.0, 0.0, 0.0)
    power = [replace(base, id=f"r{k}", heavy=k == 2) for k in range(6)]
    runs = (*power, replace(base, id="r6", mark="UTP", circuit="low"))
    w = Wiring(2700.0, False, (), runs)
    up = {frozenset(p.runs) for p in source_conduits(w, "walls")}
    along = {frozenset(p.runs) for p in plan_conduits(w, "walls")}
    assert up == along
    assert {"r2"} in up and {"r6"} in up and max(len(p) for p in up) == 3
    assert sorted(r for p in up for r in p) == [r.id for r in runs]


def test_a_line_of_two_cables_takes_room_for_both() -> None:
    """Decision 2026-12-18: two 2x1.5 to a switch — both in its conduit (the area of both), two of
    the CONDUIT_CABLES of a shared one."""
    one = cable_area("2x1.5")
    assert one is not None and cable_area("2x1.5+2x1.5") == pytest.approx(2 * one)
    assert conduit_of(["2x1.5+2x1.5"]) == shared_diameter(["2x1.5", "2x1.5"])
    pair = _run("2x1.5+2x1.5")
    assert pair.cables == 2
    assert one_conduit([pair, _run()]) and not one_conduit([pair, _run(), _run()])
