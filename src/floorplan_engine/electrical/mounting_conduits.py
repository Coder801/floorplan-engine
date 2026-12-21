"""Conduit sizes (mounting.py, decisions 2026-11-11 and 2026-11-13): the conduit of a cable type and
of a chain pair, the cross-section of a flat cable, which lines may share a conduit (up to
CONDUIT_CABLES and CONDUIT_FILL; who lies with whom is decided in bundles.plane_lanes), and the
conduit pieces on the ceiling, the floor and the rises from the panel and the low-voltage cabinet.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from floorplan_engine.electrical.bundles import PlaneLanes, RunFits, plane_lanes
from floorplan_engine.electrical.mounting_norms import Surface
from floorplan_engine.electrical.wiring_model import Route, Run, Wiring, cable_parts
from floorplan_engine.model.schema import Conduit

# Cross-section, mm² → conduit Ø, mm. A flat 3×1.5 is up to 11.5 mm wide: it does not go in a
# Ø16, so it takes a Ø20 like 3×2.5 (studio data 2026-11-11, docs/mounting.md)
CONDUIT_SIZES = ((2.5, 20), (6.0, 25), (1e9, 32))
# Inner Ø of a light PVC corrugated conduit by its outer Ø, mm (typical DKC, IEK), and how much of
# its inner cross-section cables may fill (decision 2026-11-13). Lines lying together on a
# stretch share a conduit up to that fill (one_conduit); the largest shared conduit is the largest
# size here. CONDUIT_SIZES gives the same sizes as this fill; a chain pair (decision
# 2026-11-11) comes to Ø25 for 2×1.5 and Ø32 for 2×2.5
CONDUIT_INNER: dict[int, float] = {16: 10.7, 20: 14.1, 25: 18.3, 32: 24.3}
CONDUIT_FILL = 0.4
CONDUIT_CABLES = 3  # cables in one shared conduit, at most (decision 2026-12-15)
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


def stackable(run: Run, conduit: Conduit) -> bool:
    """The line's cable may lie in a stack on the pads of its plan route (decision 2026-12-14,
    docs/mounting.md): laid bare — on the ceiling with no conduit there (on the floor always in
    conduit) — and one that may share at all (shareable)."""
    return not plan_in_conduit(run.route, conduit) and shareable(run)


def shareable(run: Run) -> bool:
    """The line may lie with others on one pad or in one conduit: a flat cable with studio sizes
    (FLAT_CABLE) of a 230 V power line (lights, sockets) whose group has no heavy load
    (Run.heavy). Internet and TV, a heavy line, a cable without sizes and a 12 V LED line
    (decision 2026-12-21: its own pad and conduit, also apart from other LED lines) go alone."""
    # circuit, not Run.lay: a 12 V LED line is laid with power (chase, wall hole), circuit "low"
    return run.circuit == "power" and not run.heavy and cable_area(run.mark) is not None


def with_stacks(
    runs: Sequence[Run],
    heavy: Collection[str],
    conduit: Conduit,
    sockets: Collection[str] = (),
) -> list[Run]:
    """The lines with Run.heavy (groups with a heavy load), Run.socket (socket groups, at most
    bundles.SOCKET_STACK_MAX in a stack) and Run.stack (stackable) set."""
    marked = [replace(r, heavy=r.group in heavy, socket=r.group in sockets) for r in runs]
    return [replace(r, stack=stackable(r, conduit)) for r in marked]


def plan_in_conduit(route: Route, conduit: Conduit) -> bool:
    """The plan part of a route is in conduit: on the floor always, on the ceiling as chosen."""
    return route == "floor" or conduit in ("ceiling", "walls")


def one_conduit(runs: Sequence[Run]) -> bool:
    """The cables may lie in one conduit (decision 2026-12-15): up to CONDUIT_CABLES shareable
    ones that fill the largest conduit to at most CONDUIT_FILL."""
    return (
        sum(r.cables for r in runs) <= CONDUIT_CABLES
        and all(shareable(r) for r in runs)
        and shared_diameter([r.mark for r in runs]) is not None
    )


def plane_fits(conduit: Conduit) -> dict[Route, RunFits]:
    """The route planes laid in conduit, for bundles.lane_paths."""
    routes: tuple[Route, ...] = ("ceiling", "floor")
    return {route: one_conduit for route in routes if plan_in_conduit(route, conduit)}


def wiring_lanes(wiring: Wiring, route: Route, conduit: Conduit) -> PlaneLanes:
    """Which lines lie in one conduit or one stack on the plane (bundles.plane_lanes)."""
    return plane_lanes(wiring.runs, route, plane_fits(conduit).get(route))


def conduit_diameter(mark: str) -> int:
    """Conduit by cable type, mm: up to 2.5 mm² Ø20, up to 6 Ø25, larger Ø32; an unreadable
    type (low-voltage) gets Ø20."""
    section = cable_section(mark) or 2.5
    return next((d for limit, d in CONDUIT_SIZES if section <= limit), CONDUIT_SIZES[-1][1])


def cable_area(mark: str) -> float | None:
    """Cross-section a cable takes in a conduit, mm²: the ellipse of a flat cable (FLAT_CABLE,
    three cores), more cores in proportion, fewer as three (no sizes of a 2-core one: the larger
    bound); a line of several cables (cable_parts) — their sum; None for a cable without
    sizes."""
    parts = cable_parts(mark)
    if len(parts) > 1:
        areas = [cable_area(p) for p in parts]
        return None if any(a is None for a in areas) else sum(a for a in areas if a is not None)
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


def _piece(runs: Sequence[Run], length: float, surface: Surface) -> ConduitPiece:
    """The conduit the lines lie in together, of the Ø they need."""
    return ConduitPiece(
        conduit_of([r.mark for r in runs]), length, tuple(r.id for r in runs), surface
    )


def conduit_of(marks: Sequence[str]) -> int:
    """Ø of the conduit cables of these types lie in together (the lines of one lane, the
    cables of a line of several, cable_parts), mm."""
    parts = [p for m in marks for p in cable_parts(m)]
    shared = shared_diameter(parts) if len(parts) > 1 else None
    return shared or max(conduit_diameter(m) for m in parts)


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
    electrical/bundles.bundles) a conduit per lane (wiring_lanes), of the Ø its cables there
    need; what a line has outside the bundles (a slanted piece) is in a conduit of its own."""
    out: list[ConduitPiece] = []
    for route in plane_fits(conduit):
        surface: Surface = "floor" if route == "floor" else "ceiling"
        covered: dict[int, float] = defaultdict(float)
        plane = wiring_lanes(wiring, route, conduit)
        for b in plane.bundles({}):
            for k in b.runs:
                covered[k] += b.length
            for lane in b.stacks:
                out.append(_piece([wiring.runs[k] for k in lane], b.length, surface))
        for k in plane.runs:
            r = wiring.runs[k]
            if r.plan_mm - covered[k] > AXIS_TOL_MM:
                out.append(_piece([r], r.plan_mm - covered[k], surface))
    return out


