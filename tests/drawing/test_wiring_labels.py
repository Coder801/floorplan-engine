"""Wiring sheet labels: text direction, metres, the label box, soft areas, bundle piece texts."""

from __future__ import annotations

import math

import pytest

from floorplan_engine.drawing.wiring_labels import (
    LENGTH_MM,
    Labels,
    _readable,
    length_label,
    metres,
)
from floorplan_engine.model.geometry import Vec


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        (Vec(1, 0), Vec(1, 0)),
        (Vec(-1, 0), Vec(1, 0)),
        (Vec(0, 1), Vec(0, 1)),
        (Vec(0, -1), Vec(0, 1)),
        (Vec(-1, 1), Vec(1, -1)),  # left-up → right-down
        (Vec(1, -1), Vec(1, -1)),
        (Vec(1e-12, -1), Vec(-1e-12, 1)),  # almost vertical down: vertical within tolerance
    ],
)
def test_readable_reads_left_to_right_or_bottom_up(direction: Vec, expected: Vec) -> None:
    assert _readable(direction) == expected


@pytest.mark.parametrize(
    ("mm", "text"), [(0, "0,0"), (1000, "1,0"), (1260, "1,3"), (12340, "12,3"), (49, "0,0")]
)
def test_metres_with_comma(mm: float, text: str) -> None:
    assert metres(mm) == text


@pytest.mark.parametrize("along", [Vec(1, 0), Vec(0, 1)])
def test_label_box_covers_the_real_text_with_descender(along: Vec) -> None:
    """A label's reserved box is the drawn text's extents, descender included: two labels the
    placer puts side by side never overlap on the sheet."""
    from ezdxf import bbox

    from floorplan_engine.drawing.layers import add_text, new_document

    labels = Labels([])
    center = Vec(1000, 1000)
    text = "↑h1,0"
    rect = labels._rect(text, center, along)
    msp = new_document().modelspace()  # with the sheet text style: its font
    add_text(msp, text, center, LENGTH_MM, "0", math.degrees(math.atan2(along.y, along.x)))
    ext = bbox.extents(msp.query("TEXT"))
    tol = 1e-6
    x0, y0, x1, y1 = rect.bounds
    assert x0 <= ext.extmin.x + tol and y0 <= ext.extmin.y + tol
    assert x1 >= ext.extmax.x - tol and y1 >= ext.extmax.y - tol


def test_labels_keep_off_soft_areas_but_not_at_any_cost() -> None:
    """The point labels of the electrical sheet (avoid): a wiring label takes another spot if it
    has one, and still goes there when it has none, so the printed sheet loses nothing."""
    from shapely.geometry import box

    labels = Labels([])
    first, second = (Vec(0, 0), Vec(1, 0)), (Vec(0, 100), Vec(1, 0))
    labels.avoid(box(-50, -50, 50, 50))
    placed = labels.place("↓h1,0", [first, second])
    assert placed is not None and placed[1] == second[0]
    alone = Labels([])
    alone.avoid(box(-50, -50, 50, 50))
    assert alone.place("↓h1,0", [first]) is not None


def test_length_label_gives_the_stacks() -> None:
    """Decision 2026-12-14: a stack is drawn as one line, the label tells the lanes apart."""
    assert length_label(2000.0, 1) == "L2,0"
    assert length_label(2000.0, 3, [3]) == "L2,0 ×3"  # one stack: one line, ×3
    assert length_label(2000.0, 5, [3, 2]) == "L2,0 ×5 (3+2)"
    assert length_label(2000.0, 2, [1, 1]) == "L2,0 ×2"  # no stack: lanes as before
    # Shared conduits (decision 2026-12-15): square brackets, a single one is told too
    assert length_label(2000.0, 5, [3, 2], in_conduit=True) == "L2,0 ×5 [3+2]"
    assert length_label(2000.0, 3, [3], in_conduit=True) == "L2,0 ×3 [3]"
    assert length_label(2000.0, 2, [1, 1], in_conduit=True) == "L2,0 ×2"
