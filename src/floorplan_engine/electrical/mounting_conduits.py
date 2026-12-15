"""Conduit sizes (mounting.py, decisions 2026-11-11 and 2026-11-13): the conduit of a cable type and
of a chain pair, the cross-section of a flat cable, lines lying together packed into a shared
conduit up to CONDUIT_FILL, and the conduit pieces on the ceiling, the floor and the rises from
the panel and the low-voltage cabinet.
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from floorplan_engine.electrical.bundles import bundles, segments
from floorplan_engine.electrical.chases import source_rises
from floorplan_engine.electrical.mounting_norms import Surface
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.schema import Conduit

# Cross-section, mm² → conduit Ø, mm. A flat 3×1.5 is up to 11.5 mm wide: it does not go in a
# Ø16, so it takes a Ø20 like 3×2.5 (studio data 2026-11-11, docs/mounting.md)
CONDUIT_SIZES = ((2.5, 20), (6.0, 25), (1e9, 32))
# A chain point's cable in and cable out in one conduit (Electrical.loop_conduit "shared"): by
# the larger cross-section, two cables fill a conduit to about 40 % up to Ø25 for 2×1.5 and Ø32
# for 2×2.5 (decision 2026-11-11)
PAIR_SIZES = ((1.5, 25), (1e9, 32))
# Inner Ø of a light PVC corrugated conduit by its outer Ø, mm (typical DKC, IEK), and how much of
# its inner cross-section cables may fill (decision 2026-11-13). Lines lying together on a
# stretch share a conduit up to that fill (conduits); the largest shared conduit is the largest
# size here. CONDUIT_SIZES and PAIR_SIZES give the same sizes as this fill
CONDUIT_INNER: dict[int, float] = {16: 10.7, 20: 14.1, 25: 18.3, 32: 24.3}
CONDUIT_FILL = 0.4
# Flat ВВГ-Пнг(А) by cross-section: thickness × width, mm, the upper bound of the studio sizes
# (docs/mounting.md, internal: not shown to clients)
FLAT_CABLE: dict[float, tuple[float, float]] = {
    1.5: (5.5, 11.5),
    2.5: (6.0, 13.0),
    4.0: (6.5, 15.0),
    6.0: (7.0, 16.5),
}
AXIS_TOL_MM = 1.0  # a route piece closer than this to an axis is bundled (bundles.segments)


def cable_section(mark: str) -> float | None:
    """Conductor cross-section of a cable type, mm² ("3x2.5" → 2.5); None if unreadable."""
    m = re.search(r"[x×]\s*([\d.,]+)", mark)
    return float(m.group(1).replace(",", ".")) if m else None


def stackable(run: Run, heavy: Collection[str], conduit: Conduit) -> bool:
    """The line's cable may lie in a stack on the pads of its plan route (decision 2026-12-14,
    docs/mounting.md): a flat cable with studio sizes (FLAT_CABLE) laid bare — on the ceiling
    with no conduit there (on the floor always in conduit: one cable per conduit) — of a power
    line (Run.lay: lights, sockets, 12 V LED) whose group has no heavy load (loads.heavy_groups).
    """
    section = cable_section(run.mark)
    return (
        run.route == "ceiling"
        and conduit == "none"
        and run.lay == "power"
        and run.group not in heavy
        and section is not None
        and section in FLAT_CABLE
    )


def with_stacks(runs: Sequence[Run], heavy: Collection[str], conduit: Conduit) -> list[Run]:
    """The lines with Run.stack set (stackable)."""
    return [replace(r, stack=stackable(r, heavy, conduit)) for r in runs]


def conduit_diameter(mark: str) -> int:
    """Conduit by cable type, mm: up to 2.5 mm² Ø20, up to 6 Ø25, larger Ø32; an unreadable
    type (low-voltage) gets Ø20."""
    section = cable_section(mark) or 2.5
    return next((d for limit, d in CONDUIT_SIZES if section <= limit), CONDUIT_SIZES[-1][1])


def pair_diameter(a: str, b: str) -> int:
    """Conduit of a chain pair, mm (PAIR_SIZES): by the larger cross-section of the two cable
    types; an unreadable type counts as 2.5 mm²."""
    section = max(cable_section(a) or 2.5, cable_section(b) or 2.5)
    return next(d for limit, d in PAIR_SIZES if section <= limit)


def cable_area(mark: str) -> float | None:
    """Cross-section a cable takes in a conduit, mm²: the ellipse of a flat cable (FLAT_CABLE,
    three cores), more cores in proportion; None for a cable without sizes."""
    section = cable_section(mark)
    size = FLAT_CABLE.get(section) if section is not None else None
    if size is None:
        return None
    cores = re.match(r"\s*(\d+)", mark)
    return math.pi / 4 * size[0] * size[1] * max(int(cores.group(1)) if cores else 3, 3) / 3


def shared_diameter(marks: Sequence[str]) -> int | None:
    """The smallest conduit the cables together fill to at most CONDUIT_FILL of its inner
    cross-section, mm; None if the largest one is not enough or a cable has no sizes."""
    areas = [cable_area(m) for m in marks]
    if not areas or any(a is None for a in areas):
        return None
    total = sum(a for a in areas if a is not None)
    for d, inner in sorted(CONDUIT_INNER.items()):
        if total <= CONDUIT_FILL * math.pi / 4 * inner**2 + 1e-9:
            return d
    return None


def conduits(runs: Sequence[Run]) -> list[tuple[int, tuple[str, ...]]]:
    """Conduits of lines lying together on one stretch, (Ø, line ids), decision 2026-11-13:
    power cables share a conduit while they fill it to at most CONDUIT_FILL (shared_diameter),
    the thickest first, each into the first conduit it fits; a 12 V LED line from the panel lies
    with the power cables (Run.lay). An internet or TV cable and a cable without sizes go in a
    conduit of their own (conduit_diameter)."""
    bins: list[tuple[str, list[int]]] = []  # kind of the lines and their indices in runs
    alone: list[int] = []
    areas = [cable_area(r.mark) for r in runs]
    order = sorted(range(len(runs)), key=lambda k: (-(areas[k] or 0.0), k))
    for k in order:
        r = runs[k]
        if areas[k] is None or (r.circuit == "low" and not r.led):
            alone.append(k)
            continue
        kind = r.lay
        for other, inside in bins:
            marks = [runs[j].mark for j in (*inside, k)]
            if other == kind and shared_diameter(marks) is not None:
                inside.append(k)
                break
        else:
            bins.append((kind, [k]))
    groups = [sorted(inside) for _, inside in bins] + [[k] for k in alone]
    out: list[tuple[int, tuple[str, ...]]] = []
    for group in sorted(groups):
        marks = [runs[k].mark for k in group]
        d = shared_diameter(marks) if len(group) > 1 else None
        out.append((d or conduit_diameter(marks[0]), tuple(runs[k].id for k in group)))
    return out


@dataclass(frozen=True)
class ConduitPiece:
    """A stretch of conduit that lines share (or one line has): on the ceiling or the floor a
    bundle piece, on a wall the rise from the panel or the low-voltage cabinet."""

    diameter: int
    length: float  # mm
    runs: tuple[str, ...]
    surface: Surface


def plan_conduits(wiring: Wiring, conduit: Conduit) -> list[ConduitPiece]:
    """Conduit on the ceiling and on the floor (on the floor always, on the ceiling as chosen):
    on each bundle piece (a piece of a line where the set of cables does not change,
    electrical/bundles.bundles) the lines are packed into conduits; what a line has outside the
    bundles (a slanted piece) is in a conduit of its own."""
    out: list[ConduitPiece] = []
    for route in ("ceiling", "floor"):
        if not (route == "floor" or conduit in ("ceiling", "walls")):
            continue
        runs = [r for r in wiring.runs if r.route == route]
        surface: Surface = "floor" if route == "floor" else "ceiling"
        covered = [0.0] * len(runs)
        for b in bundles(segments([r.path for r in runs]), {}):
            for k in b.runs:
                covered[k] += b.length
            for d, ids in conduits([runs[k] for k in b.runs]):
                out.append(ConduitPiece(d, b.length, ids, surface))
        for r, mm in zip(runs, covered, strict=True):
            if r.plan_mm - mm > AXIS_TOL_MM:
                out.append(ConduitPiece(conduit_diameter(r.mark), r.plan_mm - mm, (r.id,), surface))
    return out


def source_conduits(wiring: Wiring, conduit: Conduit) -> list[ConduitPiece]:
    """Conduit on the rise from the panel and from the low-voltage cabinet (floor routes always,
    ceiling routes with conduit in the walls): the lines of one chase (chases.source_rises) are
    packed into conduits."""
    out: list[ConduitPiece] = []
    for source in ("board", "media"):
        for same in source_rises(wiring.runs, source):
            if same[0].route == "floor" or conduit == "walls":
                for d, ids in conduits(same):
                    out.append(ConduitPiece(d, same[0].rise_start_mm, ids, "wall"))
    return out


def shared_pairs(wiring: Wiring) -> dict[str, Run]:
    """Chain pairs in one conduit: the line coming into a point → the line going out of it, whose
    rise goes in the conduit of the first (Wiring.shared_rises)."""
    coming = {r.target: r for r in wiring.runs}
    return {
        coming[r.source].id: r
        for r in wiring.runs
        if r.id in wiring.shared_rises and r.source in coming
    }
