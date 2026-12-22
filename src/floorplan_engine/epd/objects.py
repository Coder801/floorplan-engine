"""Project object cards for hints in the viewer: a title and "what: value" rows (ObjectInfo).

The key is the same "type:id" as in the primitive XDATA (ids.py) and the `o` key of the .epd
artifact. Everything comes from the model and the wiring calculation (wiring.py), in the
project language; nothing is written to the DXF. Rooms, walls, openings, elevations, ceilings,
floor heating zones and furniture are carded here, electrical objects in electrical_cards.py;
what is highlighted together on click is in highlights.py.
"""

from __future__ import annotations

from dataclasses import replace

from floorplan_engine.drawing.floor_heating import zone_label
from floorplan_engine.drawing.furniture import furniture_label
from floorplan_engine.electrical.ceilings import (
    CeilingView,
    box_key,
    ceiling_lines,
    ceiling_views,
    dimension_key,
    dimension_spots,
    lane_key,
)
from floorplan_engine.electrical.elevations import (
    PointView,
    WaterMap,
    behind_text,
    wall_elevations,
)
from floorplan_engine.electrical.floor_heating import heating_zones
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.point_numbers import BLOCK_TYPES
from floorplan_engine.electrical.splices import DEFAULT_SPLICE, Splice
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.epd.electrical_cards import device_cards, electrical_cards
from floorplan_engine.epd.object_info import ObjectInfo, metres, mm, text
from floorplan_engine.model.furniture import Furniture
from floorplan_engine.model.geometry import Contour
from floorplan_engine.model.schema import Electrical, OpeningType, Plan, PointType
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.model.wall_names import wall_names
from floorplan_engine.model.zones import room_floors

# Points whose pinned hint draws the frame they stand in, even when alone in it (a floor heating
# thermostat too: a plate "t°" on its own or beside sockets)
FRAME_TYPES = (
    *BLOCK_TYPES,
    PointType.SWITCH,
    PointType.PASS_SWITCH,
    PointType.CROSS_SWITCH,
    PointType.THERMOSTAT,
)


