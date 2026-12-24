"""What the viewer highlights and edits on a page of the .epd artifact, by object key "type:id"
(the same keys as the cards, objects.py): wall areas and floor outlines for clicks and hover on
the plan, chains of keys lit together on click (plan, lighting and wiring sheets), group members
on the wiring sheet and the editable handles of its lines and boxes.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import shapely
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.dimensions import facing_walls, mirrored_wall
from floorplan_engine.drawing.walls import wall_areas, wall_pieces
from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.boxes import BOX_CLEARANCE, box_wall
from floorplan_engine.electrical.led_supply import strip_owner
from floorplan_engine.electrical.routing import opening_strip
from floorplan_engine.electrical.switch_links import SwitchLink, switch_links
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, Vec, room_geometries
from floorplan_engine.model.schema import Electrical, Opening, Plan
from floorplan_engine.model.zones import plan_floors, room_floors

Point = tuple[float, float]

SOURCES = frozenset({"board", "media"})  # line sources that are not boxes: panel and cabinet


def plan_areas(plan: Plan, contours: dict[str, Contour]) -> dict[str, list[list[Point]]]:
    """Wall areas for clicks on the plan sheet: wall key → outer rings and holes, mm of the model.
    Hatching is thin strokes, a click must land anywhere on the wall."""
    out: dict[str, list[list[Point]]] = {}
    for tag, area in wall_areas(room_geometries(plan, contours)).items():
        polys = [p for p in shapely.get_parts(area) if isinstance(p, Polygon)]
        rings = [ring for p in polys for ring in (p.exterior, *p.interiors)]
        out[f"wall:{tag}"] = [[(x, y) for x, y in ring.coords] for ring in rings]
    return out


def plan_floor_rings(plan: Plan, contours: dict[str, Contour]) -> dict[str, list[list[Point]]]:
    """Floors for the hover highlight on the plan sheet: floor key (a room,
    or a zone of an open-plan room, zones.plan_floors) → its outline, mm of the model. The viewer
    fills the floor under the cursor; walls are not highlighted."""
    return {f.key: [[(v.x, v.y) for v in f.vertices]] for f in plan_floors(plan, contours)}


def _covering_wall(geoms: Sequence[RoomGeometry]) -> dict[str, str]:
    """Walls without their own area on the plan → the wall that covers them: the top of a pylon
    is drawn as part of the thick wall next to it."""
    areas = wall_areas(geoms)
    bodies: dict[str, list[BaseGeometry]] = {}
    for g in geoms:
        for piece in wall_pieces(g):
            bodies.setdefault(piece.tag, []).append(piece.body)
    out: dict[str, str] = {}
    for tag, parts in bodies.items():
        if tag in areas:
            continue
        body = shapely.unary_union(parts)
        shares = {t: a.intersection(body).area for t, a in areas.items()}
        best = max(sorted(shares), key=lambda t: shares[t], default=None)
        if best is not None and shares[best] > 0:
            out[tag] = best
    return out


def plan_chains(plan: Plan, contours: dict[str, Contour]) -> dict[str, list[str]]:
    """What to highlight on click on the plan sheet: a wall or its dimensions — the wall, its
    openings, the dimensions with them and the other side of the partition (also one that differs
    in length or openings, `facing_walls`), with the walls it covers; an opening — both of its
    sides (a door in one room, an opening in the neighbour) and their dimensions, which are drawn
    on one side only; a room — all of that for its walls."""
    geoms = room_geometries(plan, contours)
    strips = [(g.room.id, op, opening_strip(g, op)) for g in geoms for op in g.room.openings]

    def opening_keys(room: str, opening: Opening, strip: Polygon) -> list[str]:
        sides = [
            (r, op)
            for r, op, s in strips
            if op is opening or s.intersection(strip).area > 0.5 * min(s.area, strip.area)
        ]
        return [
            *(f"opening:{op.id}" for _, op in sides),
            *(f"dimension:{r}.{op.wall}" for r, op in sides),
        ]

    walls: dict[str, list[str]] = {}
    for g in geoms:
        for seg in g.contour.segments:
            tag = f"{g.room.id}.{seg.id}"
            chain = [f"wall:{tag}", f"dimension:{tag}"]
            for other in geoms:
                mirror = mirrored_wall(g, seg, other) if other is not g else None
                sides = [mirror] if mirror is not None else []
                if other is not g:
                    sides += [o for o in facing_walls(g, seg, other) if o is not mirror]
                for side in sides:
                    chain += [f"wall:{other.room.id}.{side.id}"]
                    chain += [f"dimension:{other.room.id}.{side.id}"]
            for r, op, strip in strips:
                if r == g.room.id and op.wall == seg.id:
                    chain += opening_keys(r, op, strip)
            walls[tag] = chain
    covered = _covering_wall(geoms)
    for tag, owner in covered.items():
        walls[owner] = walls[owner] + walls[tag]
    for tag, owner in covered.items():
        walls[tag] = walls[owner]
    out: dict[str, list[str]] = {}
    for tag, chain in walls.items():
        out[f"wall:{tag}"] = out[f"dimension:{tag}"] = list(dict.fromkeys(chain))
    for g in geoms:
        for floor in room_floors(g.room, g.contour):  # a room, or each zone with its walls
            tags = [f"{g.room.id}.{w}" for w in floor.walls]
            keys = [floor.key, *(k for tag in tags for k in walls[tag])]
            out[floor.key] = list(dict.fromkeys(keys))
    for r, op, strip in strips:
        out[f"opening:{op.id}"] = list(dict.fromkeys(opening_keys(r, op, strip)))
    return out


def light_chains(elec: Electrical, plan: Plan | None) -> dict[str, list[str]]:
    """What to highlight on click on the lighting sheet: the whole switch bundle. Switches that
    share a light (pass switches of one light) are one bundle: the switches, their links to the
    lights (switch_link), the links between the lights (light_set, keyed as the sheet draws them)
    and the lights. Every key of a bundle maps to all of it, the switches first: a link has no card
    of its own, the hint shows the switch. A strip also lights the LED output that feeds it."""
    links = [lk for lk in switch_links(elec, plan) if lk.targets]
    strips = {s.id for s in elec.led_strips}
    parent = {lk.switch: lk.switch for lk in links}

    def root(k: str) -> str:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    owner: dict[str, str] = {}  # light → a switch of it
    for lk in links:
        for t in lk.targets:
            if t in owner:
                parent[root(lk.switch)] = root(owner[t])
            else:
                owner[t] = lk.switch
    bundles: dict[str, list[SwitchLink]] = {}
    for lk in links:
        bundles.setdefault(root(lk.switch), []).append(lk)
    out: dict[str, list[str]] = {}
    for group in bundles.values():
        switches = sorted(lk.switch for lk in group)
        sets = sorted({",".join(sorted(lk.targets)) for lk in group if len(lk.targets) > 1})
        lights = sorted({t for lk in group for t in lk.targets})
        keys = [
            *(f"point:{s}" for s in switches),
            *(f"switch_link:{s}" for s in switches),
            *(f"light_set:{s}" for s in sets),
            *(f"led_strip:{t}" if t in strips else f"point:{t}" for t in lights),
        ]
        for k in keys:
            out[k] = keys
    # A strip (docs/led.md): its switch bundle, the output that feeds it and
    # the strip; the group is in the card (the lighting sheet has no group object)
    for sid, output in strip_owner(elec).items():
        key = f"led_strip:{sid}"
        bundle = out.get(key) or out.get(f"point:{output.id}") or []
        out[key] = list(dict.fromkeys([*bundle, f"point:{output.id}", key]))
    return out


def line_chains(wiring: Wiring) -> dict[str, list[str]]:
    """What to highlight on click on the wiring sheet: object → its own line. A line or a point
    lights the line to the point and the way up to the panel (or the cabinet) through every node it
    passes: boxes, and points of a daisy chain. Other branches of those nodes and whatever the
    point feeds further stay dim (2026-12-20: no branches across). A box lights the same way up
    plus its own lines to the next nodes; a cable pass lights itself and every line through it.
    The first key is the object's own line (a point gets the card of the line to it)."""
    boxes = {b.id for b in wiring.boxes}

    def node(end: str) -> str:
        return f"box:{end}" if end in boxes else f"point:{end}"

    feed = {r.target: r for r in wiring.runs}
    children: dict[str, list[Run]] = {}
    for r in wiring.runs:
        children.setdefault(r.source, []).append(r)

    def up(end: str) -> list[str]:
        keys = [node(end)]
        seen = {end}
        while end in feed:
            r = feed[end]
            keys.append(f"wire:{r.id}")
            if r.source in SOURCES or r.source in seen:
                break
            end = r.source
            seen.add(end)
            keys.append(node(end))
        return keys

    def line(end: str) -> list[str]:
        own = [f"wire:{feed[end].id}"] if end in feed else []
        return list(dict.fromkeys([*own, *up(end)]))

    out: dict[str, list[str]] = {}
    for b in wiring.boxes:
        kids = [k for r in children.get(b.id, []) for k in (f"wire:{r.id}", node(r.target))]
        out[f"box:{b.id}"] = list(dict.fromkeys([node(b.id), *line(b.id), *kids]))
    for r in wiring.runs:
        chain = line(r.target)
        out[f"wire:{r.id}"] = chain
        if r.target not in boxes:
            out[node(r.target)] = chain
    for h in wiring.holes:  # a cable pass: itself and the lines through it
        out[f"pass:{h.key}"] = [f"pass:{h.key}", *(f"wire:{rid}" for rid in h.runs)]
    return out


