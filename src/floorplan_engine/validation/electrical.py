"""Electrical check (electrical.yaml): references to rooms and walls, anchoring points to walls
and heights (a point above the ceiling is a warning), frames of mechanisms too close to each
other (a warning), the panel, switch `controls`, a cross switch without its two pass switches,
groups spanning several rooms in standard and proper modes, LED (decision 2026-12-21,
led_supply.py; warnings): a strip longer than two feed lengths of its class, strips of different
voltage on one output, and with the supply at the strip an output above the largest supply and a
voltage drop over DROP_MAX (in the panel — weak spots of the panel, by the routed line). Floor
heating zones are checked in floor_heating.py."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from floorplan_engine.electrical.frames import BOX_HALF_MM, POST_PITCH_MM, close_frames
from floorplan_engine.electrical.led_supply import (
    DROP_MAX,
    led_line,
    long_strips,
    output_loads,
    strip_kind,
    strip_metres,
    strip_owner,
)
from floorplan_engine.electrical.low_links import is_low
from floorplan_engine.electrical.panel_text import text
from floorplan_engine.electrical.switch_links import pass_sets, switch_links
from floorplan_engine.model.geometry import Contour, Vec, point_in_polygon
from floorplan_engine.model.led_catalog import STRIP_CLASSES
from floorplan_engine.model.schema import (
    SWITCH_TYPES,
    SWITCHED_TYPES,
    Board,
    Electrical,
    ElectricalPoint,
    Plan,
    PointType,
)
from floorplan_engine.validation.floor_heating import check_floor_heating
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE, Issue, Severity
from floorplan_engine.validation.plan import duplicates, no_wall, opening_name

HEIGHT_MIN_MM = 0.0
HEIGHT_MAX_MM = 3000.0


def _check_height(value: float | None, path: str, file: str) -> list[Issue]:
    if value is None or HEIGHT_MIN_MM <= value <= HEIGHT_MAX_MM:
        return []
    return [
        Issue(
            file,
            path,
            f"высота {value:g} мм вне разумных пределов {HEIGHT_MIN_MM:g}–{HEIGHT_MAX_MM:g} мм",
        )
    ]


def _check_controls(elec: Electrical, file: str) -> list[Issue]:
    """A switch's controls refers to a light, an LED output, a fan output or a strip of the
    project."""
    lights = {p.id for p in elec.points if p.type in SWITCHED_TYPES}
    lights |= {s.id for s in elec.led_strips}
    return [
        Issue(
            file,
            f"points[{k}].controls[{j}]",
            f"«{ref}» — не светильник, не вывод LED, не вывод под вентиляцию и не лента проекта",
        )
        for k, pt in enumerate(elec.points)
        for j, ref in enumerate(pt.controls)
        if ref not in lights
    ]


def _check_cross(elec: Electrical, plan: Plan, file: str) -> list[Issue]:
    """A cross switch stands between the two pass switches of its light (decision 2026-12-18):
    its set (switch_links.pass_sets — by controls or assumed by group and room) has exactly two
    pass switches, otherwise the travellers have nowhere to go."""
    index = {p.id: k for k, p in enumerate(elec.points)}
    switches = [p for p in elec.points if p.type in SWITCH_TYPES]
    links = {lk.switch: list(lk.targets) for lk in switch_links(elec, plan)}
    on = {s.id: links.get(s.id, []) for s in switches}
    issues: list[Issue] = []
    for g in pass_sets(switches, on):
        passes = sum(s.type is PointType.PASS_SWITCH for s in g)
        if passes == 2:
            continue
        for c in (s for s in g if s.type is PointType.CROSS_SWITCH):
            k = index[c.id]
            field = "controls" if c.controls else "type"
            if not on[c.id]:
                why = "не включает ни одного света (нет controls и света его группы в помещении)"
            else:
                why = f"на его свете проходных выключателей {passes}, а нужно ровно два"
            issues.append(
                Issue(
                    file,
                    f"points[{k}].{field}",
                    f"перекрёстный выключатель {c.id} {why}: свет из трёх мест и больше — "
                    "проходной, перекрёстный (один или несколько), проходной на тот же свет "
                    "(controls или одна группа в помещении)",
                )
            )
    return issues


def _above_ceiling(elec: Electrical, plan: Plan, file: str) -> list[Issue]:
    """Wall point above the ceiling: either the point height or the ceiling height is wrong (a
    warning: on the wall elevation such a point shows above the ceiling line)."""
    ceiling = plan.ceiling_height
    default = "ceiling_height" not in plan.model_fields_set
    note = " (не задана в room.yaml — по умолчанию)" if default else ""
    return [
        Issue(
            file,
            f"points[{k}].height",
            f"точка {pt.id} на высоте {pt.height:g} мм — выше потолка {ceiling:g} мм{note}: "
            "уточните высоту точки или потолка",
            Severity.WARNING,
        )
        for k, pt in enumerate(elec.points)
        if pt.wall is not None and pt.height is not None and pt.height > ceiling
    ]


def _check_frames(elec: Electrical, file: str) -> list[Issue]:
    """Two frames of mechanisms on one wall at one height closer than two posts: their boxes
    overlap or a part of a post is left between them. Usually one frame written with two
    offsets: a symbol «socket ×2» in a row of symbols taken for the middle of its block (a
    warning on the right point's offset)."""
    index = {p.id: k for k, p in enumerate(elec.points)}
    out: list[Issue] = []
    for p, q, gap in close_frames(elec.points):
        how = (
            "коробки налезают друг на друга"
            if gap < 2 * BOX_HALF_MM
            else f"меньше двух постов ({2 * POST_PITCH_MM:g} мм) — похоже на одну рамку"
        )
        out.append(
            Issue(
                file,
                f"points[{index[q.id]}].offset",
                f"рамки {p.id} и {q.id} на стене {q.wall} ({q.room}, высота {q.height:g} мм): "
                f"между центрами ближайших постов {gap:g} мм — {how}. Если это одна рамка — "
                "дайте точкам общий offset (середина рамки): посты встанут подряд в порядке "
                "строк, слаботочка справа",
                Severity.WARNING,
            )
        )
    return out


def check_wall_anchor(
    plan: Plan, room_id: str, wall: str, offset: float, path: str, file: str
) -> list[Issue]:
    room = next((r for r in plan.rooms if r.id == room_id), None)
    if room is None:
        known = ", ".join(r.id for r in plan.rooms)
        return [Issue(file, f"{path}.room", f"комнаты «{room_id}» нет в room.yaml (есть: {known})")]
    index = room.wall_index(wall)
    if index is None:
        return [no_wall(room, wall, f"{path}.wall", file)]
    length = room.walls[index].length
    if offset > length:
        return [
            Issue(
                file,
                f"{path}.offset",
                f"offset {offset:g} мм за пределами стены {wall} длиной {length:g} мм",
            )
        ]
    issues: list[Issue] = []
    for op in room.openings:
        if op.wall == wall and op.offset < offset < op.offset + op.width:
            issues.append(
                Issue(
                    file,
                    f"{path}.offset",
                    f"точка попадает в {opening_name(op.type)} "
                    f"({op.offset:g}–{op.offset + op.width:g} мм на стене {wall})",
                    Severity.WARNING,
                )
            )
    return issues


def _check_point(
    plan: Plan, contours: dict[str, Contour], pt: ElectricalPoint, path: str, file: str
) -> list[Issue]:
    issues = _check_height(pt.height, f"{path}.height", file)
    if pt.wall is not None and pt.offset is not None:
        return issues + check_wall_anchor(plan, pt.room, pt.wall, pt.offset, path, file)
    room = next((r for r in plan.rooms if r.id == pt.room), None)
    if room is None:
        known = ", ".join(r.id for r in plan.rooms)
        return [
            *issues,
            Issue(file, f"{path}.room", f"комнаты «{pt.room}» нет в room.yaml (есть: {known})"),
        ]
    contour = contours.get(room.id)
    if pt.ceiling is not None and contour is not None and contour.is_closed():
        pos = Vec(*room.origin) + Vec(*pt.ceiling)
        if not point_in_polygon(pos, contour.vertices):
            issues.append(
                Issue(
                    file,
                    f"{path}.ceiling",
                    f"точка [{pt.ceiling[0]:g}, {pt.ceiling[1]:g}] (от origin комнаты) "
                    f"вне контура «{room.name}»",
                )
            )
    return issues


def _check_board_width(plan: Plan, board: Board, file: str, path: str = "board") -> list[Issue]:
    """The panel or the low-voltage cabinet (offset is its centre) fits entirely on the wall."""
    room = next((r for r in plan.rooms if r.id == board.room), None)
    index = room.wall_index(board.wall) if room is not None else None
    if room is None or index is None:
        return []
    length = room.walls[index].length
    lo, hi = board.offset - board.width / 2, board.offset + board.width / 2
    if lo < 0 or hi > length:
        return [
            Issue(
                file,
                path,
                f"щит шириной {board.width:g} мм с серединой на offset {board.offset:g} "
                f"занимает {lo:g}…{hi:g} мм и не помещается на стене {board.wall} "
                f"длиной {length:g} мм",
            )
        ]
    return []


def _check_board(plan: Plan, board: Board, path: str, file: str) -> list[Issue]:
    """The panel (path "board") or the low-voltage cabinet ("media"): height, wall anchor and
    width on the wall."""
    issues = _check_height(board.height, f"{path}.height", file)
    issues += check_wall_anchor(plan, board.room, board.wall, board.offset, path, file)
    issues += _check_board_width(plan, board, file, path)
    return issues


def resolve_ref(ref: str, points: Sequence[ElectricalPoint]) -> int | None:
    """Point index by its id; None if not found."""
    return next((k for k, pt in enumerate(points) if pt.id == ref), None)


def validate_electrical(
    elec: Electrical, plan: Plan, contours: dict[str, Contour], file: str = ELECTRICAL_FILE
) -> list[Issue]:
    issues: list[Issue] = []
    # Object ids are unique across the whole project, plan openings included
    taken = {
        op.id: f"{ROOM_FILE}: rooms[{r}].openings[{k}]"
        for r, room in enumerate(plan.rooms)
        for k, op in enumerate(room.openings)
    }
    taken["board"] = "board (зарезервировано для щита)"
    taken["media"] = "media (зарезервировано для слаботочного щита)"
    issues += duplicates(
        [
            *((f"points[{k}].id", pt.id) for k, pt in enumerate(elec.points)),
            *((f"cables[{k}].id", c.id) for k, c in enumerate(elec.cables)),
            *((f"led_strips[{k}].id", st.id) for k, st in enumerate(elec.led_strips)),
            *((f"cable_channels[{k}].id", ch.id) for k, ch in enumerate(elec.cable_channels)),
            *((f"floor_heating[{k}].id", fh.id) for k, fh in enumerate(elec.floor_heating)),
        ],
        file,
        "id",
        taken,
    )
    for k, pt in enumerate(elec.points):
        issues += _check_point(plan, contours, pt, f"points[{k}]", file)
    issues += _above_ceiling(elec, plan, file)
    issues += _check_frames(elec, file)
    issues += _check_controls(elec, file)
    issues += _check_cross(elec, plan, file)
    for path, board in (("board", elec.board), ("media", elec.media)):
        if board is not None:
            issues += _check_board(plan, board, path, file)
    for s, strip in enumerate(elec.led_strips):
        # The strip end must lie on the wall; landing in an opening is not an error here
        issues += [
            replace(i, path=i.path.replace(".offset", ".end"))
            for i in check_wall_anchor(
                plan, strip.room, strip.wall, strip.end, f"led_strips[{s}]", file
            )
            if i.severity is Severity.ERROR
        ]
    issues += _check_strip_length(elec, plan, file)
    issues += _check_led_loads(elec, plan, file)
    for k, ch in enumerate(elec.cable_channels):
        path = f"cable_channels[{k}]"
        issues += check_wall_anchor(plan, ch.room, ch.wall, ch.offset, path, file)
        issues += _check_height(ch.entry, f"{path}.entry", file)
        issues += _check_height(ch.exit, f"{path}.exit", file)
    issues += _check_room_groups(elec, plan, file)
    issues += check_floor_heating(elec, plan, contours, file)
    used = {p.group for p in elec.points if p.group} | {c.group for c in elec.cables if c.group}
    for name in elec.groups:
        if name not in used:
            issues.append(
                Issue(
                    file,
                    f"groups.{name}",
                    f"группы «{name}» нет ни у одной точки и кабеля",
                    Severity.WARNING,
                )
            )
    issues += _check_cable_refs(elec, file)
    issues += _check_low_cables(elec, file)
    return issues


def _check_cable_refs(elec: Electrical, file: str) -> list[Issue]:
    """Cable ends name board, media (when the model has them) or a point of the project."""
    issues: list[Issue] = []
    for c, cable in enumerate(elec.cables):
        path = f"cables[{c}]"
        refs = [("from", cable.from_), *((f"to[{t}]", r) for t, r in enumerate(cable.to))]
        for key, ref in refs:
            if ref == "board":
                if elec.board is None:
                    issues.append(Issue(file, f"{path}.{key}", "ссылка на board, но щит не задан"))
                continue
            if ref == "media":
                if elec.media is None:
                    issues.append(
                        Issue(file, f"{path}.{key}", "ссылка на media, но слаботочный щит не задан")
                    )
                continue
            if resolve_ref(ref, elec.points) is None:
                issues.append(
                    Issue(
                        file,
                        f"{path}.{key}",
                        f"не найдена точка «{ref}»: ожидается board, media или id точки",
                    )
                )
    return issues


def _check_strip_length(elec: Electrical, plan: Plan, file: str) -> list[Issue]:
    """A strip longer than two feed lengths of its class (led_supply.long_strips) is fed in
    pieces, each with a feed of its own: a warning, in either led_supply mode and with or without
    a panel."""
    rooms = {r.id: r.name for r in plan.rooms}
    owners = strip_owner(elec)
    out = []
    for k, s in long_strips(elec):
        kind, _ = strip_kind(s, owners.get(s.id))
        feed = STRIP_CLASSES[kind].feed_m
        out.append(
            Issue(
                file,
                f"led_strips[{k}]",
                text(
                    "w_led_long",
                    "ru",
                    s=s.id,
                    room=rooms.get(s.room, s.room),
                    wall=s.wall,
                    m=_dec(strip_metres(s)),
                    v=STRIP_CLASSES[kind].voltage,
                    max=f"{2 * feed:g}",
                    feed=f"{feed:g}",
                ),
                Severity.WARNING,
            )
        )
    return out


def _check_led_loads(elec: Electrical, plan: Plan, file: str) -> list[Issue]:
    """LED outputs (led_supply.output_loads): strips of different voltage; with the supply at the
    strip also a load above the largest supply and the voltage drop over the chain (a supply in
    the panel — weak spots of the panel, panel_boxes.led_spots and panel_data)."""
    index = {p.id: k for k, p in enumerate(elec.points)}
    out: list[Issue] = []
    for ld in output_loads(elec, plan):
        path = f"points[{index[ld.point]}]"
        if ld.place == "room" and ld.oversize:
            msg = text("w_led_big", "ru", p=ld.point, w=f"{ld.power:g}", s=ld.supply)
            out.append(Issue(file, path, msg, Severity.WARNING))
        if ld.mixed:
            volts = ", ".join(sorted({f"{f.voltage} В" for f in ld.feeds}))
            msg = text("w_led_mixed", "ru", p=ld.point, v=volts)
            out.append(Issue(file, path, msg, Severity.WARNING))
        if ld.place == "room" and not ld.oversize:
            line = led_line(ld)
            if not line.ok:
                worst = max(line.strips, key=lambda s: s.drop)
                msg = text(
                    "w_led_drop_room",
                    "ru",
                    p=ld.point,
                    s=worst.strip or "—",
                    d=_dec(worst.drop * 100),
                    max=f"{DROP_MAX * 100:g}",
                    sec=f"{line.section:g}".replace(".", ","),
                )
                out.append(Issue(file, path, msg, Severity.WARNING))
    return out


def _dec(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _check_low_cables(elec: Electrical, file: str) -> list[Issue]:
    """Cables without a group that name internet and TV points without a group (low-voltage
    topology, low_links.low_feeds): only such points in `to`, the source is board, media or such a
    point, a point is fed once, no ring."""
    issues: list[Issue] = []
    points = {p.id: p for p in elec.points}
    low = {p.id for p in elec.points if is_low(p)}
    fed: dict[str, tuple[str, str]] = {}  # point → (its source, path of the cable)
    for c, cable in enumerate(elec.cables):
        path = f"cables[{c}]"
        if cable.group is not None or not any(t in low for t in cable.to):
            continue
        mixed = [(k, t) for k, t in enumerate(cable.to) if t in points and t not in low]
        for k, other in mixed:
            issues.append(
                Issue(
                    file,
                    f"{path}.to[{k}]",
                    f"точка «{other}» не слаботочная без группы: в кабеле без group только "
                    "интернет и TV без группы; силовые точки — кабелем со своей группой",
                )
            )
        src = points.get(cable.from_)
        if src is not None and src.id not in low:
            issues.append(
                Issue(
                    file,
                    f"{path}.from",
                    f"слаботочная линия не идёт от точки «{src.id}» ({src.type.value}"
                    f"{', группа ' + src.group if src.group else ''}): источник — board, media "
                    "или интернет / TV без группы",
                )
            )
            continue
        for t, target in enumerate(cable.to):
            if target not in low:
                continue
            where = f"{path}.to[{t}]"
            if target in fed:
                issues.append(
                    Issue(
                        file,
                        where,
                        f"точка «{target}» уже получает линию: {fed[target][1]} — у слаботочной "
                        "точки один источник",
                    )
                )
                continue
            ring = _ring(fed, cable.from_, target)
            if ring:
                way = " → ".join([*reversed(ring), target])
                issues.append(
                    Issue(
                        file,
                        where,
                        f"кольцо слаботочных линий: {way} — линия должна начинаться в board "
                        "или media",
                    )
                )
                continue
            fed[target] = (cable.from_, path)
    return issues


def _ring(fed: dict[str, tuple[str, str]], source: str, target: str) -> list[str]:
    """Sources up from `source` to the target if feeding it from there closes a ring; else []."""
    chain = [source]
    while chain[-1] != target and chain[-1] in fed and len(chain) <= len(fed):
        chain.append(fed[chain[-1]][0])
    return chain if chain[-1] == target else []


# Lighting and socket groups are per room (except in economy mode); dedicated appliance lines
# and floor heating controllers do not count
_ROOM_GROUP_TYPES = frozenset(
    {
        PointType.LIGHT,
        PointType.DOWNLIGHT,
        PointType.PENDANT,
        PointType.SCONCE,
        PointType.LED_OUTPUT,
        PointType.SOCKET,
    }
)


def _check_room_groups(elec: Electrical, plan: Plan, file: str) -> list[Issue]:
    """In standard and proper modes a lighting or socket group stays within one room."""
    if elec.mode == "economy":
        return []
    names = {r.id: r.name for r in plan.rooms}
    rooms: dict[str, set[str]] = {}
    for p in elec.points:
        if p.group and p.type in _ROOM_GROUP_TYPES:
            rooms.setdefault(p.group, set()).add(p.room)
    return [
        Issue(
            file,
            f"groups.{g}",
            f"режим {elec.mode}: группа {g} охватывает несколько помещений "
            f"({', '.join(sorted(names.get(r, r) for r in rs))}) — каждое помещение "
            "своей группой (или mode: economy)",
            Severity.WARNING,
        )
        for g, rs in sorted(rooms.items())
        if len(rs) > 1
    ]
