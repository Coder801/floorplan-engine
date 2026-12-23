"""Fixing spots along routes and their counts."""

from __future__ import annotations

import itertools
import math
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


@pytest.mark.parametrize("length", [40.0, 300.0, 549.0, 600.0, 1000.0, 1100.0, 1101.0, 3000.0])
def test_spots_are_even_and_no_farther_apart_than_the_step(length: float) -> None:
    """Decision 2026-12-23: the step is the largest gap, closer is fine. The end fixings offset
    from the ends, the gaps between them equal and none over the step; a stretch too short for
    two fixings a step apart — one in the middle; shorter than the offset — none."""
    step, offset = 500.0, 50.0
    found = spots(length, step, offset)
    if length < offset:
        assert found == []
        return
    if length - 2 * offset < step:
        assert found == [length / 2]
        assert length / 2 <= step / 2 + offset  # from either end, so across a turn under a step
        return
    assert found[0] == pytest.approx(offset) and found[-1] == pytest.approx(length - offset)
    gaps = [b - a for a, b in itertools.pairwise(found)]
    assert all(g <= step + 1e-9 for g in gaps)
    assert max(gaps) - min(gaps) < 1e-9  # evenly
    assert len(gaps) == math.ceil((length - 2 * offset) / step - 1e-9)  # no more than needed


def test_spots_examples() -> None:
    """A step is the largest gap (2026-12-23): 900 mm inside at 300 — three gaps of 300; at 500 —
    two of 450, not one of 900; 1050 inside — three of 350."""
    assert spots(1000.0, 300.0, 50.0) == pytest.approx([50.0, 350.0, 650.0, 950.0])
    assert spots(400.0, 300.0, 50.0) == pytest.approx([50.0, 350.0])  # exactly one step
    assert spots(1000.0, 500.0, 50.0) == pytest.approx([50.0, 500.0, 950.0])
    assert spots(1150.0, 500.0, 50.0) == pytest.approx([50.0, 400.0, 750.0, 1100.0])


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
