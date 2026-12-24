"""Cable pass cards in the viewer: where a pass goes through a wall and what goes through it.

The wiring sheet draws a pass as a rectangle through the wall with its mark "P1"
(drawing/wiring.py, object pass:<Hole.key>); its card, titled with the mark, says which wall (the
rooms on both sides and their wall codes), where on it (from the wall start, under the ceiling or
by the floor, above which door), the sleeves and the cables through it: group, cable type, from
where to where. Power and low voltage at one
passage are two passes, as in the calculation (chases.wall_holes).
The key sleeves carries the same sleeves as data for the drawing of the pass in the viewer
(sleeve_data): each sleeve by its outer and inner Ø with the cables in it, a cable by its shape
only (flat or round, no sizes), the wall thickness and how far a sleeve sticks out of it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from floorplan_engine.electrical.chases import PassSide, pass_sides
from floorplan_engine.electrical.sleeves import SLEEVE_INNER, SLEEVE_OUT_MM
from floorplan_engine.electrical.wiring_model import Hole, Run, Wiring, cable_parts
from floorplan_engine.epd.object_info import ObjectInfo, mm, text
from floorplan_engine.model.geometry import RoomGeometry
from floorplan_engine.model.schema import Opening, OpeningType, Plan
from floorplan_engine.model.texts import Language


def pass_cards(
    plan: Plan,
    geoms: Sequence[RoomGeometry],
    wiring: Wiring,
    codes: Mapping[tuple[str, str], str],
    short: Callable[[str], str],
) -> dict[str, ObjectInfo]:
    """Cards of the cable passes by "pass:<Hole.key>"; codes are wall codes ("2.C") by (room,
    wall); short names a line end as the other cards do."""
    lang = plan.language
    rooms = {r.id: r.name for r in plan.rooms}
    openings = {op.id: op for r in plan.rooms for op in r.openings}
    runs = {r.id: r for r in wiring.runs}
    out: dict[str, ObjectInfo] = {}
    for h in wiring.holes:
        sides = pass_sides(geoms, h.at) if h.at is not None else []
        rows: list[tuple[str, str]] = [(text("kind", lang), text(f"pass_{h.circuit}", lang))]
        where: list[tuple[str, str]] = []
        if sides:
            where.append((text("wall", lang), _walls(sides, codes, rooms)))
            where.append((text("pass_at", lang), _position(sides[0], codes, lang)))
        where.append((text("pass_plane", lang), _plane(h, openings.get(h.passage), lang)))
        rows += where
        if h.wall_mm > 0:
            thick = mm(h.wall_mm)
            shown = text("default_wall", lang, t=thick) if h.wall_assumed else thick
            rows.append((text("thickness", lang), shown))
        if h.sleeves:
            rows.append((text("sleeves", lang), _sleeves(h, lang)))
        rows.append((text("pass_cables", lang), str(len(h.runs))))
        rows += _cables(h, runs, short, lang)
        title = f"{text('pass', lang)} {h.label}".rstrip()
        brief = ObjectInfo(title, tuple(where))
        data = sleeve_data(h, runs) if h.sleeves else None
        out[f"pass:{h.key}"] = ObjectInfo(title, tuple(rows), brief=brief, sleeves=data)
    return out


def sleeve_data(h: Hole, runs: Mapping[str, Run]) -> dict[str, object]:
    """The sleeves of a pass for its drawing: the circuit, the wall thickness (0 — unknown) and
    whether it is assumed, how far a sleeve sticks out of the wall, and each sleeve by its outer
    and inner Ø with its cables in the order of the sleeve (sleeves.fit_sleeves)."""
    return {
        "circuit": h.circuit,
        "wall_mm": h.wall_mm,
        "wall_assumed": h.wall_assumed,
        "out_mm": SLEEVE_OUT_MM,
        "items": [
            {
                "d": s.diameter,
                "inner": SLEEVE_INNER[s.diameter],
                "by_section": s.by_section,
                "cables": [_cable(runs[rid]) for rid in s.runs if rid in runs],
            }
            for s in h.sleeves
        ],
    }


def _cable(run: Run) -> dict[str, object]:
    """A line in a sleeve: its key, group, cable type and the shape of each of its cables: a
    low-voltage one round, a power one flat. No sizes: the studio cable sizes (docs/mounting.md)
    are not shown to clients, the drawing draws the cables to no scale."""
    shape = "round" if run.lay == "low" else "flat"
    return {
        "key": f"wire:{run.id}",
        "group": run.group,
        "mark": run.mark,
        "shapes": [shape] * len(cable_parts(run.mark)),
    }


def _cables(
    h: Hole, runs: Mapping[str, Run], short: Callable[[str], str], lang: Language
) -> list[tuple[str, str]]:
    """A row per cable: "QF4 · 3x1.5" → "ЩР → К3", by sleeve when there are several (the
    installer fills one sleeve at a time), with its sleeve number."""
    sleeve_of = {rid: k for k, s in enumerate(h.sleeves, 1) for rid in s.runs}
    several = len(h.sleeves) > 1
    order = sorted(
        (rid for rid in h.runs if rid in runs),
        key=lambda rid: sleeve_of.get(rid, 0) if several else 0,
    )
    out: list[tuple[str, str]] = []
    for rid in order:
        run = runs[rid]
        way = f"{short(run.source)} → {short(run.target)}"
        if several and rid in sleeve_of:
            way += " · " + text("in_sleeve", lang, n=sleeve_of[rid])
        out.append((_line(run), way))
    return out


def _walls(
    sides: Sequence[PassSide], codes: Mapping[tuple[str, str], str], rooms: Mapping[str, str]
) -> str:
    """The wall from both sides: "1.C Кухня | 2.A Коридор"."""
    return " | ".join(
        f"{codes.get((s.room, s.wall.id), s.wall.id)} {rooms.get(s.room, s.room)}" for s in sides
    )


def _position(side: PassSide, codes: Mapping[tuple[str, str], str], lang: Language) -> str:
    """Where on the wall: from its start and to its end, mm."""
    code = codes.get((side.room, side.wall.id), side.wall.id)
    rest = side.wall.length - side.offset
    return text("pass_offset", lang, a=f"{side.offset:.0f}", wall=code, b=f"{rest:.0f}")


def _plane(h: Hole, opening: Opening | None, lang: Language) -> str:
    """Under the ceiling (above a door or an opening) or by the floor."""
    if h.route == "floor":
        return text("pass_floor", lang)
    if opening is None:
        return text("pass_ceiling", lang)
    key = "pass_door" if opening.type is OpeningType.DOOR else "pass_opening"
    return text(key, lang, id=opening.id)


def _sleeves(h: Hole, lang: Language) -> str:
    """The sleeves by Ø and their length: "Ø40 ×2, Ø20 ×1; длина 140 мм"."""
    counts: dict[int, int] = {}
    for s in h.sleeves:
        counts[s.diameter] = counts.get(s.diameter, 0) + 1
    listed = ", ".join(f"Ø{d} ×{n}" for d, n in sorted(counts.items(), reverse=True))
    if h.wall_mm <= 0:
        return listed
    length = h.wall_mm + 2 * SLEEVE_OUT_MM
    return text("sleeves_value", lang, listed=listed, length=f"{length:g}")


def _line(run: Run) -> str:
    """The row name of a cable: its group and cable type, "QF4 · 3×1,5"."""
    mark = " + ".join(cable_parts(run.mark))
    return f"{run.group} · {mark}" if mark else run.group
