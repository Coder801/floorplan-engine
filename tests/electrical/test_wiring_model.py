"""Wiring result types (electrical/wiring_model.py): a line of several cables."""

from __future__ import annotations

import pytest

from floorplan_engine.electrical.wiring_model import Run, Wiring, cable_count, cable_parts
from floorplan_engine.model.geometry import Vec


def _run(rid: str, mark: str, length: float) -> Run:
    path = (Vec(0, 0), Vec(length, 0))
    return Run(rid, "QF1", mark, False, "box_1", "p", path, length, 0.0, 0.0, 0.0)


def test_cable_parts_of_a_line() -> None:
    """Decision 2026-12-18: only 2- and 3-core cable on site, a line may be several cables."""
    assert cable_parts("3x1.5") == ("3x1.5",)
    assert cable_parts("2x1.5+2x1.5") == ("2x1.5", "2x1.5")
    assert cable_parts("3x1.5 + 2x1.5") == ("3x1.5", "2x1.5")
    assert cable_count("UTP cat.6") == 1 and cable_count("3x1.5+2x1.5") == 2


def test_length_by_mark_counts_each_cable_of_a_line() -> None:
    wiring = Wiring(2700.0, False, (), (_run("a", "3x1.5", 2000), _run("b", "2x1.5+2x1.5", 1500)))
    assert wiring.by_mark() == pytest.approx({"2x1.5": 3.0, "3x1.5": 2.0})
