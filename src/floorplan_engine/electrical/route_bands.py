"""Bands of the plan a route pays to cross or may not cross (routing.py): the free area of rooms and
door openings, the strips of openings, the bands of drillable walls, the openings lower than the
ceiling and the crossings of a routed line with them
(its holes).
"""

from __future__ import annotations

import math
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
# mm: a wall inside one room no longer than this is a ledge the cables go round, not through
# (ledge); the partition of an entrance hall (1900 in nahirna-16) is longer
LEDGE_MAX = 1000.0
LEDGE_PROBE = 50.0  # mm: probe step along a wall for its ledge pieces (_own_pieces)
# A band has an axis across it at a spot (across_axis) when its chord that way is at most this
# part of the other: a wall, not a slanted one nor the corner where two walls meet
ACROSS_RATIO = 0.5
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
    """Walls a route may cross (drillable): between rooms and inside one room, without doors and
    openings: those are bands of their own (ceiling_passes) or free passes (floor)."""
    openings = [
        opening_strip(g, op)
        for g in geoms
        for op in g.room.openings
        if op.type is not OpeningType.WINDOW
    ]
    between = wall_strips(geoms, drillable, openings)
    inside = wall_strips(geoms, drillable, openings, inner=True)
    bands = _polygons(shapely.unary_union(between + inside)) if inside else between
    found = ledges(geoms)
    if not found:
        return bands
    solid = shapely.unary_union(found).buffer(1.0)
    return _polygons(shapely.unary_union([b.difference(solid) for b in bands]))


def ledges(geoms: Sequence[RoomGeometry]) -> list[Polygon]:
    """The ledges of the plan (ledge), through their thickness: solid, the cables go round them
    (the lanes round them: axes.round_ledges)."""
    return [p for p in _polygons(shapely.unary_union(_own_pieces(geoms))) if ledge(p)]


def ledge(band: Polygon) -> bool:
    """A ledge inside one room: a wall with the same room on both sides no
    longer than LEDGE_MAX, such as the end of a bathroom wall sticking 600 into the kitchen-living
    room. The room goes on past its free end, so the way round is at most a short piece longer:
    cables go round it instead of through one hole full of them. It stays solid."""
    rect = band.minimum_rotated_rectangle
    if not isinstance(rect, Polygon):
        return True
    xy = list(rect.exterior.coords)
    sides = [math.dist(xy[i], xy[i + 1]) for i in range(len(xy) - 1)]
    return max(sides) <= LEDGE_MAX


def _own_pieces(geoms: Sequence[RoomGeometry]) -> list[Polygon]:
    """The pieces of walls, through their thickness, with the room itself beyond them, probed every
    LEDGE_PROBE along each wall: a wall between rooms in its middle may still end in a ledge (the
    corridor side of a bathroom wall that goes on 600 past the bathroom into the living room)."""
    out: list[Polygon] = []
    for g in geoms:
        for seg in g.contour.segments:
            if seg.partition:  # marked drillable on purpose (a plasterboard box): stays drillable
                continue
            n = max(1, math.ceil(seg.length / LEDGE_PROBE))
            step = seg.length / n
            for i in range(n):
                at = seg.point_at((i + 0.5) * step) + seg.outward * (seg.thickness + 50.0)
                beyond = [o for o in geoms if point_in_polygon(at, o.contour.vertices)]
                if beyond and all(o is g for o in beyond):
                    a, b = seg.point_at(i * step), seg.point_at((i + 1) * step)
                    out_v = seg.outward * seg.thickness
                    out.append(
                        Polygon(
                            [
                                a.as_tuple(),
                                b.as_tuple(),
                                (b + out_v).as_tuple(),
                                (a + out_v).as_tuple(),
                            ]
                        )
                    )
    return out


def below_ceiling(op: Opening, ceiling: float) -> bool:
    """A door or an opening with wall above it: its top (DOOR_TOP_MM without a height) is lower
    than the ceiling, so a ceiling route passing it drills that wall."""
    if op.type is OpeningType.WINDOW:
        return False
    top = op.height if op.height is not None else DOOR_TOP_MM
    return top < ceiling


def ceiling_passes(geoms: Sequence[RoomGeometry], ceiling: float) -> list[Polygon]:
    """Strips of doors and openings lower than the ceiling, merged: on the ceiling plane each is
    a band that costs WALL_PASS_COST to cross, like a drillable wall. A door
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


def across_axis(band: Polygon, at: Vec) -> int | None:
    """The axis a cable crosses the band (a wall or an opening) along at a spot inside it: 0 —
    x, 1 — y, that of the shorter chord of the band through the spot (the wall thickness), if it is
    at most ACROSS_RATIO of the other; None for a slanted wall, the corner where two walls meet or a
    spot outside the band. A cable goes through a wall only straight across it, never along it
    inside its thickness."""
    minx, miny, maxx, maxy = band.bounds
    h = _chord(band, LineString([(minx - 1, at.y), (maxx + 1, at.y)]), at)
    v = _chord(band, LineString([(at.x, miny - 1), (at.x, maxy + 1)]), at)
    if h <= 0.0 or v <= 0.0:
        return None
    return 0 if h <= ACROSS_RATIO * v else 1 if v <= ACROSS_RATIO * h else None


def _chord(band: Polygon, line: LineString, at: Vec) -> float:
    """Length of the piece of the line inside the band that holds the spot, 0 if none does."""
    cut = line.intersection(band)
    spot = shapely.Point(at.x, at.y)
    return next(
        (
            p.length
            for p in getattr(cut, "geoms", [cut])
            if isinstance(p, LineString) and p.distance(spot) < 1e-6
        ),
        0.0,
    )


def along_band(a: Vec, b: Vec, bands: Sequence[Polygon]) -> bool:
    """The straight piece a–b runs inside a band not straight across it (across_axis): along a
    wall or an opening, or slanted through a straight one. Spots where the band has no axis (a
    corner of two walls, a slanted wall) and a piece on the face of the band do not count."""
    if (b - a).length() <= 1e-6 or not bands:
        return False
    way = 0 if abs(a.y - b.y) <= 1e-6 else 1 if abs(a.x - b.x) <= 1e-6 else None
    line = LineString([a.as_tuple(), b.as_tuple()])
    for band in bands:
        cut = line.intersection(band)
        for piece in getattr(cut, "geoms", [cut]):
            if not isinstance(piece, LineString) or piece.length <= 1.0:
                continue
            mid = piece.interpolate(0.5, normalized=True)
            if band.exterior.distance(mid) <= 1.0:  # on the face of the wall, not inside it
                continue
            axis = across_axis(band, Vec(mid.x, mid.y))
            if axis is not None and axis != way:
                return True
    return False


def room_area(g: RoomGeometry) -> BaseGeometry:
    return shapely.make_valid(Polygon([v.as_tuple() for v in g.contour.vertices]))
