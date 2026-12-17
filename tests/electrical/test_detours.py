"""Drops past openings and wall lights: where the cable goes down the wall to a point under a
window or a sconce, and the sconce's own drop beside its axis."""

from __future__ import annotations

import math
from typing import Any

import pytest

from floorplan_engine.electrical.detours import (
    LIGHT_CLEAR,
    OPENING_GAP,
    SLANT_MM,
    drop_offset,
    light_entry,
    light_feeds,
    opening_heights,
    slant_offset,
    turn_mm,
)
from floorplan_engine.model.geometry import DOOR_TOP_MM, RoomGeometry, room_geometries
from floorplan_engine.model.schema import ElectricalPoint, Opening
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan

RECT = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
WINDOW = {
    "wall": "w2",
    "type": "window",
    "offset": 1000,
    "width": 1500,
    "sill": 800,
    "height": 1900,
}


def _room(*openings: dict[str, Any]) -> RoomGeometry:
    plan = make_plan(RECT, list(openings))
    issues, contours = validate_plan(plan)
    assert not issues
    return room_geometries(plan, contours)[0]


def _socket(offset: float, height: float = 300, wall: str = "w2") -> ElectricalPoint:
    return ElectricalPoint.model_validate(
        {"id": "s", "room": "r", "type": "socket", "wall": wall, "offset": offset, "height": height}
    )


def test_drop_goes_beside_window_on_the_nearer_side() -> None:
    g = _room(WINDOW)
    assert drop_offset(g, _socket(1300), 2700, "ceiling") == 1000 - OPENING_GAP
    assert drop_offset(g, _socket(2300), 2700, "ceiling") == 2500 + OPENING_GAP


def test_no_detour_when_the_drop_misses_the_window() -> None:
    g = _room(WINDOW)
    assert drop_offset(g, _socket(500), 2700, "ceiling") is None  # beside the window
    assert drop_offset(g, _socket(1300, wall="w4"), 2700, "ceiling") is None  # another wall
    assert drop_offset(g, _socket(1300), 2700, "floor") is None  # up from the floor
    low = {**WINDOW, "height": 1200}  # top at 2000: a point above it is reached from above
    assert drop_offset(_room(low), _socket(1300, 2300), 2700, "ceiling") is None


def test_detour_skips_a_door_beside_the_window() -> None:
    """Left of the window a door: the drop goes to the far side, the turn under the window."""
    door = {"wall": "w2", "type": "door", "offset": 100, "width": 850}
    g = _room(WINDOW, door)
    assert drop_offset(g, _socket(1100), 2700, "ceiling") == 2500 + OPENING_GAP


def test_window_to_the_corner_drops_in_the_corner() -> None:
    """The spot beside the window is off the wall: the drop is clamped into the corner."""
    g = _room({**WINDOW, "offset": 50, "width": 3900})
    assert drop_offset(g, _socket(500), 2700, "ceiling") == 0.0
    assert drop_offset(g, _socket(3800), 2700, "ceiling") == 4000.0


def test_no_clear_spot_keeps_the_drop_at_the_point() -> None:
    """Doors on both sides of the window: every way round crosses one, so no detour."""
    left = {"wall": "w2", "type": "door", "offset": 0, "width": 1000}
    right = {"wall": "w2", "type": "door", "offset": 2500, "width": 1500}
    g = _room(WINDOW, left, right)
    assert drop_offset(g, _socket(1200), 2700, "ceiling") is None


@pytest.mark.parametrize(
    ("opening", "expected"),
    [
        ({"type": "window", "sill": 700, "height": 2500}, (700, 2700)),  # cut at the ceiling
        ({"type": "window"}, (900, 2300)),  # assumed sill and height
        ({"type": "door"}, (0, DOOR_TOP_MM)),
        ({"type": "opening", "height": 2400}, (0, 2400)),
    ],
)
def test_opening_heights(opening: dict[str, Any], expected: tuple[float, float]) -> None:
    op = Opening.model_validate({"id": "o", "wall": "w1", "offset": 0, "width": 900, **opening})
    assert opening_heights(op, 2700) == expected


def _point(pid: str, kind: str, offset: float, height: float, count: int = 1) -> ElectricalPoint:
    data: dict[str, Any] = {"id": pid, "room": "r", "type": kind, "wall": "w2"}
    data |= {"offset": offset, "height": height}
    return ElectricalPoint.model_validate(data | ({"count": count} if count > 1 else {}))


SCONCE = _point("sc", "sconce", 2000, 1300)
# A block under the sconce: two sockets and a switch, 3 posts, 213 mm wide
BLOCK = [_point("s", "socket", 2000, 700, count=2), _point("k", "switch", 2000, 700)]


