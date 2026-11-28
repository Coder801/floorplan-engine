"""Bands of the plan a route pays to cross or may not cross (routing.py, decision 2026-11-11 and
2026-11-23): the free area of rooms and door openings, the strips of openings, the bands of
drillable walls, the openings lower than the ceiling and the crossings of a routed line with them
(its holes).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.model.geometry import (
    DOOR_TOP_MM,
    RoomGeometry,
    Vec,
    WallSegment,
    point_in_polygon,
)
from floorplan_engine.model.schema import Opening, OpeningType

WALL_DRILL_MAX = 300.0  # mm: thicker non-bearing walls (shafts, pylons, boxes) are not drilled
# A ready hole: the piece of a routed line across a band of a wall or an opening (crossings)
Crossing = tuple[Vec, Vec]


def free_area(geoms: Sequence[RoomGeometry]) -> BaseGeometry:
    """Rooms and openings of doors and open passages (not windows)."""
    parts: list[BaseGeometry] = [Polygon([v.as_tuple() for v in g.contour.vertices]) for g in geoms]
    for g in geoms:
        for op in g.room.openings:
            if op.type is not OpeningType.WINDOW:
                parts.append(opening_strip(g, op))
    return shapely.unary_union([shapely.make_valid(p) for p in parts])


def opening_strip(g: RoomGeometry, op: Opening) -> Polygon:
    """Opening on the plan: opening width, through the whole wall thickness outward from the
    room.
    """
    seg = g.contour.segment(op.wall)
    a, b = seg.point_at(op.offset), seg.point_at(op.offset + op.width)
    out = seg.outward * seg.thickness
    return Polygon([a.as_tuple(), b.as_tuple(), (b + out).as_tuple(), (a + out).as_tuple()])


def wall_strips(
    geoms: Sequence[RoomGeometry],
    accept: Callable[[WallSegment], bool],
    blocked: Sequence[Polygon] = (),
    inner: bool = False,
) -> list[Polygon]:
    """Bands of walls between rooms of the flat through the whole wall thickness, for walls that
    accept() lets through; without windows and without the blocked bands (openings). inner=True
    means walls inside one room (the same room on both sides) instead: which of them pass is up
    to accept() too. Outer walls (no room beyond) are never in. A shared wall is described in both
    rooms (a partition inside a room — twice, once per side), so its bands are merged: one wall,
    one band."""
    cut = shapely.unary_union(list(blocked)).buffer(1.0) if blocked else None
    out: list[Polygon] = []
    for g in geoms:
        for seg in g.contour.segments:
            if not accept(seg):
                continue
            probe = seg.point_at(seg.length / 2) + seg.outward * (seg.thickness + 50.0)
            beyond = [o for o in geoms if point_in_polygon(probe, o.contour.vertices)]
            if not beyond:
                continue
            if all(o is g for o in beyond) != inner:
                continue
            out_v = seg.outward * seg.thickness
            strip: BaseGeometry = Polygon(
                [
                    seg.start.as_tuple(),
                    seg.end.as_tuple(),
                    (seg.end + out_v).as_tuple(),
                    (seg.start + out_v).as_tuple(),
                ]
            )
            for op in g.room.openings:
                if op.wall == seg.id and op.type is OpeningType.WINDOW:
                    strip = strip.difference(opening_strip(g, op))
            if cut is not None:
                strip = strip.difference(cut)
            out += _polygons(strip)
    return _polygons(shapely.unary_union(out)) if out else []


def _polygons(geom: BaseGeometry) -> list[Polygon]:
    parts = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    return [p for p in parts if isinstance(p, Polygon) and p.area > 1.0]


def drillable(seg: WallSegment) -> bool:
    """A wall a cable may go through: not load-bearing and no thicker than WALL_DRILL_MAX, or
    explicitly a partition."""
    return not seg.bearing and (seg.thickness <= WALL_DRILL_MAX or seg.partition)


def drillable_walls(geoms: Sequence[RoomGeometry]) -> list[Polygon]:
    """Walls a route may cross (drillable): between rooms and inside one room (decision
    2026-11-24), without doors and openings: those are bands of their own (ceiling_passes) or
    free passes (floor)."""
    openings = [
        opening_strip(g, op)
        for g in geoms
        for op in g.room.openings
        if op.type is not OpeningType.WINDOW
    ]
    between = wall_strips(geoms, drillable, openings)
    inside = wall_strips(geoms, drillable, openings, inner=True)
    return _polygons(shapely.unary_union(between + inside)) if inside else between


def below_ceiling(op: Opening, ceiling: float) -> bool:
    """A door or an opening with wall above it: its top (DOOR_TOP_MM without a height) is lower
    than the ceiling, so a ceiling route passing it drills that wall (decision 2026-11-23)."""
    if op.type is OpeningType.WINDOW:
        return False
    top = op.height if op.height is not None else DOOR_TOP_MM
    return top < ceiling


def ceiling_passes(geoms: Sequence[RoomGeometry], ceiling: float) -> list[Polygon]:
    """Strips of doors and openings lower than the ceiling, merged: on the ceiling plane each is
    a band that costs WALL_PASS_COST to cross, like a drillable wall (decision 2026-11-23). A door
    and the opening of the neighbour at the same spot merge into one band."""
    strips = [
        opening_strip(g, op) for g in geoms for op in g.room.openings if below_ceiling(op, ceiling)
    ]
    return _polygons(shapely.unary_union(strips)) if strips else []


def crossings(path: Sequence[Vec], bands: Sequence[Polygon]) -> list[Crossing]:
    """Pieces of a route across the bands (walls or openings), each as its two ends: the holes the
    route makes, in path order."""
    if len(path) < 2 or not bands:
        return []
    line = LineString([v.as_tuple() for v in path])
    out: list[Crossing] = []
    for band in bands:
        cut = line.intersection(band)
        for piece in getattr(cut, "geoms", [cut]):
            if isinstance(piece, LineString) and piece.length > 1.0:
                (x0, y0), (x1, y1) = piece.coords[0], piece.coords[-1]
                out.append((Vec(x0, y0), Vec(x1, y1)))
    return out


def room_area(g: RoomGeometry) -> BaseGeometry:
    return shapely.make_valid(Polygon([v.as_tuple() for v in g.contour.vertices]))
