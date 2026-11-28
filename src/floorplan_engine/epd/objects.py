"""Project object cards for hints in the viewer: a title and "what: value" rows.

The key is the same "type:id" as in the primitive XDATA (ids.py) and the `o` key of the .epd
artifact. Everything comes from the model and the wiring calculation (wiring.py), in the
project language; nothing is written to the DXF.
A wiring line is named by meaning, "QF4: К3 → Розетка, Кухня", not by wire_n.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import shapely
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.dimensions import facing_walls, mirrored_wall
from floorplan_engine.drawing.floor_heating import zone_label
from floorplan_engine.drawing.furniture import furniture_label
from floorplan_engine.drawing.plan import wall_areas, wall_pieces
from floorplan_engine.drawing.wiring import lay_out
from floorplan_engine.electrical.anchors import symbol_key
from floorplan_engine.electrical.box_joints import box_joints
from floorplan_engine.electrical.boxes import BOX_CLEARANCE, BOX_TITLES, box_wall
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
from floorplan_engine.electrical.panel import BoardPanel, build_panel
from floorplan_engine.electrical.panel_text import amps, kw
from floorplan_engine.electrical.point_numbers import BLOCK_TYPES, block_name, number_points
from floorplan_engine.electrical.routing import opening_strip
from floorplan_engine.electrical.splices import DEFAULT_SPLICE, Splice, back_box_joints, splice_cell
from floorplan_engine.electrical.switch_links import SwitchLink, switch_links
from floorplan_engine.electrical.wiring import RESERVE
from floorplan_engine.electrical.wiring_model import (
    BOX_ABOVE_FLOOR,
    BOX_BELOW_CEILING,
    Run,
    Wiring,
    line_starts,
)
from floorplan_engine.epd.box_card import box_card, splice_card
from floorplan_engine.model.furniture import Furniture
from floorplan_engine.model.geometry import Contour, RoomGeometry, Vec, room_geometries
from floorplan_engine.model.schema import (
    Electrical,
    ElectricalPoint,
    Opening,
    OpeningType,
    Plan,
    PointType,
)
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.model.wall_names import wall_names
from floorplan_engine.model.zones import plan_floors, point_places, room_floors

Point = tuple[float, float]

TEXT: dict[str, dict[str, str]] = {
    "group": {"ru": "Автомат (группа)", "uk": "Автомат (група)"},
    "cable": {"ru": "Кабель", "uk": "Кабель"},
    "assumed": {"ru": "{mark} — допущение", "uk": "{mark} — припущення"},
    "from": {"ru": "Откуда", "uk": "Звідки"},
    "to": {"ru": "Куда", "uk": "Куди"},
    "route": {"ru": "Трасса", "uk": "Траса"},
    "ceiling": {"ru": "по потолку", "uk": "по стелі"},
    "floor": {"ru": "по полу, в стяжке", "uk": "по підлозі, у стяжці"},
    "length": {"ru": "Длина", "uk": "Довжина"},
    "size": {"ru": "Размер", "uk": "Розмір"},
    "ceiling_lines": {"ru": "Линий через помещение", "uk": "Ліній через приміщення"},
    "in_room": {"ru": "В этом помещении", "uk": "У цьому приміщенні"},
    "from_wall": {"ru": "от стены {wall}", "uk": "від стіни {wall}"},
    "from_edge_x": {"ru": "от левого края помещения", "uk": "від лівого краю приміщення"},
    "from_edge_y": {"ru": "от нижнего края помещения", "uk": "від нижнього краю приміщення"},
    "dim_spots": {"ru": "Мест на этом размере", "uk": "Місць на цьому розмірі"},
    "parts": {
        "ru": "{total} м: по плану {plan}, вертикаль {vert}, выпуски {ends}",
        "uk": "{total} м: по плану {plan}, вертикаль {vert}, випуски {ends}",
    },
    "with_reserve": {"ru": "С запасом {pct} %", "uk": "З запасом {pct} %"},
    "box": {"ru": "Коробка {label}", "uk": "Коробка {label}"},
    "box_where": {"ru": "коробка {label}, {room}", "uk": "коробка {label}, {room}"},
    "room": {"ru": "Помещение", "uk": "Приміщення"},
    "lines": {"ru": "Линий", "uk": "Ліній"},
    "box_lines": {"ru": "{n}: 1 от щита, {k} к точкам", "uk": "{n}: 1 від щита, {k} до точок"},
    "box_height": {"ru": "Высота", "uk": "Висота"},
    "box_size": {"ru": "Типоразмер", "uk": "Типорозмір"},
    "below_ceiling": {"ru": "{mm} мм ниже потолка", "uk": "{mm} мм нижче стелі"},
    "on_ceiling": {
        "ru": "на потолке, к центру помещения",
        "uk": "на стелі, ближче до центру приміщення",
    },
    "above_floor": {"ru": "{mm} мм от пола", "uk": "{mm} мм від підлоги"},
    "wet": {"ru": "Влажное помещение", "uk": "Вологе приміщення"},
    "ip44": {"ru": "коробка IP44", "uk": "коробка IP44"},
    "wall": {"ru": "Стена", "uk": "Стіна"},
    "offset": {"ru": "От начала стены", "uk": "Від початку стіни"},
    "height": {"ru": "Высота", "uk": "Висота"},
    "ceiling_point": {"ru": "на потолке", "uk": "на стелі"},
    "posts": {"ru": "Постов", "uk": "Постів"},
    "note": {"ru": "Примечание", "uk": "Примітка"},
    "feed": {"ru": "Питание", "uk": "Живлення"},
    "from_board": {"ru": "от щита {board}", "uk": "від щита {board}"},
    "no_group": {
        "ru": "группы нет — в расчёт проводки не входит",
        "uk": "групи немає — до розрахунку проводки не входить",
    },
    "groups": {"ru": "Автоматы", "uk": "Автомати"},
    "board_lines": {"ru": "Линий от щита", "uk": "Ліній від щита"},
    "area": {"ru": "Площадь", "uk": "Площа"},
    "ceiling_height": {"ru": "Высота потолка", "uk": "Висота стелі"},
    "default": {"ru": "{h} мм (допущение)", "uk": "{h} мм (припущення)"},
    "thickness": {"ru": "Толщина", "uk": "Товщина"},
    "kind": {"ru": "Тип", "uk": "Тип"},
    "bearing": {"ru": "несущая", "uk": "несуча"},
    "partition": {"ru": "перегородка", "uk": "перегородка"},
    "width": {"ru": "Ширина", "uk": "Ширина"},
    "sill": {"ru": "Подоконник", "uk": "Підвіконня"},
    "door": {"ru": "Дверь", "uk": "Двері"},
    "window": {"ru": "Окно", "uk": "Вікно"},
    "opening": {"ru": "Проём", "uk": "Проріз"},
    "dimension": {"ru": "Размеры стены {wall}", "uk": "Розміри стіни {wall}"},
    "about": {"ru": "Описание", "uk": "Опис"},
    "points": {"ru": "Точки", "uk": "Точки"},
    "splice": {"ru": "Соединение", "uk": "З'єднання"},
    "label": {"ru": "Подпись точек", "uk": "Підпис точок"},
    "led": {"ru": "LED-подсветка", "uk": "LED-підсвітка"},
    "board": {"ru": "Щит {name}", "uk": "Щит {name}"},
    "media": {"ru": "Слаботочный щит {name}", "uk": "Слабкострумовий щит {name}"},
    "media_lines": {"ru": "Линий от щита", "uk": "Ліній від щита"},
    "device": {"ru": "Аппарат", "uk": "Апарат"},
    "load": {"ru": "Нагрузка", "uk": "Навантаження"},
    "load_value": {"ru": "{p} кВт, {i} А", "uk": "{p} кВт, {i} А"},
    "load_assumed": {
        "ru": "{p} кВт, {i} А (мощность типовая — допущение)",
        "uk": "{p} кВт, {i} А (потужність типова — припущення)",
    },
    "consumer": {"ru": "{title} ×{n}, {room}", "uk": "{title} ×{n}, {room}"},
    "consumer_one": {"ru": "{title}, {room}", "uk": "{title}, {room}"},
    "watts": {"ru": "{w} Вт", "uk": "{w} Вт"},
    "more": {"ru": "ещё {n}", "uk": "ще {n}"},
    "warning": {"ru": "Внимание", "uk": "Увага"},
    "behind": {"ru": "За стеной", "uk": "За стіною"},
    "points_on_wall": {"ru": "Точек", "uk": "Точок"},
    "water_on_wall": {"ru": "Подводов воды и выпусков", "uk": "Підводів води і випусків"},
}
CARD_LOADS = 8  # loads shown on a device card; the rest as "N more"
# Points whose pinned hint draws the frame they stand in, even when alone in it (a floor heating
# thermostat too: a plate "t°" on its own or beside sockets)
FRAME_TYPES = (*BLOCK_TYPES, PointType.SWITCH, PointType.PASS_SWITCH, PointType.THERMOSTAT)


def text(key: str, language: Language, **values: object) -> str:
    return TEXT[key][language].format(**values)


@dataclass(frozen=True)
class ObjectInfo:
    title: str
    rows: tuple[tuple[str, str], ...]
    block: dict[str, object] | None = None  # socket block: its scheme and wall in a pinned hint
    # Short card for the simple interface mode: where a line runs, without group, cable and
    # lengths (wiring lines and boxes)
    brief: ObjectInfo | None = None
    # Junction box: where its cables come from and go to (box_card, decision 2026-11-17)
    box: dict[str, object] | None = None
    # Flush box of a chain point: its joints (box_card.splice_card, decision 2026-11-25)
    splice: dict[str, object] | None = None

    def as_dict(self) -> dict[str, object]:
        out: dict[str, object] = {"title": self.title, "rows": [list(r) for r in self.rows]}
        if self.block is not None:
            out["block"] = self.block
        if self.box is not None:
            out["box"] = self.box
        if self.splice is not None:
            out["splice"] = self.splice
        if self.brief is not None:
            out["brief"] = self.brief.as_dict()
        return out


def _mm(value: float) -> str:
    return f"{value:g} мм"


def _m(mm: float) -> str:
    return f"{mm / 1000:.1f}".replace(".", ",")


def _point_name(pt: ElectricalPoint, language: Language) -> str:
    return tr(f"symbol_{symbol_key(pt)}", language)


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
        else _mm(plan.ceiling_height)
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
                (text("length", lang), _mm(seg.length)),
                (text("about", lang), wname.text),
                (text("thickness", lang), _mm(seg.thickness)),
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
                (text("width", lang), _mm(op.width)),
            ]
            if op.height is not None:
                rows.append((text("height", lang), _mm(op.height)))
            if op.sill is not None:
                rows.append((text("sill", lang), _mm(op.sill)))
            out[f"opening:{op.id}"] = ObjectInfo(f"{text(name, lang)} {op.id}", tuple(rows))
    if elec is not None:
        out.update(_electrical(plan, elec, wiring, codes, splice))
        # Elevations: name (viewer pager and hint) and what is behind the wall
        for e in wall_elevations(plan, contours, elec, wiring, water=water):
            rows = [
                (text("length", lang), _mm(e.length)),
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
                    "items": [
                        {"type": q.type.value, "posts": q.posts, "own": q.id == pv.id} for q in same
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
                        here = (text("in_room", lang), f"{_m(ln.length)} м")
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


def device_cards(panel: BoardPanel, lang: Language) -> dict[str, ObjectInfo]:
    """Device cards of the "Panel" sheet: a group breaker gets the group's load, loads and weak
    spots."""
    groups = {g.group: g for g in panel.groups}
    out: dict[str, ObjectInfo] = {}
    for d in panel.devices:
        g = groups.get(d.group or "")
        if g is None:
            out[d.key] = ObjectInfo(f"{d.id} — {d.title}", ((text("device", lang), d.label),))
            continue
        key = "load_assumed" if g.assumed else "load_value"
        rows = [
            (text("device", lang), d.label),
            (
                text("cable", lang),
                text("assumed", lang, mark=g.cable) if g.cable_assumed else g.cable or "—",
            ),
            (text("load", lang), text(key, lang, p=kw(g.power), i=amps(g.current))),
        ]
        for ld in g.loads[:CARD_LOADS]:
            k = "consumer" if ld.count > 1 else "consumer_one"
            label = text(k, lang, title=ld.title, n=ld.count, room=ld.room)
            rows.append((label, text("watts", lang, w=f"{ld.power:g}")))
        if len(g.loads) > CARD_LOADS:
            rows.append(("…", text("more", lang, n=len(g.loads) - CARD_LOADS)))
        rows += [
            (text("warning", lang), w.text[lang]) for w in panel.warnings if w.group == g.group
        ]
        out[d.key] = ObjectInfo(f"{d.id}: {g.purpose}", tuple(rows))
    return out


def _electrical(
    plan: Plan,
    elec: Electrical,
    wiring: Wiring | None,
    codes: Mapping[tuple[str, str], str] | None = None,
    splice: Splice = DEFAULT_SPLICE,
) -> dict[str, ObjectInfo]:
    """Cards of electrical objects; codes are wall codes ("2.C") by (room, wall), else the id.
    A point whose flush box joins wires gets the row "Joint" and the key splice (splice_card)."""
    lang = plan.language

    def wall(room: str, wall_id: str | None) -> str:
        return (codes or {}).get((room, wall_id or ""), str(wall_id))

    rooms = {r.id: r.name for r in plan.rooms}
    points = {p.id: p for p in elec.points}
    places = point_places(plan, elec.points)  # a zone of an open-plan room, or the room
    board_name = elec.board.name if elec.board else "ЩР"
    names = {"board": board_name, "media": elec.media.name if elec.media else "ЩСС"}
    boxes = {b.id: b for b in wiring.boxes} if wiring else {}
    feeds = {r.target: r for r in wiring.runs} if wiring else {}
    out: dict[str, ObjectInfo] = {}

    def where(end: str) -> str:
        if end in names:
            return names[end]
        if end in boxes:
            b = boxes[end]
            return text("box_where", lang, label=b.label, room=rooms.get(b.room, b.room))
        pt = points[end]
        return f"{_point_name(pt, lang)}, {places[pt.id]}"

    def short(end: str) -> str:
        if end in names:
            return names[end]
        if end in boxes:
            return boxes[end].label
        pt = points[end]
        return f"{_point_name(pt, lang)}, {places[pt.id]}"

    # The title carries the point's number from the electrical sheet and the "Points" table, not
    # its model id (hall_socket_9): the id is a key for the files, a person does not need it
    numbers = number_points(plan, elec)
    joints = back_box_joints(wiring, elec) if wiring is not None else {}
    for pt in elec.points:
        rows = [(text("room", lang), places[pt.id])]
        if pt.ceiling is None:
            rows += [
                (text("wall", lang), wall(pt.room, pt.wall)),
                (text("offset", lang), _mm(pt.offset or 0)),
                (text("height", lang), _mm(pt.height or 0)),
            ]
        else:
            rows.append((text("height", lang), text("ceiling_point", lang)))
        if pt.count > 1:
            rows.append((text("posts", lang), str(pt.count)))
        if pt.note:
            rows.append((text("note", lang), pt.note))
        run = feeds.get(pt.id)
        if pt.group is None:
            rows.append((text("group", lang), text("no_group", lang)))
        else:
            rows.append((text("group", lang), pt.group))
        if run is not None:
            src = (
                text("from_board", lang, board=names[run.source])
                if run.source in names
                else where(run.source)
            )
            rows += [
                (text("feed", lang), src),
                (text("length", lang), f"{_m(run.length_mm)} м"),
            ]
        fb = joints.get(pt.id)
        card = None
        if fb is not None and wiring is not None:
            rows.append((text("splice", lang), splice_cell(fb, splice, lang)))
            card = splice_card(fb, splice, wiring, numbers, points, short)
        out[f"point:{pt.id}"] = ObjectInfo(
            f"{block_name(pt, lang)} · № {numbers[pt.id]}", tuple(rows), splice=card
        )

    if wiring is not None:
        # Joints by core in the boxes (box_joints, decision 2026-11-28): the same as the estimate
        box_wires = box_joints(wiring, elec, numbers)
        for run in wiring.runs:
            out[f"wire:{run.id}"] = _run_info(run, short, where, lang)
        for b in wiring.boxes:
            k = sum(1 for r in wiring.runs if r.source == b.id)
            if b.on_ceiling:
                height = text("on_ceiling", lang)
            elif b.route == "floor":
                height = text("above_floor", lang, mm=f"{BOX_ABOVE_FLOOR:g}")
            else:
                height = text("below_ceiling", lang, mm=f"{BOX_BELOW_CEILING:g}")
            rows = [
                (text("group", lang), b.group),
                (text("room", lang), rooms.get(b.room, b.room)),
                (text("lines", lang), text("box_lines", lang, n=k + 1, k=k)),
                (text("box_size", lang), BOX_TITLES.get(b.size, b.size)),
                (text("box_height", lang), height),
            ]
            if b.wet:
                rows.append((text("wet", lang), text("ip44", lang)))
            title = text("box", lang, label=b.label)
            brief = ObjectInfo(title, (rows[1], rows[4]))  # room and height
            card = box_card(b, wiring, numbers, points, short, box_wires.get(b.id))
            out[f"box:{b.id}"] = ObjectInfo(title, tuple(rows), brief=brief, box=card)

    if elec.board is not None:
        groups = sorted({r.group for r in wiring.runs}) if wiring else []
        rows = [
            (text("room", lang), rooms.get(elec.board.room, elec.board.room)),
            (text("wall", lang), wall(elec.board.room, elec.board.wall)),
            (text("height", lang), _mm(elec.board.height)),
        ]
        if wiring is not None:
            from_board = sum(1 for r in wiring.runs if r.source == "board")
            rows += [
                (text("groups", lang), ", ".join(groups)),
                (text("board_lines", lang), str(from_board)),
            ]
        out["board:board"] = ObjectInfo(text("board", lang, name=elec.board.name), tuple(rows))

    if elec.media is not None:
        m = elec.media
        rows = [
            (text("room", lang), rooms.get(m.room, m.room)),
            (text("wall", lang), wall(m.room, m.wall)),
            (text("height", lang), _mm(m.height)),
        ]
        if wiring is not None:
            from_media = sum(1 for r in wiring.runs if r.source == "media")
            rows.append((text("media_lines", lang), str(from_media)))
        out["board:media"] = ObjectInfo(text("media", lang, name=m.name), tuple(rows))

    for strip in elec.led_strips:
        strip_rows = (
            (text("room", lang), rooms.get(strip.room, strip.room)),
            (text("wall", lang), wall(strip.room, strip.wall)),
            (text("length", lang), _mm(strip.end - strip.start)),
        )
        out[f"led_strip:{strip.id}"] = ObjectInfo(f"{text('led', lang)} · {strip.id}", strip_rows)
    return out


def _run_info(
    run: Run, short: Callable[[str], str], where: Callable[[str], str], lang: Language
) -> ObjectInfo:
    route = text("floor" if run.route == "floor" else "ceiling", lang)
    mark = text("assumed", lang, mark=run.mark) if run.mark_assumed else run.mark
    parts = text(
        "parts",
        lang,
        total=_m(run.length_mm),
        plan=_m(run.plan_mm),
        vert=_m(run.vertical_mm),
        ends=_m(run.ends_mm),
    )
    rows = (
        (text("group", lang), run.group),
        (text("cable", lang), mark),
        (text("from", lang), where(run.source)),
        (text("to", lang), where(run.target)),
        (text("route", lang), route),
        (text("length", lang), parts),
        (
            text("with_reserve", lang, pct=round(RESERVE * 100)),
            f"{_m(run.length_mm * (1 + RESERVE))} м",
        ),
    )
    way = f"{short(run.source)} → {short(run.target)}"
    brief = ObjectInfo(way, (rows[2], rows[3], rows[4]))  # from, to, route
    return ObjectInfo(f"{run.group}: {way}", rows, brief=brief)


def wire_titles(plan: Plan, elec: Electrical, wiring: Wiring) -> dict[str, str]:
    """Meaningful line names for the log: line id → "QF4: К3 → Розетка…, Кухня"."""
    infos = _electrical(plan, elec, wiring)
    return {r.id: infos[f"wire:{r.id}"].title for r in wiring.runs}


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
    """Floors for the hover highlight on the plan sheet (decision 2026-11-11): floor key (a room,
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


SOURCES = frozenset({"board", "media"})  # line sources that are not boxes: panel and cabinet


def light_chains(elec: Electrical) -> dict[str, list[str]]:
    """What to highlight on click on the lighting sheet: the whole switch bundle. Switches that
    share a light (pass switches of one light) are one bundle: the switches, their links to the
    lights (switch_link), the links between the lights (light_set, keyed as the sheet draws them)
    and the lights. Every key of a bundle maps to all of it, the switches first: a link has no card
    of its own, the hint shows the switch."""
    links = [lk for lk in switch_links(elec) if lk.targets]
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
    return out


def line_chains(wiring: Wiring) -> dict[str, list[str]]:
    """What to highlight on click on the wiring sheet: object → its whole line.
    A panel → box line and the box itself: the box and all its lines to the points;
    a box → point line and the point: this branch, the box and the panel → box line;
    a daisy chain: all its lines and points."""
    feed = {r.target: r for r in wiring.runs if r.source == "board"}
    children: dict[str, list[str]] = {}
    for r in wiring.runs:
        if r.source not in SOURCES:
            children.setdefault(r.source, []).extend([f"wire:{r.id}", f"point:{r.target}"])
    out: dict[str, list[str]] = {}

    def whole_box(box: str) -> list[str]:
        up = [f"wire:{feed[box].id}"] if box in feed else []
        return [*up, f"box:{box}", *children.get(box, [])]

    for b in wiring.boxes:
        out[f"box:{b.id}"] = whole_box(b.id)
    for r in wiring.runs:
        if r.target.startswith("box_"):
            chain = whole_box(r.target)
        else:
            chain = [f"wire:{r.id}"]
            if r.source not in SOURCES:
                chain.append(f"box:{r.source}")
                if r.source in feed:
                    chain.append(f"wire:{feed[r.source].id}")
            chain.append(f"point:{r.target}")
            out[f"point:{r.target}"] = chain
        out[f"wire:{r.id}"] = chain
    boxes = {b.id for b in wiring.boxes}
    starts = line_starts(wiring.runs)
    chained = {starts[r.source] for r in wiring.runs if r.source in starts} - boxes
    loops: dict[str, list[Run]] = {}
    for r in wiring.runs:
        if starts[r.target] in chained:
            loops.setdefault(starts[r.target], []).append(r)
    for runs in loops.values():
        chain = [key for r in runs for key in (f"wire:{r.id}", f"point:{r.target}")]
        for key in chain:
            out[key] = chain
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
