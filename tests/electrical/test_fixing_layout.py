"""The fixing rows of the ceiling views (decisions 2026-12-20 and 2026-12-22,
electrical/fixing_layout.py): rows with their binding and their table line, the wall drops,
out/fixings.csv — the same spots as the estimate."""

from __future__ import annotations

import itertools
import re
from collections import Counter
from dataclasses import replace
from typing import Any

import pytest

from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.fixing_layout import (
    CSV_HEADER,
    FixingRow,
    SpotMark,
    clamp_total,
    csv_rows,
    fixing_layout,
    row_titles,
)
from floorplan_engine.electrical.mounting_fixings import (
    CLAMP,
    CLIP,
    PAD,
    fixing_counts,
    plan_fixings,
)
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan, wall_point

WALLS = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]


def _room(conduit: str = "none") -> tuple[Plan, Any, Electrical, Wiring]:
    """A 3000 × 4000 room, the panel on w1, sockets on w3, two downlights on the ceiling."""
    from floorplan_engine.electrical.wiring import box_wiring

    plan = make_plan(WALLS, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    points = [
        wall_point("s1", "socket", 600, 300, "QF1"),
        wall_point("s2", "socket", 1500, 300, "QF1"),
        wall_point("s3", "socket", 2400, 300, "QF2"),
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [800, 1000], "group": "QF3"},
        {"id": "l2", "room": "r", "type": "downlight", "ceiling": [2200, 3000], "group": "QF3"},
    ]
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    elec = Electrical.model_validate({"points": points, "board": board, "conduit": conduit})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return plan, contours, elec, wiring


@pytest.mark.parametrize("conduit", ["none", "ceiling", "walls"])
def test_rows_hold_the_same_spots_as_the_estimate(conduit: str) -> None:
    """Single source (decision 2026-12-20): the rows have every plan spot once, with the items the
    estimate counts on the ceiling; a conduit clip row is a row like a pad one."""
    plan, contours, elec, wiring = _room(conduit)
    rough = fixing_layout(plan, contours, elec, wiring)
    spots = [s for row in rough.rows for s in row.spots]
    assert len(spots) == len(plan_fixings(wiring, elec.conduit_level)) > 0
    items = Counter(k for s in spots for k in s.keys)
    counts = fixing_counts(wiring, elec.conduit_level)
    assert items == Counter({k: n for (k, surface), n in counts.items() if surface == "ceiling"})
    bare = conduit == "none"
    assert all(set(s.keys) == {PAD} if bare else s.keys[0].startswith(CLIP) for s in spots)
    assert all(row.in_conduit is not bare for row in rough.rows)


