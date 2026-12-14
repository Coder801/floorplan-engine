"""Drops past openings and wall lights.

Openings: a cable cannot go down the wall through a window. To a point under a window (with a
floor route, over an opening) the cable goes down the wall beside it, OPENING_GAP from its edge,
to the point height and turns at 90° along the wall to the point. The drop spot is the nearest
one on the wall that is clear of openings, with the turn clear of them too.

Wall lights (decision 2026-12-14): the plate of a sconce is screwed to the wall round its box,
and over it people hang pictures and shelves, so no cable but its own goes down the wall within
LIGHT_CLEAR of its centre. A frame of mechanisms under a sconce takes the cable at an outer edge
of its block clear of that (frames.entries); a narrower frame and any other point get the drop
beside the sconce and the turn along the wall at the point height, as past an opening
(drop_offset). The sconce's own cable comes down SLANT_MM beside its axis, on the side away from
the points under it, and goes the last SLANT_MM into the box at 45° (slant_offset): under the
canopy, clear of the screws of a plate fixed above and below the box.

A bedside frame under a sconce (decision 2026-12-14, light_feeds): when the sconce's group (its
switches) stands at one end of the frame and the sockets at the other, each comes in at its own
outer edge of the frame (frames.split_edges), and the sconce's cable goes along the light line,
in its chase, and into the box at 45° from there (from above for a ceiling route): two bedside
frames come out mirror images. Both edges must be clear of the sconce (LIGHT_CLEAR), as a frame
of three posts is.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from floorplan_engine.electrical.frames import MECHANISMS, frame_edges, frames, split_edges
from floorplan_engine.electrical.wiring_model import Route
from floorplan_engine.model.geometry import (
    DOOR_TOP_MM,
    WINDOW_HEIGHT_MM,
    WINDOW_SILL_MM,
    RoomGeometry,
)
from floorplan_engine.model.schema import ElectricalPoint, Opening, OpeningType, PointType

OPENING_GAP = 100.0  # mm from the opening edge to the drop beside it
WALL_LIGHTS = frozenset({PointType.SCONCE})  # lights on a wall: a plate round the box
LIGHT_CLEAR = 100.0  # mm from a wall light's centre: no other drop (its canopy, plate, screws)
SLANT_MM = 60.0  # mm: a wall light's own drop beside its axis, the last of it into the box at 45°
_TOL = 1.0  # mm: touching an opening edge is not crossing it

# What a drop must not cross: along the wall a..b, heights y0..y1, the drop spot gap from its edges
_Span = tuple[float, float, float, float, float]


def opening_heights(op: Opening, ceiling: float) -> tuple[float, float]:
    """Bottom and top of an opening from the floor, mm; missing heights are the assumptions of
    the elevations and the 3D scene."""
    if op.type is OpeningType.WINDOW:
        sill = op.sill if op.sill is not None else WINDOW_SILL_MM
        top = sill + (op.height if op.height is not None else WINDOW_HEIGHT_MM)
        return sill, min(top, ceiling)
    return 0.0, min(op.height if op.height is not None else DOOR_TOP_MM, ceiling)


def light_zone(light: ElectricalPoint) -> tuple[float, float, float, float]:
    """Where no other drop goes past a wall light: along the wall and by height, mm."""
    x, y = light.offset or 0.0, light.height or 0.0
    return x - LIGHT_CLEAR, x + LIGHT_CLEAR, y - LIGHT_CLEAR, y + LIGHT_CLEAR


def light_hit(x: float, lo: float, hi: float, light: ElectricalPoint) -> bool:
    """A drop at wall offset x between heights lo and hi goes through the zone of the light;
    touching its edge does not."""
    a, b, y0, y1 = light_zone(light)
    return a + _TOL < x < b - _TOL and min(hi, y1) - max(lo, y0) > _TOL


def drop_heights(pt: ElectricalPoint, ceiling: float, route: Route) -> tuple[float, float]:
    """Heights the drop to a wall point spans: from the point up to the ceiling (from the floor
    up to the point for a floor route)."""
    h = pt.height or 0.0
    return (0.0, h) if route == "floor" else (h, ceiling)


def wall_lights(pt: ElectricalPoint, points: Sequence[ElectricalPoint]) -> list[ElectricalPoint]:
    """The wall lights of the point's wall, without the point itself."""
    return [
        q
        for q in points
        if q.type in WALL_LIGHTS
        and q.id != pt.id
        and q.room == pt.room
        and q.wall == pt.wall
        and q.offset is not None
        and q.height is not None
    ]


