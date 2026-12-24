"""Mounting rules checked on the finished wiring (drawing tests by rules,
not by pixels): every line and box of a Wiring against the rules the build is meant to follow.
The build computes the rules (routing.py, wiring_routes.py, box_spots.py, chases.py,
detours.py); this module only checks the result, so a regression shows as a violation with the
line or box id. scripts/check_rules.py runs it on the projects.

- wall: a route crosses a load-bearing, outer or thicker-than-WALL_DRILL_MAX wall only through
  an opening, never through the wall body (what is outside the rooms, door openings and
  drillable walls);
- across: a route goes through a drillable wall (and, on the ceiling, an opening lower than the
  ceiling) only straight across it, never along it inside its thickness nor slanted through a
  straight one (route_bands.along_band);
- hole: a ceiling route past a door or opening lower than the ceiling has the Hole of that
  passage; a route across a drillable wall has a "wall:…" Hole near the crossing;
- box: a box square touches no foreign line of its plane, as drawn (box_spots.passing_lines);
- wet: no box inside a wet room that has a door (or a passage) into a dry room
(wet_rooms.wet_exits): its boxes stand outside by that door; a box left inside
  because the wall by the door is taken shows here too, to be looked at;
- apart: internet and TV keep APART from power lines of their plane and cross them at right
  angles; only at right angles (path "right": on the shortest path the build does not keep them
  apart, wiring_routes.apart), not within PANEL_FREE of the panel or the low-voltage cabinet
  (CALM_MM with the grid cell) and not within END_FREE_MM of the line's own
  ends (the approach to a point among power drops); up to APART_TOL of a line beside power in
  all is allowed;
- chase: a drop to a wall point is vertical, from the route plane (ceiling or floor) to the
  point height, with the rise of the line exactly that plus the turn beside an opening, and
  does not cross an opening of its wall (detours.py), nor does the turn;
- jog: a sideways step of at most JOG_MM between two pieces of a ceiling
  (floor) route going the same way, right after the end piece (at a point, a box, the panel),
  that the build could have slid back (route_grid.slide_jog): the stretch beyond it is clear of
  walls by CLEARANCE, shared with no other line of the plane and, for internet and TV, not beside
  power; and anywhere on a line along the room axes, a step between a lane piece and a piece off
  the lanes continuing it that the build could have put onto the lane's line (axes.align_path,
  _aligned): the off-lane piece is not an end piece and its new place is clear of walls by
  CLEARANCE. The other jogs are warnings, not violations (jog_warnings): one in the middle of a
  route (two lanes or grid columns a few cm apart, a line not along the axes, a move a wall
  blocks) and one at an end held there by a bundle (a lane line the build keeps, axes.on_lane),
  a wall or power;
- hook: a route that runs past the line of its end point, turns and comes
  back to it by an end piece of at most HOOK_MM, antiparallel to the piece before the turn (a
  bracket between two lights on one row, a light joined from the cell beyond it), where the
  build could have moved the piece before the end piece onto the point's line
  (route_grid.slide_hook): the moved piece clear of walls by CLEARANCE and, for internet and TV,
  not beside power, not on a lane line of the room axes, and the piece before it long enough
  not to turn over at the other end of the route. The other hooks are warnings with the reason
  (hook_warnings): the approach to a wall point (the moved piece would run along the wall), a
  box lead, a lane line, power.
- over: a ceiling route passes no closer than route_grid.OVER_REACH to a
  ceiling point that is not its own end (a light of another line: its cut-out or mounting plate
  sits there). A violation when the piece over it could go OVER_SHIFT aside, clear of walls by
  CLEARANCE and of the other ceiling points; else a warning with the reason (the wall, the other
  lights, the line's own end next to it). The build only prefers such a route among equal ones
  (route_ties FIXTURE), so the rule shows how often that is not enough.

Point heights: docs/mounting.md has no table of point heights (they come from the source, and
the typical ones are assumptions, analyzer_prompt.md); the range and "not above the ceiling"
are checked by validation/electrical.py, so here only that the line reaches the point height.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.axes import lane_step, moved_pieces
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
    along_band,
    crossings,
    drillable_walls,
    free_area,
)
from floorplan_engine.electrical.route_grid import (
    APART,
    CLEARANCE,
    OVER_REACH,
    STEP,
    alongside,
    simplify,
)
from floorplan_engine.electrical.route_search import PANEL_FREE, WALL_HOLE_SHARE
from floorplan_engine.electrical.wet_rooms import wet_exits
from floorplan_engine.electrical.wiring_context import rise_from
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, Vec, room_geometries
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan

Rule = Literal["wall", "across", "hole", "box", "wet", "apart", "chase", "jog", "hook", "over"]
RULES: tuple[Rule, ...] = (
    "wall",
    "across",
    "hole",
    "box",
    "wet",
    "apart",
    "chase",
    "jog",
    "hook",
    "over",
)

WALL_TOL = 1.0  # mm of a route outside the passable area that still counts as touching a wall
# mm of a low-voltage line beside power, in all, that is not a violation: the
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
JOG_MM = 100.0  # mm: a sideways step this short between two pieces going the same way is a jog
HOOK_MM = STEP  # mm: an end piece this short coming back towards the route is a hook
# mm: how far aside of a ceiling point the piece over it would go, one grid step (past
# OVER_REACH), and how far along the piece the moved stretch reaches each way
OVER_SHIFT = STEP
OVER_SPAN = 2 * STEP


@dataclass(frozen=True)
class Violation:
    rule: Rule
    id: str  # line (wire_…) or box id
    message: str  # in Russian, for the user
    warning: bool = False  # to be looked at, not a violation (shape_warnings)


def wiring_violations(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> list[Violation]:
    """Every rule on the finished wiring, in RULES order."""
    geoms = room_geometries(plan, contours)
    ceiling = _ceiling_ids(elec.points)
    return [
        *wall_violations(geoms, wiring),
        *across_violations(geoms, wiring),
        *hole_violations(geoms, wiring),
        *box_violations(wiring),
        *wet_violations(geoms, wiring),
        *apart_violations(wiring, elec.shortest_path),
        *chase_violations(geoms, elec.points, wiring),
        *(v for v in jog_findings(wiring, ceiling) if not v.warning),
        *(v for v in hook_findings(wiring, ceiling) if not v.warning),
        *(v for v in over_findings(ceiling, wiring) if not v.warning),
    ]


def jog_warnings(wiring: Wiring, ceiling: Collection[str] = ()) -> list[Violation]:
    """The jogs that are not violations (jog_findings): to be listed, not to fail a check."""
    return [v for v in jog_findings(wiring, ceiling) if v.warning]


def shape_warnings(wiring: Wiring, points: Sequence[ElectricalPoint] = ()) -> list[Violation]:
    """The jogs and hooks of the routes and the lines over ceiling points that are not violations
    (jog_findings, hook_findings, over_findings): to be listed, not to fail a check."""
    ceiling = _ceiling_ids(points)
    over = over_findings(ceiling, wiring)
    return [
        *jog_warnings(wiring, ceiling),
        *(v for v in hook_findings(wiring, ceiling) if v.warning),
        *(v for v in over if v.warning),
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


def across_violations(geoms: Sequence[RoomGeometry], wiring: Wiring) -> list[Violation]:
    """Pieces of routes inside a drillable wall (on the ceiling, also an opening lower than the
    ceiling) that do not go straight across it (route_bands.along_band)."""
    walls = drillable_walls(geoms)
    openings = [strip for _, strip in passages(geoms, wiring.ceiling_height)]
    out: list[Violation] = []
    for r in wiring.runs:
        bands = [*walls, *openings] if r.route == "ceiling" else walls
        for a, b in itertools.pairwise(r.path):
            if along_band(a, b, bands):
                mid = Point(((a + b) * 0.5).as_tuple())
                out.append(
                    Violation(
                        "across",
                        r.id,
                        f"линия {r.id} ({r.source} → {r.target}) идёт вдоль стены или проёма "
                        f"внутри его толщины у {_at(mid)}: сквозь стену — только поперёк",
                    )
                )
                break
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
    own point and those on one vertical with it in a chain (detours.py)."""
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