def source_conduits(wiring: Wiring, conduit: Conduit) -> list[ConduitPiece]:
    """Conduit on the rise from the panel and from the low-voltage cabinet (floor routes always,
    ceiling routes with conduit in the walls): the cables that share a conduit on the plane come
    up in it (decision 2026-12-15, PlaneLanes.groups)."""
    out: list[ConduitPiece] = []
    for source in ("board", "media"):
        for route in plane_fits(conduit):
            if route == "ceiling" and conduit != "walls":
                continue
            plane = wiring_lanes(wiring, route, conduit)
            inside: dict[int, list[Run]] = {}
            for j, k in enumerate(plane.runs):
                r = wiring.runs[k]
                if r.source == source and r.rise_start_mm > 0:
                    # a line that goes alone has no group: a key of its own
                    inside.setdefault(plane.groups.get(j, -1 - j), []).append(r)
            out += [_piece(lines, lines[0].rise_start_mm, "wall") for lines in inside.values()]
    return out


def shared_drops(wiring: Wiring) -> dict[str, tuple[Run, ...]]:
    """Chain drops in one conduit: the line coming into a point → the lines going out of it whose
    rise goes in the conduit of the first (Wiring.shared_rises, chases.shared_rises)."""
    coming = {r.target: r.id for r in wiring.runs}
    out: dict[str, tuple[Run, ...]] = {}
    for r in wiring.runs:
        if r.id in wiring.shared_rises and r.source in coming:
            first = coming[r.source]
            out[first] = (*out.get(first, ()), r)
    return out
