"""Cards of electrical objects for viewer hints: points, wiring lines, junction boxes, the panel
and the low-voltage cabinet, LED strips (led_card.py), and the devices of the "Panel" sheet.

A wiring line is named by meaning, "QF4: К3 → Розетка, Кухня", not by wire_n; a point by its
number from the electrical sheet, not by its model id.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from floorplan_engine.electrical.anchors import symbol_key
from floorplan_engine.electrical.box_joints import box_joints
from floorplan_engine.electrical.boxes import BOX_TITLES
from floorplan_engine.electrical.mounting_fixings import fixing_spans
from floorplan_engine.electrical.mounting_norms import PRACTICE, MountingNorms, Surface
from floorplan_engine.electrical.panel import BoardPanel
from floorplan_engine.electrical.panel_text import amps, kw
from floorplan_engine.electrical.point_numbers import block_name, number_points
from floorplan_engine.electrical.splices import DEFAULT_SPLICE, Splice, back_box_joints, splice_cell
from floorplan_engine.electrical.wiring import RESERVE
from floorplan_engine.electrical.wiring_model import (
    BOX_ABOVE_FLOOR,
    BOX_BELOW_CEILING,
    Run,
    Wiring,
    cable_parts,
)
from floorplan_engine.epd.box_card import box_card, box_places, splice_card
from floorplan_engine.epd.led_card import strip_cards
from floorplan_engine.epd.object_info import ObjectInfo, metres, mm, text
from floorplan_engine.epd.pass_card import pass_cards
from floorplan_engine.model.geometry import Contour, room_geometries
from floorplan_engine.model.schema import Conduit, Electrical, ElectricalPoint, Plan
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.model.zones import point_places

CARD_LOADS = 8  # loads shown on a device card; the rest as "N more"


def _point_name(pt: ElectricalPoint, language: Language) -> str:
    return tr(f"symbol_{symbol_key(pt)}", language)


def electrical_cards(
    plan: Plan,
    elec: Electrical,
    wiring: Wiring | None,
    codes: Mapping[tuple[str, str], str] | None = None,
    splice: Splice = DEFAULT_SPLICE,
    contours: dict[str, Contour] | None = None,
) -> dict[str, ObjectInfo]:
    """Cards of electrical objects; codes are wall codes ("2.C") by (room, wall), else the id.
    A point whose flush box joins wires gets the row "Joint" and the key splice (splice_card);
    with contours a box card also says where the box stands (box_places)."""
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
                (text("offset", lang), mm(pt.offset or 0)),
                (text("height", lang), mm(pt.height or 0)),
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
                (text("length", lang), f"{metres(run.length_mm)} м"),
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
        # Joints by core in the boxes (box_joints): the same as the estimate
        box_wires = box_joints(wiring, elec, numbers)
        box_at = box_places(plan, contours, elec, wiring) if contours is not None else {}
        for run in wiring.runs:
            out[f"wire:{run.id}"] = _run_info(run, short, where, lang, elec.conduit_level)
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
            card = box_card(
                b, wiring, numbers, points, short, box_wires.get(b.id), box_at.get(b.id)
            )
            out[f"box:{b.id}"] = ObjectInfo(title, tuple(rows), brief=brief, box=card)
        if contours is not None:  # where a pass is needs the rooms
            geoms = room_geometries(plan, contours)
            out.update(pass_cards(plan, geoms, wiring, codes or {}, short))

    if elec.board is not None:
        groups = sorted({r.group for r in wiring.runs}) if wiring else []
        rows = [
            (text("room", lang), rooms.get(elec.board.room, elec.board.room)),
            (text("wall", lang), wall(elec.board.room, elec.board.wall)),
            (text("height", lang), mm(elec.board.height)),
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
            (text("height", lang), mm(m.height)),
        ]
        if wiring is not None:
            from_media = sum(1 for r in wiring.runs if r.source == "media")
            rows.append((text("media_lines", lang), str(from_media)))
        out["board:media"] = ObjectInfo(text("media", lang, name=m.name), tuple(rows))

    out.update(strip_cards(plan, elec, wiring, numbers, wall))  # LED strips (led_card.py)
    return out


def _run_info(
    run: Run,
    short: Callable[[str], str],
    where: Callable[[str], str],
    lang: Language,
    conduit: Conduit = "none",
) -> ObjectInfo:
    route = text("floor" if run.route == "floor" else "ceiling", lang)
    shown = " + ".join(cable_parts(run.mark))  # a line of several cables: each of them
    mark = text("assumed", lang, mark=shown) if run.mark_assumed else shown
    parts = text(
        "parts",
        lang,
        total=metres(run.length_mm),
        plan=metres(run.plan_mm),
        vert=metres(run.vertical_mm),
        ends=metres(run.ends_mm),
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
            f"{metres(run.length_mm * (1 + RESERVE))} м",
        ),
        (text("fixing", lang), fixing_text(run, conduit, lang)),
    )
    way = f"{short(run.source)} → {short(run.target)}"
    brief = ObjectInfo(way, (rows[2], rows[3], rows[4]))  # from, to, route
    return ObjectInfo(f"{run.group}: {way}", rows, brief=brief)


def fixing_text(run: Run, conduit: Conduit, lang: Language, norms: MountingNorms = PRACTICE) -> str:
    """What a line is fixed on, by surface (fixing_spans, as the rows and the estimate count): the
    plan part on the ceiling or floor, then the wall drops; in conduit a clip (its Ø: a
    conduit lines share may be wider, so the rows say it), bare cable a pad
    on the ceiling and a dowel clamp on a wall; with the step and the offset of the first one."""
    (plan_in, plane, plan_mm), *rises = fixing_spans(run, conduit)
    wall_mm = sum(mm for _, _, mm in rises) + run.jump_mm
    wall_in = rises[0][0]

    def one(in_conduit: bool, surface: Surface, place: str) -> str:
        step = f"{norms.step(surface, in_conduit):g}"
        if in_conduit:
            return text("fix_clip", lang, where=place, step=step)
        key = "fix_clamp" if surface == "wall" else "fix_pad"
        return text(key, lang, where=place, step=step)

    parts: list[str] = []
    if plan_mm > 0:
        parts.append(one(plan_in, plane, text(f"fix_plan_{plane}", lang)))
    if wall_mm > 0:
        parts.append(one(wall_in, "wall", text("fix_wall", lang)))
    parts.append(text("fix_offset", lang, o=f"{norms.offset:g}"))
    return "; ".join(parts)


def wire_titles(plan: Plan, elec: Electrical, wiring: Wiring) -> dict[str, str]:
    """Meaningful line names for the log: line id → "QF4: К3 → Розетка…, Кухня"."""
    infos = electrical_cards(plan, elec, wiring)
    return {r.id: infos[f"wire:{r.id}"].title for r in wiring.runs}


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
