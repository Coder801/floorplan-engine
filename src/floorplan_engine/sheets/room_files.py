"""Room files for the installer (decision 2026-12-22): one DXF per room with electrical, its tabs
in order — the room's plan (points, boxes and cables only: the "Electrical" and "Wiring" layers),
its ceiling (and the floor route plane, each its own tab) and each of its walls with electrical
items. Every tab has the frame and the title block of the set; the title block names the room and
what the tab shows. A wall's tab has a paper of its own: its view, table of
points and legend at the largest scale of WALL_SCALES (1:10, 1:20, 1:25) on which they fit one
page of a wall paper (wall_papers: from the smallest landscape candidate, A3 for "auto", up to the
room file's paper, both orientations), on the smallest such paper (elevation_sheets.wall_fit). So
a wall is neither small on the large paper a big ceiling gives the file nor larger than it. A
ceiling's tab chooses its scale and paper from the same papers (elevation_sheets.ceiling_fit):
whole at 1:20, else whole at the set's scale, else — its drawing larger than a page at 1:20 —
in parts at 1:20, a tab each, "Потолок, часть 1" (electrical/ceiling_parts.py).

The model holds the plan and the electrical stage only: no plumbing, floor heating or furniture is
drawn (not frozen — absent). It is drawn once for all rooms; each room gets its own sheets,
saved, and the next room's replace them (`room_documents`). The ceiling and wall blocks are the
ones of the "Electrical elevations" sheets (sheets/elevation_sheets.py), the ceilings at the
set's scale: call inside drawing_scale.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import partial

from ezdxf.document import Drawing
from shapely.geometry import LineString, Polygon

from floorplan_engine.drawing.ceilings import part_tab
from floorplan_engine.drawing.electrical import legend_rows, wiring_legend_rows
from floorplan_engine.drawing.fields import finalize_fields
from floorplan_engine.drawing.layers import A_VPORT, ALL_LAYERS, new_document, sheet_texts
from floorplan_engine.drawing.plan import draw_plan, plan_stamp
from floorplan_engine.drawing.symbols import define_blocks
from floorplan_engine.drawing.titleblock import format_candidates
from floorplan_engine.drawing.wall_table import wall_links
from floorplan_engine.drawing.wire_style import run_family
from floorplan_engine.drawing.wiring import draw_wiring
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.colors import group_families, line_families
from floorplan_engine.electrical.elevation_views import WallElevation, electrical_walls
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, room_geometries
from floorplan_engine.model.scale import sheet_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.sheets.document import add_sheet, fitting_paper
from floorplan_engine.sheets.elevation_sheets import (
    WALL_SCALES,
    CeilingKit,
    cable_looks,
    ceiling_fit,
    ceiling_kit,
    view_blocks,
    wall_blocks,
    wall_fit,
)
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
class RoomTab:
    """A tab of a room file as laid out: its name, the title block's drawing title, its paper and
    what is on it."""

    tab: str
    image: str
    paper: Paper
    spec: SheetSpec


Own = Callable[[Sequence[Paper], Paper], list[RoomTab]]


@dataclass(frozen=True)
class RoomSheet:
    """One view of a room file: its tab name, the title block's drawing title and what is on it
    (spec: a wall or a ceiling at the set's scale, what the file's paper is chosen by); a wall
    and a ceiling choose their own scale and paper (own: by the tab's papers and the file's
    paper), a ceiling may take more than one tab (its parts)."""

    tab: str
    image: str
    spec: SheetSpec
    own: Own | None = None

    def on(self, paper: Paper, papers: Sequence[Paper]) -> list[RoomTab]:
        """The tabs of the view in a file on paper: the file's paper and spec; a wall — the
        largest scale and the smallest of its papers (wall_papers) for it; a ceiling — its scale,
        parts and paper (ceiling_tabs)."""
        if self.own is None:
            return [RoomTab(self.tab, self.image, paper, self.spec)]
        return self.own(wall_papers(papers, paper), paper)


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
    kit = ceiling_kit(plan, contours, elec, wiring, layers) if wiring else None
    ceilings = [(v, view_blocks(kit, v, scale)) for v in kit.views] if kit is not None else []
    walls = electrical_walls(wall_elevations(plan, contours, elec, wiring))
    links = wall_links(elec, wiring, lang)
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
            assert kit is not None
            sheets.append(
                RoomSheet(
                    tr(f"room_tab_{plane}", lang),
                    tr(f"room_{plane}_image", lang, room=room.name),
                    _paged(f"room_tab_{plane}", f"room_{plane}_image", blocks),
                    partial(ceiling_tabs, kit, view),
                )
            )
        for e in own:
            code = e.name.code if e.name is not None else e.wall

            def blocks_at(s: float, e: WallElevation = e) -> list[Panel]:
                return wall_blocks(e, s, lang, looks, layers, links)

            tab = tr("room_tab_wall", lang, code=code)
            image = tr("room_wall_image", lang, room=room.name, code=code)

            def wall_tab(
                papers: Sequence[Paper],
                _: Paper,
                blocks_at: Callable[[float], list[Panel]] = blocks_at,
                tab: str = tab,
                image: str = image,
            ) -> list[RoomTab]:
                s, paper = wall_fit(blocks_at, papers)
                spec = _paged("room_tab_wall", "room_wall_image", blocks_at(s))
                return [RoomTab(tab, image, paper, spec)]

            sheets.append(
                RoomSheet(
                    tab,
                    image,
                    _paged("room_tab_wall", "room_wall_image", blocks_at(WALL_SCALES[-1])),
                    wall_tab,
                )
            )
        out.append(RoomFile(room.id, tuple(sheets)))
    return out


def ceiling_tabs(
    kit: CeilingKit, view: CeilingView, papers: Sequence[Paper], paper: Paper
) -> list[RoomTab]:
    """The tabs of a ceiling (a floor route plane) in a room file on paper, papers the tab's
    (wall_papers): the view whole at 1:20 if it fits one page, else whole at the set's scale,
    else in parts at 1:20, a tab each, "Стеля, частина 1" (elevation_sheets.ceiling_fit); nothing
    fits — at the set's scale on the file's paper, page by page, as before."""
    lang = kit.plan.language
    plane = "ceiling" if view.plane == "ceiling" else "floor"
    tab, image = f"room_tab_{plane}", f"room_{plane}_image"
    fit = ceiling_fit(kit, view, papers)
    if fit is None:
        blocks = view_blocks(kit, view, sheet_scale())
        return [RoomTab(tr(tab, lang), tr(image, lang, room=view.room_name), paper,
                        _paged(tab, image, blocks))]  # fmt: skip
    _, own, parts = fit
    if len(parts) == 1:
        return [RoomTab(tr(tab, lang), tr(image, lang, room=view.room_name), own,
                        _paged(tab, image, parts[0]))]  # fmt: skip
    of = len(parts)
    return [
        RoomTab(
            part_tab(view.plane, n, lang),
            tr("room_part_image", lang, image=tr(image, lang, room=view.room_name), n=n, of=of),
            own,
            _paged(tab, image, blocks),
        )
        for n, blocks in enumerate(parts, 1)
    ]


def wall_papers(papers: Sequence[Paper], paper: Paper) -> list[Paper]:
    """The papers a wall's tab may take in a file on paper, smallest first: of the candidates
    (format_candidates) from the smallest landscape one (A3 for "auto"; A4 if it is the only one)
    up to the file's paper by area, both orientations; the file's paper if none."""
    start = next((k for k, p in enumerate(papers) if p[1] > p[2]), 0)
    area = paper[1] * paper[2]
    return [p for p in papers[start:] if p[1] * p[2] <= area + 0.5] or [paper]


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
    room's sheets, save it before taking the next one. Paper: the smallest of the set's
    candidates on which every tab of the room fits (room.yaml `sheet.format` fixes it, a wall at
    the set's scale); a wall's tab takes a paper of its own, no larger (RoomSheet.on)."""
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
    """The room's tabs on paper (a wall's on its own, RoomSheet.on), numbered in the title block;
    a view that needs more than one page continues on a "(продолжение)" tab right after it.
    Returns the tab names."""
    lang = plan.language
    papers = format_candidates(plan.sheet.format)
    pages: list[tuple[str, str, SheetSpec, Paper]] = []
    for s in f.sheets:
        for t in s.on(paper, papers):
            for k, spec in enumerate(fit_specs([t.spec], t.paper)):
                more = f" {tr('sheet_continued', lang)}" if k else ""
                pages.append((t.tab + more, t.image + more, spec, t.paper))
    names: list[str] = []
    for no, (tab, image, spec, own) in enumerate(pages, 1):
        name = _unique(tab, names)
        stamp = replace(plan_stamp(plan, "plan_image", no, len(pages), today), image=image)
        add_sheet(doc, spec, name, stamp, own)
        names.append(name)
    return names


def _unique(tab: str, taken: list[str]) -> str:
    """A tab name not taken yet in the file: "Потолок (продолжение) 2"."""
    name, n = tab, 1
    while name in taken:
        n += 1
        name = f"{tab} {n}"
    return name
