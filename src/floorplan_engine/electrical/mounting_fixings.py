"""Fixing spots (mounting.py, decisions 2026-11-11, 2026-11-12 and 2026-11-17): along each
straight stretch `offset` from its ends and evenly between, no closer than the step of the
surface; a bundle is fixed in one line, a clip per conduit or a pad per bare cable — on the
plan routes a pad per stack of up to three flat cables (decision 2026-12-14, bundles.STACK_MAX);
the counts by estimate item and surface, as drawn, and the estimate with the reserve.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from floorplan_engine.electrical.bundles import Bundle, bundles, lane_numbers, segments
from floorplan_engine.electrical.mounting_conduits import (
    AXIS_TOL_MM,
    conduit_diameter,
    conduits,
    pair_diameter,
    shared_pairs,
    source_conduits,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE, MountingNorms, Surface
from floorplan_engine.electrical.wiring_model import Route, Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Conduit

PAD = "cable_pad"  # estimate key of a pad for cable without conduit
CLIP = "conduit_clip"  # estimate key of a conduit clip, conduit_clip.<Ø>


def fixing_key(run: Run, in_conduit: bool) -> str:
    """Estimate item of a fixing: a clip by conduit diameter, or a pad."""
    return f"{CLIP}.{conduit_diameter(run.mark)}" if in_conduit else PAD


def spots(length: float, step: float, offset: float) -> list[float]:
    """Fixings along a straight stretch, mm from its start: the first and last `offset` from the
    ends, between them evenly and no closer together than `step` (as many as fit, decision
    2026-11-17). A stretch whose end fixings would stand closer than `step` gets one in the
    middle; one shorter than offset gets none (the neighbours' fixings hold it)."""
    if length < offset or length <= 0:
        return []
    inner = length - 2 * offset
    if inner < step - 1e-9:
        return [length / 2]
    n = max(1, math.floor(inner / step + 1e-9))
    return [offset + inner * k / n for k in range(n + 1)]


@dataclass(frozen=True)
class Fixing:
    """One fixing of a line. A plan fixing (ceiling or floor) lies on piece `piece` of the route,
    `at` mm from its start; a wall one (piece None) is on a rise, `at` mm from its top."""

    surface: Surface
    in_conduit: bool
    piece: int | None
    at: float
    pair: bool = False  # on the conduit of a chain pair (shared_pairs): a clip of pair_diameter


def fixing_spans(run: Run, conduit: Conduit) -> list[tuple[bool, Surface, float]]:
    """Fixed stretches of a line: (in conduit, surface, mm). The plan part lies on the ceiling
    or, for a floor route, on the floor; the rises go along the walls; the ends inside boxes and
    the panel are not fixed. In conduit: on the floor always, on the ceiling as chosen, the
    rises with conduit in the walls (estimate.quantities.conduit_mm)."""
    on_floor = run.route == "floor"
    plan_in = on_floor or conduit in ("ceiling", "walls")
    wall_in = on_floor or conduit == "walls"
    return [
        (plan_in, "floor" if on_floor else "ceiling", run.plan_mm),
        (wall_in, "wall", run.rise_start_mm),
        (wall_in, "wall", run.rise_end_mm),
    ]


def run_fixings(
    run: Run,
    conduit: Conduit,
    norms: MountingNorms = PRACTICE,
    *,
    inside: bool = False,
    pair: bool = False,
) -> list[Fixing]:
    """Fixings of a line: along each piece of the plan route, then along each rise. A chain pair
    in one conduit (shared_pairs) is fixed once: the line going out (inside) has none on its
    first rise, the clips of the line coming in hold both (pair)."""
    out: list[Fixing] = []
    (plan_in, plane, _), (start_in, wall, start), (end_in, _, end) = fixing_spans(run, conduit)
    rises = [(end_in, wall, end, pair)]
    if not (inside and start_in):
        rises.insert(0, (start_in, wall, start, False))
    if run.jump_mm > 0:  # up (down) the wall between two points on one vertical, in the chase
        rises.append((end_in, wall, run.jump_mm, False))
    for i, (a, b) in enumerate(itertools.pairwise(run.path)):
        length = (b - a).length()
        out += [
            Fixing(plane, plan_in, i, d)
            for d in spots(length, norms.step(plane, plan_in), norms.offset)
        ]
    for wall_in, surface, mm, paired in rises:
        out += [
            Fixing(surface, wall_in, None, d, paired and wall_in)
            for d in spots(mm, norms.step(surface, wall_in), norms.offset)
        ]
    return out


@dataclass(frozen=True)
class PlanFixing:
    """A fixing spot on the ceiling or the floor (decision 2026-11-12): one line across the
    bundle — the conduit clips of the cables snap together by their groove, the pads stand side
    by side — so a bundle is fixed at one spot with one clip per conduit and one pad per stack of
    bare flat cables (decision 2026-12-14: up to three lie one on another on a pad, a cable that
    may not stack has a pad of its own). at is the spot on the bundle axis, along the line
    direction; runs are the line ids held there, stacks the ids by pad (bare cable). A slanted
    piece (routing.any_angle) is not bundled: one line, axis None."""

    route: Route
    at: Vec
    along: Vec
    runs: tuple[str, ...]
    axis: str | None = None  # "h" / "v": the bundle line; fixed is its coordinate across
    fixed: float = 0.0
    first: bool = True  # the first spot of its bundle piece: the number of fixings is signed here
    # Fixings at the spot by estimate item: a pad per stack of bare cable, a clip per conduit
    # (lines that share a conduit have one, conduits)
    keys: tuple[str, ...] = ()
    stacks: tuple[tuple[str, ...], ...] = ()  # bare cable: the line ids on each pad


def plan_fixings(
    wiring: Wiring, conduit: Conduit, norms: MountingNorms = PRACTICE
) -> list[PlanFixing]:
    """Fixing spots of the plan routes: along each stretch of a bundle line (the bundle pieces
    on one axis line that touch, electrical/bundles.bundles) `offset` from its ends and evenly
    between, no closer together than the step of the surface (in conduit or bare: on the floor
    always in conduit, on the ceiling as chosen); the same along a slanted piece. A spot holds
    the lines of the bundle piece it falls on: a cable joining or leaving the bundle does not
    start a new row of fixings (decision 2026-11-17: they crowded at every branch). In conduit
    the lines of a piece share conduits (conduits): a clip per conduit, by its diameter; bare, a
    pad per stack (bundles.lane_numbers, decision 2026-12-14)."""
    out: list[PlanFixing] = []
    for route in ("ceiling", "floor"):
        idx = [k for k, r in enumerate(wiring.runs) if r.route == route]
        surface: Surface = "floor" if route == "floor" else "ceiling"
        in_conduit = route == "floor" or conduit in ("ceiling", "walls")
        step = norms.step(surface, in_conduit)
        local = [wiring.runs[k].path for k in idx]
        segs = segments(local)
        stack = {j for j, k in enumerate(idx) if wiring.runs[k].stack and not in_conduit}
        numbers = lane_numbers(segs, local, stack)
        for stretch in stretches(bundles(segs, {}, numbers)):
            lo, hi = stretch[0].lo, stretch[-1].hi
            last: Bundle | None = None
            for t in spots(hi - lo, step, norms.offset):
                pos = lo + t
                b = next((b for b in stretch if pos <= b.hi + AXIS_TOL_MM), stretch[-1])
                lines = [wiring.runs[idx[j]] for j in b.runs]
                pads = () if in_conduit else tuple(
                    tuple(wiring.runs[idx[j]].id for j in st) for st in b.stacks
                )  # fmt: skip
                keys = (
                    tuple(f"{CLIP}.{d}" for d, _ in conduits(lines))
                    if in_conduit
                    else (PAD,) * len(pads)
                )
                along = Vec(1.0, 0.0) if b.axis == "h" else Vec(0.0, 1.0)
                at = Vec(pos, b.fixed) if b.axis == "h" else Vec(b.fixed, pos)
                ids = tuple(r.id for r in lines)
                out.append(
                    PlanFixing(route, at, along, ids, b.axis, b.fixed, b != last, keys, pads)
                )
                last = b
        for k in idx:
            r = wiring.runs[k]
            for a, c in itertools.pairwise(r.path):
                d = c - a
                if abs(d.x) <= AXIS_TOL_MM or abs(d.y) <= AXIS_TOL_MM:
                    continue  # along an axis: in a bundle (or a zero piece)
                length = d.length()
                u = d * (1 / length)
                key = fixing_key(r, in_conduit)
                pads = () if in_conduit else ((r.id,),)
                out += [
                    PlanFixing(route, a + u * t, u, (r.id,), keys=(key,), stacks=pads)
                    for t in spots(length, step, norms.offset)
                ]
    return out


def stretches(pieces: Sequence[Bundle]) -> list[list[Bundle]]:
    """Bundle pieces grouped by stretch: the pieces of one axis line that touch end to end, from
    the lower end up; a gap along the line starts a new stretch."""
    lines: dict[tuple[str, float], list[Bundle]] = {}
    for b in pieces:
        lines.setdefault((b.axis, b.fixed), []).append(b)
    out: list[list[Bundle]] = []
    for line in lines.values():
        for b in sorted(line, key=lambda b: b.lo):
            if (
                out
                and out[-1][-1].axis == b.axis
                and out[-1][-1].fixed == b.fixed
                and (b.lo <= out[-1][-1].hi + AXIS_TOL_MM)
            ):
                out[-1].append(b)
            else:
                out.append([b])
    return out


def fixing_counts(
    wiring: Wiring, conduit: Conduit, norms: MountingNorms = PRACTICE
) -> Counter[tuple[str, Surface]]:
    """Fixings by (estimate item, surface), as drawn, without the reserve: on the plan routes a
    pad per stack of bare cable or a clip per conduit at each bundle spot (plan_fixings), on the
    rises along each rise; a chain pair in one conduit by its clips of pair_diameter; the rise
    from the panel or the cabinet in conduit by the conduits its lines share (source_conduits)."""
    count: Counter[tuple[str, Surface]] = Counter()
    for spot in plan_fixings(wiring, conduit, norms):
        surface: Surface = "floor" if spot.route == "floor" else "ceiling"
        for key in spot.keys:
            count[(key, surface)] += 1
    from_source: set[str] = set()
    for piece in source_conduits(wiring, conduit):
        from_source.update(piece.runs)
        n = len(spots(piece.length, norms.step("wall", True), norms.offset))
        count[(f"{CLIP}.{piece.diameter}", "wall")] += n
    pairs = shared_pairs(wiring)
    for r in wiring.runs:
        out = pairs.get(r.id)
        inside = r.id in wiring.shared_rises or r.id in from_source
        for f in run_fixings(r, conduit, norms, inside=inside, pair=out is not None):
            if f.piece is not None:
                continue  # the plan part: by bundle spots above
            paired = f"{CLIP}.{pair_diameter(r.mark, out.mark)}" if f.pair and out else None
            count[(paired or fixing_key(r, f.in_conduit), f.surface)] += 1
    return count


def fixings(wiring: Wiring, conduit: Conduit, norms: MountingNorms = PRACTICE) -> dict[str, int]:
    """Fixings for the estimate by item: clips by diameter, then pads, with the reserve."""
    total: Counter[str] = Counter()
    for (key, _), n in fixing_counts(wiring, conduit, norms).items():
        total[key] += n
    clips = sorted((k for k in total if k != PAD), key=lambda k: int(k.partition(".")[2]))
    return {k: math.ceil(total[k] * (1 + norms.reserve)) for k in [*clips, PAD] if total[k]}