def test_rows_are_numbered_per_room_and_bound_to_its_walls() -> None:
    """Rows "Р1", "Р2"… from the top left; a spot "Р1.2"; the offsets as on the ceiling views:
    from the left and the bottom wall of the room."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    view = ceiling_views(plan, contours, elec, wiring)[0]
    o = view.origin
    assert [r.label for r in rough.rows] == [f"Р{n}" for n in range(1, len(rough.rows) + 1)]
    for row in rough.rows:
        assert row.left == view.left and row.bottom == view.bottom
        assert [s.label for s in row.spots] == [
            f"{row.label}.{k}" for k in range(1, len(row.spots) + 1)
        ]
        for s in row.spots:
            assert (s.x, s.y) == (round(s.at.x - o.x), round(s.at.y - o.y))
        if row.axis == "h":
            assert row.offset == round(row.spots[0].at.y - o.y)
            assert row.first == row.spots[0].x
            assert [s.x for s in row.spots] == sorted(s.x for s in row.spots)
        elif row.axis == "v":
            assert row.offset == round(row.spots[0].at.x - o.x)
            assert row.first == row.spots[0].y
        if len(row.spots) > 1:
            gaps = {round((b.at - a.at).length()) for a, b in itertools.pairwise(row.spots)}
            assert row.step is not None and all(abs(g - row.step) <= 1 for g in gaps)
        assert row.guide


def _row(axis: str | None, n: int, step: float | None = 500.0) -> FixingRow:
    spots = tuple(
        SpotMark(
            f"Р3.{k + 1}", Vec(300.0 + 500 * k, 1450.0), 300.0 + 500 * k, 1450.0, (PAD,), ("w",)
        )
        for k in range(n)
    )
    return FixingRow(
        "r", "Кухня", "ceiling", "Р3", axis, 1450.0, 300.0, step, spots, (), "1.A", "1.B", False
    )


def test_binding_reads_axis_first_step_count() -> None:
    """The row for the installer: the axis from its wall, the first spot from the other wall,
    the step and the count; one spot — only where it is."""
    assert _row("h", 8).binding("ru") == "Р3: Y 1450 от 1.B · X 300 от 1.A · шаг 500 · ×8"
    assert _row("h", 8).binding("uk") == "Р3: Y 1450 від 1.B · X 300 від 1.A · крок 500 · ×8"
    assert _row("v", 2).binding("ru", label=False) == "X 1450 от 1.A · Y 300 от 1.B · шаг 500 · ×2"
    assert _row("h", 1, None).binding("ru") == "Р3: Y 1450 от 1.B · X 300 от 1.A"
    edge = FixingRow(**{**_row("h", 2).__dict__, "left": None})
    assert "X 300 от края" in edge.binding("ru")


def test_table_line_splits_the_binding_into_columns() -> None:
    """The rows table beside a ceiling view (2026-12-22): the row, its axis from a wall, the first
    spot from the other wall, the step, the spots and what stands there, short."""
    assert row_titles("ru") == ("Ряд", "Ось ряда", "Первое", "Шаг", "Мест", "Что")
    assert _row("h", 8).cells("ru") == (
        "Р3",
        "Y 1450 от 1.B",
        "X 300 от 1.A",
        "500",
        "8",
        "площадка",
    )
    assert _row("v", 2).cells("uk")[1:3] == ("X 1450 від 1.A", "Y 300 від 1.B")
    assert _row("h", 1, None).cells("ru")[3] == "—"
    slanted = _row(None, 2)
    assert slanted.place("ru") == ("X 300 от 1.A", "Y 1450 от 1.B")
    floor = FixingRow(**{**_row("h", 2).__dict__, "plane": "floor"})
    assert floor.cells("ru")[0] == "Р3 (пол)"


def test_items_say_how_many_side_by_side() -> None:
    """One pad at every spot: "площадка"; two to three along the row: "площадка ×2–3"; clips by
    their conduit Ø."""
    row = _row("h", 3)
    two = replace(row.spots[1], keys=(PAD, PAD))
    three = replace(row.spots[2], keys=(PAD, PAD, PAD))
    assert replace(row, spots=(row.spots[0], two, three)).items("ru") == "площадка ×1–3"
    assert replace(row, spots=(two, two)).items("ru") == "площадка ×2"
    clips = replace(row.spots[0], keys=(f"{CLIP}.20", f"{CLIP}.16"))
    assert replace(row, spots=(clips,)).items("uk") == "кліпса Ø16 + кліпса Ø20"


@pytest.mark.parametrize(("conduit", "item"), [("none", CLAMP), ("walls", CLIP)])
def test_wall_drops_are_dowel_clamps_or_clips(conduit: str, item: str) -> None:
    """Decision 2026-12-20: bare cable down a wall is held by dowel clamps, conduit by clips; a
    drop is at the wall face on the plan, its heights from the top."""
    plan, contours, elec, wiring = _room(conduit)
    rough = fixing_layout(plan, contours, elec, wiring)
    assert rough.drops and all(d.item.startswith(item) for d in rough.drops)
    for d in rough.drops:
        assert d.heights == tuple(sorted(d.heights, reverse=True)) and d.count >= 1
        assert d.total == d.count * len(d.heights)
        assert d.key.startswith(f"clamp:{d.room}.") and d.code
        assert d.runs
    if conduit == "none":
        assert clamp_total(rough.drops) == sum(d.total for d in rough.drops) > 0
        assert not any(d.clips for d in rough.drops)
    else:
        assert clamp_total(rough.drops) == 0
        # The clip by the conduit Ø, as the estimate counts it
        for d in rough.drops:
            assert d.clips and all(k.startswith(f"{CLIP}.") for k in d.clips)
            if len(d.clips) == 1:
                assert d.item == d.clips[0]


def test_the_ceiling_view_holds_the_rows_and_the_wall_drops() -> None:
    """The plane view of a room (the ceiling, else the floor) shows its rows and marks its wall
    drops (2026-12-22); another plane of the room marks no drops."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    assert list(rough.views) == ["r"]
    view = rough.views["r"]
    assert view.plane == "ceiling"
    assert rough.room_rows("r") == rough.rows and rough.room_drops("r") == rough.drops
    assert rough.room_rows("r", "ceiling") == rough.rows and rough.room_rows("r", "floor") == ()
    assert rough.room_rows("nowhere") == ()
    assert rough.view_drops(view) == rough.drops
    floor = replace(view, plane="floor")
    assert rough.view_drops(floor) == ()


def test_a_floor_row_says_so() -> None:
    """Ceiling and floor rows of a room share one count: a floor row is "Р3 (пол)"."""
    row = FixingRow(**{**_row("h", 2).__dict__, "plane": "floor"})
    assert row.binding("ru").startswith("Р3 (пол): Y 1450")
    assert row.name("uk") == "Р3 (підлога)"
    assert _row("h", 2).name("ru") == "Р3"


def test_csv_has_a_line_per_spot_and_item_and_per_drop_height() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    rows = csv_rows(rough.rows, rough.drops)
    assert all(len(r) == len(CSV_HEADER) for r in rows)
    plan_lines = [r for r in rows if r[1] == "ceiling"]
    assert len(plan_lines) == sum(len(set(s.keys)) for row in rough.rows for s in row.spots)
    first = rough.rows[0].spots[0]
    line = plan_lines[0]
    assert line[2] == "Р1" and line[3] == first.label
    assert (line[5], line[6]) == (f"{first.x:.0f}", f"{first.y:.0f}")
    assert line[9] == PAD and int(line[10]) == first.keys.count(PAD)
    walls = [r for r in rows if r[1] == "wall"]
    assert len(walls) == sum(len(d.heights) for d in rough.drops)
    assert all(r[9] == CLAMP and r[4] for r in walls)
    assert re.fullmatch(r"\d+", walls[0][6])