def jog_findings(wiring: Wiring, ceiling: Collection[str] = ()) -> list[Violation]:
    """Every jog of the ceiling and floor routes: a violation when the build
    could have removed it, at an end by sliding it back (_held is None) or anywhere by putting
    the piece off the lanes that continues a lane piece onto the lane's line (_aligned), else a
    warning with the reason. ceiling: the ids of the ceiling points, which a moved piece does not
    go over (as the build: wiring_routes.align_runs, route_grid._clear)."""
    if wiring.free is None:
        return []
    inner = wiring.free.buffer(-CLEARANCE, join_style="mitre").buffer(1.0)
    shapely.prepare(inner)
    marks = ceiling_marks(ceiling, wiring)
    out: list[Violation] = []
    for r in wiring.runs:
        pts = simplify(r.path)
        if r.route not in ("ceiling", "floor") or len(pts) < 4:
            continue
        spots = _spots(r, marks)
        for i in range(1, len(pts) - 2):
            a, b, c, d = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
            ab, jog, cd = b - a, c - b, d - c
            if _axis(a, b) is None or _axis(c, d) != _axis(a, b) or _axis(b, c) is None:
                continue
            if ab.dot(cd) <= 0 or _axis(b, c) == _axis(a, b) or jog.length() > JOG_MM + 1e-6:
                continue
            at = f"{jog.length():.0f} мм у {_at(Point(b.as_tuple()))}"
            kept = _aligned(wiring, r, inner, pts, i, spots)
            if kept is None:
                out.append(
                    Violation(
                        "jog",
                        r.id,
                        f"линия {r.id}: ступенька {at} — участок вне осей можно перенести на "
                        "линию оси, которую он продолжает",
                    )
                )
                continue
            if i + 2 == len(pts) - 1:  # right before the last piece: slid from the target
                why = _held(wiring, r, inner, (d, c, b, a), spots)
            elif i == 1:  # right after the first piece: slid from the source
                why = _held(wiring, r, inner, (a, b, c, d), spots)
            else:
                why = f"в середине трассы, {kept}"
            if why is None:
                out.append(
                    Violation(
                        "jog",
                        r.id,
                        f"линия {r.id}: ступенька {at} у конца трассы — её можно увести назад "
                        "по трассе",
                    )
                )
            else:
                out.append(Violation("jog", r.id, f"линия {r.id}: ступенька {at} — {why}", True))
    return out


