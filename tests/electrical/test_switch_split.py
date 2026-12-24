"""Lights split between switches that the source did not tell what they turn on
(switch_split.py): by kind, then at the widest gap on the plan, each light to one switch."""

from __future__ import annotations

from floorplan_engine.electrical.switch_split import Unit, split_lights
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import ElectricalPoint


def _lamp(pid: str, kind: str = "sconce") -> ElectricalPoint:
    return ElectricalPoint.model_validate(
        {"id": pid, "room": "r", "type": kind, "ceiling": [0, 0], "group": "QF1"}
        if kind != "sconce"
        else {"id": pid, "room": "r", "type": kind, "wall": "w1", "offset": 0, "height": 1800,
              "group": "QF1"}
    )  # fmt: skip


def _unit(at: Vec | None, ids: list[str], keys: int = 1) -> Unit:
    return Unit(keys=keys, spots=(at,) if at else (), eligible=frozenset(ids))


def test_one_kind_is_cut_at_the_widest_gap_and_goes_to_the_nearest_switch() -> None:
    lamps = [_lamp(x) for x in ("a", "b", "c", "d")]
    spot = {"a": Vec(0, 0), "b": Vec(500, 0), "c": Vec(4000, 0), "d": Vec(4500, 0)}
    ids = list(spot)
    far, near = _unit(Vec(4200, 0), ids), _unit(Vec(100, 0), ids)
    assert split_lights([far, near], lamps, spot) == [("c", "d"), ("a", "b")]


def test_a_two_key_switch_takes_a_second_kind_before_a_one_key_one() -> None:
    lamps = [_lamp("dl", "downlight"), _lamp("pe", "pendant"), _lamp("sc")]
    ids = ["dl", "pe", "sc"]
    two, one = _unit(None, ids, keys=2), _unit(None, ids)
    assert split_lights([two, one], lamps, {}) == [("dl", "sc"), ("pe",)]


def test_more_switches_than_lamps_share_the_nearest() -> None:
    lamps = [_lamp("a")]
    assert split_lights([_unit(None, ["a"]), _unit(None, ["a"])], lamps, {}) == [("a",), ("a",)]


def test_a_lamp_goes_only_to_a_switch_that_may_turn_it_on() -> None:
    lamps = [_lamp("a"), _lamp("b")]
    only_b, both = _unit(None, ["b"]), _unit(None, ["a", "b"])
    assert split_lights([only_b, both], lamps, {}) == [("b",), ("a",)]
