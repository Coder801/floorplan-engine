"""Surfaces of a room on the elevations (elevations.py, decision 2026-11-17): the walls of one
plane joined into one elevation, their openings (the opening on the far side of a door is that
door), what is behind them and the outlets of the neighbours on the far side in frames.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from shapely.geometry import Polygon

from floorplan_engine.electrical.elevation_items import WallItems, merged_fixings
from floorplan_engine.electrical.elevation_views import (
    OpeningView,
    PointView,
    WallElevation,
    WaterMap,
    moved,
)
from floorplan_engine.electrical.frames import LOW_VOLTAGE, posts
from floorplan_engine.electrical.route_bands import opening_strip
from floorplan_engine.model.geometry import (
    DOOR_TOP_MM,
    WINDOW_HEIGHT_MM,
    WINDOW_SILL_MM,
    RoomGeometry,
    Vec,
    WallSegment,
)
from floorplan_engine.model.schema import Electrical, OpeningType, Room, Wall
from floorplan_engine.model.wall_names import (
    FACE_TOLERANCE_MM,
    WallName,
    behind,
    facing_segments,
    surfaces,
)

Doors = Sequence[tuple[Polygon, Vec]]  # doors of the flat: place on the plan and the hinge point


@dataclass(frozen=True)
class Flat:
    """What every elevation of the flat shares: the model, the room geometries, the surface
    names, the sheet numbers of the points, the doors (the opening on the far side of a door is
    that door) and the ceiling height with whether it is assumed."""

    elec: Electrical
    geoms: dict[str, RoomGeometry]
    names: dict[tuple[str, str], WallName]
    numbers: dict[str, int]
    doors: Doors
    ceiling: float
    assumed: bool


def surface_elevation(
    room: Room,
    chain: Sequence[int],
    walls: Mapping[tuple[str, str], WallItems],
    water: WaterMap,
    flat: Flat,
) -> WallElevation | None:
    """The elevation of one surface of the room (chain: walk indices of its walls, from 0): the
    items of its parts moved along to the start of each part, the openings, what is behind and
    the outlets of the far side. None for a surface with nothing electrical and no water."""
    g = flat.geoms[room.id]
    parts = [room.walls[k] for k in chain]
    shifts = _shifts([wall.length for wall in parts])
    here = [walls.get((room.id, wall.id)) for wall in parts]
    wet = [tuple(water.get((room.id, wall.id), ())) for wall in parts]
    if all(w is None for w in here) and not any(wet):
        return None
    w = _joined(here, shifts)
    segs = [g.contour.segments[k] for k in chain]
    back = [
        moved(v, dx)
        for seg, dx in zip(segs, shifts, strict=True)
        for v in _back_points(seg, room.id, flat.geoms, flat.elec, flat.numbers)
    ]
    water_views = [moved(v, dx) for part_wet, dx in zip(wet, shifts, strict=True) for v in part_wet]
    return WallElevation(
        room.id,
        room.name,
        parts[0].id,
        chain[0] + 1,
        sum(wall.length for wall in parts),
        flat.ceiling,
        flat.assumed,
        tuple(_surface_openings(g, parts, flat.ceiling, flat.doors)),
        tuple(sorted(_blocks(w.points), key=lambda p: (p.x, p.y))),
        tuple(sorted(w.boxes, key=lambda b: b.x)),
        tuple(sorted(w.chases, key=lambda c: (c.x, c.y0))),
        w.board,
        tuple(_behind_rooms(g, segs, flat.geoms, flat.names)),
        tuple(sorted(_blocks(_unique(back)), key=lambda p: (p.x, p.y))),
        tuple(sorted(water_views, key=lambda v: v.x)),
        flat.names[(room.id, parts[0].id)],
        merged_fixings(w.fixings),
        tuple(sorted(w.cables, key=lambda c: (c.x, c.run))),
        tuple(wall.id for wall in parts),
    )


def _joined(parts: Sequence[WallItems | None], shifts: Sequence[float]) -> WallItems:
    """The items of a surface's parts in one plane: each part's items moved along by the start of
    the part (the panel: from the last part that has one)."""
    w = WallItems()
    for part, dx in zip(parts, shifts, strict=True):
        if part is None:
            continue
        w.points += [moved(v, dx) for v in part.points]
        w.boxes += [moved(v, dx) for v in part.boxes]
        w.chases += [moved(v, dx) for v in part.chases]
        w.fixings += [moved(v, dx) for v in part.fixings]
        w.cables += [moved(v, dx) for v in part.cables]
        if part.board is not None:
            w.board = moved(part.board, dx)
    return w


def _surface_openings(
    g: RoomGeometry, parts: Sequence[Wall], ceiling: float, doors: Doors
) -> list[OpeningView]:
    """Openings of a surface: those of each part (_openings) moved along to the part's start."""
    return [
        moved(o, dx)
        for part, dx in zip(parts, _shifts([wall.length for wall in parts]), strict=True)
        for o in _openings(g, part.id, ceiling, doors)
    ]


def _behind_rooms(
    g: RoomGeometry,
    segs: Sequence[WallSegment],
    geoms: Mapping[str, RoomGeometry],
    names: Mapping[tuple[str, str], WallName],
) -> list[tuple[str, str | None]]:
    """What is behind a surface, without repeats: the neighbouring room's name and the code of
    its wall on the far side (None where no wall of it faces this one)."""
    out: list[tuple[str, str | None]] = []
    for seg in segs:
        for near in behind(g, seg, list(geoms.values())):
            code = names[(near.room, near.wall)].code if near.wall else None
            item = (near.name, code)
            if item not in out:
                out.append(item)
    return out