def _aligned(
    wiring: Wiring,
    r: Run,
    inner: BaseGeometry,
    pts: Sequence[Vec],
    i: int,
    spots: Sequence[Point] = (),
) -> str | None:
    """Why the step pts[i]–pts[i + 1] is not removed by putting the piece off the lanes that
    continues a lane piece onto the lane's line (axes.align_path); None
    when the build could have done it: a line along the room axes (Wiring.laned), the moved
    stretches clear of walls by CLEARANCE and not along an internet or TV line closer than APART
    (wiring_routes.align_runs), not over a ceiling point of spots."""
    if r.id not in wiring.laned:
        return "линия не идёт по осям"

    def on(a: Vec, b: Vec) -> bool:
        return any(_overlap((a, b), lane) > 1.0 for lane in wiring.lanes)

    step = lane_step(pts, i, on)
    if step is None:
        first, second = on(pts[i - 1], pts[i]), on(pts[i + 1], pts[i + 2])
        if first and second:
            return "оба участка на линиях осей"
        if not first and not second:
            return "оба участка вне осей"
        return "участок вне осей — крайний, конец трассы не двигается"
    new = moved_pieces(pts, i, step)
    if not all(inner.covers(_line(p)) for p in new):
        return f"участок вне осей не перенести на линию оси: стена ближе {CLEARANCE:.0f} мм"
    if _over_spot(new, spots):
        return "участок вне осей не перенести на линию оси: там светильник"
    comms = [o.path for o in wiring.runs if o.route == r.route and _comms(o)]
    if any(alongside(comms, a, b) for a, b in new):
        return f"участок вне осей не перенести на линию оси: слаботочная ближе {APART:.0f} мм"
    return None