def line_groups(wiring: Wiring) -> dict[str, list[str]]:
    """Members of each group on the wiring sheet, for highlighting neighbours of the selected line:
    its lines, boxes and points."""
    out: dict[str, list[str]] = {}
    for b in wiring.boxes:
        out.setdefault(b.group, []).append(f"box:{b.id}")
    for r in wiring.runs:
        keys = out.setdefault(r.group, [])
        keys.append(f"wire:{r.id}")
        if not r.target.startswith("box_"):
            keys.append(f"point:{r.target}")
    return out


def _xy(v: Vec) -> list[float]:
    return [round(v.x, 1), round(v.y, 1)]


def wiring_handles(plan: Plan, contours: dict[str, Contour], wiring: Wiring) -> dict[str, Any]:
    """What can be edited on the wiring sheet (the `edit` key of an .epd page), model mm: line
    routes (source to target) and how they are drawn, shifted into the bundle lane (lane, same
    vertices; what is edited is what the sheet shows), and boxes: spot, direction into the room,
    square side and the wall segment the box can move along (none on the ceiling). manual means
    the wiring.yaml edit was applied. Loads and the panel do not move.
    Call at the sheet scale (scale.drawing_scale) so lanes match the drawing."""
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    lanes, _ = lay_out(wiring)
    wires = {
        r.id: {
            "from": r.source,
            "to": r.target,
            "path": [_xy(v) for v in r.path],
            "lane": [_xy(v) for v in lane],
            "manual": f"wire:{r.id}" in wiring.edited,
        }
        for r, lane in zip(wiring.runs, lanes, strict=True)
    }
    boxes: dict[str, Any] = {}
    for b in wiring.boxes:
        a = b.anchor
        seg = box_wall(geoms[b.room], a)
        span = (
            [_xy(seg.point_at(BOX_CLEARANCE)), _xy(seg.point_at(seg.length - BOX_CLEARANCE))]
            if seg is not None and seg.length >= 2 * BOX_CLEARANCE
            else None
        )
        boxes[b.id] = {
            "room": b.room,
            "group": b.group,
            "label": b.label,
            "at": _xy(a.pos),
            "inward": None if a.inward is None else [round(a.inward.x, 6), round(a.inward.y, 6)],
            "size": round(a.depth, 1),
            "span": span,
            "manual": f"box:{b.id}" in wiring.edited,
        }
    return {"wires": wires, "boxes": boxes}
