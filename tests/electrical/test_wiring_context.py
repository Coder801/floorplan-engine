"""Tests of electrical/wiring_context.py: the chain order with the drop to a wall point
(decision 2026-11-28)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from floorplan_engine.electrical.wiring import _context, box_wiring
from floorplan_engine.electrical.wiring_context import (
    VERTICAL_JUMP_MAX,
    Context,
    _shorter,
    wall_jump,
)
from floorplan_engine.model.schema import Electrical, ElectricalPoint
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, wall_point

BOARD = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}


def _lights(led_wall: str = "w4", led_offset: float = 2000) -> list[dict[str, Any]]:
    """Three downlights in a row at y = 1000 and an LED output at 1300 on the wall under the
    middle one: 927.5 mm from it on the plan, nearer than the next downlight (1000 mm)."""
    return [
        {"id": "a", "room": "r", "type": "downlight", "ceiling": [1000, 1000], "group": "QF1"},
        {"id": "b", "room": "r", "type": "downlight", "ceiling": [2000, 1000], "group": "QF1"},
        {"id": "c", "room": "r", "type": "downlight", "ceiling": [3000, 1000], "group": "QF1"},
        wall_point("led", "led_output", led_wall, led_offset, 1300, "QF1"),
        wall_point("k", "switch", "w3", 1500, 900, "QF1"),
    ]


def _ctx(points: list[dict[str, Any]], **extra: Any) -> tuple[Context, Electrical]:
    plan = make_plan(RECT, [DOOR])
    issues, contours = validate_plan(plan)
    assert not issues
    elec = Electrical.model_validate({"points": points, "board": BOARD, **extra})
    return _context(plan, contours, elec), elec


def _by_id(elec: Electrical) -> dict[str, ElectricalPoint]:
    return {p.id: p for p in elec.points}


def test_wall_point_goes_to_the_tail_of_a_chain() -> None:
    ctx, elec = _ctx(_lights())
    by = _by_id(elec)
    near = (ctx.anchors["led"].node - ctx.anchors["b"].node).length()
    assert near < (ctx.anchors["a"].node - ctx.anchors["b"].node).length()  # by plan: led next
    order = ctx.nearest_chain(ctx.anchors["b"].node, [by["a"], by["c"], by["led"]], "ceiling",
                              by["b"])  # fmt: skip
    assert [p.id for p in order][-1] == "led"


def test_light_chain_ends_at_the_wall_led_output() -> None:
    """Decision 2026-11-28: no downlight → wall output → downlight, the output is a leaf."""
    plan = make_plan(RECT, [DOOR])
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate({"points": _lights(), "board": BOARD, "light_wiring": "chain"})
    w = box_wiring(plan, contours, elec)
    assert w is not None
    sources = {r.source for r in w.runs}
    assert "led" not in sources  # nothing goes on from the output
    assert {r.target: r.source for r in w.runs}["led"] in ("a", "b", "c")


def test_chain_link_counts_the_verticals_of_both_ends() -> None:
    ctx, elec = _ctx(_lights())
    by = _by_id(elec)
    ceiling = ctx.ceiling
    flat = ctx.chain_link("ceiling", ctx.anchors["a"].node, by["a"], by["b"])
    assert flat == 1000  # ceiling to ceiling: the plan only
    down = ctx.chain_link("ceiling", ctx.anchors["b"].node, by["b"], by["led"])
    assert down == 927.5 + ceiling - 1300
    up = ctx.chain_link("ceiling", ctx.anchors["k"].node, by["k"], by["c"])
    d = ctx.anchors["c"].node - ctx.anchors["k"].node
    assert up == abs(d.x) + abs(d.y) + ceiling - 900  # at right angles: along the axes
    from_box = ctx.chain_link("ceiling", ctx.anchors["b"].node, None, by["led"])
    assert from_box == down  # a box's own rise is the same for every point


def test_chain_link_inside_one_frame_stays_in_the_wall() -> None:
    pts = [wall_point("s1", "socket", "w3", 1500, 300, "QF2"),
           wall_point("s2", "socket", "w3", 1570, 300, "QF2")]  # fmt: skip
    ctx, elec = _ctx(pts)
    by = _by_id(elec)
    assert ctx.chain_link("ceiling", ctx.anchors["s1"].node, by["s1"], by["s2"]) == 70


def test_chain_plan_distance_is_straight_at_any_angle() -> None:
    ctx, elec = _ctx(_lights(), path="shortest")
    by = _by_id(elec)
    d = ctx.anchors["c"].node - ctx.anchors["k"].node
    got = ctx.chain_link("ceiling", ctx.anchors["k"].node, by["k"], by["c"])
    assert got == d.length() + ctx.ceiling - 900


def test_shorter_takes_a_cheaper_order_and_keeps_ties() -> None:
    _, elec = _ctx(_lights())
    a, b, c = (p for p in elec.points if p.id in ("a", "b", "c"))
    x = {"a": 0.0, "b": 1000.0, "c": 2000.0}

    def total(order: Sequence[ElectricalPoint]) -> float:
        at, out = 0.0, 0.0  # a line from 0: the cost is the way along it
        for p in order:
            out, at = out + abs(x[p.id] - at), x[p.id]
        return out

    assert _shorter([c, a, b], total) == [a, b, c]
    x["c"] = 1000.0  # b and c at one spot: [a, c, b] costs the same as [a, b, c]
    assert _shorter([a, c, b], total) == [a, c, b]
    assert _shorter([b, a], total) == [a, b]  # two points: which goes first
    assert _shorter([], total) == [] and _shorter([b], total) == [b]


def test_wall_jump_only_on_one_vertical() -> None:
    """Decision 2026-11-28: same room and wall, at most VERTICAL_JUMP_MAX apart along it, any
    heights; farther sideways or on another wall — None (via the ceiling or the floor)."""
    k = ElectricalPoint.model_validate(wall_point("k", "switch", "w3", 1500, 900, "QF1"))

    def other(wall: str, offset: float, height: float) -> ElectricalPoint:
        return ElectricalPoint.model_validate(
            wall_point("x", "sconce", wall, offset, height, "QF1")
        )

    assert wall_jump(k, other("w3", 1500 + VERTICAL_JUMP_MAX, 1700)) == 800
    assert wall_jump(k, other("w3", 1500, 200)) == 700  # down as well as up
    assert wall_jump(k, other("w3", 1501 + VERTICAL_JUMP_MAX, 1700)) is None
    assert wall_jump(k, other("w1", 1500, 1700)) is None
    assert wall_jump(k, other("w3", 1550, 900)) == 0  # one frame


def test_chain_link_on_one_vertical_is_the_wall_piece() -> None:
    ctx, elec = _ctx([wall_point("k", "switch", "w3", 1500, 900, "QF1"),
                      wall_point("x", "sconce", "w3", 1550, 1700, "QF1")])  # fmt: skip
    by = _by_id(elec)
    d = ctx.anchors["x"].node - ctx.anchors["k"].node
    got = ctx.chain_link("ceiling", ctx.anchors["k"].node, by["k"], by["x"])
    assert got == pytest.approx(abs(d.x) + abs(d.y) + 800)  # not 1800 up and 1000 down
