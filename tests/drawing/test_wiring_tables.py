"""Notes under the wiring sheet's cable table: stacks and shared conduits."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from floorplan_engine.drawing.wiring_tables import wiring_notes, write_fixings
from floorplan_engine.electrical.fixing_layout import CSV_HEADER, csv_rows, fixing_layout
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language


def test_notes_explain_the_stacks_only_with_stacks() -> None:
    run = Run("w1", "QF1", "3x1.5", False, "board", "p", (Vec(0, 0), Vec(1000, 0)), 1000.0, 0.0,
              0.0, 0.0)  # fmt: skip
    plain = Wiring(2700.0, False, (), (run,))
    stacked = Wiring(2700.0, False, (), (replace(run, stack=True),))
    assert not any("(3+2)" in n for n in wiring_notes(plain, "ru"))
    assert any("(3+2)" in n and "4 плоских" in n for n in wiring_notes(stacked, "ru"))


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_notes_explain_shared_conduits_only_when_shared(lang: Language) -> None:
    run = Run("w1", "QF1", "3x1.5", False, "board", "p", (Vec(0, 0), Vec(1000, 0)), 1000.0, 0.0,
              0.0, 0.0)  # fmt: skip
    two = (run, replace(run, id="w2"))
    shared = Wiring(2700.0, False, (), two, conduit="ceiling")
    assert any("[3+2]" in n and "3 " in n for n in wiring_notes(shared, lang))
    assert not any("(3+2)" in n for n in wiring_notes(shared, lang))
    alone = replace(shared, runs=tuple(replace(r, heavy=True) for r in two))
    assert not any("[3+2]" in n for n in wiring_notes(alone, lang))
    bare = replace(shared, conduit="none")
    assert not any("[3+2]" in n for n in wiring_notes(bare, lang))


def test_fixings_csv_has_a_header_and_a_line_per_spot(tmp_path: Path) -> None:
    from tests.electrical.test_fixing_layout import _room

    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    path = write_fixings(rough, tmp_path / "out" / "fixings.csv")
    with path.open(encoding="utf-8") as fh:
        lines = list(csv.reader(fh))
    assert tuple(lines[0]) == CSV_HEADER
    assert [tuple(r) for r in lines[1:]] == csv_rows(rough.rows, rough.drops)
