"""Views of the wall elevations (elevations.py): openings, points, boxes, chases, fixings, cables,
the panel and the water outlets on a wall, in mm from the wall start and the floor; the wall
elevation itself, its electrical and plumbing variants and what is behind it, in words.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from floorplan_engine.model.schema import PointType
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.model.wall_names import WallName


@dataclass(frozen=True)
class OpeningView:
    kind: str  # door | window | opening
    x0: float
    x1: float
    y0: float  # bottom: 0 for a door, sill for a window
    y1: float  # top
    assumed: bool  # height not in room.yaml, typical value
    hinge: str | None = None  # door: start | end, the side of the hinges on the elevation


@dataclass(frozen=True)
class PointView:
    """Point on the wall: block centre (x from the wall start, y from the floor), mm. Points at
    one spot share a frame (sockets with INT, sockets with switches): block is its posts in
    all, slot is the shift of this point's centre from the block centre, in post pitches."""

    id: str
    number: int
    type: PointType
    x: float
    y: float
    posts: int
    slot: float = 0.0
    block: int = 0  # 0: the point alone, block = posts

    @property
    def frame(self) -> int:
        return self.block or self.posts


@dataclass(frozen=True)
class BoxView:
    id: str
    label: str  # "К3"
    x: float
    y: float
    size: float  # side, mm


@dataclass(frozen=True)
class ChaseView:
    """Chase: vertical at x, from y0 to y1 (y0 < y1), mm; wide means more than two cables. With
    x1 it goes from (x, y0) to (x1, y1): horizontal (y0 = y1), the turn past an opening, or at
    45°, the entry into a wall light (decision 2026-12-14)."""

    x: float
    y0: float
    y1: float
    cables: int
    wide: bool
    low: bool  # low-voltage (internet, TV)
    x1: float | None = None


@dataclass(frozen=True)
class FixingView:
    """Fixing on a cable drop along the wall (mounting.py): spot x, height y, mm; count is how
    many clips or dowel clamps stand there in one line (one per cable of the drop, decision
    2026-11-12; in conduit one per conduit). conduit: clips on conduit, else dowel clamps on bare
    cable (decision 2026-12-20); runs: the lines of the drop, for its card (fixing_layout.py)."""

    x: float
    y: float
    count: int = 1
    conduit: bool = False
    runs: tuple[str, ...] = ()


@dataclass(frozen=True)
class CableView:
    """A cable along the wall (decision 2026-11-12): line `run` of `group` at x, from height y0
    to y1, mm — from the route plane (ceiling or floor) down or up to its point, panel or box.
    With x1 it goes from (x, y0) to (x1, y1): horizontal (y0 = y1), the turn past an opening,
    and radius is its bend radius on the cable axis, mm (turn_radii; None for a cable without
    sizes: low voltage, LED); or at 45°, the entry into a wall light (no radius).
    lane: the first line of the conduit it shares there (conduit_lanes), empty when alone: the
    cables of one conduit are drawn as one line (decision 2026-12-15)."""

    run: str
    group: str
    x: float
    y0: float
    y1: float
    x1: float | None = None
    radius: float | None = None
    lane: str = ""

    @property
    def line(self) -> str:
        """What it is drawn as: its conduit, or itself."""
        return self.lane or self.run


@dataclass(frozen=True)
class BoardView:
    name: str
    x: float  # centre
    y: float  # centre
    width: float
    height: float


@dataclass(frozen=True)
class WaterView:
    """Water outlet or drain on the wall, computed by plumbing (plumbing/rows.water_views):
    x from the wall start, y is the axis from the floor, mm; number is the fixture number on the
    "Plumbing" sheet."""

    fixture: str
    number: int
    kind: str  # cold | hot | sewer
    x: float
    y: float
    d: int  # Ø, mm
    assumed: bool  # typical height
    names: dict[str, str] = field(default_factory=dict)  # fixture in words: ru, uk


WaterMap = Mapping[tuple[str, str], Sequence[WaterView]]  # (room, wall) → supplies
_View = TypeVar(
    "_View", OpeningView, PointView, BoxView, ChaseView, FixingView, CableView, BoardView, WaterView
)


