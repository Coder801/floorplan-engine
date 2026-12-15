"""Mounting rules checked on the finished wiring (decision 2026-11-27: drawing tests by rules,
not by pixels): every line and box of a Wiring against the rules the build is meant to follow.
The build computes the rules (routing.py, wiring_routes.py, box_spots.py, chases.py,
detours.py); this module only checks the result, so a regression shows as a violation with the
line or box id. scripts/check_rules.py runs it on the projects.

- wall: a route crosses a load-bearing, outer or thicker-than-WALL_DRILL_MAX wall only through
  an opening, never through the wall body (what is outside the rooms, door openings and
  drillable walls);
- hole: a ceiling route past a door or opening lower than the ceiling has the Hole of that
  passage; a route across a drillable wall has a "wall:…" Hole near the crossing;
- box: a box square touches no foreign line of its plane, as drawn (box_spots.passing_lines);
- wet: no box inside a wet room that has a door (or a passage) into a dry room (decision
  2026-12-11, wet_rooms.wet_exits): its boxes stand outside by that door; a box left inside
  because the wall by the door is taken shows here too, to be looked at;
- apart: internet and TV keep APART from power lines of their plane and cross them at right
  angles; only at right angles (path "right": on the shortest path the build does not keep them
  apart, wiring_routes.apart), not within PANEL_FREE of the panel or the low-voltage cabinet
  (decision 2026-11-18; CALM_MM with the grid cell) and not within END_FREE_MM of the line's own
  ends (the approach to a point among power drops); up to APART_TOL of a line beside power in
  all is allowed (decision 2026-12-15);
- chase: a drop to a wall point is vertical, from the route plane (ceiling or floor) to the
  point height, with the rise of the line exactly that plus the turn beside an opening, and
  does not cross an opening of its wall (detours.py), nor does the turn.

Point heights: docs/mounting.md has no table of point heights (they come from the source, and
the typical ones are assumptions, analyzer_prompt.md); the range and "not above the ceiling"
are checked by validation/electrical.py, so here only that the line reaches the point height.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.box_spots import passing_lines
from floorplan_engine.electrical.chases import pass_wall, passages
from floorplan_engine.electrical.detours import (
    drop_heights,
    light_hit,
    opening_heights,
    turn_mm,
    wall_lights,
)
from floorplan_engine.electrical.route_bands import (
    WALL_DRILL_MAX,
    crossings,
    drillable_walls,
    free_area,
)
from floorplan_engine.electrical.route_grid import APART, STEP
from floorplan_engine.electrical.route_search import PANEL_FREE, WALL_HOLE_SHARE
from floorplan_engine.electrical.wet_rooms import wet_exits
from floorplan_engine.electrical.wiring_context import rise_from
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, Vec, room_geometries
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan

Rule = Literal["wall", "hole", "box", "wet", "apart", "chase"]
RULES: tuple[Rule, ...] = ("wall", "hole", "box", "wet", "apart", "chase")

WALL_TOL = 1.0  # mm of a route outside the passable area that still counts as touching a wall
# mm of a low-voltage line beside power, in all, that is not a violation (decision 2026-12-15): the
# search takes a short stretch beside power rather than a long detour (route_grid.APART_COST)
APART_TOL = 150.0
ANGLE_TOL = 1.0  # degrees from 90° at a low-voltage / power crossing
# The search keeps apart by grid cells (route_search.apart_cells): a cell whose centre is within
# PANEL_FREE of the panel is calm, so the calm zone reaches half a cell diagonal farther
CALM_MM = PANEL_FREE + STEP * math.sqrt(2) / 2
# The approach to its own point: a data socket beside power sockets on one wall ends among their
# drops (test_routing: only the ends stay close, at most 2 × APART)
END_FREE_MM = 2 * APART
HEIGHT_TOL = 1.0  # mm between the rise of a line and the way from its plane to the point


@dataclass(frozen=True)
class Violation:
    rule: Rule
    id: str  # line (wire_…) or box id
    message: str  # in Russian, for the user


def wiring_violations(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> list[Violation]:
    """Every rule on the finished wiring, in RULES order."""
    geoms = room_geometries(plan, contours)
    return [
        *wall_violations(geoms, wiring),
        *hole_violations(geoms, wiring),
        *box_violations(wiring),
        *wet_violations(geoms, wiring),
        *apart_violations(wiring, elec.shortest_path),
        *chase_violations(geoms, elec.points, wiring),
    ]


def _line(path: Sequence[Vec]) -> LineString:
    return LineString([v.as_tuple() for v in path])


def _at(p: Point) -> str:
    return f"({p.x:.0f}, {p.y:.0f})"


def wall_violations(geoms: Sequence[RoomGeometry], wiring: Wiring) -> list[Violation]:
    """Routes through the body of a wall that may not be drilled: load-bearing, outer, thicker
    than WALL_DRILL_MAX, or through a window (outside free_area and drillable_walls)."""
    allowed = shapely.unary_union([free_area(geoms), *drillable_walls(geoms)]).buffer(WALL_TOL)
    shapely.prepare(allowed)
    out: list[Violation] = []
    for r in wiring.runs:
        if len(r.path) < 2:
            continue
        line = _line(r.path)
        if allowed.covers(line):
            continue
        cut = line.difference(allowed)
        for piece in getattr(cut, "geoms", [cut]):
            if piece.is_empty or piece.length <= WALL_TOL:
                continue
            at = piece.centroid
            seg = pass_wall(geoms, at)
            what = "стену" if seg is None else _wall_title(seg.id, seg.bearing, seg.thickness)
            out.append(
                Violation(
                    "wall",
                    r.id,
                    f"линия {r.id} ({r.source} → {r.target}) проходит сквозь {what} "
                    f"не через проём: {piece.length:.0f} мм у {_at(at)}",
                )
            )
    return out


def _wall_title(wall: str, bearing: bool, thickness: float) -> str:
    why = "несущую" if bearing else ("толстую" if thickness > WALL_DRILL_MAX else "наружную")
    return f"{why} стену {wall} ({thickness:.0f} мм)"


def hole_violations(geoms: Sequence[RoomGeometry], wiring: Wiring) -> list[Violation]:
    """Passes without a recorded hole: a ceiling route past a door or opening lower than the
    ceiling without the Hole of that passage, a route across a drillable wall without a "wall:…"
    Hole of its plane within WALL_HOLE_SHARE of the crossing."""
    out: list[Violation] = []
    by_pass: dict[str, set[str]] = {}
    wall_holes: list[tuple[str, Point, set[str]]] = []  # plane, spot, lines
    for h in wiring.holes:
        if h.passage.startswith("wall:"):
            _, _, route, xy = h.passage.split(":")
            x, y = (float(v) for v in xy.split(","))
            wall_holes.append((route, Point(x, y), set(h.runs)))
        else:
            by_pass.setdefault(h.passage, set()).update(h.runs)
    strips = passages(geoms, wiring.ceiling_height)
    walls = drillable_walls(geoms)
    for r in wiring.runs:
        if len(r.path) < 2:
            continue
        line = _line(r.path)
        if r.route == "ceiling":
            for pid, strip in strips:
                if line.intersection(strip).length > 1.0 and r.id not in by_pass.get(pid, set()):
                    out.append(
                        Violation(
                            "hole",
                            r.id,
                            f"линия {r.id} идёт по потолку над проёмом {pid}, "
                            "а отверстия над ним в проводке нет",
                        )
                    )
        for a, b in crossings(r.path, walls):
            mid = Point((a.x + b.x) / 2, (a.y + b.y) / 2)
            if not any(
                route == r.route and r.id in ids and spot.distance(mid) <= WALL_HOLE_SHARE
                for route, spot, ids in wall_holes
            ):
                out.append(
                    Violation(
                        "hole",
                        r.id,
                        f"линия {r.id} пересекает перегородку у {_at(mid)}, "
                        "а отверстия там в проводке нет",
                    )
                )
    return out


def box_violations(wiring: Wiring) -> list[Violation]:
    """Boxes on foreign lines of their plane, as drawn (box_spots.passing_lines)."""
    labels = {b.id: b for b in wiring.boxes}
    return [
        Violation(
            "box",
            box,
            f"коробка {labels[box].label} ({labels[box].group}, {labels[box].room}) стоит на "
            f"чужих линиях: {', '.join(lines)}",
        )
        for box, lines in passing_lines(wiring.boxes, wiring.runs, wiring.free).items()
    ]


def wet_violations(geoms: Sequence[RoomGeometry], wiring: Wiring) -> list[Violation]:
    """Boxes inside a wet room that has a door into a dry room (wet_rooms.wet_exits)."""
    by_id = {g.room.id: g for g in geoms}
    out: list[Violation] = []
    for b in wiring.boxes:
        g = by_id.get(b.room)
        if g is None or not g.room.wet:
            continue
        exits = wet_exits(by_id, b.room)
        if exits:
            out.append(
                Violation(
                    "wet",
                    b.id,
                    f"коробка {b.label} ({b.group}) стоит в мокром помещении {b.room}, а у него "
                    f"есть дверь в {exits[0].room} (стена {exits[0].wall}): коробка — снаружи у "
                    "двери",
                )
            )
    return out


def _comms(r: Run) -> bool:
    return r.circuit == "low" and not r.led


def _axis(a: Vec, b: Vec) -> bool | None:
    """True along x, False along y, None slanted or a point."""
    if abs(a.y - b.y) <= 0.5 < abs(a.x - b.x):
        return True
    if abs(a.x - b.x) <= 0.5 < abs(a.y - b.y):
        return False
    return None


def apart_violations(wiring: Wiring, any_angle: bool = False) -> list[Violation]:
    """Internet and TV beside power closer than APART (outside the panel zones and their own
    ends) or across it not at right angles; nothing on the shortest path (any_angle), where the
    build does not keep them apart."""
    if any_angle:
        return []
    power = [r for r in wiring.runs if r.lay == "power" and len(r.path) > 1]
    calm = [
        Point(r.path[0].as_tuple()).buffer(CALM_MM)
        for r in wiring.runs
        if r.source in ("board", "media") and r.path
    ]
    out: list[Violation] = []
    for r in wiring.runs:
        if not _comms(r) or len(r.path) < 2:
            continue
        mine = [p for p in power if p.route == r.route]
        zone: BaseGeometry = shapely.unary_union(
            [*calm, *(Point(v.as_tuple()).buffer(END_FREE_MM) for v in (r.path[0], r.path[-1]))]
        )
        beside = _beside(r.path, [p.path for p in mine]).difference(zone)
        if beside.length > APART_TOL:
            near = sorted({p.id for p in mine if _line(p.path).distance(beside) < APART})
            out.append(
                Violation(
                    "apart",
                    r.id,
                    f"слаботочная линия {r.id} идёт ближе {APART:.0f} мм к силовой "
                    f"({', '.join(near)}) на {beside.length:.0f} мм у {_at(beside.centroid)}",
                )
            )
        for p in mine:
            angle = _bad_crossing(r.path, p.path)
            if angle is not None:
                out.append(
                    Violation(
                        "apart",
                        r.id,
                        f"слаботочная линия {r.id} пересекает силовую {p.id} под углом "
                        f"{angle:.0f}°, а не 90°",
                    )
                )
    return out


def _beside(path: Sequence[Vec], others: Sequence[Sequence[Vec]]) -> BaseGeometry:
    """Pieces of path running the same way as other routes closer than APART (as
    routing.beside_mm, but where)."""
    pieces: list[LineString] = []
    spans = [
        (ax, a, b)
        for other in others
        for a, b in itertools.pairwise(other)
        if (ax := _axis(a, b)) is not None
    ]
    for a, b in itertools.pairwise(path):
        ax = _axis(a, b)
        if ax is None:
            continue
        fixed = a.y if ax else a.x
        lo, hi = sorted((a.x, b.x) if ax else (a.y, b.y))
        for s_ax, sa, sb in spans:
            if s_ax != ax or abs((sa.y if ax else sa.x) - fixed) >= APART - 1e-6:
                continue
            s_lo, s_hi = sorted((sa.x, sb.x) if ax else (sa.y, sb.y))
            x0, x1 = max(lo, s_lo), min(hi, s_hi)
            if x1 - x0 > 1e-6:
                ends = ((x0, fixed), (x1, fixed)) if ax else ((fixed, x0), (fixed, x1))
                pieces.append(LineString(ends))
    return shapely.unary_union(pieces) if pieces else LineString()


def _bad_crossing(path: Sequence[Vec], other: Sequence[Vec]) -> float | None:
    """The angle of the first crossing of two routes that is not 90° (collinear overlaps are
    beside, not crossing); None when every crossing is square."""
    for a, b in itertools.pairwise(path):
        s = _line((a, b))
        for c, d in itertools.pairwise(other):
            hit = s.intersection(_line((c, d)))
            if hit.is_empty or hit.geom_type != "Point":
                continue
            u, v = b - a, d - c
            cos = abs(u.x * v.x + u.y * v.y) / (math.hypot(u.x, u.y) * math.hypot(v.x, v.y))
            angle = math.degrees(math.acos(min(cos, 1.0)))
            if 90.0 - angle > ANGLE_TOL and angle > ANGLE_TOL:
                return angle
    return None


def chase_violations(
    geoms: Sequence[RoomGeometry], points: Sequence[ElectricalPoint], wiring: Wiring
) -> list[Violation]:
    """Drops to wall points: from the route plane to the point height (the rise of the line is
    exactly that plus the turn beside an opening or the 45° entry into a wall light), vertical
    and clear of the openings of the wall, the turn too, and of the wall lights other than its
    own point and those on one vertical with it in a chain (decision 2026-12-14, detours.py)."""
    rooms = {g.room.id: g for g in geoms}
    by_id = {p.id: p for p in points}
    paired = {frozenset((r.source, r.target)) for r in wiring.runs if r.jump_mm > 0}
    ceiling = wiring.ceiling_height
    out: list[Violation] = []
    for r in wiring.runs:
        for end, rise, at, slant in (
            (r.target, r.rise_end_mm, r.end_drop, r.end_slant),
            (r.source, r.rise_start_mm, r.start_drop, r.start_slant),
        ):
            p = by_id.get(end)
            if rise <= 0 or p is None or p.wall is None or p.offset is None or p.height is None:
                continue
            x = wiring.entry(p.id, p.offset) if at is None else at
            turn = 0.0 if at is None else turn_mm(at, p.offset, slant)
            need = rise_from(p.height, ceiling, r.route) + turn
            if abs(rise - need) > HEIGHT_TOL:
                out.append(
                    Violation(
                        "chase",
                        r.id,
                        f"линия {r.id}: спуск к {p.id} {rise:.0f} мм, а от "
                        f"{'пола' if r.route == 'floor' else 'потолка'} до точки на высоте "
                        f"{p.height:.0f} мм — {need:.0f} мм",
                    )
                )
            g = rooms.get(p.room)
            if g is None:
                continue
            hit = _opening_hit(g, p, x, ceiling, r.route, at is not None and not slant)
            if hit is not None:
                out.append(
                    Violation(
                        "chase",
                        r.id,
                        f"линия {r.id}: спуск к {p.id} по стене {p.room}.{p.wall} на {x:.0f} мм "
                        f"проходит через проём {hit}",
                    )
                )
            lo, hi = drop_heights(p, ceiling, r.route)
            for q in wall_lights(p, points):
                if light_hit(x, lo, hi, q) and frozenset((p.id, q.id)) not in paired:
                    out.append(
                        Violation(
                            "chase",
                            r.id,
                            f"линия {r.id}: спуск к {p.id} по стене {p.room}.{p.wall} на "
                            f"{x:.0f} мм проходит за бра {q.id}",
                        )
                    )
    return out


def _opening_hit(
    g: RoomGeometry, p: ElectricalPoint, x: float, ceiling: float, route: str, turns: bool
) -> str | None:
    """The opening of the point's wall that the drop at offset x (and its turn to the point at
    the point height) crosses; touching an edge is not crossing."""
    assert p.height is not None and p.offset is not None
    lo, hi = (0.0, p.height) if route == "floor" else (p.height, ceiling)
    tol = 1.0
    for op in g.room.openings:
        if op.wall != p.wall:
            continue
        a, b = op.offset, op.offset + op.width
        y0, y1 = opening_heights(op, ceiling)
        if a + tol < x < b - tol and min(hi, y1) - max(lo, y0) > tol:
            return op.id
        x0, x1 = sorted((x, p.offset))
        if turns and min(x1, b) - max(x0, a) > tol and y0 + tol < p.height < y1 - tol:
            return op.id
    return None