def test_sconce_drop_goes_beside_its_axis_away_from_the_block_under_it() -> None:
    """Decision 2026-12-14: the own drop of a sconce is SLANT_MM beside its axis, the last of it
    into the box at 45°: left by default, right when a block stands under it (its drop goes
    left), the other side when the first is off the wall or in an opening."""
    g = _room()
    assert slant_offset(g, SCONCE, 2700, "ceiling") == 2000 - SLANT_MM
    assert slant_offset(g, SCONCE, 2700, "ceiling", [SCONCE, *BLOCK]) == 2000 + SLANT_MM
    right = _point("s", "socket", 2080, 700)  # right of the axis: its drop goes right
    assert slant_offset(g, SCONCE, 2700, "ceiling", [right]) == 2000 - SLANT_MM
    corner = _point("sc", "sconce", 30, 1300)
    assert slant_offset(g, corner, 2700, "ceiling") == 30 + SLANT_MM
    door = {"wall": "w2", "type": "door", "offset": 1000, "width": 990}  # up to 1990
    assert slant_offset(_room(door), SCONCE, 2700, "ceiling") == 2000 + SLANT_MM
    assert slant_offset(g, _socket(2000), 2700, "ceiling") is None  # not a wall light


def test_drop_past_a_sconce_goes_beside_it() -> None:
    """No other drop within LIGHT_CLEAR of a sconce: a lone switch under it gets its drop beside
    the sconce (the nearer side, left on a tie) and turns to it; a block wide enough takes the
    cable at an edge instead (light_entry), no turn."""
    g = _room()
    switch = _point("k", "switch", 2000, 900)
    assert drop_offset(g, switch, 2700, "ceiling", [SCONCE, switch]) == 2000 - LIGHT_CLEAR
    off = _point("k", "switch", 2050, 900)
    assert drop_offset(g, off, 2700, "ceiling", [SCONCE, off]) == 2000 + LIGHT_CLEAR
    assert drop_offset(g, BLOCK[0], 2700, "ceiling", [SCONCE, *BLOCK]) is None
    aside = _point("k", "switch", 2150, 900)  # its frame edge is 114.5 mm from the sconce
    assert drop_offset(g, aside, 2700, "ceiling", [SCONCE, aside]) is None
    assert drop_offset(g, switch, 2700, "floor", [SCONCE, switch]) is None  # up from the floor
    assert drop_offset(g, SCONCE, 2700, "ceiling", [SCONCE, switch]) is None  # its own


def test_block_under_a_sconce_takes_the_cable_at_its_far_edge() -> None:
    """The entry of a block under a sconce (the joint of switch and socket, in the zone) moves to
    the outer edge clear of the sconce, farther from its own drop; with no clear edge it stays."""
    points = [SCONCE, *BLOCK]
    edges = (2000 - 106.5, 2000 + 106.5)
    joint = 2000 + 35.5
    assert light_entry(BLOCK[0], joint, edges, points, 2700, "ceiling", {"sc": 2060}) == edges[0]
    assert light_entry(BLOCK[0], joint, edges, points, 2700, "ceiling", {"sc": 1940}) == edges[1]
    assert light_entry(BLOCK[0], 1800, edges, points, 2700, "ceiling", {}) == 1800  # clear
    narrow = (2000 - 35.5, 2000 + 35.5)
    assert light_entry(BLOCK[1], 1964.5, narrow, points, 2700, "ceiling", {}) == 1964.5


def test_turn_mm_counts_the_slant_by_its_diagonal() -> None:
    assert turn_mm(700, 1000, False) == 300
    assert turn_mm(2060, 2000, True) == pytest.approx(60 * (math.sqrt(2) - 1))


def test_light_feeds_split_a_frame_of_three_posts_only() -> None:
    """Decision 2026-12-14: a frame under a sconce with its group's switch at one end is split by
    circuit and the sconce's cable comes along the light line; its own drop is there too. A
    frame of two posts has an edge under the sconce: no split, the old drop beside its axis."""
    g = _room()
    light = SCONCE.model_copy(update={"group": "QF2"})
    sockets = _point("s", "socket", 2000, 700, count=2).model_copy(update={"group": "QF1"})
    switch = _point("k", "switch", 2000, 700).model_copy(update={"group": "QF2"})
    points = [light, sockets, switch]
    fixed, feeds = light_feeds(points)
    assert fixed == {"s": 2000 - 106.5, "k": 2000 + 106.5}
    assert feeds == {"sc": 2000 + 106.5}
    assert slant_offset(g, light, 2700, "ceiling", points) == 2000 + 106.5
    one = _point("s", "socket", 2000, 700).model_copy(update={"group": "QF1"})
    assert light_feeds([light, one, switch]) == ({}, {})
