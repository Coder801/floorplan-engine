"""Fixing spots (mounting.py, decisions 2026-11-11, 2026-11-12 and 2026-11-17): along each straight
stretch `offset` from its ends and evenly between, no farther apart than the step of the surface
(decision 2026-12-23); a bundle is fixed in one line, a clip per conduit or a pad per bare cable —
on the plan routes a pad per stack of up to four flat cables (decisions 2026-12-14 and 2026-12-20,
bundles.STACK_MAX), on the wall drops a dowel clamp per bare cable (decision 2026-12-20); the counts
by estimate item and surface, as drawn, and the estimate with the reserve. Each plan spot knows its
row (the stretch it is on): the ceiling views bind the rows (fixing_layout.py)."""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.mounting_conduits import (
    AXIS_TOL_MM,
    conduit_of,
    plan_in_conduit,
    shared_drops,
    source_conduits,
    wiring_lanes,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE, MountingNorms, Surface
from floorplan_engine.electrical.wiring_model import Route, Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Conduit

PAD = "cable_pad"  # estimate key of a pad for cable without conduit, on the ceiling
TIE = "cable_tie"  # estimate key of the cable tie that holds a stack on its pad, one per pad
CLAMP = "dowel_clamp"  # estimate key of a dowel clamp: cable without conduit on a wall drop
CLIP = "conduit_clip"  # estimate key of a conduit clip, conduit_clip.<Ø>


def fixing_key(run: Run, in_conduit: bool, surface: Surface = "ceiling") -> str:
    """Estimate item of a fixing: a clip by conduit diameter; bare cable a pad on the ceiling, a
    dowel clamp on a wall (decision 2026-12-20: the drops are not on pads)."""
    if in_conduit:
        return f"{CLIP}.{conduit_of([run.mark])}"
    return CLAMP if surface == "wall" else PAD


def spots(length: float, step: float, offset: float) -> list[float]:
    """Fixings along a straight stretch, mm from its start: the first and last `offset` from the
    ends, between them evenly, no farther apart than `step` (decision 2026-12-23: the step is
    the largest gap, closer is fine; before it was the smallest, and gaps came out 500–999 mm).
    A stretch whose end fixings would stand closer than `step` gets one in the middle: it is no
    farther than step / 2 + offset from either end, and the next stretch's fixing stands offset
    past the shared turn, so the gap across the turn stays under `step` (offset ≤ step / 4). One
    shorter than offset gets none (the neighbours' fixings, offset from its ends, hold it)."""
    if length < offset or length <= 0:
        return []
    inner = length - 2 * offset
    if inner < step - 1e-9:
        return [length / 2]
    n = max(1, math.ceil(inner / step - 1e-9))
    return [offset + inner * k / n for k in range(n + 1)]


@dataclass(frozen=True)
class Fixing:
    """One fixing of a line. A plan fixing (ceiling or floor) lies on piece `piece` of the route,
    `at` mm from its start; a wall one (piece None) is on a rise, `at` mm from its top."""

    surface: Surface
    in_conduit: bool
    piece: int | None
    at: float
    pair: bool = False  # on the conduit of a chain drop several cables share (shared_drops)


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
    in one conduit (shared_drops) is fixed once: the line going out (inside) has none on its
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
    # (lines that share a conduit have one)
    keys: tuple[str, ...] = ()
    stacks: tuple[tuple[str, ...], ...] = ()  # bare cable: the line ids on each pad
    # The row: the number of its stretch (or slanted piece) on the plan and its ends, model mm
    row: int = -1
    ends: tuple[Vec, Vec] | None = None


def plan_fixings(
    wiring: Wiring, conduit: Conduit, norms: MountingNorms = PRACTICE
) -> list[PlanFixing]:
    """Fixing spots of the plan routes: along each stretch of a bundle line (the bundle pieces
    on one axis line that touch, electrical/bundles.bundles) `offset` from its ends and evenly
    between, no farther apart than the step of the surface (in conduit or bare: on the floor
    always in conduit, on the ceiling as chosen); the same along a slanted piece. A spot holds
    the lines of the bundle piece it falls on: a cable joining or leaving the bundle does not
    start a new row of fixings (decision 2026-11-17: they crowded at every branch). A fixing
    per lane (mounting_conduits.wiring_lanes): in conduit a clip by its diameter (the lines of a
    lane share it), bare a pad per stack (decision 2026-12-14)."""
    out: list[PlanFixing] = []
    row = 0
    routes: tuple[Route, ...] = ("ceiling", "floor")
    for route in routes:
        surface: Surface = "floor" if route == "floor" else "ceiling"
        in_conduit = plan_in_conduit(route, conduit)
        step = norms.step(surface, in_conduit)
        plane = wiring_lanes(wiring, route, conduit)
        for stretch in stretches(plane.bundles({})):
            lo, hi = stretch[0].lo, stretch[-1].hi
            s0 = stretch[0]
            ends = (
                (Vec(lo, s0.fixed), Vec(hi, s0.fixed))
                if s0.axis == "h"
                else (Vec(s0.fixed, lo), Vec(s0.fixed, hi))
            )
            last: Bundle | None = None
            for t in spots(hi - lo, step, norms.offset):
                pos = lo + t
                b = next((b for b in stretch if pos <= b.hi + AXIS_TOL_MM), stretch[-1])
                lanes = [[wiring.runs[k] for k in lane] for lane in b.stacks]
                pads = () if in_conduit else tuple(tuple(r.id for r in lane) for lane in lanes)
                marks = [[r.mark for r in lane] for lane in lanes]
                keys = tuple(f"{CLIP}.{conduit_of(m)}" if in_conduit else PAD for m in marks)
                along = Vec(1.0, 0.0) if b.axis == "h" else Vec(0.0, 1.0)
                at = Vec(pos, b.fixed) if b.axis == "h" else Vec(b.fixed, pos)
                ids = tuple(wiring.runs[k].id for k in b.runs)
                out.append(
                    PlanFixing(
                        route, at, along, ids, b.axis, b.fixed, b != last, keys, pads, row, ends
                    )
                )
                last = b
            row += 1
        for k in plane.runs:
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
                    PlanFixing(
                        route, a + u * t, u, (r.id,), keys=(key,), stacks=pads, row=row, ends=(a, c)
                    )
                    for t in spots(length, step, norms.offset)
                ]
                row += 1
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
    rises along each rise; a chain pair in one conduit by the clips of that conduit; the rise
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
    drops = shared_drops(wiring)
    for r in wiring.runs:
        going = drops.get(r.id, ())
        inside = r.id in wiring.shared_rises or r.id in from_source
        for f in run_fixings(r, conduit, norms, inside=inside, pair=bool(going)):
            if f.piece is not None:
                continue  # the plan part: by bundle spots above
            together = f"{CLIP}.{conduit_of([r.mark, *(g.mark for g in going)])}"
            key = together if f.pair else fixing_key(r, f.in_conduit, f.surface)
            count[(key, f.surface)] += 1
    return count


def fixings(wiring: Wiring, conduit: Conduit, norms: MountingNorms = PRACTICE) -> dict[str, int]:
    """Fixings for the estimate by item: clips by diameter, then pads, their ties (a line of its
    own, one per pad: decision 2026-12-22), then dowel clamps, with the reserve."""
    total: Counter[str] = Counter()
    for (key, _), n in fixing_counts(wiring, conduit, norms).items():
        total[key] += n
    out: dict[str, int] = {}
    for k in fixing_order(total):
        if total[k]:
            out[k] = math.ceil(total[k] * (1 + norms.reserve))
            if k == PAD:
                out[TIE] = out[k]
    return out


def fixing_order(keys: Iterable[str]) -> list[str]:
    """Fixing items in table order: clips by diameter, then pads, then dowel clamps."""
    found = set(keys)
    clips = sorted(
        (k for k in found if k.startswith(f"{CLIP}.")), key=lambda k: int(k.partition(".")[2])
    )
    return [*clips, *(k for k in (PAD, CLAMP) if k in found)]
