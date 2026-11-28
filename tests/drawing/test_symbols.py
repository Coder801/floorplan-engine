"""Plan symbols against the conventional signs (ГОСТ 21.614 as used on plans, 2026-11-28)."""

from __future__ import annotations

from ezdxf.entities.line import Line

from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.symbols import (
    BLOCK_PASS_SWITCH,
    BLOCK_SWITCH,
    BLOCK_SWITCH2,
    define_blocks,
)
from floorplan_engine.electrical.anchors import SWITCH_ARM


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
