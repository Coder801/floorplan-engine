"""Heated area of a floor heating zone: wall gap and cut-outs."""

from __future__ import annotations

import pytest

from floorplan_engine.electrical.heating_area import WALL_GAP, heated_area
from floorplan_engine.model.schema import FloorHeating, HeatingExclude
from tests.electrical.test_floor_heating import _plan


def test_heated_area_is_the_floor_less_the_wall_gap_and_exclusions() -> None:
    plan, contours = _plan()
    fh = FloorHeating(id="fh", room="r", thermostat="t1")
    found = heated_area(plan, contours, fh)
    assert found is not None
    floor, area, blocked = found.floor, found.area, found.blocked
    assert floor.area == pytest.approx(12e6) and blocked == () and found.furniture == ()
    assert area.area == pytest.approx((4000 - 2 * WALL_GAP) * (3000 - 2 * WALL_GAP))
    spot = HeatingExclude(at=(0, 0), size=(1700, 750), note="ванна")
    found = heated_area(plan, contours, fh.model_copy(update={"exclude": [spot]}))
    assert found is not None
    cut, blocked = found.area, found.blocked
    assert len(blocked) == 1
    # The cable goes right up to the exclusion (no gap of its own): the part inside the wall gap
    assert cut.area == pytest.approx(area.area - (1700 - WALL_GAP) * (750 - WALL_GAP))
    assert cut.intersection(blocked[0].shape).area == 0
    # Solid furniture is cut out too and named; a piece off this floor is not
    sofa = HeatingExclude(at=(0, 2000), size=(2000, 600), note="furniture.yaml: k")
    away = HeatingExclude(at=(5000, 0), size=(500, 500), note="furniture.yaml: far")
    found = heated_area(plan, contours, fh.model_copy(update={"furniture": [sofa, away]}))
    assert found is not None and found.furniture == ("k",) and len(found.blocked) == 1


def test_zone_of_a_room_is_its_own_floor() -> None:
    plan, contours = _plan([{"name": "Прихожая", "walls": ["w1", "w2"]}])
    fh = FloorHeating(id="fh", room="r", thermostat="t1", zone="Прихожая")
    found = heated_area(plan, contours, fh)
    assert found is not None
    assert found.floor.area == pytest.approx(6e6)  # the walls w1, w2 closed by a diagonal
    assert heated_area(plan, contours, fh.model_copy(update={"zone": "нет"})) is None
