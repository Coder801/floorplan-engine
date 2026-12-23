"""Dimensions of a wall elevation (drawing/wall_dims.py): chains under the
floor through the axes and the opening edges, values that never sit inside a neighbouring
segment, heights on the right, level marks in metres."""

from __future__ import annotations

import itertools
from dataclasses import replace
from typing import Any

from ezdxf.entities.text import Text

from floorplan_engine.drawing.ceiling_room import Pen
from floorplan_engine.drawing.clashes import hit, text_box
from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.wall_dims import (
    MIN_STEP_MM,
    axis_x,
    chain_rows,
    draw_chains,
    draw_heights,
    level_text,
    merge_stops,
)
from floorplan_engine.electrical.elevation_views import (
    BoxView,
    OpeningView,
    PointView,
    WallElevation,
)
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import PointType


def _wall(**kw: Any) -> WallElevation:
    return replace(WallElevation("r", "Р", "w1", 1, 3000, 2700, False), **kw)


def test_axis_is_the_middle_of_the_points_own_posts() -> None:
    assert axis_x(1000, 0.0) == 1000
    assert axis_x(1000, -1.0) == 1000 - 71  # a switch left of the block's middle


def test_chain_runs_through_the_frames_and_the_opening_edges() -> None:
    """A shared frame is one stop at its middle (2026-12-23: its posts gave "36 36" inside the
    frame); each point's own axis is in the table of points."""
    e = _wall(
        points=(
            PointView("s", 1, PointType.SOCKET, 500, 300, 1, slot=-0.5, block=2),
            PointView("k", 2, PointType.SWITCH, 500, 300, 1, slot=0.5, block=2),
            PointView("b", 3, PointType.SCONCE, 500, 1700, 1),  # a sconce over the frame
        ),
        openings=(OpeningView("door", 1800, 2600, 0, 2100, False),),
    )
    rows = chain_rows(e)
    assert rows == [[0.0, 500.0, 1800.0, 2600.0, 3000.0], [0.0, 3000.0]]
    assert chain_rows(_wall()) == [[0.0, 3000.0]]  # nothing on it: the whole wall once


def test_close_stops_are_one_the_stronger_stays() -> None:
    """Stops closer than MIN_STEP_MM are one: the corner over an opening edge, the edge over a
    point, a point over a box; of two of a kind the first stays."""
    e = _wall(
        points=(
            PointView("s", 1, PointType.SOCKET, 1010, 300, 1),
            PointView("t", 2, PointType.SOCKET, 2000, 300, 1),
            PointView("u", 3, PointType.SOCKET, 2020, 300, 1),
        ),
        boxes=(BoxView("box_1", "К1", 1020, 2600, 80),),
        openings=(OpeningView("door", 10, 900, 0, 2100, False),),
    )
    assert chain_rows(e)[0] == [0.0, 900.0, 1010.0, 2000.0, 3000.0]
    assert merge_stops({0: 0, 10: 0}) == [0, 10]  # a wall shorter than the step keeps its corners
    assert all(b - a >= MIN_STEP_MM for a, b in itertools.pairwise(chain_rows(e)[0]))


def _chain_texts(rows: list[list[float]]) -> list[tuple[str, tuple[float, float, float, float]]]:
    psp = new_document().layouts.new("t")
    pen = Pen(psp, Vec(0, 0), 0, 0, 20)
    draw_chains(pen, rows, lambda x: x / 20, 0.0)
    return [(t.dxf.text, text_box(t)) for t in psp.query("TEXT") if isinstance(t, Text)]


def test_chain_values_add_up_and_never_overlap() -> None:
    rows = [[0.0, 189.0, 260.0, 296.0, 366.0, 630.0, 3000.0], [0.0, 3000.0]]
    texts = _chain_texts(rows)
    values = [int(s) for s, _ in texts]
    assert sum(values[:-1]) == 3000 and values[-1] == 3000
    boxes = [b for _, b in texts]
    assert not any(hit(a, b) for k, a in enumerate(boxes) for b in boxes[k + 1 :])


def test_a_short_segment_puts_its_value_under_the_line_not_beside() -> None:
    """2026-12-23: "71" and "36" side by side read as "7136"; a value too wide for its segment
    goes under the line, centred on it, never into the next segment."""
    texts = dict(_chain_texts([[0.0, 1000.0, 1036.0, 2000.0]]))
    b = texts["36"]
    mid = (1000 + 1036) / 2 / 20
    assert abs((b[0] + b[2]) / 2 - mid) < 0.01
    assert b[3] < texts["1000"][1]  # below the line, the in-place values are over it


def test_short_segments_side_by_side_push_their_values_aside() -> None:
    """Four short segments in a row (the living room wall 12 of nahirna-16 at 1:25: 64, 72, 4,
    50 mm... between socket axes) still give values that do not touch (2026-12-23)."""
    psp = new_document().layouts.new("t")
    pen = Pen(psp, Vec(0, 0), 0, 0, 25)
    stops = [0.0, 430.0, 1500.0, 1564.0, 1636.0, 1640.0, 1690.0, 1870.0, 3870.0]
    draw_chains(pen, [stops, [0.0, 3870.0]], lambda x: x / 25, 0.0)
    boxes = [text_box(t) for t in psp.query("TEXT") if isinstance(t, Text)]
    assert len(boxes) == 9
    assert not any(hit(a, b) for k, a in enumerate(boxes) for b in boxes[k + 1 :])


def test_heights_spread_close_values_apart() -> None:
    psp = new_document().layouts.new("t")
    pen = Pen(psp, Vec(0, 0), 0, 0, 25)
    boxes = draw_heights(pen, [(850.0, "850"), (900.0, "900"), (1100.0, "1100")], 100, 0, 25, 200)
    assert len(boxes) == 3
    assert not any(hit(a, b) for k, a in enumerate(boxes) for b in boxes[k + 1 :])


def test_level_marks_in_metres() -> None:
    assert level_text(0) == "±0,000"
    assert level_text(2950) == "+2,950"
    assert level_text(-150) == "−0,150"
