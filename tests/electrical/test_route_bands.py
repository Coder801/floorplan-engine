"""Route bands: drillable walls, openings lower than the ceiling, crossings."""

from __future__ import annotations

import pytest
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from floorplan_engine.electrical.route_bands import (
    WALL_DRILL_MAX,
    across_axis,
    along_band,
    below_ceiling,
    ceiling_passes,
    crossings,
    drillable_walls,
)
from floorplan_engine.model.geometry import Vec
from tests.conftest import make_plan
from tests.electrical.test_routing import _two_rooms


def test_crossings_are_the_pieces_across_the_bands() -> None:
    _, walls, passes = _two_rooms()
    path = [Vec(250, 300), Vec(5000, 300), Vec(5000, 1500), Vec(2000, 1500)]
    found = crossings(path, [*walls, *passes])
    assert [(round(a.x), round(a.y), round(b.x), round(b.y)) for a, b in found] == [
        (3000, 300, 3100, 300),
        (3100, 1500, 3000, 1500),
    ]
    assert crossings(path, []) == [] and crossings(path[:1], walls) == []


def test_below_ceiling_and_ceiling_passes() -> None:
    """A door with its top under the ceiling is a band on the ceiling; one up to the ceiling and a
    window are not; a door without a height is DOOR_TOP_MM high."""
    from floorplan_engine.model.geometry import DOOR_TOP_MM, room_geometries
    from floorplan_engine.validation.plan import validate_plan

    plan = make_plan(
        [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}],
        [
            {"wall": "w1", "type": "door", "offset": 500, "width": 900},
            {"wall": "w2", "type": "door", "offset": 500, "width": 900, "height": 2700},
            {"wall": "w3", "type": "opening", "offset": 500, "width": 1200, "height": 2200},
            {"wall": "w4", "type": "window", "offset": 500, "width": 1200, "height": 1400},
        ],
    )
    (o1, o2, o3, o4) = plan.rooms[0].openings
    ceiling = plan.ceiling_height
    assert ceiling > DOOR_TOP_MM
    assert below_ceiling(o1, ceiling) and below_ceiling(o3, ceiling)
    assert not below_ceiling(o2, ceiling) and not below_ceiling(o4, ceiling)
    _, contours = validate_plan(plan)
    geoms = list(room_geometries(plan, contours))
    strips = ceiling_passes(geoms, ceiling)
    assert len(strips) == 2
    assert not ceiling_passes(geoms, DOOR_TOP_MM)  # a ceiling at the door tops: nothing above


@pytest.mark.parametrize("thickness", [100, 400])
def test_partition_inside_one_room_is_drillable(thickness: int) -> None:
    """A wall with the same room on both sides (the partition of an entrance
    hall inside the kitchen-living room, 1900 long from the outer wall) is drilled by the same
    rule as a wall between rooms: one band through its thickness, both sides merged; a thick one
    (a box) is not. Room 6000×4000 with the partition at x 2950…3050, y 0…1900."""
    from floorplan_engine.model.geometry import room_geometries
    from floorplan_engine.validation.plan import validate_plan

    stub = {"thickness": thickness}
    plan = make_plan(
        [
            {"length": 4000},
            {"length": 6000},
            {"length": 4000},
            {"length": 2950},
            {"length": 1900, "turn": 270, **stub},
            {"length": 100, "turn": 270, **stub},
            {"length": 1900, **stub},
            {"length": 2950},
        ]
    )
    _, contours = validate_plan(plan)
    geoms = list(room_geometries(plan, contours))
    bands = drillable_walls(geoms)
    if thickness > WALL_DRILL_MAX:
        assert bands == []
        return
    assert len(bands) == 1
    assert bands[0].bounds == pytest.approx((2950, 0, 3050, 1900))


@pytest.mark.parametrize(("length", "drilled"), [(600, False), (1000, False), (1100, True)])
def test_short_ledge_inside_one_room_is_not_drilled(length: int, drilled: bool) -> None:
    """A wall inside one room no longer than LEDGE_MAX (the end of a bathroom
    wall sticking 600 into the kitchen-living room, vavilovykh-11) is gone round, not drilled; a
    longer one is a partition (2026-11-24). Room 6000×4000, a 100-thick wall at x 2950…3050 from
    the bottom outer wall."""
    from floorplan_engine.electrical.route_bands import LEDGE_MAX
    from floorplan_engine.model.geometry import room_geometries
    from floorplan_engine.validation.plan import validate_plan

    assert (length > LEDGE_MAX) is drilled
    stub = {"thickness": 100}
    plan = make_plan(
        [
            {"length": 4000},
            {"length": 6000},
            {"length": 4000},
            {"length": 2950},
            {"length": length, "turn": 270, **stub},
            {"length": 100, "turn": 270, **stub},
            {"length": length, **stub},
            {"length": 2950},
        ]
    )
    _, contours = validate_plan(plan)
    bands = drillable_walls(list(room_geometries(plan, contours)))
    assert len(bands) == int(drilled)


def test_marked_partition_is_never_a_ledge() -> None:
    """A short wall marked `partition: true` (a plasterboard box) stays drillable (2026-12-20)."""
    from floorplan_engine.electrical.route_bands import ledges
    from floorplan_engine.model.geometry import room_geometries
    from floorplan_engine.validation.plan import validate_plan

    stub = {"thickness": 100, "partition": True}
    plan = make_plan(
        [
            {"length": 4000},
            {"length": 6000},
            {"length": 4000},
            {"length": 2950},
            {"length": 600, "turn": 270, **stub},
            {"length": 100, "turn": 270, **stub},
            {"length": 600, **stub},
            {"length": 2950},
        ]
    )
    _, contours = validate_plan(plan)
    geoms = list(room_geometries(plan, contours))
    assert ledges(geoms) == []
    assert len(drillable_walls(geoms)) == 1


WALL = box(3000, 0, 3100, 3000)  # a 100 wall along y


@pytest.mark.parametrize(
    ("band", "at", "axis"),
    [
        (WALL, Vec(3050, 1500), 0),  # a wall along y is crossed along x
        (box(0, 3000, 3000, 3100), Vec(1500, 3050), 1),
        (box(0, 0, 400, 400), Vec(200, 200), None),  # chords alike: no axis
        (WALL, Vec(2000, 1500), None),  # outside the band
    ],
)
def test_across_axis_is_that_of_the_wall_thickness(
    band: Polygon, at: Vec, axis: int | None
) -> None:
    assert across_axis(band, at) == axis


def test_corner_of_two_walls_has_no_axis() -> None:
    corner = unary_union([box(3000, 0, 3100, 1000), box(3000, 900, 4000, 1000)])
    assert isinstance(corner, Polygon)
    assert across_axis(corner, Vec(3050, 950)) is None
    assert across_axis(corner, Vec(3050, 300)) == 0


@pytest.mark.parametrize(
    ("a", "b", "along"),
    [
        ((3050, 500), (3050, 1000), True),  # along the wall inside it
        ((2900, 500), (3200, 500), False),  # straight across
        ((2900, 400), (3200, 700), True),  # slanted through it
        ((3000, 500), (3000, 1000), False),  # on its face, not inside
        ((1000, 500), (1000, 1000), False),  # away from it
    ],
)
def test_along_band(a: tuple[float, float], b: tuple[float, float], along: bool) -> None:
    assert along_band(Vec(*a), Vec(*b), [WALL]) is along
