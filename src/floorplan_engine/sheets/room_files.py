"""Room files for the installer (decision 2026-12-22): one DXF per room with electrical, its tabs
in order — the room's plan (points, boxes and cables only: the "Electrical" and "Wiring" layers),
its ceiling (and the floor route plane, each its own tab) and each of its walls with electrical
items. Every tab has the frame and the title block of the set; the title block names the room and
what the tab shows.

The model holds the plan and the electrical stage only: no plumbing, floor heating or furniture is
drawn (not frozen — absent). It is drawn once for all rooms; each room gets its own sheets,
saved, and the next room's replace them (`room_documents`). The ceiling and wall blocks are the
ones of the "Electrical elevations" sheets (sheets/elevation_sheets.py), at the set's scale:
call inside drawing_scale.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date

from ezdxf.document import Drawing
from shapely.geometry import LineString, Polygon

from floorplan_engine.drawing.electrical import legend_rows, wiring_legend_rows
from floorplan_engine.drawing.fields import finalize_fields
from floorplan_engine.drawing.layers import A_VPORT, ALL_LAYERS, new_document, sheet_texts
from floorplan_engine.drawing.plan import draw_plan, plan_stamp
from floorplan_engine.drawing.symbols import define_blocks
from floorplan_engine.drawing.titleblock import format_candidates
from floorplan_engine.drawing.wire_style import run_family
from floorplan_engine.drawing.wiring import draw_wiring
from floorplan_engine.electrical.colors import group_families, line_families
from floorplan_engine.electrical.elevation_views import electrical_walls
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, room_geometries
from floorplan_engine.model.scale import sheet_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.sheets.document import add_sheet, fitting_paper
from floorplan_engine.sheets.elevation_sheets import cable_looks, ceiling_blocks, wall_block
from floorplan_engine.sheets.layout import Panel, Paper, SheetSpec, fit_specs
from floorplan_engine.sheets.stage_panels import legend_columns
from floorplan_engine.sheets.stages import (
    ELECTRICAL_SHEET_LAYERS,
    WIRING_SHEET_LAYERS,
    draw_points,
)

ROOM_MARGIN = 10.0  # around the room on its plan tab, sheet mm (250 mm of the flat at 1:25)
# The room plan: walls, openings, point symbols, the panel, boxes and cables
ROOM_PLAN_LAYERS = tuple(dict.fromkeys((*ELECTRICAL_SHEET_LAYERS, *WIRING_SHEET_LAYERS)))
DEFAULT_LAYOUT = "Layout1"  # the empty sheet ezdxf makes


@dataclass(frozen=True)
class RoomSheet:
    """One tab of a room file: its name, the title block's drawing title and what is on it."""

    tab: str
    image: str
    spec: SheetSpec


@dataclass(frozen=True)
class RoomFile:
    room: str  # room id: the file name
    sheets: tuple[RoomSheet, ...]


def room_files(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
) -> list[RoomFile]:
    """What goes into each room's file, rooms in plan order; a room with no points, no lines and
    boxes on its ceiling or floor and no electrical items on its walls has no file."""
    lang = plan.language
    scale = sheet_scale()
    looks, layers = cable_looks(plan, elec, wiring) if wiring is not None else ({}, {})
    ceilings = ceiling_blocks(plan, contours, elec, wiring, looks, layers) if wiring else []
    walls = electrical_walls(wall_elevations(plan, contours, elec, wiring))
    pointed = {p.room for p in elec.points}
    out: list[RoomFile] = []
    for g in room_geometries(plan, contours):
        room = g.room
        views = [(v, blocks) for v, blocks in ceilings if v.room == room.id]
        own = [e for e in walls if e.room == room.id]
        if room.id not in pointed and not views and not own:
            continue
        xs, ys = [c.x for c in g.corners], [c.y for c in g.corners]
        pad = ROOM_MARGIN * scale
        plan_spec = SheetSpec(
            "room_tab_plan",
            "room_plan_image",
            ROOM_PLAN_LAYERS,
            _legends(elec, wiring, g, lang),
            view_box=(min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad),
        )
        sheets = [
            RoomSheet(
                tr("room_tab_plan", lang),
                tr("room_plan_image", lang, room=room.name, scale=f"{scale:g}"),
                plan_spec,
            )
        ]
        for view, blocks in views:
            plane = "ceiling" if view.plane == "ceiling" else "floor"
            sheets.append(
                RoomSheet(
                    tr(f"room_tab_{plane}", lang),
                    tr(f"room_{plane}_image", lang, room=room.name),
                    _paged(f"room_tab_{plane}", f"room_{plane}_image", blocks),
                )
            )
        for e in own:
            code = e.name.code if e.name is not None else e.wall
            block = wall_block(e, scale, lang, looks, layers)
            sheets.append(
                RoomSheet(
                    tr("room_tab_wall", lang, code=code),
                    tr("room_wall_image", lang, room=room.name, code=code),
                    _paged("room_tab_wall", "room_wall_image", [block]),
                )
            )
        out.append(RoomFile(room.id, tuple(sheets)))
    return out


