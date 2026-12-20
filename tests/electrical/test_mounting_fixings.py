"""Fixing spots along routes and their counts."""

from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from floorplan_engine.electrical.mounting_fixings import (
    PAD,
    fixing_counts,
    fixing_spans,
    plan_fixings,
    spots,
)
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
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


def _straight(rid: str, stack: bool) -> Run:
    path = (Vec(0, 0), Vec(3000, 0))
    return Run(rid, rid, "3x1.5", False, "board", rid, path, 3000.0, 0.0, 0.0, 0.0, stack=stack)


def test_a_pad_per_stack_split_evenly() -> None:
    """Decisions 2026-12-14 and 2026-12-20: bare flat cables lie up to four on one pad, five are
    split evenly, 3 + 2, on two pads side by side; a heavy line (no stack) on a pad of its own, at
    the same spot."""
    runs = (*(_straight(f"s{k}", True) for k in range(5)), _straight("oven", False))
    wiring = Wiring(2700.0, False, (), runs)
    spots_ = plan_fixings(wiring, "none")
    assert spots_ and all(f.keys == (PAD,) * 3 for f in spots_)
    assert all(sorted(len(st) for st in f.stacks) == [1, 2, 3] for f in spots_)
    assert all(("oven",) in f.stacks for f in spots_)
    counts = fixing_counts(wiring, "none")
    assert counts[(PAD, "ceiling")] == 3 * len(spots_)
    # Without stacks (as before 2026-12-14): a pad per cable
    single = Wiring(2700.0, False, (), tuple(replace(r, stack=False) for r in runs))
    assert fixing_counts(single, "none")[(PAD, "ceiling")] == 6 * len(spots_)
    # In conduit nothing stacks: a clip per conduit, as before
    assert all(not f.stacks for f in plan_fixings(wiring, "ceiling"))


def test_pads_share_the_cables_evenly() -> None:
    """Decision 2026-12-20: up to four on a pad, more split evenly: nine flat cables on three pads
    of three, not 4 + 4 + 1; every spot of the stretch is one row."""
    runs = tuple(_straight(f"s{k}", True) for k in range(9))
    spots_ = plan_fixings(Wiring(2700.0, False, (), runs), "none")
    assert spots_ and all(sorted(len(st) for st in f.stacks) == [3, 3, 3] for f in spots_)
    assert len({f.row for f in spots_}) == 1
    assert all(f.ends == (Vec(0, 0), Vec(3000, 0)) for f in spots_)
