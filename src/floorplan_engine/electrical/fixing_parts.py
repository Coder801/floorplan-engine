"""A room too large for one rough-in sheet at 1:10, in fragments (decision 2026-12-20).

A room whose plate does not fit its sheet at 1:10 is cut into parts that each do, so every
fixing row keeps a readable binding. The cut goes where the room narrows, if it can: a chord of
the inner outline from a reflex corner across the room (the corridor where it meets the living
room — a natural zone), the shortest such chord that is a real narrowing; failing that, a
straight cut across the longer side in the middle. Parts that still do not fit are cut again.

Pure geometry, model mm: the parts are drawn by drawing/fixings.py (each on its own sheet, with
the cut line and a match-line mark to the neighbour's sheet), the rows keep their ids and their
binding from the room's own walls (fixing_layout.py) on every part.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import linemerge, split

from floorplan_engine.electrical.ceilings import CeilingView

NECK = 0.6  # a chord is a narrowing if it is shorter than this share of the room across it
MIN_SHARE = 0.1  # a part keeps at least this share of the room's area
MIN_CUT_MM = 10.0  # a shared border shorter than this is not a cut
REACH_MM = 100_000.0  # a line through a corner, long enough to cross any room
MOST = 8  # parts at most, by default: a room that needs more is not cut

Fits = Callable[[float, float], bool]  # does a clip of this width × height (model mm) fit


@dataclass(frozen=True)
class RoomPart:
    """A fragment of a room: number from 1 of count (top left first), the area of the plane it
    covers (the room's inner part with its walls around), the room with its walls cut by it, and
    the cut lines to its neighbours with the neighbour's number."""

    index: int
    count: int
    area: Polygon
    clip: Polygon
    cuts: tuple[tuple[LineString, int], ...]

    def holds(self, p: tuple[float, float]) -> bool:
        """The point is in this part (a point on a cut belongs to the first part it touches)."""
        return bool(self.area.buffer(1.0).contains(Point(p)))


def whole(view: CeilingView) -> RoomPart:
    """The room in one piece."""
    area = view.clip.buffer(1.0)
    return RoomPart(1, 1, Polygon(area.exterior), view.clip, ())


def room_parts(view: CeilingView, fits: Fits, most: int = MOST) -> list[RoomPart] | None:
    """The room in as few natural parts as needed so each part's clip fits; one part if the room
    fits whole; None if that takes more than `most` parts."""
    if _fits(view.clip, fits):
        return [whole(view)]
    inner = Polygon([v.as_tuple() for v in view.outline]).buffer(0)
    thick = max((w.thickness for w in view.walls), default=200.0) + 50.0
    pieces = _cut(inner, view.clip, thick, fits, most)
    if pieces is None:
        return None
    pieces.sort(key=lambda p: (-round(p.bounds[3], -2), p.bounds[0]))
    count = len(pieces)
    out = []
    for k, piece in enumerate(pieces):
        cuts = []
        for j, other in enumerate(pieces):
            if j == k:
                continue
            border = piece.boundary.intersection(other.boundary)
            for line in _lines(border):
                if line.length >= MIN_CUT_MM:
                    cuts.append((line, j + 1))
        # The part with its walls around, up to its cut lines: not the walls beyond a cut
        grown: BaseGeometry = piece.buffer(thick, join_style="mitre")
        for line, _ in cuts:
            grown = grown.difference(_beyond(line, piece, thick))
        grown = grown.union(piece)
        for j, q in enumerate(pieces):
            if j != k:
                grown = grown.difference(q)
        area = _largest(grown)
        clip = _largest(view.clip.intersection(area))
        out.append(RoomPart(k + 1, count, area, clip, tuple(cuts)))
    return out


def _fits(clip: BaseGeometry, fits: Fits) -> bool:
    x0, y0, x1, y1 = clip.bounds
    return fits(x1 - x0, y1 - y0)


def _cut(
    inner: Polygon, clip: Polygon, thick: float, fits: Fits, most: int
) -> list[Polygon] | None:
    """Cut until every part's clip fits; None if that takes more than `most` parts (or a part
    cannot be cut any more and still does not fit)."""
    if _fits(clip.intersection(inner.buffer(thick, join_style="mitre")), fits):
        return [inner]
    halves = (_at_neck(inner) or _across(inner)) if most > 1 else None
    if halves is None:
        return None
    out: list[Polygon] = []
    for k, half in enumerate(halves):
        # the halves still to come need at least one part each
        parts = _cut(half, clip, thick, fits, most - len(out) - (len(halves) - k - 1))
        if parts is None:
            return None
        out += parts
    return out


def _at_neck(poly: Polygon) -> list[Polygon] | None:
    """Two parts cut by the shortest chord from a reflex corner along an axis that is a real
    narrowing (NECK) and leaves each part at least MIN_SHARE of the area."""
    best: tuple[float, list[Polygon]] | None = None
    coords = list(poly.exterior.coords)[:-1]
    x0, y0, x1, y1 = poly.bounds
    for x, y in coords:
        for horizontal in (True, False):
            line = (
                LineString([(x - REACH_MM, y), (x + REACH_MM, y)])
                if horizontal
                else LineString([(x, y - REACH_MM), (x, y + REACH_MM)])
            )
            chord = _chord(poly, line, (x, y))
            if chord is None or chord.length < MIN_CUT_MM:
                continue
            across = (x1 - x0) if horizontal else (y1 - y0)
            if chord.length > NECK * across:
                continue
            parts = [p for p in split(poly, _longer(chord)).geoms if isinstance(p, Polygon)]
            if len(parts) != 2 or min(p.area for p in parts) < MIN_SHARE * poly.area:
                continue
            if best is None or chord.length < best[0]:
                best = (chord.length, parts)
    return best[1] if best is not None else None


def _chord(poly: Polygon, line: LineString, corner: tuple[float, float]) -> LineString | None:
    """The stretch of the line across the inside of the polygon that starts at the corner (not
    the wall the line runs along)."""
    hits: list[tuple[float, float]] = []
    crossing = line.intersection(poly.exterior)
    for part in getattr(crossing, "geoms", [crossing]):
        hits += [(float(cx), float(cy)) for cx, cy in getattr(part, "coords", [])]
    at = sorted({(round(line.project(Point(h)), 3), h) for h in hits})
    inside = poly.buffer(-0.5)
    for (_, a), (_, b) in pairwise(at):
        chord = LineString([a, b])
        near = Point(corner)
        if chord.length < MIN_CUT_MM or min(Point(a).distance(near), Point(b).distance(near)) > 1:
            continue
        if inside.contains(chord.interpolate(0.5, normalized=True)):
            return chord
    return None


def _longer(chord: LineString, extra: float = 1.0) -> LineString:
    """The chord longer at each end (1 mm: a split needs it to cross the outline)."""
    (ax, ay), (bx, by) = chord.coords[0], chord.coords[-1]
    k = extra / chord.length
    dx, dy = (bx - ax) * k, (by - ay) * k
    return LineString([(ax - dx, ay - dy), (bx + dx, by + dy)])


def _beyond(line: LineString, piece: Polygon, thick: float) -> BaseGeometry:
    """The strip thick wide on the far side of a cut line from the piece, its ends included."""
    ends = LineString([line.coords[0], line.coords[-1]])
    if ends.length < MIN_CUT_MM:
        return Polygon()
    longer = _longer(ends, thick)
    left = longer.buffer(thick, single_sided=True)
    right = longer.buffer(-thick, single_sided=True)
    return right if piece.intersection(left).area >= piece.intersection(right).area else left


def _across(poly: Polygon) -> list[Polygon] | None:
    """Two parts cut straight across the longer side in the middle."""
    x0, y0, x1, y1 = poly.bounds
    if x1 - x0 >= y1 - y0:
        m = (x0 + x1) / 2
        line = LineString([(m, y0 - 1), (m, y1 + 1)])
    else:
        m = (y0 + y1) / 2
        line = LineString([(x0 - 1, m), (x1 + 1, m)])
    parts = [p for p in split(poly, line).geoms if isinstance(p, Polygon)]
    if len(parts) < 2:
        return None
    # A concave room may fall apart into more pieces: keep two, the pieces by the side of the cut
    left = [p for p in parts if p.centroid.coords[0][0 if x1 - x0 >= y1 - y0 else 1] < m]
    right = [p for p in parts if p not in left]
    if not left or not right:
        return None
    return [_largest(_union(left)), _largest(_union(right))]


def _union(parts: list[Polygon]) -> BaseGeometry:
    out: BaseGeometry = parts[0]
    for p in parts[1:]:
        out = out.union(p.buffer(0.01))
    return out


def _largest(geom: BaseGeometry) -> Polygon:
    if isinstance(geom, Polygon):
        return geom
    if isinstance(geom, MultiPolygon):
        return max(geom.geoms, key=lambda g: g.area)
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    return max(polys, key=lambda g: g.area) if polys else Polygon()


def _lines(geom: BaseGeometry) -> list[LineString]:
    if isinstance(geom, LineString):
        return [geom] if not geom.is_empty else []
    out: list[LineString] = []
    for g in getattr(geom, "geoms", []):
        out += _lines(g)
    if len(out) > 1:
        merged = linemerge(out)
        return [merged] if isinstance(merged, LineString) else list(merged.geoms)
    return out