def _shifts(lengths: Sequence[float]) -> list[float]:
    """Start of each part of a surface from the start of the first one, mm."""
    out, at = [], 0.0
    for length in lengths:
        out.append(at)
        at += length
    return out


def _unique(points: Sequence[PointView]) -> list[PointView]:
    """Points without repeats by id: at the joint of two parts one point may face both."""
    seen: dict[str, PointView] = {}
    for p in points:
        seen.setdefault(p.id, p)
    return list(seen.values())


def bare_surface(
    room: Room, k: int, g: RoomGeometry, ceiling: float, doors: Doors
) -> WallElevation:
    """The surface of wall k (walk index from 0) with nothing on it but its openings: a corner
    neighbour of an elevation that has no elevation of its own."""
    chain = next(c for c in surfaces(room) if k in c)
    parts = [room.walls[j] for j in chain]
    return WallElevation(
        room.id,
        room.name,
        parts[0].id,
        0,
        sum(w.length for w in parts),
        ceiling,
        True,
        tuple(_surface_openings(g, parts, ceiling, doors)),
    )


def _back_points(
    seg: WallSegment,
    room: str,
    geoms: Mapping[str, RoomGeometry],
    elec: Electrical,
    numbers: Mapping[str, int],
) -> list[PointView]:
    """Outlets of neighbouring rooms on the far side of wall seg: a point on the neighbour's wall
    along the same face, in this wall's coordinates (offset from its left corner, view from
    inside); not yet in frames (_blocks)."""
    out: list[PointView] = []
    for g in geoms.values():
        if g.room.id == room:
            continue
        for other in facing_segments(seg, g):
            for p in elec.points:
                if (
                    p.room != g.room.id
                    or p.wall != other.id
                    or p.offset is None
                    or p.height is None
                ):
                    continue
                x = (other.point_at(p.offset) - seg.start).dot(seg.direction)
                if -FACE_TOLERANCE_MM <= x <= seg.length + FACE_TOLERANCE_MM:
                    out.append(PointView(p.id, numbers[p.id], p.type, x, p.height, posts(p)))
    return out


def _blocks(points: Sequence[PointView]) -> list[PointView]:
    """Points at one spot side by side in one frame, in model order, low-voltage last (to the
    right): INT in a block of sockets no longer covers them. The block stays centred on the
    spot, the offset in the model is to the middle of the block."""
    by_spot: dict[tuple[float, float], list[PointView]] = defaultdict(list)
    for p in points:
        by_spot[(round(p.x), round(p.y))].append(p)
    out: list[PointView] = []
    for same in by_spot.values():
        if len(same) == 1:
            out.extend(same)
            continue
        same.sort(key=lambda p: p.type in LOW_VOLTAGE)
        total = sum(p.posts for p in same)
        k = 0
        for p in same:
            out.append(replace(p, slot=k + p.posts / 2 - total / 2, block=total))
            k += p.posts
    return out


def flat_doors(geoms: Mapping[str, RoomGeometry]) -> list[tuple[Polygon, Vec]]:
    """Doors of the flat: place on the plan and the hinge point."""
    out: list[tuple[Polygon, Vec]] = []
    for g in geoms.values():
        for op in g.room.openings:
            if op.type is OpeningType.DOOR:
                seg = g.contour.segment(op.wall)
                at = op.offset if op.hinge == "start" else op.offset + op.width
                out.append((opening_strip(g, op), seg.point_at(at)))
    return out


def _openings(g: RoomGeometry, wall: str, ceiling: float, doors: Doors) -> tuple[OpeningView, ...]:
    """Openings of a wall. The opening on the other side of a door is that door, seen from here."""
    seg = g.contour.segment(wall)
    out: list[OpeningView] = []
    for op in sorted((o for o in g.room.openings if o.wall == wall), key=lambda o: o.offset):
        view = _opening(op.type, op.offset, op.width, op.sill, op.height, ceiling)
        if op.type is OpeningType.DOOR:
            view = replace(view, hinge=op.hinge)
        elif op.type is OpeningType.OPENING:
            strip = opening_strip(g, op)
            for place, hinge in doors:
                if place.intersection(strip).area > 0.5 * min(place.area, strip.area):
                    near = (hinge - seg.start).dot(seg.direction) < op.offset + op.width / 2
                    view = replace(view, kind="door", hinge="start" if near else "end")
                    break
        out.append(view)
    return tuple(out)


def _opening(
    kind: OpeningType,
    offset: float,
    width: float,
    sill: float | None,
    height: float | None,
    ceiling: float,
) -> OpeningView:
    if kind is OpeningType.WINDOW:
        s = sill if sill is not None else WINDOW_SILL_MM
        top = s + (height if height is not None else WINDOW_HEIGHT_MM)
        return OpeningView(
            "window", offset, offset + width, s, min(top, ceiling), sill is None or height is None
        )
    top = height if height is not None else DOOR_TOP_MM
    return OpeningView(kind.value, offset, offset + width, 0.0, min(top, ceiling), height is None)
