"""The rough-in sheet "Разметка: коробки и крепления" (decision 2026-12-20): where the installer
marks out and shoots every fixing before pulling cable, room by room.

No new calculations: the plan spots are mounting_fixings.plan_fixings (the estimate and the
"Fixings by the drawing" table count the same ones), the wall drops are the fixings of the wall
elevations (elevation_items: one per spot, the number of cables or conduits there). A row is
the part of one straight bundle stretch (or one slanted piece) inside one room: its spots stand
evenly on the stretch, so a row is bound by its axis (offset from a wall of the room), its first
spot (from the perpendicular wall), its step and count, "Y 1450 от 1.B · X 300 от 1.A · шаг 500
· ×8". The offsets are counted as on the ceiling views (ceilings.view_offsets): x from the
leftmost wall of the room, y from the lowest, the wall codes of model/wall_names. Rows are
numbered per room from the top left, "Р1", "Р2"…, a spot is "Р3.2"; ceiling and floor rows in
one count (the surface tells them apart). Conduit clips are rows exactly like pads (decision
2026-12-20): only the item differs. A wall drop is one mark on the plan at the wall, with the
number of its fixings; the heights are on the wall elevation.

Pure geometry and words: drawn by drawing/fixings.py, written to out/fixings.csv by
pipeline/build.py, carded for the viewer by epd/objects.py.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from shapely.geometry import LineString, Point, Polygon

from floorplan_engine.electrical.ceilings import CeilingView, ceiling_views
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.mounting import fixing_name, text
from floorplan_engine.electrical.mounting_fixings import (
    CLAMP,
    CLIP,
    PlanFixing,
    fixing_key,
    fixing_order,
    plan_fixings,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE, MountingNorms, Surface
from floorplan_engine.electrical.wiring_model import Route, Wiring
from floorplan_engine.model.geometry import Contour, Vec, room_geometries
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language

MIN_GUIDE_MM = 1.0  # a row axis shorter than this inside the room is not drawn


@dataclass(frozen=True)
class SpotMark:
    """One fixing spot of a row: its id "Р3.2", where it is (model mm and from the room's left and
    bottom walls), the estimate items there (a pad per stack, a clip per conduit, side by side),
    the lines it holds and the lines on each pad (bare cable)."""

    label: str
    at: Vec
    x: float
    y: float
    keys: tuple[str, ...]
    runs: tuple[str, ...]
    stacks: tuple[tuple[str, ...], ...] = ()

    @property
    def count(self) -> int:
        return len(self.keys)


@dataclass(frozen=True)
class FixingRow:
    """A row of fixings in one room: its spots in order along the axis (left to right, bottom to
    top); axis "h" / "v" (None — a slanted piece), the axis offset from its wall (y from the
    bottom wall for "h", x from the left wall for "v"), the first spot from the other wall,
    the step between spots (None for one spot); guide: the axis inside the room, model mm."""

    room: str
    room_name: str
    plane: Route
    label: str
    axis: str | None
    offset: float
    first: float
    step: float | None
    spots: tuple[SpotMark, ...]
    guide: tuple[tuple[Vec, Vec], ...]
    left: str | None  # code of the wall x is counted from (None — from the room's edge)
    bottom: str | None
    in_conduit: bool

    @property
    def key(self) -> str:
        """The object of the row: "frow:<room>.<plane>.<label>"."""
        return f"frow:{self.room}.{self.plane}.{self.label}"

    @property
    def surface(self) -> Surface:
        return "floor" if self.plane == "floor" else "ceiling"

    def spot_key(self, spot: SpotMark) -> str:
        """The object of a spot: "fix:<room>.<plane>.<Р3.2>"."""
        return f"fix:{self.room}.{self.plane}.{spot.label}"

    def binding(self, language: Language, label: bool = True) -> str:
        """The row for the installer: "Р3: Y 1450 от 1.B · X 300 от 1.A · шаг 500 · ×8"; a row of
        one spot without the step and the count."""
        x_from = _wall(self.left, language)
        y_from = _wall(self.bottom, language)
        if self.axis == "h":
            parts = [f"Y {self.offset:.0f} {y_from}", f"X {self.first:.0f} {x_from}"]
        elif self.axis == "v":
            parts = [f"X {self.offset:.0f} {x_from}", f"Y {self.first:.0f} {y_from}"]
        else:
            s0 = self.spots[0]
            parts = [f"X {s0.x:.0f} {x_from}", f"Y {s0.y:.0f} {y_from}"]
        if self.step is not None:  # more than one spot
            parts.append(text("row_step", language, step=f"{self.step:.0f}"))
            parts.append(f"×{len(self.spots)}")
        body = " · ".join(parts)
        return f"{self.name(language)}: {body}" if label else body

    def name(self, language: Language) -> str:
        """ "Р3"; a floor row (in the screed) "Р3 (пол)": the rows of a room share one sheet."""
        if self.plane == "floor":
            return f"{self.label} ({text('row_floor', language)})"
        return self.label

    def along(self, spot: SpotMark) -> float:
        """Where a spot stands along a straight row, mm from the wall its first spot is bound to:
        x from the left wall for "h", y from the bottom wall for "v" (as in out/fixings.csv)."""
        return spot.y if self.axis == "v" else spot.x

    def chain(self, spots: Sequence[SpotMark] | None = None) -> tuple[float, ...]:
        """The chain ruler along a straight row (2026-12-20), mm: from the wall (the room's edge)
        to the first spot, then each gap to the next; they add up to the last spot's distance.
        spots: a share of the row (a room fragment), the row's own by default. Empty for a
        slanted row."""
        if self.axis is None:
            return ()
        at = [self.along(s) for s in (self.spots if spots is None else spots)]
        return (at[0], *(b - a for a, b in pairwise(at))) if at else ()


@dataclass(frozen=True)
class WallDrop:
    """The fixings of one drop (or rise) along a wall, the dowel clamps of bare cable or the clips
    of conduit (decision 2026-12-20): wall code, x from the start of the wall (as on its
    elevation), the heights from the floor, the clamps or clips at each height (one per cable,
    one per conduit), the lines; at is the spot on the inner face of the wall on the plan,
    inward the normal into the room."""

    room: str
    room_name: str
    wall: str  # elevation key part: the first wall of the surface
    code: str
    x: float
    heights: tuple[float, ...]
    count: int
    conduit: bool
    runs: tuple[str, ...]
    at: Vec
    inward: Vec
    clips: tuple[str, ...] = ()  # in conduit: the clip items by Ø, "conduit_clip.20"

    @property
    def total(self) -> int:
        return self.count * len(self.heights)

    @property
    def key(self) -> str:
        """The object of the drop: "clamp:<room>.<wall>.<x>"."""
        return f"clamp:{self.room}.{self.wall}.{self.x:.0f}"

    @property
    def item(self) -> str:
        """Estimate item of its fixings: a dowel clamp, or the clip by Ø ("conduit_clip" if the
        conduits here differ)."""
        if not self.conduit:
            return CLAMP
        return self.clips[0] if len(self.clips) == 1 else CLIP

    @property
    def mark(self) -> str:
        """The drop on the sheet: the number of its fixings, in conduit with the Ø: "6 · Ø20"."""
        if not self.conduit or not self.clips:
            return str(self.total)
        sizes = "/".join(k.partition(".")[2] for k in self.clips)
        return f"{self.total} · Ø{sizes}"


@dataclass(frozen=True)
class RefWall:
    """A wall the rows of a room are bound to (its left or bottom wall): its code and its inner
    face, model mm; inward is the normal into the room; id is the wall's id in the model."""

    room: str
    code: str
    start: Vec
    end: Vec
    inward: Vec
    id: str = ""


@dataclass(frozen=True)
class RoughIn:
    """Everything on the rough-in sheets: the rows, the wall drops and the walls they are bound
    to; views: the plane view of each room with fixings or boxes (the ceiling, else the floor:
    its outline, walls, boxes), in plan room order — one sheet each."""

    rows: tuple[FixingRow, ...]
    drops: tuple[WallDrop, ...]
    walls: tuple[RefWall, ...]
    outlines: Mapping[str, tuple[Vec, ...]] = field(default_factory=dict)  # room → inner outline
    views: Mapping[str, CeilingView] = field(default_factory=dict)

    @property
    def rooms(self) -> tuple[str, ...]:
        """The rooms with a sheet, in plan order."""
        return tuple(self.views)

    def room_rows(self, room: str) -> tuple[FixingRow, ...]:
        return tuple(r for r in self.rows if r.room == room)

    def room_drops(self, room: str) -> tuple[WallDrop, ...]:
        return tuple(d for d in self.drops if d.room == room)


@dataclass(frozen=True)
class RulerTick:
    """A tick of a wall ruler (2026-12-20): the axis offset of its rows from the wall, mm
    (FixingRow.offset, as in the binding), the rows on that axis; rows on one axis share a tick."""

    value: float
    rows: tuple[FixingRow, ...]

    def label(self, language: Language) -> str:
        """ "1650 · Р3, Р7"."""
        return f"{self.value:.0f} · " + ", ".join(r.name(language) for r in self.rows)


def ruler_ticks(rows: Sequence[FixingRow], axis: str) -> list[RulerTick]:
    """The ticks of the rows along axis ("h": their Y from the bottom wall, on the ruler along the
    left side; "v": their X from the left wall, on the ruler along the bottom side), ascending;
    slanted rows have none."""
    by_value: dict[float, list[FixingRow]] = defaultdict(list)
    for row in rows:
        if row.axis == axis:
            by_value[row.offset].append(row)
    return [RulerTick(v, tuple(by_value[v])) for v in sorted(by_value)]


def _wall(code: str | None, language: Language) -> str:
    return text("row_from", language, wall=code) if code else text("row_from_edge", language)


def fixing_layout(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring,
    norms: MountingNorms = PRACTICE,
) -> RoughIn:
    """The fixing rows of the plan routes by room (in plan room order, numbered per room from
    the top left), the wall drops (in elevation order) and the walls the rows are bound to."""
    views = ceiling_views(plan, contours, elec, wiring)
    by_row: dict[int, list[PlanFixing]] = defaultdict(list)
    for f in plan_fixings(wiring, elec.conduit_level, norms):
        by_row[f.row].append(f)
    parts: dict[str, list[tuple[CeilingView, list[PlanFixing]]]] = defaultdict(list)
    for row in sorted(by_row):
        spots = by_row[row]
        plane = spots[0].route
        room_views = [v for v in views if v.plane == plane]
        if not room_views:
            continue
        current: CeilingView | None = None
        for f in spots:
            view = _room_of(f.at, room_views)
            if view is not current:
                parts[view.key].append((view, []))
                current = view
            parts[view.key][-1][1].append(f)
    rows: list[FixingRow] = []
    for view in views:
        if view.plane != "ceiling":
            continue
        found = [*parts.get(view.key, []), *parts.get(f"{view.room}.floor", [])]
        found.sort(key=lambda p: (p[0].plane != "ceiling", -_top(p[1]), _left(p[1])))
        rows += [_row(v, spots, n + 1, plane_in(v, elec)) for n, (v, spots) in enumerate(found)]
    # A room with floor lines only (no ceiling view): its rows too
    seen = {v.room for v in views if v.plane == "ceiling"}
    for view in views:
        if view.plane == "floor" and view.room not in seen:
            found = sorted(parts.get(view.key, []), key=lambda p: (-_top(p[1]), _left(p[1])))
            rows += [_row(v, s, n + 1, plane_in(v, elec)) for n, (v, s) in enumerate(found)]
    walls: dict[tuple[str, str], RefWall] = {}
    with_rows = {r.room for r in rows}
    for view in views:
        if view.room not in with_rows:
            continue
        for w in view.walls:
            if w.code in (view.left, view.bottom) and (view.room, w.code) not in walls:
                walls[(view.room, w.code)] = RefWall(
                    view.room, w.code, w.start, w.end, w.outward * -1.0, w.id
                )
    drops = wall_drops(plan, contours, elec, wiring)
    outlines = {v.room: v.outline for v in views}
    busy = {r.room for r in rows} | {d.room for d in drops}
    sheets: dict[str, CeilingView] = {}
    for view in views:  # the ceiling first: plan order, ceiling before floor
        if view.room not in sheets and (view.room in busy or view.boxes):
            sheets[view.room] = view
    return RoughIn(tuple(rows), tuple(drops), tuple(walls.values()), outlines, sheets)


def plane_in(view: CeilingView, elec: Electrical) -> bool:
    """The plane of the view is laid in conduit: the floor always, the ceiling as chosen."""
    return view.plane == "floor" or elec.conduit_level in ("ceiling", "walls")


def _top(spots: Sequence[PlanFixing]) -> float:
    return max(f.at.y for f in spots)


def _left(spots: Sequence[PlanFixing]) -> float:
    return min(f.at.x for f in spots)


def _room_of(p: Vec, views: Sequence[CeilingView]) -> CeilingView:
    """The room a spot is in: the one whose inner outline holds it, else the nearest (a spot in a
    wall passage)."""
    point = Point(p.x, p.y)
    inners = [(Polygon([v.as_tuple() for v in view.outline]).buffer(0), view) for view in views]
    inside = next((view for poly, view in inners if poly.contains(point)), None)
    if inside is not None:
        return inside
    return min(inners, key=lambda pv: pv[0].distance(point))[1]


def _row(view: CeilingView, found: Sequence[PlanFixing], number: int, conduit: bool) -> FixingRow:
    """A row of one room: the spots in order along the axis, bound to the room's walls."""
    o = view.origin
    first = found[0]
    axis = first.axis
    label = f"{_PREFIX}{number}"
    along = (lambda f: f.at.x) if axis == "h" else (lambda f: f.at.y)
    ordered = sorted(found, key=along) if axis is not None else list(found)
    marks = tuple(
        SpotMark(
            f"{label}.{k + 1}",
            f.at,
            round(f.at.x - o.x),
            round(f.at.y - o.y),
            f.keys,
            f.runs,
            f.stacks,
        )
        for k, f in enumerate(ordered)
    )
    if axis == "h":
        offset, start = first.fixed - o.y, marks[0].x
    elif axis == "v":
        offset, start = first.fixed - o.x, marks[0].y
    else:
        offset, start = 0.0, marks[0].x
    step = None
    if len(ordered) > 1:
        step = round((ordered[1].at - ordered[0].at).length())
    return FixingRow(
        view.room,
        view.room_name,
        first.route,
        label,
        axis,
        round(offset),
        round(start),
        step,
        marks,
        _guide(first, view),
        view.left,
        view.bottom,
        conduit,
    )


_PREFIX = "Р"  # a row of fixings: "ряд" in both project languages


def _guide(f: PlanFixing, view: CeilingView) -> tuple[tuple[Vec, Vec], ...]:
    """The row axis inside the room: its stretch cut by the inner outline."""
    if f.ends is None:
        return ()
    a, b = f.ends
    inner = Polygon([v.as_tuple() for v in view.outline]).buffer(0)
    cut = LineString([a.as_tuple(), b.as_tuple()]).intersection(inner)
    out: list[tuple[Vec, Vec]] = []
    for part in getattr(cut, "geoms", [cut]):
        if isinstance(part, LineString) and part.length >= MIN_GUIDE_MM:
            (x0, y0), (x1, y1) = part.coords[0], part.coords[-1]
            out.append((Vec(x0, y0), Vec(x1, y1)))
    return tuple(out)


def wall_drops(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> list[WallDrop]:
    """The fixings along the walls by drop, as on the wall elevations: one drop per spot along a
    wall, its fixings by height."""
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    by_id = {r.id: r for r in wiring.runs}
    out: list[WallDrop] = []
    for e in wall_elevations(plan, contours, elec, wiring):
        if not e.fixings:
            continue
        g = geoms[e.room]
        first = e.parts[0] if e.parts else e.wall
        seg = next(s for s in g.contour.segments if s.id == first)
        by_x: dict[float, list[float]] = defaultdict(list)
        for f in e.fixings:
            by_x[f.x].append(f.y)
        for x, heights in sorted(by_x.items()):
            here = [f for f in e.fixings if f.x == x]
            runs = tuple(dict.fromkeys(r for f in here for r in f.runs))
            conduit = any(f.conduit for f in here)
            clips = (
                tuple(fixing_order(fixing_key(by_id[r], True, "wall") for r in runs if r in by_id))
                if conduit
                else ()
            )
            out.append(
                WallDrop(
                    e.room,
                    e.room_name,
                    first,
                    e.name.code if e.name is not None else first,
                    x,
                    tuple(sorted(heights, reverse=True)),
                    max(f.count for f in here),
                    conduit,
                    runs,
                    seg.start + seg.direction * x,
                    seg.inward,
                    clips,
                )
            )
    return out


def spot_items(spot: SpotMark, language: Language) -> str:
    """What stands at a spot: "2 × Площадка, кабель" or "Клипса, гофра 20 мм + Клипса…"."""
    names = [fixing_name(k, language) for k in spot.keys]
    counts: dict[str, int] = {}
    for n in names:
        counts[n] = counts.get(n, 0) + 1
    return " + ".join(f"{n} × {name}" if n > 1 else name for name, n in counts.items())


CSV_HEADER = (
    "room",
    "surface",
    "row",
    "spot",
    "wall",
    "x_mm",
    "y_mm",
    "x_from",
    "y_from",
    "item",
    "count",
    "lines",
)


def csv_rows(rows: Sequence[FixingRow], drops: Sequence[WallDrop]) -> list[tuple[str, ...]]:
    """out/fixings.csv: one line per spot and item. A plan spot: room, ceiling / floor, row and
    spot id, x from the left wall and y from the bottom wall, mm, the walls they are counted
    from; the item and how many stand there; the lines, pads separated by "|". A wall spot: the
    wall code, x along the wall from its start, y the height from the floor; the item, its count,
    the lines."""
    out: list[tuple[str, ...]] = []
    for row in rows:
        for s in row.spots:
            items = sorted(set(s.keys), key=s.keys.index)
            lines = " | ".join(" ".join(st) for st in s.stacks) if s.stacks else " ".join(s.runs)
            out += [
                (
                    row.room_name,
                    row.surface,
                    row.label,
                    s.label,
                    "",
                    f"{s.x:.0f}",
                    f"{s.y:.0f}",
                    row.left or "",
                    row.bottom or "",
                    item,
                    str(s.keys.count(item)),
                    lines,
                )
                for item in items
            ]
    for d in drops:
        out += [
            (
                d.room_name,
                "wall",
                "",
                "",
                d.code,
                f"{d.x:.0f}",
                f"{h:.0f}",
                d.code,
                "",
                d.item,
                str(d.count),
                " ".join(d.runs),
            )
            for h in d.heights
        ]
    return out


def clamp_total(drops: Sequence[WallDrop]) -> int:
    """Dowel clamps on the wall drops, as drawn (without the estimate's reserve)."""
    return sum(d.total for d in drops if not d.conduit)
