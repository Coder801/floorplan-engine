"""Chases and holes: cable drops and rises along walls to points and boxes (shared ones in one
chase, a wider one above CHASE_NARROW cables), cable channels, cable passes through door
openings and through drillable walls."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from shapely.geometry import LineString, Point, Polygon

from floorplan_engine.electrical.detours import slant_foot
from floorplan_engine.electrical.mounting_conduits import one_conduit
from floorplan_engine.electrical.route_bands import below_ceiling, opening_strip
from floorplan_engine.electrical.route_search import WALL_HOLE_SHARE
from floorplan_engine.electrical.wiring_model import (
    Chase,
    ChaseKey,
    Circuit,
    Hole,
    JunctionBox,
    Route,
    Run,
)
from floorplan_engine.model.geometry import RoomGeometry, Vec, WallSegment
from floorplan_engine.model.schema import (
    Board,
    CableChannel,
    Conduit,
    ElectricalPoint,
    LoopConduit,
    OpeningType,
    Plan,
)

CHASE_SHARE = 150.0  # mm along the wall: closer drops share a chase
CHASE_CABLES = 4  # cables per chase, at most
# Lines crossing a wall closer than route_search.WALL_HOLE_SHARE (300 mm) share a hole; the routing
# follows the same rule, so a line goes into a hole already made rather than beside it

# A drop to a point: wall offset, rise, point id, turn past an opening (offset and height),
# whether that turn is a wall light's 45° entry, the cables of the line (Run.cables)
_Drop = tuple[float, float, str, tuple[float, float] | None, bool, int]


def wall_chases(
    runs: Sequence[Run],
    points: Sequence[ElectricalPoint],
    board: Board | None,
    boxes: Sequence[JunctionBox],
    media: Board | None = None,
    entries: Mapping[str, float] | None = None,
    ceiling: float | None = None,
) -> tuple[Chase, ...]:
    """Wall chases: shared by drops close together (CHASE_SHARE), up to CHASE_CABLES cables. A
    drop beside an opening (Run.end_drop, start_drop) is at its own spot and turns along the
    wall to the point (Chase.bend); any other goes to the point's frame entry (entries,
    frames.py: the side of the block), without one above the point. A line between two points
    on one vertical (Run.jump_mm) lies in the chase from the route plane
    (ceiling height `ceiling`) to the farther of them: one more cable there, the chase as long as
    that, so where the drop to that point already makes it, it is not counted twice. When the
    nearer of them has no drop of its own (a wall light fed from its switch under it), the chase is
    only between the two, on their axis (span)."""
    entries = entries or {}
    by_id = {p.id: p for p in points}
    drops: dict[ChaseKey, list[_Drop]] = defaultdict(list)
    ends = [(r.target, r.rise_end_mm) for r in runs] + [(r.source, r.rise_start_mm) for r in runs]
    dropped = {end for end, rise in ends if rise > 0}
    spans: list[Chase] = []
    for r in runs:
        if r.jump_mm > 0 and ceiling is not None and r.jump_entry is not None:
            slanted = _jump_slant(r, by_id, entries, dropped, ceiling)
            if slanted is not None:
                chase, along = slanted
                spans.append(chase)
                if along is not None:
                    drops[(chase.room, chase.wall, r.route, r.lay)].append(along)
                continue
        if r.jump_mm > 0 and ceiling is not None:
            between = _jump_span(r, by_id, dropped)
            if between is not None:
                spans.append(between)
                continue
            far = _jump_drop(r, by_id, ceiling)
            if far is not None:
                pt, up = far
                assert pt.wall is not None and pt.offset is not None
                drops[(pt.room, pt.wall, r.route, r.lay)].append(
                    (entries.get(pt.id, pt.offset), up, pt.id, None, False, r.cables)
                )
        # In a daisy chain the line also leaves a point: a second cable in its chase
        for end, rise, at, slant in (
            (r.target, r.rise_end_mm, r.end_drop, r.end_slant),
            (r.source, r.rise_start_mm, r.start_drop, r.start_slant),
        ):
            p = by_id.get(end)
            if rise <= 0 or p is None or p.wall is None or p.offset is None:
                continue
            bend = None if at is None or p.height is None else (p.offset, p.height)
            drops[(p.room, p.wall, r.route, r.lay)].append(
                (entries.get(p.id, p.offset) if at is None else at, rise, p.id, bend, slant,
                 r.cables)
            )  # fmt: skip
    out: list[Chase] = []
    for key, items in sorted(drops.items()):
        group: list[_Drop] = []
        for item in sorted(items):
            full = sum(g[5] for g in group) + item[5] > CHASE_CABLES
            if group and (item[0] - group[0][0] > CHASE_SHARE or full):
                # A chain point's cable in and cable out stay in one chase (they may share a
                # conduit, with_conduit): a full chase hands the first of the pair on
                carry = group.pop() if len(group) > 1 and group[-1][2] == item[2] else None
                out.append(_shared(key, group))
                group = [carry] if carry is not None else []
            group.append(item)
        out.append(_shared(key, group))
    out += spans

    def bundle(kind: str, room: str, wall: str, offset: float, source: str) -> None:
        for same in source_rises(runs, source):
            rise, route, circuit = same[0].rise_start_mm, same[0].route, same[0].circuit
            n = sum(r.cables for r in same)
            out.append(Chase(kind, room, wall, offset, rise, n, (), route, circuit,
                             doubled=n - len(same)))  # fmt: skip

    if board is not None:
        bundle("board", board.room, board.wall, board.offset, "board")
    if media is not None:
        bundle("media", media.room, media.wall, media.offset, "media")
    for b in boxes:
        if b.on_ceiling:  # on the ceiling: no chase in the wall
            continue
        lines = [r.cables for r in runs if b.id in (r.source, r.target)]
        for part in _by_cables(lines):
            out.append(Chase("box", b.room, "", 0.0, b.rise_mm, sum(part), (), b.route,
                             doubled=sum(part) - len(part)))  # fmt: skip
    return tuple(out)


def _by_cables(lines: Sequence[int]) -> list[list[int]]:
    """Lines (their cables) by chase, in order, up to CHASE_CABLES cables in one; a line of more
    cables than that takes a chase of its own."""
    out: list[list[int]] = []
    for n in lines:
        if out and sum(out[-1]) + n <= CHASE_CABLES:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def _jump_span(r: Run, by_id: Mapping[str, ElectricalPoint], dropped: set[str]) -> Chase | None:
    """The chase of a line between two points on one vertical when the one nearer the route
    plane (the upper one for a ceiling route) has no drop of its own: it is fed only by this
    line. Between their heights, on the line's axis (the source's offset, as the elevation draws
    the cable); None when it has a drop, then the line lies in that chase (_jump_drop)."""
    a, b = by_id.get(r.source), by_id.get(r.target)
    if a is None or b is None or a.wall is None or a.offset is None:
        return None
    if a.height is None or b.height is None:
        return None
    (lo, low), (hi, high) = sorted(((a.height, a.id), (b.height, b.id)))
    if (low if r.route == "floor" else high) in dropped:
        return None
    return Chase("point", a.room, a.wall, a.offset, hi - lo, r.cables, (low, high), r.route,
                 r.lay, span=(lo, hi), doubled=r.cables - 1)  # fmt: skip


def _jump_slant(
    r: Run,
    by_id: Mapping[str, ElectricalPoint],
    entries: Mapping[str, float],
    dropped: set[str],
    ceiling: float,
) -> tuple[Chase, _Drop | None] | None:
    """A line on one vertical into a wall light at 45° (Run.jump_entry): the
    chase along the wall at the entry of the other end up (down) to the turn and the 45° piece
    into the light. When the other end has its own drop there (the light line from the route
    plane), the line lies in that chase (one more cable, the returned drop) and only the 45°
    piece is new. None when an end is missing."""
    assert r.jump_entry is not None
    at, lid = r.jump_entry
    light = by_id.get(lid)
    other = by_id.get(r.target if lid == r.source else r.source)
    if light is None or other is None or light.wall is None or light.offset is None:
        return None
    if light.height is None or other.height is None:
        return None
    foot = slant_foot(light, at, r.route)
    d = abs(at - light.offset)
    along: _Drop | None = None
    if other.id in dropped and entries.get(other.id) == at:
        lo = hi = foot
        up = other.height if r.route == "floor" else max(ceiling - other.height, 0.0)
        along = (at, up, other.id, None, False, r.cables)
    else:
        lo, hi = sorted((other.height, foot))
    chase = Chase("point", light.room, light.wall, at, hi - lo + d * math.sqrt(2.0), r.cables,
                  (other.id, light.id), r.route, r.lay, span=(lo, hi),
                  bend=(light.offset, light.height), slant=True,
                  doubled=r.cables - 1)  # fmt: skip
    return chase, along


def _jump_drop(
    r: Run, by_id: Mapping[str, ElectricalPoint], ceiling: float
) -> tuple[ElectricalPoint, float] | None:
    """The end of a line on one vertical farther from its route plane and the way to it from the
    plane, mm: the chase the line lies in reaches that far."""
    ends = [by_id.get(r.source), by_id.get(r.target)]
    found = [
        (p.height if r.route == "floor" else ceiling - p.height, p.id, p)
        for p in ends
        if p is not None and p.height is not None and p.wall is not None and p.offset is not None
    ]
    if not found:
        return None
    rise, _, p = max(found, key=lambda f: (f[0], f[1]))
    return p, max(rise, 0.0)


def source_rises(runs: Sequence[Run], source: str) -> list[list[Run]]:
    """Lines going up (down) the wall from the panel or the low-voltage cabinet (source "board",
    "media"), by chase: the same route and circuit together, CHASE_CABLES per chase."""
    by_kind: dict[tuple[Route, Circuit], list[Run]] = defaultdict(list)
    for r in runs:
        if r.source == source and r.rise_start_mm > 0:
            by_kind[(r.route, r.lay)].append(r)
    return [
        same[k : k + CHASE_CABLES]
        for _, same in sorted(by_kind.items())
        for k in range(0, len(same), CHASE_CABLES)
    ]


def channel_chases(channels: Sequence[CableChannel]) -> tuple[Chase, ...]:
    """Cable channels: a wide chase from entry to exit; cables go in later, so no run and no
    power circuit."""
    return tuple(
        Chase(
            "channel",
            c.room,
            c.wall,
            c.offset,
            abs(c.exit - c.entry),
            CHASE_CABLES,
            (c.id,),
            circuit="low",
            span=(min(c.entry, c.exit), max(c.entry, c.exit)),
        )
        for c in channels
    )


def before_plaster(chases: Sequence[Chase]) -> tuple[Chase, ...]:
    """Cable laid before the plaster needs no chases: it fits in the plaster layer. Conduit does
    not, so chases stay where it goes down the wall (marked by with_conduit: ceiling routes with
    conduit in the walls, floor routes always, as conduit only on the ceiling ends there). A
    cable channel stays too: it is cut for cables that come later."""
    return tuple(c for c in chases if c.kind == "channel" or c.conduit)


def with_conduit(
    chases: Sequence[Chase], conduit: Conduit, joined: Mapping[str, int] | None = None
) -> tuple[Chase, ...]:
    """Mark the chases the cables go down in conduit (estimate.quantities.conduit_mm): floor
    routes always, ceiling routes with conduit in the walls. Such a chase is narrow only for one
    conduit (CHASE_NARROW_CONDUIT). joined: chain point → how many of its cables out go in the
    conduit of the cable in (shared_rises): so many conduits fewer
    (Chase.pairs). A cable channel is cut wide for cables that come later: unchanged."""
    out: list[Chase] = []
    for c in chases:
        if c.kind == "channel" or not (c.route == "floor" or conduit == "walls"):
            out.append(c)
            continue
        twice = max(c.cables - c.doubled - len(c.targets), 0) if c.kind == "point" else 0
        pairs = min(twice, sum((joined or {}).get(t, 0) for t in c.targets))
        out.append(replace(c, conduit=True, pairs=pairs))
    return tuple(out)


def shared_rises(
    runs: Sequence[Run], points: Sequence[ElectricalPoint], conduit: Conduit, loop: LoopConduit
) -> frozenset[str]:
    """Lines whose rise from a chain point shares one conduit with the cable coming in (loop
    "shared"): a wall point with a cable in and a cable out, both down the
    wall in conduit (floor routes always, ceiling routes with conduit in the walls). Up
    to CONDUIT_CABLES and the fill go in one conduit, a heavy line and low voltage alone
    (mounting_conduits.one_conduit); the cables out that do not fit have
    conduits of their own. The same cables make Chase.pairs (with_conduit)."""
    if loop != "shared":
        return frozenset()
    on_wall = {p.id for p in points if p.wall is not None}
    coming = {r.target: r for r in runs}
    inside: dict[str, list[Run]] = {}
    for r in runs:
        first = coming.get(r.source)
        if r.source not in on_wall or first is None:
            continue
        if r.rise_start_mm <= 0 or first.rise_end_mm <= 0:
            continue
        together = inside.setdefault(r.source, [first])
        if (r.route == "floor" or conduit == "walls") and one_conduit([*together, r]):
            together.append(r)
    return frozenset(r.id for together in inside.values() for r in together[1:])


def with_material(chases: Sequence[Chase], plan: Plan) -> tuple[Chase, ...]:
    """Wall material of every chase (the estimate prices chases by it): the wall's own material,
    otherwise the plan default; a chase at a box has no wall, so the default too."""
    walls = {(r.id, w.id): w.material for r in plan.rooms for w in r.walls}
    default = plan.default_wall_material
    return tuple(replace(c, material=walls.get((c.room, c.wall)) or default) for c in chases)


def _shared(key: ChaseKey, group: Sequence[_Drop]) -> Chase:
    """Shared chase for a group of drops: middle along the wall, length to the farthest point; a
    turn past an opening to the farthest point it reaches. A wall light's 45° entry leaves the chase
    at its own height while a drop to a point under it goes on down (the light line of a bedside
    frame, detours.light_feeds): the vertical to the farthest drop,
    plus the 45° piece."""
    room, wall, route, circuit = key
    cables = sum(g[5] for g in group)
    offsets = [g[0] for g in group]
    middle = (min(offsets) + max(offsets)) / 2
    bends = [(g[3], g[4]) for g in group if g[3] is not None]
    bend = max(bends, key=lambda b: (abs(b[0][0] - middle), b)) if bends else None
    length = max(g[1] for g in group)
    if bend is not None and bend[1]:
        diagonal = abs(bend[0][0] - middle) * math.sqrt(2.0)
        vertical = max(g[1] - diagonal if g[4] else g[1] for g in group)
        length = vertical + diagonal
    return Chase(
        "point",
        room,
        wall,
        middle,
        length,
        cables,
        tuple(dict.fromkeys(g[2] for g in group)),  # a chain passes a point twice
        route,
        circuit,
        bend=bend[0] if bend else None,
        doubled=cables - len(group),
        slant=bool(bend and bend[1]),
    )


def passages(
    geoms: Sequence[RoomGeometry], ceiling: float | None = None
) -> list[tuple[str, Polygon]]:
    """Doors and openings between rooms: id and position on the plan. The pair "door in one
    room, opening in the neighbour at the same spot" is one pass with the door id. With ceiling,
    only openings lower than it (route_bands.below_ceiling): above an opening up to the ceiling
    there is no wall, so a ceiling route makes no hole there."""
    out: list[tuple[str, Polygon]] = []
    for g in geoms:
        for op in g.room.openings:
            if op.type is OpeningType.WINDOW:
                continue
            if ceiling is not None and not below_ceiling(op, ceiling):
                continue
            strip = opening_strip(g, op)
            same = next(
                (
                    k
                    for k, (_, s) in enumerate(out)
                    if s.intersection(strip).area > 0.5 * min(s.area, strip.area)
                ),
                None,
            )
            if same is None:
                out.append((op.id, strip))
            elif op.type is OpeningType.DOOR:
                out[same] = (op.id, out[same][1])
    return out


def wall_band(seg: WallSegment) -> Polygon:
    """The wall body of a room wall: through its whole thickness outward from the room."""
    out_v = seg.outward * seg.thickness
    return Polygon(
        [
            seg.start.as_tuple(),
            seg.end.as_tuple(),
            (seg.end + out_v).as_tuple(),
            (seg.start + out_v).as_tuple(),
        ]
    )


def pass_wall(geoms: Sequence[RoomGeometry], at: Point) -> WallSegment | None:
    """The wall at a point of the plan: of the wall bands (through the whole thickness outward
    from the room) the nearest to the point, the thickest of those at the same distance (a
    shared wall is described in both rooms), then one with a written thickness; None without
    rooms."""
    best: tuple[float, float, bool] | None = None  # distance, minus thickness, assumed
    wall: WallSegment | None = None
    for g in geoms:
        for seg in g.contour.segments:
            key = (round(wall_band(seg).distance(at), 1), -seg.thickness, seg.thickness_assumed)
            if best is None or key < best:
                best, wall = key, seg
    return wall


def wall_thickness(geoms: Sequence[RoomGeometry], at: Point) -> float:
    """Thickness of the wall at a point of the plan, mm (pass_wall); 0 without rooms."""
    wall = pass_wall(geoms, at)
    return wall.thickness if wall is not None else 0.0


def wall_holes(
    runs: Sequence[Run],
    passes: Sequence[tuple[str, Polygon]],
    walls: Sequence[Polygon] = (),
    geoms: Sequence[RoomGeometry] = (),
) -> tuple[Hole, ...]:
    """One pass place per entry into a room, power and low-voltage apart:
    above doors and openings for ceiling routes; through drillable walls
    (route_bands.drillable_walls) for ceiling and floor routes, lines crossing a wall closer than
    WALL_HOLE_SHARE share one. Each has the wall thickness at its spot (pass_wall, of the rooms
    geoms), marked assumed when room.yaml does not give that wall one; its cable passes, one
    sleeve each, come from sleeves.with_sleeves."""
    lines = [(r, LineString([v.as_tuple() for v in r.path])) for r in runs if len(r.path) > 1]
    out: list[Hole] = []
    for pid, strip in passes:
        through: dict[Circuit, list[str]] = defaultdict(list)
        cuts: dict[Circuit, list[Point]] = defaultdict(list)
        for r, line in lines:
            cut = line.intersection(strip)
            if r.route == "ceiling" and cut.length > 1.0:
                through[r.lay].append(r.id)
                cuts[r.lay].append(cut.centroid)
        wall = pass_wall(geoms, strip.centroid) if through else None
        for circuit, ids in sorted(through.items()):
            out.append(_hole(pid, circuit, ids, wall, "ceiling", _middle(cuts[circuit])))
    for k, strip in enumerate(walls):
        spots: dict[tuple[str, Circuit], list[tuple[Point, list[str]]]] = defaultdict(list)
        for r, line in lines:
            cut = line.intersection(strip)
            for piece in getattr(cut, "geoms", [cut]):
                if piece.is_empty or piece.length <= 1.0:
                    continue
                at = piece.centroid
                near = spots[(r.route, r.lay)]
                hit = next((ids for p, ids in near if p.distance(at) < WALL_HOLE_SHARE), None)
                if hit is None:
                    near.append((at, [r.id]))
                elif r.id not in hit:
                    hit.append(r.id)
        for (route, circuit), found in sorted(spots.items()):
            for at, ids in found:
                pid = f"wall:{k}:{route}:{at.x:.0f},{at.y:.0f}"
                plane: Route = "floor" if route == "floor" else "ceiling"
                out.append(_hole(pid, circuit, ids, pass_wall(geoms, at), plane, Vec(at.x, at.y)))
    return tuple(out)


PASS_PREFIX = "P"  # cable pass mark on the drawings: Latin, "P1" (penetration), like "JB1"


def numbered_holes(holes: Sequence[Hole]) -> tuple[Hole, ...]:
    """The passes with their marks "P1", "P2"… in reading order of the plan: top down, then left
    to right (to the mm); a pass with no spot goes last, in its order. The holes keep their
    order."""
    spots = {k: h.at for k, h in enumerate(holes) if h.at is not None}
    order = sorted(spots, key=lambda k: (-round(spots[k].y), round(spots[k].x)))
    order += [k for k, h in enumerate(holes) if h.at is None]
    number = {k: n for n, k in enumerate(order, 1)}
    return tuple(replace(h, label=f"{PASS_PREFIX}{number[k]}") for k, h in enumerate(holes))


def _middle(points: Sequence[Point]) -> Vec | None:
    """The middle of the spots where the lines of one pass cross the wall."""
    if not points:
        return None
    return Vec(sum(p.x for p in points) / len(points), sum(p.y for p in points) / len(points))


def _hole(
    pid: str,
    circuit: Circuit,
    ids: Sequence[str],
    wall: WallSegment | None,
    route: Route,
    at: Vec | None,
) -> Hole:
    """A pass place through this wall: its thickness (0 — unknown) and whether it is assumed."""
    thick = wall.thickness if wall is not None else 0.0
    assumed = wall is not None and wall.thickness_assumed
    along = wall.direction if wall is not None else None
    return Hole(pid, len(ids), circuit, tuple(ids), thick, assumed, route=route, at=at, along=along)


@dataclass(frozen=True)
class PassSide:
    """A room a cable pass opens into: its wall there and the spot along it from the wall start."""

    room: str
    wall: WallSegment
    offset: float  # mm along the wall from its start


PASS_SIDE_MM = 60.0  # a room wall this close to a pass spot is a side of the pass


def pass_sides(geoms: Sequence[RoomGeometry], at: Vec) -> list[PassSide]:
    """The rooms on both sides of a pass at a spot of the plan: in each room the nearest wall band
    (through the whole thickness outward from the room), if it is closer than PASS_SIDE_MM; the
    nearest first, then by room order."""
    found: list[tuple[float, int, PassSide]] = []
    spot = Point(at.x, at.y)
    for k, g in enumerate(geoms):
        best: tuple[float, WallSegment] | None = None
        for seg in g.contour.segments:
            d = wall_band(seg).distance(spot)
            if d <= PASS_SIDE_MM and (best is None or d < best[0]):
                best = (d, seg)
        if best is not None:
            seg = best[1]
            offset = min(max((at - seg.start).dot(seg.direction), 0.0), seg.length)
            found.append((round(best[0], 1), k, PassSide(g.room.id, seg, offset)))
    return [side for _, _, side in sorted(found, key=lambda f: (f[0], f[1]))]