def describe_objects(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical | None = None,
    wiring: Wiring | None = None,
    water: WaterMap | None = None,
    furniture: Furniture | None = None,
    splice: Splice = DEFAULT_SPLICE,
) -> dict[str, ObjectInfo]:
    """Cards of all model objects by "type:id"; water is plumbing supplies by wall (for elevations,
    also walls that only have plumbing); furniture is furniture.yaml; splice is how the studio
    joins wires in flush boxes (its price list), for the joints on the point cards."""
    lang = plan.language
    out: dict[str, ObjectInfo] = {}
    if furniture is not None:
        out.update(furniture_cards(plan, furniture))
    names = wall_names(plan, contours)
    codes = {key: n.code for key, n in names.items()}
    height_assumed = "ceiling_height" not in plan.model_fields_set
    ceiling = (
        text("default", lang, h=f"{plan.ceiling_height:g}")
        if height_assumed
        else mm(plan.ceiling_height)
    )
    for room in plan.rooms:
        contour = contours[room.id]
        rows = [
            (text("area", lang), f"{contour.area_m2:.2f} м²".replace(".", ",")),
            (text("ceiling_height", lang), ceiling),
        ]
        if room.wet:
            rows.append((text("wet", lang), text("ip44", lang)))
        out[f"room:{room.id}"] = ObjectInfo(room.name, tuple(rows))
        for floor in room_floors(room, contour):
            if floor.key.startswith("zone:"):  # a zone of an open-plan room: its own card
                zone_rows = (
                    (text("area", lang), f"{floor.area_m2:.2f} м²".replace(".", ",")),
                    (text("room", lang), room.name),
                    *rows[1:],
                )
                out[floor.key] = ObjectInfo(floor.name, zone_rows)
        for seg in contour.segments:
            kind = text("bearing" if seg.bearing else "partition", lang)
            wname = names[(room.id, seg.id)]
            wall_rows = (
                (text("room", lang), room.name),
                (text("length", lang), mm(seg.length)),
                (text("about", lang), wname.text),
                (text("thickness", lang), mm(seg.thickness)),
                (text("kind", lang), kind),
            )
            title = f"{text('wall', lang)} {wname.code}"
            out[f"wall:{room.id}.{seg.id}"] = ObjectInfo(title, wall_rows)
            out[f"dimension:{room.id}.{seg.id}"] = ObjectInfo(
                text("dimension", lang, wall=wname.code), wall_rows[:2]
            )
        for op in room.openings:
            name = {OpeningType.DOOR: "door", OpeningType.WINDOW: "window"}.get(op.type, "opening")
            rows = [
                (text("room", lang), room.name),
                (text("wall", lang), codes[(room.id, op.wall)]),
                (text("width", lang), mm(op.width)),
            ]
            if op.height is not None:
                rows.append((text("height", lang), mm(op.height)))
            if op.sill is not None:
                rows.append((text("sill", lang), mm(op.sill)))
            out[f"opening:{op.id}"] = ObjectInfo(f"{text(name, lang)} {op.id}", tuple(rows))
    if elec is not None:
        out.update(electrical_cards(plan, elec, wiring, codes, splice, contours))
        # Elevations: name (viewer pager and hint) and what is behind the wall
        keys = {p.id: p.keys for p in elec.points}  # two-key switches on the frame illustration
        for e in wall_elevations(plan, contours, elec, wiring, water=water):
            rows = [
                (text("length", lang), mm(e.length)),
                (text("behind", lang), behind_text(e, lang)),
                (text("points_on_wall", lang), str(len(e.points))),
            ]
            if e.water:
                rows.append((text("water_on_wall", lang), str(len(e.water))))
            out[f"elevation:{e.key}"] = ObjectInfo(e.title, tuple(rows))
            # The whole frame in the hint of each of its points (decision 2026-11-13): sockets,
            # switches, internet and TV at one spot, left to right; own marks the point itself
            frames: dict[tuple[int, int], list[PointView]] = {}
            for pv in e.points:
                frames.setdefault((round(pv.x), round(pv.y)), []).append(pv)
            for pv in e.points:
                same = sorted(frames[(round(pv.x), round(pv.y))], key=lambda q: q.slot)
                if pv.type not in FRAME_TYPES and len(same) == 1:
                    continue
                block = {
                    "posts": sum(q.posts for q in same),
                    "x": round(pv.x),
                    "y": round(pv.y),
                    "wall": f"elevation:{e.key}",
                    "length": round(e.length),  # the wall, for the distance to its end
                    "items": [
                        {"type": q.type.value, "posts": q.posts, "own": q.id == pv.id}
                        | ({"keys": keys[q.id]} if keys.get(q.id, 1) > 1 else {})
                        for q in same
                    ],
                }
                out[f"point:{pv.id}"] = replace(out[f"point:{pv.id}"], block=block)
        out.update(heating_cards(plan, contours, elec))
        panel = build_panel(plan, elec)
        if panel is not None:
            out.update(device_cards(panel, lang))
        # Ceilings on the elevations sheets (decision 2026-11-12): "Спальня — потолок" in the pager
        if wiring is not None:
            for view in ceiling_views(plan, contours, elec, wiring):
                plane = mounting_text(f"plane_{view.plane}", lang)
                size = f"{view.size.x:.0f} × {view.size.y:.0f} мм"
                card = (
                    (text("size", lang), size),
                    (text("ceiling_lines", lang), str(len(view.runs))),
                )
                out[f"elevation:{view.room}.{view.plane}"] = ObjectInfo(
                    f"{view.room_name} — {plane}", card
                )
                out.update(_dimension_cards(view, wiring, lang))
                # A box on the view: the box card of the wiring sheet, with its scheme
                for b in view.boxes:
                    if f"box:{b.id}" in out:
                        out[box_key(view, b.id)] = out[f"box:{b.id}"]
                # A line on the view: the card of its wiring line plus its length in this room
                for ln in ceiling_lines(plan, elec, wiring, view):
                    line = out.get(f"wire:{ln.run}")
                    if line is not None:
                        here = (text("in_room", lang), f"{metres(ln.length)} м")
                        out[lane_key(view, ln.run)] = replace(line, rows=(*line.rows, here))
    return out


