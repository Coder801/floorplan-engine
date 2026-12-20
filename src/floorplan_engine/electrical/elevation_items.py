"""What stands on each wall (elevations.py), by (room, wall): points and the panel from the model;
junction boxes, chases, the fixings on the drops and the cables along the walls from wiring.py,
with the bend radii of the cables turning past an opening.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from floorplan_engine.electrical.boxes import box_wall
from floorplan_engine.electrical.detours import slant_foot
from floorplan_engine.electrical.elevation_views import (
    BoardView,
    BoxView,
    CableView,
    ChaseView,
    FixingView,
    PointView,
)
from floorplan_engine.electrical.frames import BOX_HALF_MM, posts
from floorplan_engine.electrical.mounting import BendSize, bundle_radii, lane_size
from floorplan_engine.electrical.mounting_conduits import shared_drops, source_conduits
from floorplan_engine.electrical.mounting_fixings import spots
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.wiring_model import Chase, Route, Run, Wiring
from floorplan_engine.model.geometry import RoomGeometry
from floorplan_engine.model.schema import Conduit, Electrical, ElectricalPoint

BOARD_HEIGHT_MM = 400.0  # panel height on the elevation: not in the model, an assumption
BOX_DEFAULT_MM = 100.0

_Spot = tuple[
    str, str, float, float
]  # on a wall: room, wall, x from the wall start, y from the floor


@dataclass
class WallItems:
    """The electrical items of one wall (or of a surface, once its parts are joined), in the
    order they were placed: the elevation sorts them."""

    points: list[PointView] = field(default_factory=list)
    boxes: list[BoxView] = field(default_factory=list)
    chases: list[ChaseView] = field(default_factory=list)
    fixings: list[FixingView] = field(default_factory=list)
    cables: list[CableView] = field(default_factory=list)
    board: BoardView | None = None


Walls = defaultdict[tuple[str, str], WallItems]  # (room, wall) → its items


def model_items(elec: Electrical, numbers: Mapping[str, int]) -> Walls:
    """Points and the panel from the model, by (room, wall): a point off the walls (on the
    ceiling, in the floor) is not on any elevation."""
    walls: Walls = defaultdict(WallItems)
    for p in elec.points:
        if p.wall is None or p.offset is None or p.height is None:
            continue
        walls[(p.room, p.wall)].points.append(
            PointView(p.id, numbers[p.id], p.type, p.offset, p.height, posts(p))
        )
    if elec.board is not None:
        b = elec.board
        walls[(b.room, b.wall)].board = BoardView(
            b.name, b.offset, b.height, b.width, BOARD_HEIGHT_MM
        )
    return walls


def _in_conduit(route: Route, conduit: Conduit) -> bool:
    """Drops in conduit: from the floor always, from the ceiling with conduit in the walls."""
    return route == "floor" or conduit == "walls"


def wiring_items(
    walls: Walls,
    wiring: Wiring,
    elec: Electrical,
    geoms: Mapping[str, RoomGeometry],
    ceiling: float,
) -> None:
    """What wiring.py placed on the walls: the boxes with their fixings and chases, the fixings
    on the cable drops, the cables along the walls and the chases."""
    box_at = _box_items(walls, wiring, elec, geoms, ceiling)
    rising: dict[tuple[str, Route], int] = defaultdict(int)  # conduits from the panel, cabinet
    runs = {r.id: r for r in wiring.runs}
    for piece in source_conduits(wiring, elec.conduit_level):
        first = runs[piece.runs[0]]
        rising[(first.source, first.route)] += 1
    for c in wiring.drops:
        if c.wall and c.kind != "channel" and c.span is None:  # a span: between two boxes
            ends = set(c.targets) | ({c.kind} if c.kind in ("board", "media") else set())
            walls[(c.room, c.wall)].fixings += _drop_fixings(
                c.offset,
                _vertical(c),
                c.route,
                ceiling,
                _fixing_count(c, rising),
                c.conduit or _in_conduit(c.route, elec.conduit_level),
                tuple(r.id for r in wiring.runs if r.route == c.route and _ends_at(r, ends, c)),
            )
    _cable_items(walls, wiring, elec, box_at, ceiling)
    for c in wiring.chases:
        if c.wall:  # at a box: drawn with the box
            walls[(c.room, c.wall)].chases += chase_views(c, ceiling)


def _fixing_count(c: Chase, rising: Mapping[tuple[str, Route], int]) -> int:
    """Fixings in one line on a drop: one per cable; in conduit, one per conduit — at the panel
    and the low-voltage cabinet all the conduits going up there (rising: by source and route)."""
    if c.conduit and c.kind in ("board", "media"):
        return max(rising.get((c.kind, c.route), 0), 1)
    return max(c.conduits if c.conduit else c.cables, 1)


def conduit_lanes(wiring: Wiring, conduit: Conduit) -> dict[tuple[str, bool], str]:
    """The cables going along a wall in a shared conduit: (line, its end there: True — the far
    one) → the first line of the conduit. At the panel and the low-voltage cabinet — as on the
    plane (source_conduits), at a chain point — the cable in with the cable out (shared_drops)."""
    out: dict[tuple[str, bool], str] = {}
    for piece in source_conduits(wiring, conduit):
        if len(piece.runs) > 1:
            out |= {(run, False): piece.runs[0] for run in piece.runs}
    for coming, going in shared_drops(wiring).items():
        out |= {(coming, True): coming, **{(g.id, False): coming for g in going}}
    return out


def _box_items(
    walls: Walls,
    wiring: Wiring,
    elec: Electrical,
    geoms: Mapping[str, RoomGeometry],
    ceiling: float,
) -> dict[str, _Spot]:
    """Junction boxes on the walls (box_wall; a box on the ceiling is not on an elevation) with
    the fixings of the lines into them and the chase to the route plane (none if the cable goes in
    before the plaster: no box chases). Returns where each box stands."""
    box_at: dict[str, _Spot] = {}
    box_chases = {(c.room, c.route) for c in wiring.chases if c.kind == "box"}
    for box in wiring.boxes:
        g = geoms.get(box.room)
        seg = box_wall(g, box.anchor) if g is not None else None
        if g is None or seg is None:
            continue  # on the ceiling, not on a wall
        x = (box.anchor.pos - seg.start).dot(seg.direction)
        y = box.rise_mm if box.route == "floor" else ceiling - box.rise_mm
        wall = walls[(box.room, seg.id)]
        wall.boxes.append(BoxView(box.id, box.label, x, y, _box_side(box.size)))
        lines = tuple(r.id for r in wiring.runs if box.id in (r.source, r.target))
        wall.fixings += _drop_fixings(
            x,
            box.rise_mm,
            box.route,
            ceiling,
            max(len(lines), 1),
            _in_conduit(box.route, elec.conduit_level),
            lines,
        )
        box_at[box.id] = (box.room, seg.id, x, y)
        if (box.room, box.route) in box_chases:
            y0, y1 = (0.0, y) if box.route == "floor" else (y, ceiling)
            wall.chases.append(ChaseView(x, y0, y1, 1, False, False))
    return box_at


def _cable_items(
    walls: Walls,
    wiring: Wiring,
    elec: Electrical,
    box_at: Mapping[str, _Spot],
    ceiling: float,
) -> None:
    """The cables along the walls, by line (_cables), then the bend radii of their turns past the
    openings, by wall (turn_radii: the cables turning at one corner bend as a bundle)."""
    points = {p.id: p for p in elec.points}
    entries = dict(wiring.entries)
    lanes = conduit_lanes(wiring, elec.conduit_level)
    for r in wiring.runs:
        for wall_key, cable in _cables(r, elec, points, box_at, ceiling, entries, lanes):
            walls[wall_key].cables.append(cable)
    by_id = {run.id: run for run in wiring.runs}
    for wall in walls.values():
        turning: dict[str, list[Run]] = defaultdict(list)  # what turns as one: a conduit, a cable
        for c in wall.cables:
            if c.x1 is not None and c.run in by_id:
                turning[c.line].append(by_id[c.run])
        sizes: dict[str, tuple[bool, BendSize | None]] = {}
        for together in turning.values():
            route = together[0].route
            in_conduit = _in_conduit(route, elec.conduit_level)
            size = lane_size([r.mark for r in together], in_conduit)
            sizes |= {r.id: (route != "floor", size) for r in together}
        wall.cables = turn_radii(wall.cables, sizes)


def chase_views(c: Chase, ceiling: float) -> list[ChaseView]:
    """A wall chase on the elevation: its vertical part (a channel between its heights; else from
    the route plane: the ceiling down or the floor up) and, past an opening, the turn along the
    wall at the bend height; into a wall light, the 45° piece from the foot of the drop to it."""
    low = c.circuit != "power"
    if c.span is not None:
        y0, y1 = c.span
    elif c.route == "floor":
        y0, y1 = 0.0, _vertical(c)
    else:
        y0, y1 = ceiling - _vertical(c), ceiling
    # Only the 45° piece of a line into a wall light along a drop already there (chases._jump_slant)
    out = [ChaseView(c.offset, y0, y1, c.cables, c.wide, low)] if y1 > y0 else []
    if c.bend is not None:
        x, y = c.bend
        # into a wall light: from as far past it as it is from the axis, on the route plane side
        d = abs(x - c.offset)
        foot = (y - d if c.route == "floor" else y + d) if c.slant else y
        out.append(ChaseView(c.offset, foot, y, c.cables, c.wide, low, x))
    return out


def _vertical(c: Chase) -> float:
    """The vertical part of a chase, mm: without its turn past an opening (its 45° entry into a
    wall light)."""
    if c.bend is None:
        return c.length_mm
    turn = abs(c.bend[0] - c.offset) * (math.sqrt(2.0) if c.slant else 1.0)
    return max(c.length_mm - turn, 0.0)


def _drop_fixings(
    x: float,
    length: float,
    route: Route,
    ceiling: float,
    count: int,
    in_conduit: bool,
    runs: tuple[str, ...] = (),
) -> list[FixingView]:
    """Fixings on a drop of `length` mm at x holding `count` cables (the lines runs): counted from
    the route plane (ceiling down, floor up) with the wall step (conduit or bare) and offset of
    the norms (mounting_fixings.spots)."""
    step, offset = PRACTICE.step("wall", in_conduit), PRACTICE.offset
    return [
        FixingView(
            round(x, 1), round(d if route == "floor" else ceiling - d, 1), count, in_conduit, runs
        )
        for d in spots(length, step, offset)
    ]


def _ends_at(r: Run, ends: set[str], c: Chase) -> bool:
    """The line goes down (up) the drop: it ends at one of its points, or starts at the panel or
    cabinet of a drop there."""
    if c.kind in ("board", "media"):
        return r.source == c.kind and r.rise_start_mm > 0
    return (r.target in ends and r.rise_end_mm > 0) or (r.source in ends and r.rise_start_mm > 0)


def merged_fixings(fixings: Sequence[FixingView]) -> tuple[FixingView, ...]:
    """One fixing per spot: two drops meeting at a spot count the larger number of cables (and
    hold the lines of both)."""
    best: dict[tuple[float, float], FixingView] = {}
    for f in fixings:
        had = best.get((f.x, f.y))
        if had is None:
            best[(f.x, f.y)] = f
            continue
        runs = tuple(dict.fromkeys((*had.runs, *f.runs)))
        best[(f.x, f.y)] = replace(
            had, count=max(had.count, f.count), conduit=had.conduit or f.conduit, runs=runs
        )
    return tuple(best[k] for k in sorted(best))


def _line_end(
    end: str,
    elec: Electrical,
    points: Mapping[str, ElectricalPoint],
    boxes: Mapping[str, _Spot],
) -> _Spot | None:
    """Where a line ends on a wall: the panel ("board"), a wall point or a box on a wall; None for
    a point off the walls (on the ceiling, in the floor) and for a box on the ceiling."""
    if end == "board":
        b = elec.board
        return (b.room, b.wall, b.offset, b.height) if b is not None else None
    p = points.get(end)
    if p is not None:
        if p.wall is None or p.offset is None or p.height is None:
            return None
        return (p.room, p.wall, p.offset, p.height)
    return boxes.get(end)


def _cables(
    r: Run,
    elec: Electrical,
    points: Mapping[str, ElectricalPoint],
    boxes: Mapping[str, _Spot],
    ceiling: float,
    entries: Mapping[str, float],
    lanes: Mapping[tuple[str, bool], str],
) -> list[tuple[tuple[str, str], CableView]]:
    """The parts of a line along walls: a drop at its end to a wall point or box, a rise at its
    start from the panel, a chain point or a box on a wall; from the route plane (ceiling, or the
    floor for a floor route); between two points on one vertical (Run.jump_mm) from the top of
    the lower box to the bottom of the upper one. A drop to a mechanism goes to its frame entry
    (entries, frames.py: the side of the block) and stops at the box top (bottom), not at its
    middle; a wall light's own drop stops short of it and goes in at 45° (Run.end_slant).
    lanes: the conduit it shares at that end (conduit_lanes)."""
    plane = 0.0 if r.route == "floor" else ceiling
    out: list[tuple[tuple[str, str], CableView]] = []
    for far, end, rise, drop, slant in (
        (True, r.target, r.rise_end_mm, r.end_drop, r.end_slant),
        (False, r.source, r.rise_start_mm, r.start_drop, r.start_slant),
    ):
        lane = lanes.get((r.id, far), "")
        if rise <= 0:
            continue
        spot = _line_end(end, elec, points, boxes)
        if spot is None:
            continue
        room, wall, x, y = spot
        side = drop is None and end in entries
        if side:  # into the frame by the corner of its first box
            y += BOX_HALF_MM if plane > y else -BOX_HALF_MM
        # into a wall light at 45°: the drop stops as far from it in height as along the wall
        foot = y
        if slant and drop is not None:
            foot += abs(drop - x) if plane > y else -abs(drop - x)
        lo, hi = sorted((foot, plane))
        # beside an opening, then along the wall to the point
        down = drop if drop is not None else entries.get(end, x)
        down, lo, hi = round(down, 1), round(lo, 1), round(hi, 1)
        out.append(((room, wall), CableView(r.id, r.group, down, lo, hi, lane=lane)))
        if drop is not None:
            turn = CableView(
                r.id,
                r.group,
                round(drop, 1),
                round(foot, 1),
                round(y, 1),
                round(x, 1),
                lane=lane,
            )
            out.append(((room, wall), turn))
    if r.jump_mm > 0 and r.jump_entry is not None:  # along the light line, into it at 45°
        at, lid = r.jump_entry
        light = points.get(lid)
        other = _line_end(r.target if lid == r.source else r.source, elec, points, boxes)
        if light is not None and light.offset is not None and light.height is not None and other:
            room, wall, _, y = other
            foot = slant_foot(light, at, r.route)
            y += BOX_HALF_MM if foot > y else -BOX_HALF_MM
            lo, hi = sorted((y, foot))
            x, h = round(at, 1), round(light.height, 1)
            up = CableView(r.id, r.group, x, round(lo, 1), round(hi, 1))
            into = CableView(r.id, r.group, x, round(foot, 1), h, round(light.offset, 1))
            out += [((room, wall), up), ((room, wall), into)]
            return out
    if r.jump_mm > 0:  # on one vertical (decision 2026-11-28): from one box to the other
        a, b = (_line_end(end, elec, points, boxes) for end in (r.source, r.target))
        if a is not None and b is not None:
            (room, wall, x, ya), (_, _, _, yb) = a, b
            lo, hi = sorted((ya, yb))
            view = CableView(r.id, r.group, round(x, 1), round(lo + BOX_HALF_MM, 1),
                             round(hi - BOX_HALF_MM, 1))  # fmt: skip
            out.append(((room, wall), view))
    return out


def turn_radii(
    cables: Sequence[CableView], sizes: Mapping[str, tuple[bool, BendSize | None]]
) -> list[CableView]:
    """Bend radii of the turns past an opening (decision 2026-11-13): the cables turning at one
    corner the same way bend as a bundle (bundle_radii, the inner one is the reference). sizes:
    run → (route on the ceiling, its bend size, one for the
    cables of a shared conduit: CableView.line). The drop lanes go by run, left to right (as the
    elevations draw them); the inner lane is the one nearest the side the turn goes to."""
    corners: dict[tuple[float, float, bool, bool], list[CableView]] = defaultdict(list)
    for c in cables:
        if c.x1 is not None and c.y1 == c.y0 and c.run in sizes:  # not a 45° entry
            corners[(c.x, c.y0, c.x1 > c.x, sizes[c.run][0])].append(c)
    radius: dict[tuple[str, float], float] = {}
    for (_, _, right, _), turning in corners.items():
        known: dict[str, BendSize] = {}  # by lane, inner first
        for c in sorted(turning, key=lambda c: c.line, reverse=right):
            if (size := sizes[c.run][1]) is not None:
                known[c.line] = size
        of_lane = dict(zip(known, bundle_radii(list(known.values())), strict=True))
        radius |= {(c.run, c.x): of_lane[c.line] for c in turning if c.line in of_lane}
    return [
        replace(c, radius=radius[(c.run, c.x)])
        if c.x1 is not None and (c.run, c.x) in radius
        else c
        for c in cables
    ]


def _box_side(size: str) -> float:
    """Box side on the elevation by size: "100x100" → 100, "80" (round) → 80."""
    try:
        return float(size.split("x")[0])
    except ValueError:
        return BOX_DEFAULT_MM
