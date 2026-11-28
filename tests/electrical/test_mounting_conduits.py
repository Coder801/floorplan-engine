"""Conduit sizes: by cable type, shared conduits by fill, pieces."""

from __future__ import annotations

import math

import pytest

from floorplan_engine.electrical.mounting_conduits import (
    cable_area,
    conduit_diameter,
    pair_diameter,
    shared_diameter,
)


def test_conduit_diameter_by_section() -> None:
    marks = ("3x1.5", "3x2.5", "3x4", "5x10", "UTP")
    # a flat 3×1.5 is up to 11.5 mm wide: it takes a Ø20, not a Ø16 (studio data 2026-11-11)
    assert [conduit_diameter(m) for m in marks] == [20, 20, 25, 32, 20]


def test_pair_diameter_by_larger_section() -> None:
    assert pair_diameter("3x1.5", "3x1.5") == 25
    assert pair_diameter("3x1.5", "3x2.5") == 32
    assert pair_diameter("UTP", "3x1.5") == 32  # unreadable: as 2.5 mm²


def test_shared_diameter_by_fill_matches_the_size_tables() -> None:
    """40 % of the inner cross-section (decision 2026-11-13) gives the sizes the studio named
    for one cable and for a chain pair, and at most three cables in a Ø32."""
    assert cable_area("3x1.5") == pytest.approx(math.pi / 4 * 5.5 * 11.5)
    assert cable_area("5x2.5") == pytest.approx(math.pi / 4 * 6.0 * 13.0 * 5 / 3)
    assert cable_area("UTP") is None and cable_area("3x10") is None
    for mark in ("3x1.5", "3x2.5", "3x4", "3x6"):
        assert shared_diameter([mark]) == conduit_diameter(mark)
    for a, b in (("3x1.5", "3x1.5"), ("3x1.5", "3x2.5"), ("3x2.5", "3x2.5"), ("3x4", "3x6")):
        assert shared_diameter([a, b]) == pair_diameter(a, b)
    assert shared_diameter(["3x1.5"] * 3) == 32 and shared_diameter(["3x2.5"] * 3) == 32
    assert shared_diameter(["3x1.5"] * 4) is None  # more than a Ø32 takes
    assert shared_diameter(["3x1.5", "UTP"]) is None and shared_diameter([]) is None
