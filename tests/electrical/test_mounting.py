"""Cable mounting: fixing spots along routes, counts for the estimate, installer notes."""

from __future__ import annotations

import itertools
import math
from collections import Counter
from dataclasses import replace
from typing import Any

import pytest

from floorplan_engine.electrical.estimate.quantities import (
    CONDUIT_JOINT_EVERY,
    conduit_lengths,
    quantities,
)
from floorplan_engine.electrical.mounting import (
    BendSize,
    bend_rows,
    bend_size,
    bundle_radii,
    fixing_rows,
    lane_size,
    mounting_notes,
)
from floorplan_engine.electrical.mounting_conduits import (
    conduit_of,
    plan_conduits,
    shared_drops,
    source_conduits,
)
from floorplan_engine.electrical.mounting_fixings import (
    CLAMP,
    PAD,
    TIE,
    Fixing,
    fixing_counts,
    fixings,
    plan_fixings,
    run_fixings,
    spots,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE, MountingNorms, Surface
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Vec
from tests.conftest import make_plan
from tests.electrical.conftest import RECT, four_sockets
from tests.electrical.conftest import wiring_of as _plan_wiring
from tests.electrical.test_estimate import _wiring


def _run(path: list[Vec], rise_start: float = 0.0, rise_end: float = 0.0, **kw: Any) -> Run:
    plan = sum((b - a).length() for a, b in itertools.pairwise(path))
    return Run(
        id="r1",
        group="QF1",
        mark="3x2.5",
        mark_assumed=False,
        source="board",
        target="p1",
        path=tuple(path),
        plan_mm=plan,
        rise_start_mm=rise_start,
        rise_end_mm=rise_end,
        ends_mm=300.0,
        **kw,
    )


def test_run_fixings_per_piece_and_rise() -> None:
    """Each piece of the route counts from its own bends; the rises go along the walls with the
    wall step."""
    path = [Vec(0, 0), Vec(1000, 0), Vec(1000, 400)]
    run = _run(path, rise_start=1000.0, rise_end=2000.0)
    got = run_fixings(run, "none")
    first = [f for f in got if f.piece == 0]
    second = [f for f in got if f.piece == 1]
    ceiling = PRACTICE.steps["ceiling"]
    assert len(first) == len(spots(1000, ceiling, 50)) and len(second) == 1
    assert all(f.surface == "ceiling" and not f.in_conduit for f in first + second)
    walls = [f for f in got if f.piece is None]
    assert len(walls) == len(spots(1000, 500, 50)) + len(spots(2000, 500, 50))
    assert all(f.surface == "wall" for f in walls)


def test_floor_route_is_in_conduit_with_floor_step() -> None:
    run = _run([Vec(0, 0), Vec(2000, 0)], rise_end=300.0, route="floor")
    got = run_fixings(run, "none")
    assert all(f.in_conduit for f in got)
    assert {f.surface for f in got if f.piece is not None} == {"floor"}


def test_norms_profile_changes_the_spots() -> None:
    dense = MountingNorms(
        "test",
        {"ceiling": 100.0, "wall": 100.0, "floor": 100.0},
        {"ceiling": 100.0, "wall": 100.0, "floor": 100.0},
        50.0,
        10.0,
        2,
        0.0,
        PRACTICE.source,
    )
    run = _run([Vec(0, 0), Vec(1000, 0)])
    assert len(run_fixings(run, "none", dense)) > len(run_fixings(run, "none"))
    assert run_fixings(run, "none")[0] == Fixing("ceiling", False, 0, 50.0)


@pytest.mark.parametrize("conduit", ["none", "ceiling", "walls"])
def test_estimate_counts_the_drawn_spots(conduit: str) -> None:
    """The estimate takes the same spots as the sheet, plus the reserve (decision 2026-11-11):
    conduit gets clips by diameter, bare cable gets pads on the ceiling and dowel clamps on the
    wall drops (decision 2026-12-20); a tie per pad on a line of its own (decision 2026-12-22)."""
    wiring, elec = _wiring()
    elec = elec.model_copy(update={"conduit": conduit})
    counts = fixing_counts(wiring, elec.conduit_level)
    total: dict[str, int] = {}
    for (key, _), n in counts.items():
        total[key] = total.get(key, 0) + n
    got = fixings(wiring, elec.conduit_level)
    want = {k: math.ceil(v * (1 + PRACTICE.reserve)) for k, v in total.items()}
    if PAD in want:
        want[TIE] = want[PAD]
    assert got == want
    assert list(got).index(TIE) == list(got).index(PAD) + 1 if PAD in got else TIE not in got
    q = quantities(wiring, elec)
    assert {k: v for k, v in q.items() if k in got} == got
    if elec.conduit_level == "none":
        assert set(got) == {PAD, TIE, CLAMP}
        assert (PAD, "wall") not in counts and counts[(CLAMP, "wall")] > 0
        assert (CLAMP, "ceiling") not in counts
    elif elec.conduit_level == "walls":
        assert not {PAD, TIE, CLAMP} & set(got) and all(k.startswith("conduit_clip.") for k in got)
    else:  # ceiling in conduit, drops along the walls without it: dowel clamps
        assert PAD not in got and CLAMP in got and any(k.startswith("conduit_clip.") for k in got)


def test_summary_rows_clips_then_pads_then_clamps_with_totals() -> None:
    counts: dict[tuple[str, Surface], int] = {
        ("dowel_clamp", "wall"): 4,
        ("cable_pad", "ceiling"): 5,
        ("conduit_clip.20", "ceiling"): 7,
        ("conduit_clip.16", "floor"): 2,
    }
    rows = fixing_rows(counts, "ru")
    assert [name for name, _ in rows] == [
        "Клипса, гофра 16 мм",
        "Клипса, гофра 20 мм",
        "Площадка, кабель",
        "Дюбель-хомут, кабель",
    ]
    assert rows[1][1] == [7, 0, 0, 7] and rows[2][1] == [5, 0, 0, 5]
    assert rows[3][1] == [0, 4, 0, 4]


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_notes_follow_norms_and_conduit(lang: Any) -> None:
    _, elec = _wiring()
    notes = mounting_notes(elec.model_copy(update={"conduit": "walls"}), lang)
    joined = " ".join(notes)
    assert "550" in joined and "500" in joined and " 50 " in joined and "10" in joined
    assert PRACTICE.source[lang] in joined
    other = mounting_notes(elec.model_copy(update={"conduit": "none"}), lang)
    assert other != notes  # the conduit line follows the variant


def test_bend_size_flat_cable_by_width_and_conduit_by_larger_radius() -> None:
    """Flat cable bent lying flat: its width, the standard 70 mm, a thick one 10 thicknesses
    (studio practice 2026-11-18); conduit: its diameter, the larger of the conduit's and the cable's
    radius (studio data 2026-11-11)."""
    assert bend_size("3x2.5", False) == BendSize(13.0, 70.0)
    assert bend_size("3x6", False) == BendSize(16.5, 70.0)  # 10 thicknesses, 70, is not more
    thick = replace(PRACTICE, bend_factor=12.0)
    assert bend_size("3x6", False, thick) == BendSize(16.5, 84.0)  # 12 × 7 mm thick
    assert bend_size("3x1.5", True) == BendSize(20.0, 80.0)
    assert bend_size("3x2.5", True) == BendSize(20.0, 90.0)  # the cable needs more than Ø20
    assert bend_size("3x6", True) == BendSize(25.0, 100.0)
    assert bend_size("UTP", False) is None  # no sizes: the manufacturer's radius


def test_bundle_radii_reference_and_lanes() -> None:
    """Inner line is the reference and turns at its own radius (no reserve lanes, 2026-11-17),
    then each line goes out by its lane; a thick outer line keeps its own radius."""
    thin, thick = BendSize(11.5, 150.0), BendSize(16.5, 175.0)
    assert bundle_radii([thin, thin, thin]) == pytest.approx([150.0, 161.5, 173.0])
    radii = bundle_radii([thin, thick])
    assert radii[0] == pytest.approx(150.0)
    assert radii[1] == pytest.approx(175.0)  # 150 + 14 = 164 is less than its own 175
    assert bundle_radii([]) == []


def test_bend_rows_by_type_without_unknown() -> None:
    rows = bend_rows(["3x2.5", "3x1.5", "UTP", "3x1.5"])
    assert rows == [("3x1.5", "70", "20", "80"), ("3x2.5", "70", "20", "90")]


def _chain(loop: str, route: str = "floor", conduit: str = "none") -> Any:
    """Four sockets in a daisy chain on one wall."""
    elec = four_sockets(distribution="loop", route=route, conduit=conduit, loop_conduit=loop)
    return _plan_wiring(make_plan(walls=RECT), elec)


def test_shared_chain_drop_is_one_conduit_with_one_row_of_clips() -> None:
    """loop_conduit shared (decision 2026-11-11): at a chain point the cable going out rises in
    the conduit of the cable coming in; that conduit takes both, so it is larger."""
    two, one = _chain("separate"), _chain("shared")
    assert not two.shared_rises and len(one.shared_rises) == 3  # all but the head of the chain
    pairs = shared_drops(one)
    assert len(pairs) == 3 and {r.id for going in pairs.values() for r in going} == one.shared_rises
    (out,) = next(iter(pairs.values()))
    wall = PRACTICE.steps["wall"]
    full, inner = run_fixings(out, "none"), run_fixings(out, "none", inside=True)
    assert [f for f in full if f.piece is not None] == [f for f in inner if f.piece is not None]
    assert sum(f.piece is None for f in inner) == len(spots(out.rise_end_mm, wall, PRACTICE.offset))
    paired = [f for f in run_fixings(out, "none", pair=True) if f.pair]  # on the rise to the point
    assert len(paired) == len(spots(out.rise_end_mm, wall, PRACTICE.offset))
    sep, shared = fixing_counts(two, "none"), fixing_counts(one, "none")
    per_rise = len(spots(out.rise_start_mm, PRACTICE.steps["wall"], PRACTICE.offset))

    def walls(c: Counter[tuple[str, Surface]]) -> int:
        return sum(n for (_, surface), n in c.items() if surface == "wall")

    assert walls(sep) - walls(shared) == 3 * per_rise
    d = conduit_of([out.mark, out.mark])
    assert shared[(f"conduit_clip.{d}", "wall")] == 3 * per_rise
    lengths = conduit_lengths(one, "none")
    # besides the pair drops, the stretches lines share on the floor may take the same diameter
    along = sum(p.length for p in plan_conduits(one, "none") if p.diameter == d)
    drops = sum(r.rise_end_mm for r in one.runs if r.id in pairs)
    assert lengths[d] == pytest.approx(drops + along)
    saved = sum(r.rise_start_mm for r in one.runs if r.id in one.shared_rises)
    assert sum(lengths.values()) == pytest.approx(
        sum(conduit_lengths(two, "none").values()) - saved
    )


def test_shared_needs_conduit_on_the_drops() -> None:
    """Bare drops (ceiling route, conduit only on the ceiling): nothing to share."""
    assert not _chain("shared", route="ceiling", conduit="ceiling").shared_rises
    assert _chain("shared", route="ceiling", conduit="walls").shared_rises


def test_conduit_joints_by_metres_of_each_diameter() -> None:
    """A joint coupling per CONDUIT_JOINT_EVERY of conduit of a diameter, rounded up."""
    wiring = _chain("separate")
    elec = four_sockets(distribution="loop", route="floor")
    q = quantities(wiring, elec)
    for d, mm in conduit_lengths(wiring, "none").items():
        assert q[f"conduit_joint.{d}"] == math.ceil(mm / CONDUIT_JOINT_EVERY)


def test_no_conduit_entries_in_the_estimate() -> None:
    """Conduit goes into flush boxes, junction boxes and the panel through knock-outs: the
    estimate has no separate entry fittings."""
    wiring = _plan_wiring(make_plan(walls=RECT), four_sockets(route="floor"))
    assert wiring.boxes
    q = quantities(wiring, four_sockets(route="floor"))
    assert not any(k.startswith("conduit_entry") for k in q)


def test_bundle_is_fixed_in_one_line_with_a_fixing_per_cable() -> None:
    """Three cables along one line: every spot holds all three in one line (the clips snap
    together, decision 2026-11-12), the spots go by the bundle piece; where one turns away the
    bundle piece ends and the rest are fixed on their own spots."""
    long = [Vec(0, 0), Vec(3000, 0)]
    short = [Vec(0, 0), Vec(1500, 0), Vec(1500, 1000)]
    runs = tuple(replace(_run(p), id=rid) for rid, p in (("a", long), ("b", long), ("c", short)))
    wiring = Wiring(2700.0, False, (), runs)
    spots_ = plan_fixings(wiring, "none")
    three = [f for f in spots_ if len(f.runs) == 3]
    two = [f for f in spots_ if set(f.runs) == {"a", "b"}]
    assert three and two
    assert all(f.axis == "h" and f.at.y == 0 and 0 < f.at.x <= 1500 for f in three)
    assert all(1500 < f.at.x < 3000 for f in two)
    # The estimate: one fixing per cable at each spot, plus the vertical piece of "c"
    counts = fixing_counts(wiring, "none")
    plan = sum(n for (_, surface), n in counts.items() if surface == "ceiling")
    assert plan == sum(len(f.runs) for f in spots_)
    assert any(f.runs == ("c",) and f.axis == "v" for f in spots_)


def test_slanted_piece_is_fixed_on_its_own() -> None:
    wiring = Wiring(2700.0, False, (), (_run([Vec(0, 0), Vec(1000, 1000)]),))
    (*spots_,) = plan_fixings(wiring, "none")
    assert spots_ and all(f.axis is None and f.runs == ("r1",) for f in spots_)


def test_conduit_is_fixed_wider_apart_than_bare_cable() -> None:
    """Studio norms: conduit on a wall up to 550 mm apart (2026-11-12), everything else up to 500
    (decision 2026-12-23: the step is the largest gap)."""
    assert PRACTICE.step("ceiling", True) == 500 and PRACTICE.step("wall", True) == 550
    assert PRACTICE.step("ceiling", False) == 500 and PRACTICE.step("wall", False) == 500
    # 1050 mm between the end fixings: bare 3 gaps of 350, conduit 2 of 525
    run = _run([Vec(0, 0), Vec(3000, 0)], rise_end=1150.0)
    bare = run_fixings(run, "none")
    piped = run_fixings(run, "walls")
    assert len(piped) < len(bare)
    wiring = Wiring(2700.0, False, (), (run,))
    assert len(plan_fixings(wiring, "ceiling")) == len(plan_fixings(wiring, "none"))


def test_lane_size_of_a_shared_conduit_and_a_stack() -> None:
    """Decision 2026-12-15: a shared conduit turns as one — its diameter, its radius; a stack as
    its widest cable."""
    assert lane_size(["3x2.5"] * 3, True) == BendSize(32.0, 130.0)
    assert lane_size(["3x1.5"] * 2, True) == BendSize(25.0, 100.0)
    assert lane_size(["3x2.5"], True) == bend_size("3x2.5", True)
    assert lane_size(["3x1.5", "3x2.5"], False) == BendSize(13.0, 70.0)
    assert lane_size(["UTP"], False) is None


def test_memo_tells_a_shared_conduit() -> None:
    _, elec = _wiring()
    (note,) = [n for n in mounting_notes(elec, "ru") if n.startswith("Общая гофра")]
    assert "до 3 в одной гофре" in note and "мощные" in note and "40 %" in note


def test_plan_conduits_share_on_the_common_stretch_only() -> None:
    """Two lines together for 2 m, then one goes on alone: a Ø32 for the common stretch, a Ø20
    for the rest; without conduit on the ceiling there is none; the clips follow the conduits."""
    a = replace(_run([Vec(0, 0), Vec(2000, 0)]), id="a")
    b = replace(_run([Vec(0, 0), Vec(3000, 0), Vec(3000, 1000)]), id="b")
    w = Wiring(2700.0, False, (), (a, b))
    assert plan_conduits(w, "none") == []
    pieces = sorted(plan_conduits(w, "ceiling"), key=lambda p: (-p.length, p.diameter))
    assert [(p.diameter, p.length, p.runs) for p in pieces] == [
        (32, 2000.0, ("a", "b")),
        (20, 1000.0, ("b",)),
        (20, 1000.0, ("b",)),
    ]
    assert conduit_lengths(w, "ceiling") == {32: 2000.0, 20: 2000.0}
    counts = fixing_counts(w, "ceiling")
    step, offset = PRACTICE.step("ceiling", True), PRACTICE.offset
    # one stretch of 3 m along y = 0 (spots(3000): 50, 541,7, …, 2950), then b turns for 1 m
    along = spots(3000.0, step, offset)
    assert counts[("conduit_clip.32", "ceiling")] == sum(t <= 2000.0 for t in along)
    assert counts[("conduit_clip.20", "ceiling")] == sum(t > 2000.0 for t in along) + len(
        spots(1000.0, step, offset)
    )
    first = next(f for f in plan_fixings(w, "ceiling") if set(f.runs) == {"a", "b"})
    assert first.keys == ("conduit_clip.32",)  # one clip holds both lines
    bare = next(f for f in plan_fixings(w, "none") if set(f.runs) == {"a", "b"})
    assert bare.keys == (PAD, PAD)


def test_rise_from_the_panel_shares_conduit_with_conduit_in_the_walls() -> None:
    way = [Vec(0, 0), Vec(1000, 0)]
    runs = tuple(replace(_run(way, rise_start=1000.0), id=f"r{k}") for k in range(3))
    w = Wiring(2700.0, False, (), runs)
    assert source_conduits(w, "ceiling") == []  # the rise is bare
    (piece,) = source_conduits(w, "walls")
    assert (piece.diameter, piece.length, piece.surface) == (32, 1000.0, "wall")
    step, offset = PRACTICE.step("wall", True), PRACTICE.offset
    assert fixing_counts(w, "walls")[("conduit_clip.32", "wall")] == len(
        spots(1000.0, step, offset)
    )
    lengths = conduit_lengths(w, "walls")
    # one Ø32 up the wall and along the ceiling; each cable's end in its own Ø20, as before
    assert lengths[32] == pytest.approx(2000.0)
    assert lengths[20] == pytest.approx(sum(r.ends_mm for r in runs))


def test_plan_fixings_do_not_crowd_at_a_branch() -> None:
    """Decision 2026-11-17: a cable leaving a bundle does not start a new row of fixings: the
    spots go along the whole stretch of the line, no farther apart than the step, and each
    holds the lines lying there."""
    a = replace(_run([Vec(0, 0), Vec(3000, 0)]), id="a")
    b = replace(_run([Vec(0, 0), Vec(1200, 0), Vec(1200, 1000)]), id="b")
    c = replace(_run([Vec(0, 0), Vec(1900, 0), Vec(1900, 1000)]), id="c")
    w = Wiring(2700.0, False, (), (a, b, c))
    line = sorted((f for f in plan_fixings(w, "none") if f.axis == "h"), key=lambda f: f.at.x)
    xs = [f.at.x for f in line]
    assert xs == pytest.approx(spots(3000.0, PRACTICE.steps["ceiling"], PRACTICE.offset))
    assert max(b - a for a, b in itertools.pairwise(xs)) <= PRACTICE.steps["ceiling"] + 1e-6
    for f in line:
        held = {"a"} | ({"b"} if f.at.x < 1200 else set()) | ({"c"} if f.at.x < 1900 else set())
        assert set(f.runs) == held and f.keys == (PAD,) * len(held)
    assert [f.first for f in line] == [
        k == 0 or set(line[k - 1].runs) != set(f.runs) for k, f in enumerate(line)
    ]


def test_piece_up_the_wall_between_two_points_is_fixed() -> None:
    """Decision 2026-11-28: a line on one vertical (Run.jump_mm) has fixings along the wall."""
    run = _run([Vec(0, 0), Vec(50, 0)], jump_mm=800.0)
    wall = [f for f in run_fixings(run, "none") if f.surface == "wall"]
    assert wall and max(f.at for f in wall) < 800
    assert not [
        f for f in run_fixings(_run([Vec(0, 0), Vec(50, 0)]), "none") if f.surface == "wall"
    ]
