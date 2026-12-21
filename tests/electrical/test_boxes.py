"""Box spots in a row (decision 2026-12-21): boxes.in_line and boxes.pick_in_line."""

from __future__ import annotations

from collections.abc import Callable

from floorplan_engine.electrical.boxes import (
    LINE_UP_REACH,
    LINE_UP_SHIFT,
    box_apart,
    in_line,
    pick_in_line,
)
from floorplan_engine.model.geometry import Vec


def test_in_line_needs_one_axis_and_a_near_box() -> None:
    mate = Vec(1000, 1000)
    assert in_line(Vec(1000, 1600), [mate])  # same x
    assert in_line(Vec(400, 1000), [mate])  # same y
    assert not in_line(Vec(1100, 1300), [mate])  # diagonal
    assert not in_line(Vec(1000, 1000 + LINE_UP_REACH + 100), [mate])  # too far to matter
    assert not in_line(Vec(0, 0), [])


def test_pick_in_line_shifts_a_little_never_far() -> None:
    def rank(mates: list[Vec]) -> Callable[[Vec], int]:
        return lambda p: 0 if in_line(p, mates) else 2

    best, lined = Vec(1100, 1300), Vec(1000, 1300)
    spots = [((0.0,), best), ((1.0,), lined), ((2.0,), Vec(1200, 1400))]
    # The mate at (1000, 1000): the spot in its column beside the best one is taken
    assert pick_in_line(spots, rank([Vec(1000, 1000)])) == lined
    # No spot in line: the best one
    assert pick_in_line(spots, rank([Vec(5000, 5000)])) == best
    # A spot in line but further than LINE_UP_SHIFT from the best: the best one
    far = Vec(1100 - LINE_UP_SHIFT - 100, 1300 + 100)
    spots_far = [((0.0,), best), ((1.0,), far)]
    assert pick_in_line(spots_far, rank([Vec(far.x, 0)])) == best
    assert pick_in_line([], rank([])) is None


def test_boxes_are_not_diagonally_next_to_each_other() -> None:
    """Decision 2026-12-22: BOX_SPACING along x or y; two boxes 100 mm apart on both axes are too
    close (a cable out of one runs by the other), in a row 200 mm apart are not."""
    assert not box_apart(Vec(2050, 2050), Vec(2150, 2150))
    assert box_apart(Vec(2050, 2050), Vec(2250, 2050))
    assert box_apart(Vec(2050, 2050), Vec(2150, 2250))
    assert not box_apart(Vec(2050, 2050), Vec(2150, 2050))