@dataclass(frozen=True)
class WallElevation:
    room: str
    room_name: str
    wall: str
    index: int  # wall number in the walk, from 1
    length: float
    height: float  # ceiling height
    height_assumed: bool
    openings: tuple[OpeningView, ...] = ()
    points: tuple[PointView, ...] = ()
    boxes: tuple[BoxView, ...] = ()
    chases: tuple[ChaseView, ...] = ()
    board: BoardView | None = None
    behind: tuple[tuple[str, str | None], ...] = ()  # behind the wall: (room, its wall code)
    back: tuple[PointView, ...] = ()  # outlets on the far side of the wall (x from this side)
    water: tuple[WaterView, ...] = ()  # plumbing water outlets and drains
    name: WallName | None = None  # code and description (model/wall_names.py)
    fixings: tuple[FixingView, ...] = ()  # fixings on the cable drops (decision 2026-11-11)
    cables: tuple[CableView, ...] = ()  # the cables along the wall (decision 2026-11-12)
    # Walls of the surface in walk order (decision 2026-11-17): neighbours with no corner between
    # them (turn 180) are one plane, one elevation; x runs from the start of the first one
    parts: tuple[str, ...] = ()

    @property
    def title(self) -> str:
        """ "Спальня — 1.C · Кабинет за стеной, дверь": room, then the wall for people."""
        return f"{self.room_name} — {self.name.full if self.name else self.wall}"

    @property
    def key(self) -> str:
        return f"{self.room}.{self.wall}"

    @property
    def top(self) -> float:
        """Top of the drawing: the ceiling or, if something is above the ceiling (bad data or a
        wrong
        ceiling), that spot with a margin."""
        tops = [p.y + 100.0 for p in self.points] + [b.y + b.size / 2 for b in self.boxes]
        tops += [w.y + 100.0 for w in self.water]
        if self.board is not None:
            tops.append(self.board.y + self.board.height / 2)
        return max([self.height, *tops])

    @property
    def electrical(self) -> bool:
        """Something electrical on the wall: points, panel, boxes, chases, cables or fixings."""
        return bool(
            self.points
            or self.boxes
            or self.chases
            or self.cables
            or self.fixings
            or self.board is not None
        )

    def above_ceiling(self) -> list[str]:
        """Ids of points above the ceiling."""
        return [p.id for p in self.points if p.y > self.height]

    def heights(self) -> list[float]:
        """Heights from the floor for dimensions: points, panel, boxes (unique, ascending)."""
        ys = {round(p.y) for p in self.points} | {round(b.y) for b in self.boxes}
        ys |= {round(w.y) for w in self.water}
        if self.board is not None:
            ys.add(round(self.board.y))
        return sorted(float(y) for y in ys)

    def offsets(self) -> list[float]:
        """Offsets from the wall start: points, panel, boxes (unique, ascending)."""
        xs = {round(p.x) for p in self.points} | {round(b.x) for b in self.boxes}
        xs |= {round(w.x) for w in self.water}
        if self.board is not None:
            xs.add(round(self.board.x))
        return sorted(float(x) for x in xs)


def electrical_walls(walls: Sequence[WallElevation]) -> list[WallElevation]:
    """Walls of the electrical elevations (decision 2026-11-18): only those with something
    electrical, without the plumbing (it has its own elevations)."""
    return [replace(e, water=()) for e in walls if e.electrical]


def plumbing_walls(walls: Sequence[WallElevation]) -> list[WallElevation]:
    """Walls of the plumbing elevations (decision 2026-11-18): only those with water outlets or
    drains, without the electrical items (points, panel, boxes, chases, cables, fixings and the
    outlets of the far side)."""
    return [
        replace(e, points=(), boxes=(), chases=(), board=None, back=(), fixings=(), cables=())
        for e in walls
        if e.water
    ]


def behind_text(e: WallElevation, language: Language) -> str:
    """What is behind the wall, in words: "Спальня (1.B); Балкон" or "вне квартиры"."""
    names = [f"{room} ({code})" if code is not None else room for room, code in e.behind]
    return "; ".join(names) if names else tr("elev_outside", language)  # names may contain commas


def moved(view: _View, dx: float) -> _View:
    """A view of a wall part moved along the surface by dx, mm."""
    if dx == 0:
        return view
    fields = ("x0", "x1") if isinstance(view, OpeningView) else ("x", "x1")
    moved: dict[str, Any] = {}
    for name in fields:
        x = getattr(view, name, None)
        if x is not None:
            moved[name] = x + dx
    return replace(view, **moved)