def heating_cards(
    plan: Plan, contours: dict[str, Contour], elec: Electrical
) -> dict[str, ObjectInfo]:
    """Floor heating zone cards ("heating:<id>", sheet "Floor heating"): area, section, power,
    pitch, cold lead, each value with its unit (the labels carry none: the card is read as a
    hint, not as a table); "*" — as in the zones table, not from the project; the fixtures cut
    out by their typical size are named as an assumption (the obstacles are real, not named)."""
    lang = plan.language
    out: dict[str, ObjectInfo] = {}
    for z in heating_zones(plan, contours, elec):
        rows = [
            *([(tr("fh_zone", lang), tr("fh_auto_value", lang))] if z.spec.auto else []),
            (tr("fh_card_area", lang), f"{z.area_m2:.1f} м²".replace(".", ",")),
            *(
                [(tr("fh_card_area_src", lang), f"{z.spec.area:g} м²".replace(".", ","))]
                if z.spec.area is not None
                else []
            ),
            (tr("fh_card_length", lang), f"{z.length:g} м{'*' if z.length_assumed else ''}"),
            (tr("fh_card_power", lang), f"{z.power:.0f} Вт*"),
            (tr("fh_card_density", lang), f"{z.real_density:.0f} Вт/м²"),
            (tr("fh_card_lead", lang), f"{z.lead_m:.1f} м".replace(".", ",")),
        ]
        if z.pitch is not None:
            rows.insert(len(rows) - 2, (tr("fh_card_pitch", lang), f"{z.pitch:.0f} мм"))
        if z.typical:
            rows.append((tr("fh_fixtures", lang), tr("fh_typical", lang, ids=", ".join(z.typical))))
        if z.furniture:
            rows.append((tr("fh_cut", lang), ", ".join(z.furniture)))
        out[f"heating:{z.spec.id}"] = ObjectInfo(f"{zone_label(z)} — {z.name}", tuple(rows))
    return out


def furniture_cards(plan: Plan, furniture: Furniture) -> dict[str, ObjectInfo]:
    """Furniture cards ("furniture:<id>", plan and floor heating sheets): what, room, size, how it
    stands and whether floor heating goes under it."""
    lang = plan.language
    rooms = {r.id: r.name for r in plan.rooms}
    out: dict[str, ObjectInfo] = {}
    for item in furniture.items:
        base = tr(f"furn_{item.resting.value}", lang)
        if item.base_assumed:
            base = tr("furn_assumed", lang, base=base)
        rows = [
            (tr("furn_room", lang), rooms.get(item.room, item.room)),
            (tr("furn_size", lang), f"{item.size[0]:g} × {item.size[1]:g} мм"),
            (tr("furn_base", lang), base),
            (
                tr("furn_heating", lang),
                tr("furn_no_heating" if item.solid else "furn_heating_ok", lang),
            ),
        ]
        if item.note:
            rows.append((tr("furn_note", lang), item.note))
        title = f"{furniture_label(item, lang).capitalize()} — {item.id}"
        out[f"furniture:{item.id}"] = ObjectInfo(title, tuple(rows))
    return out


def _dimension_cards(view: CeilingView, wiring: Wiring, lang: Language) -> dict[str, ObjectInfo]:
    """Ceiling scale values (decision 2026-11-12): "1450 мм от стены 1.A" and how many spots it
    measures; hovering one lights its leaders and spots."""
    out: dict[str, ObjectInfo] = {}
    lows, rights = dimension_spots(view, wiring)
    for axis, values, wall in (("x", lows, view.left), ("y", rights, view.bottom)):
        side = text("from_wall", lang, wall=wall) if wall else text(f"from_edge_{axis}", lang)
        for v, spots in values.items():
            rows = ((text("dim_spots", lang), str(len(spots))),) if spots else ()
            out[dimension_key(view, axis, v)] = ObjectInfo(f"{v:.0f} мм {side}", rows)
    return out


def page_objects(
    keys: set[str], infos: dict[str, ObjectInfo], language: Language
) -> dict[str, dict[str, object]]:
    """Cards of objects drawn on the page. A shared label of several points ("label:a,b") lists
    their names."""
    out: dict[str, dict[str, object]] = {}
    for key in sorted(keys):
        info = infos.get(key)
        if info is None and key.startswith("label:"):
            ids = key.removeprefix("label:").split(",")
            rows = tuple(
                (pid, infos[f"point:{pid}"].title) for pid in ids if f"point:{pid}" in infos
            )
            info = ObjectInfo(text("label", language), rows)
        if info is not None:
            out[key] = info.as_dict()
    return out
