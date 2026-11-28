"""Fixing spots along routes and their counts."""

from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from floorplan_engine.electrical.mounting_fixings import (
    fixing_spans,
    spots,
)
from tests.electrical.test_estimate import _wiring


def test_spots_offset_from_ends_and_no_closer_than_step() -> None:
    """Decision 2026-11-17: the step is the smallest gap, as many fixings as fit."""
    got = spots(1000.0, 300.0, 50.0)
    assert got[0] == pytest.approx(50.0) and got[-1] == pytest.approx(950.0)
    gaps = [b - a for a, b in itertools.pairwise(got)]
    assert min(gaps) >= 300.0 - 1e-6 and len(got) == 4  # 900 mm inside: 3 gaps of 300
    assert spots(400.0, 300.0, 50.0) == pytest.approx([50.0, 350.0])  # exactly one step
    assert spots(1150.0, 500.0, 50.0) == pytest.approx([50.0, 575.0, 1100.0])  # 2 gaps of 525
    assert len(spots(1000.0, 500.0, 50.0)) == 2  # 900 inside: not two gaps of 450


def test_spots_short_pieces() -> None:
    assert spots(80.0, 300.0, 50.0) == [40.0]  # up to 2·offset: one in the middle
    assert spots(400.0, 500.0, 50.0) == [200.0]  # the end ones would be 300 apart: the middle
    assert spots(30.0, 300.0, 50.0) == []  # shorter than offset: held by the neighbours
    assert spots(0.0, 300.0, 50.0) == []


def test_fixing_spans_by_surface() -> None:
    """Plan part on the ceiling (or the floor for a floor route), rises on the walls; the ends in
    boxes are not fixed."""
    wiring, _ = _wiring()
    r = wiring.runs[0]
    spans = fixing_spans(r, "ceiling")
    assert spans[0] == (True, "ceiling", r.plan_mm)
    assert [s[:2] for s in spans[1:]] == [(False, "wall"), (False, "wall")]
    assert sum(s[2] for s in spans) == pytest.approx(r.length_mm - r.ends_mm)
    floor = replace(r, route="floor")
    assert all(s[0] for s in fixing_spans(floor, "none"))
    assert fixing_spans(floor, "none")[0][1] == "floor"