def _edge_clear(
    pt: ElectricalPoint, points: Sequence[ElectricalPoint], lights: Sequence[ElectricalPoint],
    lo: float, hi: float,
) -> bool:  # fmt: skip
    """A mechanism whose frame has an outer edge where the drop passes no wall light: the cable
    goes in there (frames.entries), no turn."""
    edges = frame_edges(pt, points)
    return edges is not None and any(
        not any(light_hit(x, lo, hi, q) for q in lights) for x in edges
    )


def drop_offset(
    g: RoomGeometry,
    pt: ElectricalPoint,
    ceiling: float,
    route: Route,
    points: Sequence[ElectricalPoint] = (),
) -> float | None:
    """Wall offset of the drop to a wall point when the drop straight above (route floor: below)
    it would cross an opening of its wall or pass a wall light (points: all points of the
    model); None when it does not, or when no spot beside them is clear (then the drop stays at
    the point)."""
    if pt.wall is None or pt.offset is None or pt.height is None:
        return None
    spans: list[_Span] = [
        (op.offset, op.offset + op.width, *opening_heights(op, ceiling), OPENING_GAP)
        for op in g.room.openings
        if op.wall == pt.wall
    ]
    lo, hi = drop_heights(pt, ceiling, route)
    if pt.type not in WALL_LIGHTS:
        lights = [q for q in wall_lights(pt, points) if light_hit(pt.offset, lo, hi, q)]
        if lights and not _edge_clear(pt, points, lights, lo, hi):
            spans += [(*light_zone(q), 0.0) for q in lights]

    def drop_clear(x: float) -> bool:
        return _clear(x, spans, lo, hi)

    def turn_clear(x: float) -> bool:
        x0, x1 = sorted((x, pt.offset or 0.0))
        return not any(
            min(x1, b) - max(x0, a) > _TOL and y0 + _TOL < (pt.height or 0.0) < y1 - _TOL
            for a, b, y0, y1, _ in spans
        )

    if drop_clear(pt.offset):
        return None
    length = g.contour.segment(pt.wall).length
    spots = {min(max(x, 0.0), length) for a, b, _, _, gap in spans for x in (a - gap, b + gap)}
    ok = sorted((abs(x - pt.offset), x) for x in spots if drop_clear(x) and turn_clear(x))
    return ok[0][1] if ok else None


def light_entry(
    pt: ElectricalPoint,
    at: float,
    edges: tuple[float, float],
    points: Sequence[ElectricalPoint],
    ceiling: float,
    route: Route,
    spots: Mapping[str, float],
) -> float:
    """The cable entry into a frame of mechanisms (frames.entries) clear of the wall lights over
    it (under it, for a floor route): `at` when it is clear; else the outer edge of the frame
    clear of them and farther from their own drops (spots: light id → wall offset of its drop);
    `at` when neither edge is clear: the drop goes beside the light then (drop_offset)."""
    lo, hi = drop_heights(pt, ceiling, route)
    lights = [q for q in wall_lights(pt, points) if light_hit(at, lo, hi, q)]
    if not lights:
        return at
    clear = [x for x in edges if not any(light_hit(x, lo, hi, q) for q in lights)]
    if not clear:
        return at

    def far(x: float) -> float:
        return min(abs(x - spots.get(q.id, q.offset or 0.0)) for q in lights)

    return max(clear, key=lambda x: (far(x), -x))


def light_feeds(
    points: Sequence[ElectricalPoint],
) -> tuple[dict[str, float], dict[str, float]]:
    """Bedside frames under wall lights split by circuit (see the module doc): (mechanism id →
    its cable entry, wall light id → the wall offset its cable comes along, the entry of its
    group's part). The frame is the nearest one under the light whose block reaches within
    LIGHT_CLEAR of its axis; a frame goes to the first light over it."""
    by_wall: dict[tuple[str, str], list[list[ElectricalPoint]]] = {}
    for frame in frames([p for p in points if p.type in MECHANISMS]):
        by_wall.setdefault((frame[0].room, frame[0].wall or ""), []).append(frame)
    fixed: dict[str, float] = {}
    feeds: dict[str, float] = {}
    for light in sorted(points, key=lambda p: p.id):
        if light.type not in WALL_LIGHTS or light.wall is None or light.group is None:
            continue
        if light.offset is None or light.height is None:
            continue
        x, h = light.offset, light.height
        under = [
            f
            for f in by_wall.get((light.room, light.wall), [])
            if (f[0].height or 0.0) < h
            and abs((f[0].offset or 0.0) - x) < LIGHT_CLEAR + _half_width(f[0], points)
        ]
        if not under:
            continue
        frame = max(under, key=lambda f: (f[0].height or 0.0, f[0].id))
        split = split_edges(frame, light.group)
        if split is None or any(pid in fixed for pid in split):
            continue
        if any(abs(at - x) < LIGHT_CLEAR - _TOL for at in split.values()):
            continue  # a narrow frame: an edge under the light, drop_offset goes beside it
        fixed.update(split)
        feeds[light.id] = next(
            split[p.id] for p in frame if p.id in split and p.group == light.group
        )
    return fixed, feeds


