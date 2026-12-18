"""Plan symbols against the conventional signs (ГОСТ 21.614 as used on plans, 2026-11-28)."""

from __future__ import annotations

from ezdxf.entities.line import Line

from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.symbols import (
    BLOCK_CROSS_SWITCH,
    BLOCK_PASS_SWITCH,
    BLOCK_SWITCH,
    BLOCK_SWITCH2,
    LEGEND_ORDER,
    SYMBOLS,
    define_blocks,
)
from floorplan_engine.electrical.anchors import SWITCH_ARM
from floorplan_engine.model.schema import PointType


def _lines(block: str) -> list[Line]:
    doc = new_document()
    define_blocks(doc)
    return [e for e in doc.blocks[block] if isinstance(e, Line)]


def _levers(lines: list[Line]) -> list[Line]:
    return [e for e in lines if abs((e.dxf.end - e.dxf.start).magnitude - SWITCH_ARM) < 1e-6]


def test_one_key_switch_is_a_lever_with_one_tick() -> None:
    lines = _lines(BLOCK_SWITCH)
    assert len(_levers(lines)) == 1 and len(lines) == 2


def test_two_key_switch_is_one_lever_with_two_ticks() -> None:
    lines = _lines(BLOCK_SWITCH2)
    assert len(_levers(lines)) == 1 and len(lines) == 3


def test_pass_switch_is_a_lever_through_the_circle_with_opposite_ticks() -> None:
    lines = _lines(BLOCK_PASS_SWITCH)
    levers = _levers(lines)
    assert len(levers) == 2 and len(lines) == 4
    a, b = (e.dxf.end - e.dxf.start for e in levers)
    assert (a + b).magnitude < 1e-6  # opposite directions, one line through the circle
    ticks = [e.dxf.end - e.dxf.start for e in lines if e not in levers]
    assert (ticks[0] + ticks[1]).magnitude < 1e-6  # ticks turned opposite ways


def test_cross_switch_is_two_crossing_levers_with_a_tick_at_each_end() -> None:
    """Cross switch (decision 2026-12-18): the pass switch lever and its mirror, four ticks."""
    lines = _lines(BLOCK_CROSS_SWITCH)
    levers = _levers(lines)
    assert len(levers) == 4 and len(lines) == 8
    dirs = [e.dxf.end - e.dxf.start for e in levers]
    assert (dirs[0] + dirs[1]).magnitude < 1e-6 and (dirs[2] + dirs[3]).magnitude < 1e-6
    assert abs(dirs[0].dot(dirs[2])) < 1e-6  # the two levers cross at a right angle
    assert SYMBOLS[PointType.CROSS_SWITCH].block == BLOCK_CROSS_SWITCH
    assert PointType.CROSS_SWITCH in LEGEND_ORDER
