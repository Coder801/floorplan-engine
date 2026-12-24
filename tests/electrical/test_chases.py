"""Cable passes through walls (chases.py): where a pass is and the rooms on its sides."""

from __future__ import annotations

from typing import Any

import pytest

from floorplan_engine.electrical.chases import numbered_holes, pass_sides, wall_band
from floorplan_engine.electrical.wiring_model import Hole
from floorplan_engine.model.geometry import Vec, room_geometries
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.electrical.conftest import two_rooms_with_door, wiring_of


def _through_partition(route: str) -> Any:
    """Panel in a and a socket in b at y 300, a 3×2.5 cable by route: through the partition."""
    data: dict[str, Any] = {
        "points": [
            {
                "id": "s1",
                "room": "b",
                "type": "socket",
                "wall": "w3",
                "offset": 2700,
                "height": 300,
                "group": "QF1",
            }
        ],
        "board": {"room": "a", "wall": "w1", "offset": 300, "height": 1700},
        "cables": [
            {"id": "c1", "from": "board", "to": ["s1"], "group": "QF1", "cable": "3x2.5"}
            | {"route": route}
        ],
    }
    return wiring_of(two_rooms_with_door(), Electrical.model_validate(data))


@pytest.mark.parametrize("route", ["ceiling", "floor"])
def test_wall_pass_knows_its_spot_plane_and_wall(route: str) -> None:
    """A drilled pass: in the partition x 3000…3100, the wall along y, its plane and key."""
    (hole,) = _through_partition(route).holes
    assert hole.route == route
    assert hole.at is not None and 3000 <= hole.at.x <= 3100
    assert hole.along is not None and abs(hole.along.x) < 1e-9 and abs(hole.along.y) == 1
    assert hole.key == f"{hole.passage}:power"


def test_door_pass_spot_is_in_the_door() -> None:
    """A ceiling route through the door: the spot is in the door strip, y 1200…2000."""
    data = {
        "points": [
            {
                "id": "s1",
                "room": "b",
                "type": "socket",
                "wall": "w3",
                "offset": 1500,
                "height": 300,
                "group": "QF1",
            }
        ],
        "board": {"room": "a", "wall": "w1", "offset": 1500, "height": 1700},
    }
    w = wiring_of(two_rooms_with_door(), Electrical.model_validate(data))
    (hole,) = w.holes
    assert hole.passage == "a_door_1" and hole.route == "ceiling"
    assert hole.at is not None and 3000 <= hole.at.x <= 3100 and 1200 <= hole.at.y <= 2000


def test_pass_sides_are_both_rooms_with_the_offset_along_the_wall() -> None:
    plan = two_rooms_with_door()
    _, contours = validate_plan(plan)
    geoms = room_geometries(plan, contours)
    sides = pass_sides(geoms, Vec(3050, 600))
    assert {s.room for s in sides} == {"a", "b"}
    for s in sides:
        assert s.wall.id == ("w3" if s.room == "a" else "w1")
        assert s.offset == pytest.approx(600 if s.room == "b" else 2400)
    assert pass_sides(geoms, Vec(1500, 1500)) == []  # mid-room: no wall near


def test_wall_band_runs_outward_through_the_thickness() -> None:
    plan = two_rooms_with_door()
    _, contours = validate_plan(plan)
    (a, _) = room_geometries(plan, contours)
    band = wall_band(a.contour.segment("w3"))
    assert band.bounds == pytest.approx((3000, 0, 3100, 3000))


def test_hole_key_tells_power_and_low_apart() -> None:
    assert Hole("d1", 1).key == "d1:power"
    assert Hole("d1", 1, circuit="low").key == "d1:low"


def test_passes_are_numbered_top_down_then_left_to_right() -> None:
    holes = (
        Hole("d1", 1, at=Vec(3000, 1000)),
        Hole("d2", 1, at=Vec(500, 4000)),
        Hole("d3", 1),
        Hole("d4", 1, at=Vec(100, 1000)),
    )
    out = numbered_holes(holes)
    assert [h.passage for h in out] == ["d1", "d2", "d3", "d4"]  # order kept
    assert [h.label for h in out] == ["P3", "P1", "P4", "P2"]


def test_wiring_passes_have_marks() -> None:
    plan = two_rooms_with_door()
    elec = Electrical.model_validate(
        {
            "points": [
                {"id": "s", "room": "b", "type": "socket", "wall": "w3", "offset": 1500,
                 "height": 300, "group": "QF1"}
            ],
            "board": {"room": "a", "wall": "w1", "offset": 1500, "height": 1700},
        }
    )  # fmt: skip
    wiring = wiring_of(plan, elec)
    assert [h.label for h in wiring.holes] == [f"P{k}" for k in range(1, len(wiring.holes) + 1)]
