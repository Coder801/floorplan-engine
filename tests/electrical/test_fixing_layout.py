"""The rough-in sheet data (decision 2026-12-20, electrical/fixing_layout.py): fixing rows with
their binding, the wall drops, out/fixings.csv — the same spots as the estimate."""

from __future__ import annotations

import itertools
import re
from collections import Counter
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
    ruler_ticks,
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
    assert {w.code for w in rough.walls} == {view.left, view.bottom}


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


def test_chain_runs_from_the_wall_to_every_spot_and_adds_up() -> None:
    """The chain ruler along a row (2026-12-20): the first spot from its wall, then the gaps, from
    the same coordinates as out/fixings.csv; a slanted row has none."""
    assert _row("h", 4).chain() == (300.0, 500.0, 500.0, 500.0)
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    straight = [r for r in rough.rows if r.axis in ("h", "v")]
    assert straight
    for row in straight:
        chain = row.chain()
        assert chain[0] == row.first
        assert sum(chain) == row.along(row.spots[-1])
        assert len(chain) == len(row.spots)
        if len(row.spots) > 1:  # a share of the row (a fragment): still from the wall
            assert row.chain(row.spots[1:])[0] == row.along(row.spots[1])
    assert _row(None, 3).chain() == ()


def test_ruler_ticks_merge_rows_on_one_axis() -> None:
    """A wall ruler tick per axis offset, the rows on it named together; "h" rows on the left
    ruler, "v" rows on the bottom one, slanted rows nowhere."""
    a, b = _row("h", 2), FixingRow(**{**_row("h", 3).__dict__, "label": "Р7"})
    c = FixingRow(**{**_row("h", 1).__dict__, "label": "Р9", "offset": 600.0})
    v = _row("v", 2)
    ticks = ruler_ticks([a, b, c, v, _row(None, 2)], "h")
    assert [(t.value, t.label("ru")) for t in ticks] == [
        (600.0, "600 · Р9"),
        (1450.0, "1450 · Р3, Р7"),
    ]
    assert [t.label("ru") for t in ruler_ticks([a, v], "v")] == ["1450 · Р3"]
    floor = FixingRow(**{**_row("h", 2).__dict__, "plane": "floor"})
    assert ruler_ticks([floor], "h")[0].label("uk") == "1450 · Р3 (підлога)"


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
        assert all(d.mark == str(d.total) and not d.clips for d in rough.drops)
    else:
        assert clamp_total(rough.drops) == 0
        # The clip by the conduit Ø, signed on the sheet: "4 · Ø20"
        for d in rough.drops:
            assert d.clips and all(k.startswith(f"{CLIP}.") for k in d.clips)
            sizes = "/".join(k.partition(".")[2] for k in d.clips)
            assert d.mark == f"{d.total} · Ø{sizes}"
            if len(d.clips) == 1:
                assert d.item == d.clips[0]


def test_a_sheet_per_room_with_fixings_or_boxes() -> None:
    """One rough-in sheet per room (decision 2026-12-20): the room's plane view, its rows and
    drops."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    assert rough.rooms == ("r",)
    assert rough.views["r"].plane == "ceiling"
    assert rough.room_rows("r") == rough.rows and rough.room_drops("r") == rough.drops
    assert rough.room_rows("nowhere") == ()


def test_a_floor_row_says_so() -> None:
    """Ceiling and floor rows of a room share its sheet: a floor row is "Р3 (пол)"."""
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
