"""The rough-in sheet in the viewer (decision 2026-12-20): the cards of its rows, spots and wall
drops (a click shows where to shoot each fixing) and its side panel tables. Everything comes from
electrical/fixing_layout.py, the same rows the sheet draws and out/fixings.csv lists.

A card is the usual title and rows (ObjectInfo) plus `fixing`, the binding as data: room,
surface, the offsets and the walls they are counted from, the items and the lines on each pad
(docs/epd-format.md, «Карточки объектов»).
"""

from __future__ import annotations

from typing import Any

from floorplan_engine.electrical.fixing_layout import (
    FixingRow,
    RoughIn,
    SpotMark,
    WallDrop,
    spot_items,
)
from floorplan_engine.electrical.mounting import fixing_name
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.wiring_model import Run, Wiring
from floorplan_engine.epd.object_info import ObjectInfo, mm
from floorplan_engine.epd.side import SideRow, SideTable
from floorplan_engine.model.texts import Language

TEXT: dict[str, dict[str, str]] = {
    "spot": {
        "ru": "Крепление {label} — {room}, {plane}",
        "uk": "Кріплення {label} — {room}, {plane}",
        "en": "Fixing {label} — {room}, {plane}",
    },
    "row": {
        "ru": "Ряд {label} — {room}, {plane}",
        "uk": "Ряд {label} — {room}, {plane}",
        "en": "Row {label} — {room}, {plane}",
    },
    "drop": {
        "ru": "Спуск по стене {wall} — {room}",
        "uk": "Спуск по стіні {wall} — {room}",
        "en": "Wall drop {wall} — {room}",
    },
    "where": {"ru": "Где", "uk": "Де", "en": "Where"},
    "where_xy": {
        "ru": "X {x} {fx}, Y {y} {fy}",
        "uk": "X {x} {fx}, Y {y} {fy}",
        "en": "X {x} {fx}, Y {y} {fy}",
    },
    "binding": {"ru": "Привязка ряда", "uk": "Прив'язка ряду", "en": "Row binding"},
    "items": {"ru": "Крепления", "uk": "Кріплення", "en": "Fixings"},
    "pad": {"ru": "Площадка {n}", "uk": "Площадка {n}", "en": "Pad {n}"},
    "lines": {"ru": "Линии", "uk": "Лінії", "en": "Lines"},
    "spots": {"ru": "Мест", "uk": "Місць", "en": "Spots"},
    "total": {"ru": "Креплений", "uk": "Кріплень", "en": "Fixings"},
    "offset": {"ru": "От начала стены", "uk": "Від початку стіни", "en": "From the wall start"},
    "heights": {"ru": "Высоты от пола", "uk": "Висоти від підлоги", "en": "Heights from floor"},
    "each": {"ru": "На каждой высоте", "uk": "На кожній висоті", "en": "At each height"},
}


def text(key: str, language: Language, **values: object) -> str:
    return TEXT[key][language].format(**values)


def _plane(row: FixingRow, language: Language) -> str:
    return mounting_text(f"plane_{row.plane}", language)


def _from(code: str | None, language: Language) -> str:
    return (
        mounting_text("row_from", language, wall=code)
        if code
        else mounting_text("row_from_edge", language)
    )


def _lines(runs: dict[str, Run], ids: tuple[str, ...]) -> str:
    """Lines on a card by group and cable, the same ones counted: "QF4 3x1.5 ×2, QF9 3x2.5"."""
    names = [f"{runs[r].group} {runs[r].mark}" if r in runs else r for r in ids]
    counts: dict[str, int] = {}
    for n in names:
        counts[n] = counts.get(n, 0) + 1
    return ", ".join(f"{n} ×{k}" if k > 1 else n for n, k in counts.items())


def fixing_cards(rough: RoughIn, wiring: Wiring, language: Language) -> dict[str, ObjectInfo]:
    """Cards of the rows ("frow:…"), the spots ("fix:…") and the wall drops ("clamp:…")."""
    runs = {r.id: r for r in wiring.runs}
    out: dict[str, ObjectInfo] = {}
    for row in rough.rows:
        plane = _plane(row, language)
        binding = row.binding(language, label=False)
        items = sum(s.count for s in row.spots)
        out[row.key] = ObjectInfo(
            text("row", language, label=row.label, room=row.room_name, plane=plane),
            (
                (text("binding", language), binding),
                (text("spots", language), str(len(row.spots))),
                (text("total", language), str(items)),
            ),
            fixing=_row_data(row),
        )
        for s in row.spots:
            out[row.spot_key(s)] = _spot_card(row, s, binding, runs, language)
    for d in rough.drops:
        out[d.key] = _drop_card(d, runs, language)
    return out