def _held(
    wiring: Wiring,
    r: Run,
    inner: BaseGeometry,
    jog: tuple[Vec, Vec, Vec, Vec],
    spots: Sequence[Point] = (),
) -> str | None:
    """Why the jog b–a next to the end piece node–b cannot be slid back over the piece a–p1
    (route_grid.slide_jog, one grid step or the piece): the stretch lies on a lane line of the
    room axes (Wiring.lanes, kept there by the build, axes.on_lane) or is shared with another
    line of the plane, the moved piece comes closer than CLEARANCE to a wall, or a low-voltage
    one beside power or over a ceiling point of spots; None when nothing holds it."""
    _, b, a, p1 = jog
    back = p1 - a
    s = min(back.length(), STEP)
    j1 = a + back * (s / back.length())
    j2 = j1 - (a - b)
    stretch = (a, j1)
    if r.route == "ceiling" and any(_overlap(stretch, lane) > 1.0 for lane in wiring.lanes):
        return "у конца, дальше линия оси помещения"
    others = [o for o in wiring.runs if o.id != r.id and o.route == r.route]
    shared = sorted({o.id for o in others if _overlap(stretch, o.path) > 1.0})
    if shared:
        return f"у конца, дальше общий участок с {', '.join(shared[:3])}"
    if not inner.covers(_line((j1, j2))) or not inner.covers(_line((j2, b))):
        return f"у конца, стена ближе {CLEARANCE:.0f} мм"
    if _over_spot([(j1, j2), (j2, b)], spots):
        return "у конца, рядом светильник"
    moved = _line((j2, b))
    if _comms(r) and any(
        _axis(c, d) == _axis(j2, b) and moved.distance(_line((c, d))) < APART - 1e-6
        for o in others
        if o.lay == "power"
        for c, d in itertools.pairwise(o.path)
    ):  # as the search's cells beside power (route_search.apart_cells): past a piece's ends too
        return f"у конца, рядом силовая ближе {APART:.0f} мм"
    return None


def _overlap(piece: tuple[Vec, Vec], path: Sequence[Vec]) -> float:
    """How long the piece runs on the pieces of path (on one line, within a millimetre), mm."""
    a, b = piece
    ax = _axis(a, b)
    if ax is None:
        return 0.0
    fixed = a.y if ax else a.x
    lo, hi = sorted((a.x, b.x) if ax else (a.y, b.y))
    total = 0.0
    for c, d in itertools.pairwise(path):
        if _axis(c, d) != ax or abs((c.y if ax else c.x) - fixed) > 1.0:
            continue
        c_lo, c_hi = sorted((c.x, d.x) if ax else (c.y, d.y))
        total += max(0.0, min(hi, c_hi) - max(lo, c_lo))
    return total


