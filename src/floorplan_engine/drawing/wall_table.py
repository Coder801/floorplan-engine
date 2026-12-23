"""The table of points beside a wall elevation: the frames on the view carry
only their numbers, what they are is here, so the installer marks the wall by the table.

A row per point of the wall, left to right (then bottom to top): № (as on the electrical sheet),
what it is (electrical/point_numbers.point_name: "Розетка 2-постовая: тумба"), from the corner
(mm from the left corner of the elevation to the point's axis — the middle of its own posts in a
shared frame, wall_dims.axis_x; the dimension chain stops once at the frame's middle), the height
(mm from the clean floor to the axis), the group and the cable of the line coming into the point
("3×2,5", wiring_marks.cable_text). A point without a line has "—".

What the drawing of a wall needs from the model and the wiring beside the elevation itself — the
marks of the lines, their kinds and the rows of the points — is WallLinks (wall_links).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from floorplan_engine.drawing.layers import TEXT_DIM_MM, text_width
from floorplan_engine.drawing.tables import CELL_PAD, TEXT_GAP, Column, Table
from floorplan_engine.drawing.wall_dims import axis_x
from floorplan_engine.drawing.wire_style import run_family
from floorplan_engine.drawing.wiring_marks import cable_text, mark_text
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.elevation_views import WallElevation
from floorplan_engine.electrical.point_numbers import point_name
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.schema import Electrical
from floorplan_engine.model.texts import Language, tr

ROW_H = 5.5  # table rows, sheet mm
NONE = "—"


@dataclass(frozen=True)
class PointInfo:
    """A point in words for the table: what it is, its group, the cable of its line."""

    what: str
    group: str
    cable: str


@dataclass(frozen=True)
class WallLinks:
    """What a wall elevation draws beside its own data: the mark of each line ("QF3 3×1,5"), its
    kind (wire_style.run_family), the lines in the screed and each point in words."""

    marks: Mapping[str, str] = field(default_factory=dict)
    families: Mapping[str, str] = field(default_factory=dict)
    floor: frozenset[str] = frozenset()
    points: Mapping[str, PointInfo] = field(default_factory=dict)


def wall_links(elec: Electrical, wiring: Wiring | None, language: Language) -> WallLinks:
    """The links of every wall of the project."""
    feeds = {r.target: r for r in wiring.runs} if wiring is not None else {}
    points = {
        p.id: PointInfo(
            point_name(p, language),
            p.group or NONE,
            cable_text(feeds[p.id].mark) if p.id in feeds else NONE,
        )
        for p in elec.points
    }
    if wiring is None:
        return WallLinks(points=points)
    families = group_families(elec)
    return WallLinks(
        {r.id: mark_text(r) for r in wiring.runs},
        {r.id: run_family(r, families) for r in wiring.runs},
        frozenset(r.id for r in wiring.runs if r.route == "floor"),
        points,
    )


@dataclass(frozen=True)
class PointRow:
    number: int
    what: str
    x: float  # mm from the left corner to the axis
    y: float  # mm from the clean floor to the axis
    group: str
    cable: str


def point_rows(e: WallElevation, links: WallLinks) -> list[PointRow]:
    """The points of the wall left to right, then bottom to top."""
    rows = []
    for p in e.points:
        info = links.points.get(p.id, PointInfo(NONE, NONE, NONE))
        rows.append(PointRow(p.number, info.what, axis_x(p.x, p.slot), p.y, info.group,
                             info.cable))  # fmt: skip
    return sorted(rows, key=lambda r: (round(r.x), round(r.y), r.number))


def points_table(e: WallElevation, links: WallLinks, language: Language) -> Table | None:
    """The table "Точки — Спальня, стена 8.B"; None without points."""
    rows = point_rows(e, links)
    if not rows:
        return None
    cells = tuple(
        (str(r.number), r.what, f"{r.x:.0f}", f"{r.y:.0f}", r.group, r.cable) for r in rows
    )
    titles = tuple(
        tr(k, language)
        for k in ("wall_no", "wall_what", "wall_from", "wall_height", "wall_group", "wall_cable")
    )
    columns = tuple(
        Column(t, _width([t, *(c[k] for c in cells)]), "left" if k == 1 else "center")
        for k, t in enumerate(titles)
    )
    code = e.name.code if e.name is not None else e.wall
    title = tr("wall_points_title", language, room=e.room_name, code=code)
    return Table(title, columns, cells, row_h=ROW_H)


def _width(texts: Sequence[str]) -> float:
    """A column as wide as its longest text; a two-line header counts by its longest line."""
    return max(text_width(part, TEXT_DIM_MM) for t in texts for part in t.split("\n")) + (
        2 * CELL_PAD + TEXT_GAP
    )
