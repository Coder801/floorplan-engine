"""Cables along a wall elevation (elevations.py): where a drop, chase or fixing lands on the
sheet when a block is drawn wider than on the wall (frame_x), the turns past an opening as
concentric arcs of the bundle (cable_turns) and their radius labels (bend_labels).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence

from floorplan_engine.electrical.elevations import CableView, WallElevation
from floorplan_engine.electrical.frames import POST_PITCH_MM
from floorplan_engine.model.geometry import Vec

Turn = tuple[Vec, float, Vec, Vec]  # arc centre, radius, lane corner, end at the point


def cable_turns(
    e: WallElevation,
    by_x: Mapping[float, Sequence[str]],
    pitch: float,
    scale: float,
    at: Callable[[float, float], Vec],
) -> dict[tuple[str, float], Turn]:
    """Turns past an opening on the sheet, by (run, drop x): the lanes of one corner bend round
    one centre, the inner lane (nearest the side the turn goes to) at its bend radius, each
    outer one a lane further (concentric, like the bundle); the radius never takes more than
    the arms have. A cable without a radius turns at a sharp corner."""
    verticals = {(c.run, c.x): c for c in e.cables if c.x1 is None}
    corners: dict[tuple[float, float, bool, bool], list[CableView]] = {}
    for c in e.cables:
        v = verticals.get((c.run, c.x))
        if c.x1 is None or c.y1 != c.y0 or v is None or c.line not in by_x.get(c.x, ()):
            continue  # a 45° entry into a wall light is no turn
        up = v.y1 > c.y0 + 0.5  # the drop goes up from the turn: a ceiling route
        corners.setdefault((c.x, c.y0, c.x1 > c.x, up), []).append(c)
    out: dict[tuple[str, float], Turn] = {}
    for (x, y, right, up), turning in corners.items():
        sx, sy = (1.0 if right else -1.0), (1.0 if up else -1.0)
        runs = by_x[x]

        def lane(c: CableView, runs: Sequence[str] = runs) -> float:
            return (runs.index(c.line) - (len(runs) - 1) / 2) * pitch

        inner = max(turning, key=lambda c: lane(c) * sx)
        corner = at(x, y)
        ix, iy = corner.x + lane(inner), corner.y + lane(inner) * sx * sy
        reach = min(
            abs(at(c.x1, y).x - ix) for c in turning if c.x1 is not None
        )  # the horizontal arm
        rise = min(
            abs(at(x, verticals[(c.run, x)].y1 if up else verticals[(c.run, x)].y0).y - iy)
            for c in turning
        )
        r0 = min((inner.radius or 0.0) / scale, reach, rise)
        centre = Vec(ix + sx * r0, iy + sy * r0)
        for c in turning:
            t = (lane(inner) - lane(c)) * sx
            k = Vec(corner.x + lane(c), iy - sy * t)
            end = at(c.x1 if c.x1 is not None else x, y).x
            out[(c.run, x)] = (centre, r0 + t, k, Vec(end, k.y))
    return out


def quarter_arc(v: Vec) -> tuple[float, float]:
    """Start and end angle, degrees, of the quarter arc round a centre: the lane corner lies at
    v from the centre, the arc runs between the two tangent points either side of it."""
    a = 180.0 if v.x < 0 else 0.0  # the tangent point on the drop
    b = 270.0 if v.y < 0 else 90.0  # the tangent point on the arm along the wall
    return (a, b) if (b - a) % 360 == 90 else (b, a)


def frame_x(e: WallElevation, scale: float, pitch: float) -> Callable[[float], float]:
    """Sheet x from the wall start of a drop, chase or fixing (decision 2026-11-17): a symbol
    is drawn no smaller than MIN_SYMBOL, so a block may be wider on the sheet than on the wall
    (pitch: sheet mm per post); a spot inside a frame keeps its place in posts, the cable at the
    side of a block stays at the side of the drawn one."""
    frames = sorted({(p.x, p.frame) for p in e.points})

    def x_of(x: float) -> float:
        for cx, n in frames:
            if abs(x - cx) <= n * POST_PITCH_MM / 2 + 0.5:
                return cx / scale + (x - cx) / POST_PITCH_MM * pitch
        return x / scale

    return x_of


def bend_labels(
    e: WallElevation, turns: Mapping[tuple[str, float], Turn], usual: float | None = None
) -> list[tuple[str, Vec]]:
    """One radius label per turning bundle: "R130–160" inner to outer, "R138" for one cable;
    with the middle of the outer lane's arc it names. A bundle whose radii are all the usual one
    (elevations.usual_radius, in the notes) gets none."""
    groups: dict[tuple[float, float], list[tuple[float, Vec, Vec]]] = {}
    for c in e.cables:
        turn = turns.get((c.run, c.x))
        if c.x1 is None or turn is None or c.radius is None:
            continue
        centre, radius, corner, _ = turn
        groups.setdefault((centre.x, centre.y), []).append((radius, corner, centre))
    out: list[tuple[str, Vec]] = []
    radii_by = {
        key: sorted(
            c.radius
            for c in e.cables
            if c.x1 is not None
            and c.radius is not None
            and (t := turns.get((c.run, c.x))) is not None
            and (t[0].x, t[0].y) == key
        )
        for key in groups
    }
    for key, members in groups.items():
        _, corner, centre = max(members, key=lambda m: m[0])  # the outer lane
        lo, hi = radii_by[key][0], radii_by[key][-1]
        if usual is not None and round(lo) == round(hi) == round(usual):
            continue
        label = f"R{lo:.0f}" if round(lo) == round(hi) else f"R{lo:.0f}–{hi:.0f}"
        out.append((label, centre + (corner - centre) * math.sqrt(0.5)))
    return out
