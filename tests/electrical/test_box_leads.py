"""Tests of electrical/box_leads.py: the cables of a box out of one side through its lead, the
cables to one wall as one line."""

from __future__ import annotations

import itertools

from floorplan_engine.electrical.box_leads import BOX_LEAD_MM, _turns_back
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical
from tests.conftest import make_plan
from tests.electrical.conftest import DOOR, RECT, base_elec, four_sockets, wall_point, wiring_of


def _box_sides(w: Wiring) -> dict[str, set[tuple[float, float]]]:
    """Sides the cables of each box with 2-3 cables take: the unit direction at the box end."""
    out: dict[str, set[tuple[float, float]]] = {}
    for b in w.boxes:
        runs = [r for r in w.runs if b.id in (r.source, r.target)]
        if not b.on_ceiling or not 2 <= len(runs) <= 3:
            continue
        sides = set()
        for r in runs:
            a, c = (r.path[0], r.path[1]) if r.source == b.id else (r.path[-1], r.path[-2])
            d = c - a
            sides.add((round(d.x / d.length(), 3), round(d.y / d.length(), 3)))
        out[b.id] = sides
    return out


def test_box_with_few_cables_takes_them_from_one_side() -> None:
    # l2 off the box line x=3000 (decision 2026-12-21: a cable along the line goes round a light
    # of another line, so with l2 on it the cable to s3 keeps its own route)
    elec = base_elec()
    points = [
        p.model_copy(update={"ceiling": (3200.0, 1500.0)}) if p.id == "l2" else p
        for p in elec.points
    ]
    w = wiring_of(make_plan(RECT, [DOOR]), elec.model_copy(update={"points": points}))
    sides = _box_sides(w)
    assert sides  # the QF3 box: feed and two sockets
    assert all(len(s) == 1 for s in sides.values())
    for b in w.boxes:
        for r in w.runs:
            if b.id in sides and b.id in (r.source, r.target):
                # The lead is straight out of the box, at least BOX_LEAD_MM long in all
                end = r.path[1] if r.source == b.id else r.path[-2]
                assert (end - b.anchor.node).length() >= BOX_LEAD_MM - 50  # grid snap


def _shared_mm(a: tuple[Vec, ...], b: tuple[Vec, ...]) -> float:
    """Length of the common start of two routes from one box, mm."""
    out = 0.0
    for (p, q), (r, s) in zip(itertools.pairwise(a), itertools.pairwise(b), strict=False):
        if (p - r).length() > 1e-6:
            break
        d, e = q - p, s - r
        if abs(d.x * e.y - d.y * e.x) > 1e-6 or d.x * e.x + d.y * e.y <= 0:
            break
        out += min(d.length(), e.length())
        if (q - s).length() > 1e-6:
            break
    return out


def test_cables_to_one_wall_leave_the_box_as_one_line() -> None:
    """Decision 2026-12-14: a box of more than three cables takes the cables to the points of one
    wall from one side, and they run as one line until each turns off to its point; the cables to
    other walls leave by their own sides. a2 is abreast of the box along w4 and joins a1."""
    pts = [
        wall_point("a1", "socket", "w4", 1000, 300, "QF2"),
        wall_point("a2", "socket", "w4", 1600, 300, "QF2"),
        wall_point("b", "socket", "w2", 2000, 300, "QF2"),
        wall_point("c", "socket", "w3", 1500, 300, "QF2"),
        wall_point("d", "socket", "w1", 2000, 300, "QF2"),
    ]
    elec = Electrical.model_validate(
        {"board": {"room": "r", "wall": "w1", "offset": 500, "height": 1500}, "points": pts}
    )
    w = wiring_of(make_plan(walls=RECT), elec)
    (box,) = w.boxes
    assert box.on_ceiling and len([r for r in w.runs if box.id in (r.source, r.target)]) == 6
    by_target = {r.target: r for r in w.runs}
    a1, a2 = by_target["a1"].path, by_target["a2"].path
    # Together down to the wall, apart only by it
    assert _shared_mm(a1, a2) >= 1000
    assert all(not _turns_back(r.path) for r in w.runs)


def test_points_on_both_sides_of_the_box_along_a_wall_are_two_lines() -> None:
    """Four sockets on one wall, the box between them: those above it and those below it are two
    bundles, each out of its own side; no cable goes round to reach its side (no loops)."""
    plan = make_plan(walls=RECT)
    w = wiring_of(plan, four_sockets(path="right"))  # along the axes: one side, decision 2026-12-18
    by_target = {r.target: r.path for r in w.runs}
    up, down = (by_target["s1"], by_target["s2"]), (by_target["s3"], by_target["s4"])
    assert _shared_mm(*up) > 0 and _shared_mm(*down) > 0
    assert (up[0][1] - up[0][0]).y * (down[0][1] - down[0][0]).y < 0  # opposite sides
    assert all(not _turns_back(r.path) for r in w.runs)


def test_turns_back() -> None:
    v = Vec
    assert _turns_back([v(0, 0), v(100, 0), v(50, 0)])
    assert _turns_back([v(0, 0), v(100, 0), v(100, 0), v(50, 0)])  # through a repeated point
    assert not _turns_back([v(0, 0), v(100, 0), v(100, 100), v(0, 100)])
    assert not _turns_back([v(0, 0), v(100, 0), v(200, 0)])