def _legends(
    elec: Electrical, wiring: Wiring | None, g: RoomGeometry, lang: Language
) -> tuple[Panel, ...]:
    """The legends of the "Electrical" and "Wiring" sheets for this room only, each in one column
    right of the plan (a room's plan is small, the bottom strip by the title block is too low for
    them): the symbols of its points, panel, media box and LED strips; the kinds of the lines that
    cross the room, transit lines too — they are on its plan."""
    room = room_electrical(elec, g.room.id)
    out: list[Panel] = []
    for rows in (
        legend_rows(room, lang),
        wiring_legend_rows(elec, lang, room_line_kinds(elec, room, wiring, g)),
    ):
        if len(rows) > 1:  # the heading alone says nothing
            out.append(legend_columns(rows)[-1])
    return tuple(out)


def room_electrical(elec: Electrical, room: str) -> Electrical:
    """The electrical of one room: its points, panel, media box and LED strips."""
    return elec.model_copy(
        update={
            "points": [p for p in elec.points if p.room == room],
            "board": elec.board if elec.board is not None and elec.board.room == room else None,
            "media": elec.media if elec.media is not None and elec.media.room == room else None,
            "led_strips": [s for s in elec.led_strips if s.room == room],
        }
    )


def room_line_kinds(
    elec: Electrical, room: Electrical, wiring: Wiring | None, g: RoomGeometry
) -> set[str]:
    """Line kinds on the room's plan: of the lines whose path crosses the room (with its walls);
    without wiring, of the room's own points."""
    if wiring is None:
        return set(line_families(room))
    area = Polygon([(c.x, c.y) for c in g.corners])
    families = group_families(elec)
    return {
        run_family(r, families)
        for r in wiring.runs
        if len(r.path) > 1 and LineString([(v.x, v.y) for v in r.path]).intersects(area)
    }


def _paged(tab: str, image: str, blocks: list[Panel]) -> SheetSpec:
    """A view as on the elevations sheets: its blocks page by page across the sheet."""
    return SheetSpec(
        tab, image, (), body=lambda w, h: None, wide=True, spill=tuple(blocks), paged=True
    )


def room_documents(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
    today: date | None = None,
) -> Iterator[tuple[str, Drawing]]:
    """Room id and its document, room by room (room_files). The model — the plan with the
    electrical stage — is drawn once: each yielded document is the same Drawing with only this
    room's sheets, save it before taking the next one. Paper: the smallest of the set's candidates
    on which every tab of the room fits (room.yaml `sheet.format` fixes it)."""
    files = room_files(plan, contours, elec, wiring)
    if not files:
        return
    doc = new_document((*ALL_LAYERS, A_VPORT))
    define_blocks(doc)
    msp = doc.modelspace()
    draw_plan(msp, plan, contours)
    classes = line_classes(plan, elec)
    labels, _ = draw_points(msp, plan, contours, elec, wiring, classes)
    if wiring is not None:
        draw_wiring(msp, wiring, elec, classes, labels)
    papers = format_candidates(plan.sheet.format)
    largest = max(papers, key=lambda p: (p[1] * p[2], p[1]))
    shown: list[str] = [DEFAULT_LAYOUT]
    for f in files:
        # The previous room's sheets (and the default one) step aside under spare names, the
        # room's own come, then the old ones go: a document keeps at least one sheet
        spare = [f"~{k}" for k in range(len(shown))]
        for name, temp in zip(shown, spare, strict=True):
            doc.layouts.rename(name, temp)
        specs = [s.spec for s in f.sheets]
        paper = fitting_paper(doc, specs, papers) or largest
        shown = _add_sheets(doc, plan, f, paper, today)
        for temp in spare:
            doc.layouts.delete(temp)
        sheet_texts(doc)  # the sheet font has no "…": "..." (layers.SHEET_TEXT_SUBS)
        finalize_fields(doc)
        yield f.room, doc


def _add_sheets(
    doc: Drawing, plan: Plan, f: RoomFile, paper: Paper, today: date | None
) -> list[str]:
    """The room's tabs on paper, numbered in the title block; a view that needs more than one page
    continues on a "(продолжение)" tab right after it. Returns the tab names."""
    lang = plan.language
    pages: list[tuple[str, str, SheetSpec]] = []
    for s in f.sheets:
        for k, spec in enumerate(fit_specs([s.spec], paper)):
            more = f" {tr('sheet_continued', lang)}" if k else ""
            pages.append((s.tab + more, s.image + more, spec))
    names: list[str] = []
    for no, (tab, image, spec) in enumerate(pages, 1):
        name = _unique(tab, names)
        stamp = replace(plan_stamp(plan, "plan_image", no, len(pages), today), image=image)
        add_sheet(doc, spec, name, stamp, paper)
        names.append(name)
    return names


def _unique(tab: str, taken: list[str]) -> str:
    """A tab name not taken yet in the file: "Потолок (продолжение) 2"."""
    name, n = tab, 1
    while name in taken:
        n += 1
        name = f"{tab} {n}"
    return name