def hook_findings(wiring: Wiring, ceiling: Collection[str] = ()) -> list[Violation]:
    """Every hook at the ends of the ceiling and floor routes: the end piece
    of at most HOOK_MM comes back antiparallel to the piece before the turn. A violation when the
    build could have moved the piece between them onto the end point's line
    (route_grid.slide_hook, _hook_held is None), else a warning with the reason. ceiling: the
    ids of the ceiling points, which the moved piece does not go over."""
    if wiring.free is None:
        return []
    inner = wiring.free.buffer(-CLEARANCE, join_style="mitre").buffer(1.0)
    shapely.prepare(inner)
    marks = ceiling_marks(ceiling, wiring)
    boxes = {b.id for b in wiring.boxes}
    out: list[Violation] = []
    for r in wiring.runs:
        pts = simplify(r.path)
        if r.route not in ("ceiling", "floor") or len(pts) < 4:
            continue
        ends = ((pts, r.target, r.source), (pts[::-1], r.source, r.target))
        for seq, near, far in ends:
            a, b, c, d = seq[-4], seq[-3], seq[-2], seq[-1]
            ab, cd = b - a, d - c
            if _axis(a, b) is None or _axis(b, c) is None or _axis(c, d) != _axis(a, b):
                continue
            if ab.dot(cd) >= 0 or cd.length() > HOOK_MM + 1e-6:
                continue
            at = f"{cd.length():.0f} мм у {_at(Point(d.as_tuple()))}"
            why = _hook_held(wiring, r, inner, seq, near in boxes, far in boxes, _spots(r, marks))
            if why is None:
                out.append(
                    Violation(
                        "hook",
                        r.id,
                        f"линия {r.id}: крючок {at} — участок перед ним можно перенести на линию "
                        "точки",
                    )
                )
            else:
                out.append(Violation("hook", r.id, f"линия {r.id}: крючок {at} — {why}", True))
    return out


def _hook_held(
    wiring: Wiring,
    r: Run,
    inner: BaseGeometry,
    seq: Sequence[Vec],
    box_near: bool,
    box_far: bool,
    spots: Sequence[Point] = (),
) -> str | None:
    """Why the hook at the end seq[-1] cannot be taken off by moving the piece seq[-3]–seq[-2]
    onto the end point's line (route_grid.slide_hook); None when nothing holds it. box_near,
    box_far: the end with the hook, the route's other end is a box, so the piece at it is the box
    lead (box_leads.one_side), which the build keeps as it is."""
    a, b, c, d = seq[-4], seq[-3], seq[-2], seq[-1]
    cd = d - c
    b2 = b + cd
    past = (b - a).length() < cd.length() - 1e-6
    if r.route == "ceiling" and any(_overlap((b, c), lane) > 1.0 for lane in wiring.lanes):
        return "участок перед ним на линии оси помещения"
    if box_near:
        return "это вывод коробки"
    if len(seq) == 4 and box_far:
        return "участок перед ним выходит из вывода коробки"
    if len(seq) == 4 and past:
        return "участок перед ним короче крючка, другой конец трассы не двигается"
    moved = [(b2, d), *([(a, b2)] if past else [])]
    if not all(inner.covers(_line(p)) for p in moved):
        return f"стена ближе {CLEARANCE:.0f} мм (подход к точке на стене)"
    if _over_spot(moved, spots):
        return "участок перед ним прошёл бы над светильником"
    others = [o for o in wiring.runs if o.id != r.id and o.route == r.route]
    if _comms(r) and any(
        _axis(p, q) == _axis(b2, d) and _line((b2, d)).distance(_line((p, q))) < APART - 1e-6
        for o in others
        if o.lay == "power"
        for p, q in itertools.pairwise(o.path)
    ):
        return f"рядом силовая ближе {APART:.0f} мм"
    return None


def _ceiling_ids(points: Sequence[ElectricalPoint]) -> set[str]:
    return {p.id for p in points if p.ceiling is not None}


def ceiling_marks(ceiling: Collection[str], wiring: Wiring) -> dict[str, Vec]:
    """Ceiling point id → where its line meets it on the ceiling: the end of a ceiling route with
    no rise at that end (a light, a ceiling LED or fan outlet)."""
    out: dict[str, Vec] = {}
    for r in wiring.runs:
        if r.route != "ceiling" or len(r.path) < 2:
            continue
        if r.target in ceiling and r.rise_end_mm == 0:
            out[r.target] = r.path[-1]
        if r.source in ceiling and r.rise_start_mm == 0:
            out[r.source] = r.path[0]
    return out


