"""Wall elevations (decision 2026-10-28, P1): what the installer does on each wall.

A wall is seen from inside the room: the wall start (in walk order) is on the left, the end on
the right (the walk is clockwise along the inner outline, so from inside the offset always
grows left to right); the floor is at the bottom, the ceiling at the top. On the wall:
openings, points (numbered as on the electrical sheet), panel, junction boxes, chases (drops
from the ceiling or rises from the floor) and the cable fixings on the drops (mounting.py; on
the drops, so they show without chases too). Only walls with points, a panel, boxes or chases.

A partition shared by two rooms has two elevations, one from each side (each from inside its
own room). To tell them apart, an elevation states what is behind the wall (behind): the
neighbouring room and the code of its wall on the other side (model/wall_names.py), or
"outside the flat". The neighbour's outlets on the far side (back) are shown in place, as seen
from this side: drill through or mount back to back.

No new calculations: points and panel come from the model, boxes and chases from wiring.py,
opening heights without data use the same assumptions as in 3D (scene3d).

The views are in elevation_views.py, what stands on each wall in elevation_items.py, the surfaces
of a room (walls of one plane, openings, what is behind) in elevation_surfaces.py; here the
elevations of the flat and their data for the viewer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from floorplan_engine.electrical.elevation_items import model_items, wiring_items
from floorplan_engine.electrical.elevation_surfaces import (
    Flat,
    bare_surface,
    flat_doors,
    surface_elevation,
)
from floorplan_engine.electrical.elevation_views import (
    BoxView,
    CableView,
    PointView,
    WallElevation,
    WaterMap,
    behind_text,
)
from floorplan_engine.electrical.point_numbers import number_points, point_name
from floorplan_engine.electrical.wiring_model import JunctionBox, Wiring
from floorplan_engine.model.geometry import Contour, room_geometries
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan, Room
from floorplan_engine.model.texts import Language
from floorplan_engine.model.wall_names import surface_names, surfaces

# Re-exported: drawing/ and epd/ import the views from here
__all__ = ["CableView", "PointView", "WallElevation", "WaterMap", "behind_text"]


def wall_elevations(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
    ceiling_default: float = 2700.0,
    water: WaterMap | None = None,
) -> list[WallElevation]:
    """Elevations of walls with electrical and plumbing items (water is fixture supplies by wall),
    by room and wall walk order."""
    ceiling = wiring.ceiling_height if wiring is not None else ceiling_default
    assumed = wiring.height_assumed if wiring is not None else True
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    flat = Flat(
        elec,
        geoms,
        surface_names(plan, contours),
        number_points(plan, elec),
        flat_doors(geoms),
        ceiling,
        assumed,
    )
    walls = model_items(elec, flat.numbers)
    if wiring is not None:
        wiring_items(walls, wiring, elec, geoms, ceiling)

    out: list[WallElevation] = []
    for room in plan.rooms:
        for chain in surfaces(room):
            e = surface_elevation(room, chain, walls, water or {}, flat)
            if e is not None:
                out.append(e)
    return out


@dataclass(frozen=True)
class _Links:
    """What the viewer shows on an elevation beside the geometry: the names of the points in the
    project language, the group colours and where the wiring line to a point or box comes from
    (the panel, the media panel, a box or the previous point of a chain)."""

    lang: Language
    points: Mapping[str, ElectricalPoint]
    boxes: Mapping[str, JunctionBox]
    board: str  # the panel name
    media: str | None  # the media panel name, if any
    feeds: Mapping[str, str]  # line target → its source
    colors: Mapping[str, int]  # group → colour

    def fed(self, target: str) -> str | None:
        """Where the line to target comes from, in words; None without a line."""
        src = self.feeds.get(target)
        if src is None:
            return None
        if src == "board":
            return self.board
        if src == "media" and self.media is not None:
            return self.media
        if src in self.boxes:
            return self.boxes[src].label
        return point_name(self.points[src], self.lang)

    def color(self, group: str | None) -> str | None:
        c = self.colors.get(group or "")
        return f"#{c:06x}" if c is not None else None


def _links(
    plan: Plan, elec: Electrical, wiring: Wiring | None, colors: Mapping[str, int]
) -> _Links:
    return _Links(
        plan.language,
        {p.id: p for p in elec.points},
        {b.id: b for b in wiring.boxes} if wiring is not None else {},
        elec.board.name if elec.board is not None else "board",
        elec.media.name if elec.media is not None else None,
        {r.target: r.source for r in wiring.runs} if wiring is not None else {},
        colors,
    )


def _r(v: float) -> float:
    return round(v, 1)


def _point_shape(p: PointView) -> dict[str, Any]:
    """Place and frame of a point: x, y, posts and, in a shared frame, its slot and the block."""
    return {
        "x": _r(p.x),
        "y": _r(p.y),
        "posts": p.posts,
        **({"slot": p.slot, "block": p.block} if p.block else {}),
    }


def _point_item(pv: PointView, links: _Links) -> dict[str, Any]:
    """A point of the wall with its sheet number, name, group and where its line comes from."""
    p = links.points[pv.id]
    return {
        "id": pv.id,
        "key": f"point:{pv.id}",
        "n": pv.number,
        "type": pv.type.value,
        "name": point_name(p, links.lang),
        **_point_shape(pv),
        "group": p.group,
        "color": links.color(p.group),
        "from": links.fed(pv.id),
    }


def _box_item(b: BoxView, links: _Links) -> dict[str, Any]:
    """A junction box with its group and where its line comes from."""
    group = links.boxes[b.id].group if b.id in links.boxes else None
    return {
        "id": b.id,
        "key": f"box:{b.id}",
        "label": b.label,
        "x": _r(b.x),
        "y": _r(b.y),
        "size": _r(b.size),
        "group": group,
        "color": links.color(group),
        "from": links.fed(b.id),
    }


def _cable_item(c: CableView, links: _Links) -> dict[str, Any]:
    """A cable along the wall, keyed as on the wiring sheet (wire:<run>), in its group colour."""
    return {
        "key": f"wire:{c.run}",
        "x": _r(c.x),
        "y0": _r(c.y0),
        "y1": _r(c.y1),
        **({"x1": _r(c.x1)} if c.x1 is not None else {}),
        **({"r": _r(c.radius)} if c.radius is not None else {}),
        **({"lane": f"wire:{c.lane}"} if c.lane else {}),
        "color": links.color(c.group),
    }


def _elevation_content(e: WallElevation, links: _Links) -> dict[str, Any]:
    """What is on the wall, as data: openings, chases, fixings, cables, boxes, points, water, the
    outlets of the far side and the panel. Object keys match the sheets (point:<id>, box:<id>,
    board:board)."""
    data: dict[str, Any] = {
        "key": f"elevation:{e.key}",
        "length": _r(e.length),
        "openings": [
            {
                "kind": o.kind,
                **({"hinge": o.hinge} if o.hinge else {}),
                "x0": _r(o.x0),
                "x1": _r(o.x1),
                "y0": _r(o.y0),
                "y1": _r(o.y1),
                "assumed": o.assumed,
            }
            for o in e.openings
        ],
        "chases": [
            {
                "x": _r(c.x),
                "y0": _r(c.y0),
                "y1": _r(c.y1),
                "wide": c.wide,
                "low": c.low,
                **({"x1": _r(c.x1)} if c.x1 is not None else {}),
            }
            for c in e.chases
        ],
        "fixings": [
            {"x": _r(f.x), "y": _r(f.y), **({"n": f.count} if f.count > 1 else {})}
            for f in e.fixings
        ],
        "cables": [_cable_item(c, links) for c in e.cables],
        "boxes": [_box_item(b, links) for b in e.boxes],
        "points": [_point_item(p, links) for p in e.points],
        "water": [
            {
                "fixture": v.fixture,
                "key": f"fixture:{v.fixture}",
                "name": v.names.get(links.lang, v.fixture),
                "n": v.number,
                "kind": v.kind,
                "x": _r(v.x),
                "y": _r(v.y),
                "d": v.d,
                "assumed": v.assumed,
            }
            for v in e.water
        ],
        "back": [
            {"id": p.id, "n": p.number, "type": p.type.value, **_point_shape(p)} for p in e.back
        ],
    }
    if e.board is not None:
        b = e.board
        data["board"] = {
            "key": "board:board",
            "name": b.name,
            "x": _r(b.x),
            "y": _r(b.y),
            "width": _r(b.width),
            "height": _r(b.height),
        }
    return data


def elevation_data(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
    colors: dict[str, int],
    water: WaterMap | None = None,
) -> list[dict[str, Any]]:
    """Elevations as data for their own view in the viewer (page key elevations, like the panel):
    wall, openings, chases, panel, boxes and points, with the electrical sheet number, name,
    group and the box the wiring line to the point comes from (link to the wiring sheet).
    Object keys match the sheets (point:<id>, box:<id>, board:board). Also the inner face on the
    plan (face: where to stand to see the wall, for a mini map) and the neighbouring walls at the
    corners (left, right: inner turn angle and what is on the neighbouring wall, for isometry)."""
    links = _links(plan, elec, wiring, colors)
    elevations = wall_elevations(plan, contours, elec, wiring, water=water)
    ceiling = elevations[0].height if elevations else 2700.0
    # Every wall of a surface leads to its elevation: a corner neighbour may be any part of it
    done = {
        (e.room, wall): _elevation_content(e, links)
        for e in elevations
        for wall in e.parts or (e.wall,)
    }
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    doors = flat_doors(geoms)

    def neighbour(room: Room, k: int, turn: float) -> dict[str, Any]:
        """Neighbouring surface at a corner (k is the walk index of its wall, from 0): the angle
        and what is on it, without the far side. A surface without electrical items has openings
        only."""
        k %= len(room.walls)
        side = done.get((room.id, room.walls[k].id))
        if side is None:
            side = _elevation_content(bare_surface(room, k, geoms[room.id], ceiling, doors), links)
        return {"turn": turn, **{key: v for key, v in side.items() if key != "back"}}

    out: list[dict[str, Any]] = []
    for e in elevations:
        room = next(x for x in plan.rooms if x.id == e.room)
        k = e.index - 1
        last = (k + max(len(e.parts), 1) - 1) % len(room.walls)
        segs = geoms[e.room].contour.segments
        start, end = segs[k].start, segs[last].end
        out.append(
            {
                **done[(e.room, e.wall)],
                "title": e.title,
                "behind": behind_text(e, plan.language),
                "height": _r(e.height),
                "height_assumed": e.height_assumed,
                "top": _r(e.top),
                # Inner face on the plan (model mm, like the 3D scene): the start is the left corner
                "face": [[_r(start.x), _r(start.y)], [_r(end.x), _r(end.y)]],
                # Corners to neighbouring surfaces: left to the previous in the walk, right to the
                # next
                "left": neighbour(room, k - 1, room.walls[k - 1].turn),
                "right": neighbour(room, last + 1, room.walls[last].turn),
            }
        )
    return out
