"""What the views of the elevations sheets share (drawing/views.py)."""

from __future__ import annotations

from itertools import pairwise

from floorplan_engine.drawing.views import spread


def test_spread_keeps_order_gap_and_bounds() -> None:
    assert spread([0, 1, 2], 2.0, 0, 100) == [0, 2, 4]
    assert spread([10, 30], 2.0, 0, 100) == [10, 30]  # far apart: in their own places
    out = spread([98, 99, 100], 2.0, 0, 100)
    assert out[-1] <= 100 and all(b - a >= 2.0 - 1e-9 for a, b in pairwise(out))