def _spots(r: Run, marks: Mapping[str, Vec]) -> list[Point]:
    """The ceiling points a moved piece of r does not go over: all but its ends, on the ceiling
    (as route_grid._foreign_spots: none within OVER_REACH of the route's ends)."""
    if r.route != "ceiling" or not r.path:
        return []
    ends = (r.path[0], r.path[-1])
    return [
        Point(v.as_tuple())
        for pid, v in sorted(marks.items())
        if pid not in (r.source, r.target) and all((v - e).length() > OVER_REACH for e in ends)
    ]


def _over_spot(pieces: Sequence[tuple[Vec, Vec]], spots: Sequence[Point]) -> bool:
    return any(_line(p).distance(s) < OVER_REACH for p in pieces for s in spots)


def over_findings(ceiling: Collection[str], wiring: Wiring) -> list[Violation]:
    """Ceiling routes over a ceiling point that is not their own end,
    ceiling: the ids of the ceiling points. A violation when the piece over the point could go
    OVER_SHIFT aside (_over_held is None), else a warning with the reason."""
    marks = ceiling_marks(ceiling, wiring)
    if not marks:
        return []
    inner = (
        None
        if wiring.free is None
        else wiring.free.buffer(-CLEARANCE, join_style="mitre").buffer(1.0)
    )
    if inner is not None:
        shapely.prepare(inner)
    out: list[Violation] = []
    for r in wiring.runs:
        if r.route != "ceiling" or len(r.path) < 2:
            continue
        line = _line(r.path)
        for pid, v in sorted(marks.items()):
            if pid in (r.source, r.target):
                continue
            spot = Point(v.as_tuple())
            if line.distance(spot) >= OVER_REACH:
                continue
            at = f"над {pid} {_at(spot)}"
            why = _over_held(r, v, inner, [m for k, m in marks.items() if k != pid])
            if why is None:
                out.append(
                    Violation(
                        "over",
                        r.id,
                        f"линия {r.id} ({r.group}) идёт {at} — можно обойти в {OVER_SHIFT:.0f} мм",
                    )
                )
            else:
                out.append(
                    Violation("over", r.id, f"линия {r.id} ({r.group}) идёт {at} — {why}", True)
                )
    return out


def _over_held(r: Run, v: Vec, inner: BaseGeometry | None, others: Sequence[Vec]) -> str | None:
    """Why the piece of r over the point v cannot go OVER_SHIFT aside; None when nothing holds it.
    The piece is the one of the path nearest to v, the moved stretch reaches OVER_SPAN along it
    each way from v and must stay CLEARANCE from walls (inner) and off the other ceiling points."""
    ends = (r.path[0], r.path[-1])
    if any((e - v).length() < OVER_SHIFT for e in ends):
        return f"конец линии ближе {OVER_SHIFT:.0f} мм"
    spot = Point(v.as_tuple())
    a, b = min(itertools.pairwise(r.path), key=lambda ab: _line(ab).distance(spot))
    along = b - a
    if along.length() < 1e-6:
        return None
    d = along * (1.0 / along.length())
    n = Vec(-d.y, d.x)
    t = (v - a).dot(d)
    held = []
    for side in (1.0, -1.0):
        base = a + d * t + n * (side * OVER_SHIFT)
        moved = _line((base - d * OVER_SPAN, base + d * OVER_SPAN))
        if inner is not None and not inner.covers(moved):
            held.append(f"стена ближе {CLEARANCE:.0f} мм")
        elif any(moved.distance(Point(o.as_tuple())) < OVER_REACH for o in others):
            held.append("рядом другие потолочные точки")
        else:
            return None
    return " и ".join(sorted(set(held)))
