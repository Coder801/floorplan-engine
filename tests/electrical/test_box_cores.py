"""Cores of a junction box (electrical/box_cores.py): the number of cores from a cable type and
the colours of a cable line by role."""

from __future__ import annotations

import pytest

from floorplan_engine.electrical.box_cores import Core, cores, line_core_list


@pytest.mark.parametrize(
    ("mark", "n"),
    [("3x1.5", 3), ("NYM 5х2,5", 5), ("2x4", 2), ("4×1.5", 4), ("UTP cat.6", None),
     ("7x1.5", None), ("", None)],
)  # fmt: skip
def test_cores_from_cable_type(mark: str, n: int | None) -> None:
    assert cores(mark) == n


def test_line_of_two_cables_takes_a_traveller_pair_in_the_last() -> None:
    """A pass switch A on two 2-core cables: L in the first, T1 and T2 in the last."""
    got, short = line_core_list((2, 2), [("L", None), ("T1", None), ("T2", None)])
    assert not short
    assert got == [
        Core("brown", "L", cable=0),
        Core("blue", None, cable=0),
        Core("brown", "T1", cable=1),
        Core("blue", "T2", remark="brown", cable=1),
    ]


def test_too_few_cores_is_reported() -> None:
    got, short = line_core_list((2,), [("L", None), ("SW", 1), ("SW", 2)])
    assert short
    assert [c.role for c in got] == ["L", "SW"]