def _spot_card(
    row: FixingRow, s: SpotMark, binding: str, runs: dict[str, Run], language: Language
) -> ObjectInfo:
    where = text(
        "where_xy",
        language,
        x=f"{s.x:.0f}",
        fx=_from(row.left, language),
        y=f"{s.y:.0f}",
        fy=_from(row.bottom, language),
    )
    rows: list[tuple[str, str]] = [
        (text("where", language), where),
        (text("binding", language), f"{row.label}: {binding}"),
        (text("items", language), spot_items(s, language)),
    ]
    if s.stacks:
        for n, stack in enumerate(s.stacks, 1):
            rows.append((text("pad", language, n=n), _lines(runs, stack)))
    else:
        rows.append((text("lines", language), _lines(runs, s.runs)))
    title = text("spot", language, label=s.label, room=row.room_name, plane=_plane(row, language))
    data = {
        **_row_data(row),
        "spot": s.label,
        "x": s.x,
        "y": s.y,
        "items": list(s.keys),
        "lines": list(s.runs),
        "stacks": [list(st) for st in s.stacks],
    }
    return ObjectInfo(title, tuple(rows), fixing=data)


def _row_data(row: FixingRow) -> dict[str, Any]:
    return {
        "room": row.room,
        "surface": row.surface,
        "row": row.label,
        "axis": row.axis,
        "offset": row.offset,
        "first": row.first,
        "step": row.step,
        "count": len(row.spots),
        "x_from": row.left,
        "y_from": row.bottom,
    }


def _drop_card(d: WallDrop, runs: dict[str, Run], language: Language) -> ObjectInfo:
    heights = ", ".join(f"{h:.0f}" for h in d.heights)
    lines = _lines(runs, d.runs)
    rows = (
        (text("offset", language), mm(round(d.x))),
        (text("heights", language), f"{heights} мм"),
        (text("items", language), f"{d.total} × {fixing_name(d.item, language)}"),
        (text("each", language), str(d.count)),
        *(((text("lines", language), lines),) if lines else ()),
    )
    title = text("drop", language, wall=d.code, room=d.room_name)
    data = {
        "room": d.room,
        "surface": "wall",
        "wall": d.code,
        "elevation": f"elevation:{d.room}.{d.wall}",
        "x": round(d.x),
        "heights": [round(h) for h in d.heights],
        "count": d.count,
        "item": d.item,
        "lines": list(d.runs),
    }
    return ObjectInfo(title, rows, fixing=data)


def fixing_tables(rough: RoughIn, language: Language) -> list[SideTable]:
    """The side panel of the rough-in page: the rows with their binding (a row lights its axis
    and spots), then the wall drops."""
    rows = tuple(
        SideRow(
            (
                row.name(language),
                row.room_name,
                row.binding(language, label=False),
                str(sum(s.count for s in row.spots)),
            ),
            keys=(row.key, *(row.spot_key(s) for s in row.spots)),
        )
        for row in rough.rows
    )
    out = [
        SideTable(
            mounting_text("rough_rows", language),
            (
                mounting_text("rough_row", language),
                mounting_text("rough_room", language),
                mounting_text("rough_binding", language),
                mounting_text("rough_items", language),
            ),
            ("center", "left", "left", "center"),
            rows,
            notes=(mounting_text("rough_order", language),),
        )
    ]
    if rough.drops:
        drops = tuple(
            SideRow(
                (
                    d.code,
                    d.room_name,
                    f"{d.x:.0f}",
                    ", ".join(f"{h:.0f}" for h in d.heights),
                    d.mark,
                ),
                keys=(d.key,),
            )
            for d in rough.drops
        )
        out.append(
            SideTable(
                mounting_text("rough_drops", language),
                (
                    mounting_text("rough_wall", language),
                    mounting_text("rough_room", language),
                    mounting_text("rough_drop_x", language),
                    mounting_text("rough_heights", language),
                    mounting_text("rough_items", language),
                ),
                ("center", "left", "center", "left", "center"),
                drops,
            )
        )
    return out