def _clear(x: float, spans: Sequence[_Span], lo: float, hi: float) -> bool:
    """A drop at x between heights lo and hi crosses none of the spans."""
    return not any(
        a + _TOL < x < b - _TOL and min(hi, y1) - max(lo, y0) > _TOL for a, b, y0, y1, _ in spans
    )


def slant_offset(
    g: RoomGeometry,
    light: ElectricalPoint,
    ceiling: float,
    route: Route,
    points: Sequence[ElectricalPoint] = (),
) -> float | None:
    """Wall offset of a wall light's own drop, the last of it into the box at 45°: over a
    bedside frame split by circuit (light_feeds, ceiling route) along the light line, at the
    entry of its group's part; else SLANT_MM beside its axis: to the right when a point under it
    (over it, for a floor route) stands at its axis or left of it, its drop goes left then; else
    to the left. The other side when that one is off the wall or in an opening; None for a point
    that is not a wall light or when no spot is clear."""
    if light.type not in WALL_LIGHTS or light.wall is None:
        return None
    if light.offset is None or light.height is None:
        return None
    x, h = light.offset, light.height
    below = route != "floor"
    spans: list[_Span] = [
        (op.offset, op.offset + op.width, *opening_heights(op, ceiling), 0.0)
        for op in g.room.openings
        if op.wall == light.wall
    ]
    lo, hi = drop_heights(light, ceiling, route)
    length = g.contour.segment(light.wall).length
    feed = light_feeds(points)[1].get(light.id) if below else None
    if feed is not None and 0.0 <= feed <= length and _clear(feed, spans, lo, hi):
        return feed
    under = [
        p
        for p in points
        if p.type not in WALL_LIGHTS
        and p.room == light.room
        and p.wall == light.wall
        and p.offset is not None
        and p.height is not None
        and (p.height < h if below else p.height > h)
        and abs(p.offset - x) < LIGHT_CLEAR + _half_width(p, points)
    ]
    side = 1.0 if any((p.offset or 0.0) <= x + _TOL for p in under) else -1.0
    for s in (side, -side):
        at = x + s * SLANT_MM
        if 0.0 <= at <= length and _clear(at, spans, lo, hi):
            return at
    return None


def _half_width(p: ElectricalPoint, points: Sequence[ElectricalPoint]) -> float:
    """Half the width of the point's frame along the wall, mm; 0 for a point without one."""
    edges = frame_edges(p, points)
    return 0.0 if edges is None else (edges[1] - edges[0]) / 2


def slant_foot(light: ElectricalPoint, at: float, route: Route) -> float:
    """Height where a cable along the wall at offset `at` turns at 45° into a wall light: as far
    from its height as from its axis, on the route plane side (over it for a ceiling route)."""
    d = abs(at - (light.offset or 0.0))
    h = light.height or 0.0
    return h - d if route == "floor" else h + d


def jump_slant_mm(light: ElectricalPoint, other: ElectricalPoint, at: float, route: Route) -> float:
    """A line on one vertical between a wall light and a mechanism of the bedside frame under it
    (light_feeds; decision 2026-12-14) goes along the wall from the mechanism at its entry `at`
    to slant_foot and into the light at 45°: what that adds to the straight line, mm."""
    foot = slant_foot(light, at, route)
    d = abs(at - (light.offset or 0.0))
    h, y = light.height or 0.0, other.height or 0.0
    return abs(foot - y) + d * math.sqrt(2.0) - abs(h - y)


def turn_mm(spot: float, offset: float, slant: bool) -> float:
    """What a drop beside the point adds to the straight one, mm: the turn along the wall past an
    opening; the 45° entry into a wall light only its diagonal less the vertical it takes."""
    d = abs(spot - offset)
    return d * (math.sqrt(2.0) - 1.0) if slant else d
