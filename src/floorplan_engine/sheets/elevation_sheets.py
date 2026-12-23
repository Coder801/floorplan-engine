"""The elevations sheets at the end of the set (decision 2026-11-18): "Electrical elevations" (each
room's ceiling with its lines and fixing rows before its walls, the table of the rows' binding
right after the view — decision 2026-12-22, instead of the rough-in sheets — and the installer
notes) and "Plumbing elevations", each with only its own walls and items, page by page.

A wall of the electrical elevations is three blocks (wall_blocks): the view
(drawing/elevations.py), its table of points (drawing/wall_table.py) and its legend with the
notes (drawing/wall_legend.py); the page flow puts the table and the legend beside the view. In
the set the walls are at the set's scale (1:25): a larger one would spread the set over more
sheets than it reads better; a room file gives each wall a tab of its own at the largest scale of
WALL_SCALES on which the three blocks fit one page of one of the tab's papers, on the smallest such
paper (wall_fit). A ceiling on a room file's tab: whole at CEILING_SCALE, whole at the set's
scale, or in parts at CEILING_SCALE (ceiling_fit, electrical/ceiling_parts.py).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from floorplan_engine.drawing.ceiling_bundles import (
    BundleMark,
    bundle_marks,
    bundles_table,
    shown_marks,
)
from floorplan_engine.drawing.ceiling_legend import ceiling_legend
from floorplan_engine.drawing.ceilings import ceiling_panel
from floorplan_engine.drawing.elevations import elevation_panel
from floorplan_engine.drawing.mounting import Turns, bends_table, fixings_table, lane_turns
from floorplan_engine.drawing.titleblock import PADDING
from floorplan_engine.drawing.views import ElevationPanel
from floorplan_engine.drawing.wall_legend import wall_legend
from floorplan_engine.drawing.wall_table import WallLinks, points_table, wall_links
from floorplan_engine.drawing.wire_style import WireLook, ceiling_looks
from floorplan_engine.drawing.wiring import cable_layer, lay_out
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceiling_parts import (
    cut_options,
    part_drops,
    part_rows,
    split_view,
)
from floorplan_engine.electrical.ceilings import CeilingView, ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.elevation_views import (
    WallElevation,
    WaterMap,
    electrical_walls,
    plumbing_walls,
)
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
from floorplan_engine.electrical.mounting import mounting_notes
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour, RoomGeometry, Vec, room_geometries
from floorplan_engine.model.scale import sheet_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.sheets.layout import (
    Panel,
    Paper,
    SheetSpec,
    paginate,
    plan_region,
    stacked,
    table_panel,
)
from floorplan_engine.sheets.stage_panels import ELEV_NOTES_W, notes_panel

# Scales of a wall on its own tab, the largest first: the first on which the
# view, its table and its legend fit one page
WALL_SCALES = (10.0, 20.0, 25.0)
# A ceiling on the tabs of a room file: this scale if it fits, whole or in parts (ceiling_fit)
CEILING_SCALE = 20.0
MAX_PARTS = 4


def elevations_specs(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
    water: WaterMap | None = None,
) -> list[SheetSpec]:
    """The elevations sheets by section (decision 2026-11-18): "Electrical elevations" and
    "Plumbing elevations", each with only its own walls and items. No walls, no sheets."""
    walls = wall_elevations(plan, contours, elec, wiring, water=water)
    out = [electrical_elevations_spec(plan, contours, elec, wiring, electrical_walls(walls))]
    out.append(plumbing_elevations_spec(plan, plumbing_walls(walls)))
    return [spec for spec in out if spec is not None]


def electrical_elevations_spec(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring | None,
    walls: Sequence[WallElevation],
) -> SheetSpec | None:
    """The "Electrical elevations" sheets: wall after wall at the set's scale, page by page, each
    room's ceiling before its walls (decision 2026-11-12: lines, fixings, boxes from above);
    first an explanation of how to read them, and with wiring the installer notes, the fixings by
    the drawing and the bend radii. No walls with electrical items and no ceilings, no sheets.
    The cable lines look as on the wiring sheet (wire_style.run_looks, wiring.cable_layer)."""
    looks: dict[str, WireLook] = {}
    layers: dict[str, str] = {}
    ceilings: dict[str, list[Panel]] = {}
    if wiring is not None:
        looks, layers = cable_looks(plan, elec, wiring)
        for view, blocks in ceiling_blocks(plan, contours, elec, wiring, layers):
            ceilings.setdefault(view.room, []).extend(blocks)
    if not walls and not ceilings:
        return None
    lang = plan.language
    # Each wall has its legend and notes (wall_blocks): no general "how to read" block
    notes: list[Panel] = _mounting_panels(wiring, elec, lang) if wiring is not None else []
    links = wall_links(elec, wiring, lang)
    return _elevations_spec(
        plan, walls, notes, ceilings, "tab_elevations", "elevations_image", looks, layers, links
    )


def plumbing_elevations_spec(plan: Plan, walls: Sequence[WallElevation]) -> SheetSpec | None:
    """The "Plumbing elevations" sheets: the walls with water outlets and drains, how to read
    them first. No such walls, no sheets."""
    if not walls:
        return None
    notes = [notes_panel([tr("elev_notes_plumbing", plan.language)], width=ELEV_NOTES_W)]
    return _elevations_spec(
        plan, walls, notes, {}, "tab_plumbing_elevations", "plumbing_elevations_image"
    )


def _elevations_spec(
    plan: Plan,
    walls: Sequence[WallElevation],
    notes: Sequence[Panel],
    ceilings: Mapping[str, list[Panel]],
    tab: str,
    image: str,
    looks: Mapping[str, WireLook] | None = None,
    cable_layers: Mapping[str, str] | None = None,
    links: WallLinks | None = None,
) -> SheetSpec:
    """Elevations sheets: the notes, then room by room its ceilings and walls, page by page;
    looks and cable_layers: the cable lines as on a ceiling view (wire_style.ceiling_looks,
    wiring.cable_layer); with links (the electrical elevations) each wall has its table of
    points and its legend (wall_blocks), without (plumbing) the view alone."""
    scale = sheet_scale()
    blocks: list[Panel] = []
    for room in plan.rooms:
        blocks += ceilings.get(room.id, [])
        for e in walls:
            if e.room != room.id:
                continue
            if links is None:
                blocks.append(_panel(elevation_panel(e, scale, plan.language)))
            else:
                blocks += wall_blocks(e, scale, plan.language, looks, cable_layers, links)
    nothing: Callable[[float, float], Panel | None] = lambda w, h: None  # noqa: E731
    return SheetSpec(tab, image, (), body=nothing, wide=True, spill=(*notes, *blocks), paged=True)


def _panel(block: ElevationPanel) -> Panel:
    return Panel(block.width, block.height, block.draw)


def cable_looks(
    plan: Plan, elec: Electrical, wiring: Wiring
) -> tuple[dict[str, WireLook], dict[str, str]]:
    """The cable lines of the walls as on a ceiling view: the look
    (wire_style.ceiling_looks) and the layer (wiring.cable_layer) of each line by its id."""
    looks = ceiling_looks(wiring.runs, group_families(elec))
    classes = line_classes(plan, elec)
    return looks, {r.id: cable_layer(r, classes) for r in wiring.runs}


def wall_blocks(
    e: WallElevation,
    scale: float,
    language: Language,
    looks: Mapping[str, WireLook] | None,
    cable_layers: Mapping[str, str] | None,
    links: WallLinks,
) -> list[Panel]:
    """One wall as sheet blocks: the view (drawing.elevations
    .elevation_panel), its table of points (wall_table.points_table) and its legend with the
    notes (wall_legend.wall_legend)."""
    out = [_panel(elevation_panel(e, scale, language, looks, cable_layers, links))]
    table = points_table(e, links, language)
    if table is not None:
        out.append(table_panel(table))
    out.append(_panel(wall_legend(e, links, language)))
    return out


def page_size(paper: Paper) -> tuple[float, float]:
    """The room of one page of the elevations sheets on paper (full width above the title
    block), sheet mm."""
    spec = SheetSpec("", "", (), body=lambda w, h: None, wide=True, paged=True)
    x0, y0, x1, y1 = plan_region(spec, paper)
    return x1 - x0 - 2 * PADDING, y1 - y0 - 2 * PADDING


def wall_fit(
    blocks: Callable[[float], Sequence[Panel]], papers: Sequence[Paper]
) -> tuple[float, Paper]:
    """The scale and paper of a wall's own tab: the largest of WALL_SCALES
    at which its blocks (by scale) fit one page of one of papers (smallest first), on the first
    such paper. The page is the strip above the title block: on A2 landscape a 2,95 m wall at
    1:10 (327 mm with its title and chains) is taller than it (315 mm), on A2 portrait it fits.
    None fits: the smallest scale on the paper it takes the fewest pages of (the larger on a
    tie), the page flow continues the wall on the next page."""
    counts: list[int] = []
    for scale in WALL_SCALES:
        panels = list(blocks(scale))
        counts = []
        for paper in papers:
            pages = paginate(panels, *page_size(paper))
            if pages is not None and len(pages) == 1:
                return scale, paper
            counts.append(len(pages) if pages is not None else 10**6)
    fewest = min(range(len(papers)), key=lambda k: (counts[k], -k))
    return WALL_SCALES[-1], papers[fewest]


@dataclass(frozen=True)
class CeilingKit:
    """What every ceiling view of a build draws from (ceiling_kit): the lanes and bundles
    (wiring.lay_out), the turns, the fixing layout, the line looks and layers, the colour families
    and the room geometries."""

    plan: Plan
    elec: Electrical
    wiring: Wiring
    paths: list[list[Vec]]
    bundles: list[Bundle]
    looks: dict[str, WireLook]
    cable_layers: Mapping[str, str]
    families: dict[str, str]
    rooms: list[RoomGeometry]
    turns: Turns
    rough: RoughIn
    views: list[CeilingView]


def ceiling_kit(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring,
    cable_layers: Mapping[str, str],
) -> CeilingKit:
    """The ceiling views of the build with what their blocks are drawn from."""
    paths, bundles = lay_out(wiring)
    families = group_families(elec)
    return CeilingKit(
        plan,
        elec,
        wiring,
        paths,
        bundles,
        ceiling_looks(wiring.runs, families),
        cable_layers,
        families,
        room_geometries(plan, contours),
        lane_turns(wiring, paths, elec.conduit_level),
        fixing_layout(plan, contours, elec, wiring),
        ceiling_views(plan, contours, elec, wiring),
    )


def view_blocks(
    kit: CeilingKit,
    view: CeilingView,
    scale: float,
    marks: Sequence[BundleMark] | None = None,
) -> list[Panel]:
    """One ceiling view (or a part of it, ceiling_parts.view_part) at 1:scale as sheet blocks:
    the view with its fixing rows, its legend and notes, the table of its dense bundles "Пучки"
    (ceiling_bundles.bundles_table, 2026-12-23): the page flow puts them under the view or in the
    next column, never over it. marks: the bundle marks of the whole room for a part (the parts
    number them alike; its table lists those on it); None — the view's own. No table of the
    rows' binding (2026-12-23, it replaced): the step is signed on the lines, the spots are in
    the viewer's cards and out/fixings.csv."""
    lang = kit.plan.language
    conduit = kit.elec.conduit_level
    rows = part_rows(kit.rough.room_rows(view.room, view.plane), view)
    drops = part_drops(kit.rough.view_drops(view), view)
    if marks is None:
        marks = bundle_marks(view, kit.wiring, kit.paths, kit.bundles, scale, lang)
    else:
        marks = shown_marks(view, kit.wiring, kit.paths, kit.bundles, marks, scale)
    block = ceiling_panel(
        view, kit.wiring, kit.paths, kit.turns, kit.cable_layers, kit.looks, rows, drops, scale,
        lang, kit.bundles, kit.rooms, marks,
    )  # fmt: skip
    legend = ceiling_legend(
        view, kit.wiring, kit.bundles, kit.turns, rows, drops, kit.families, conduit, lang,
        bool(marks),
    )  # fmt: skip
    blocks = [_panel(block), _panel(legend)]
    marked = bundles_table(view, marks, lang)
    if marked is not None:
        blocks.append(table_panel(marked))
    return blocks


def ceiling_blocks(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring,
    cable_layers: Mapping[str, str],
) -> list[tuple[CeilingView, list[Panel]]]:
    """Ceiling views room by room in plan order (a floor route plane after the ceiling) at the
    set's scale, each as its blocks (view_blocks). The lines look as on a ceiling view
    (wire_style.ceiling_looks), not as on the wiring sheet. The elevations sheets share them;
    the room files (sheets/room_files.py) draw a view at their own scale, in parts if it needs
    (ceiling_fit)."""
    kit = ceiling_kit(plan, contours, elec, wiring, cable_layers)
    return [(view, view_blocks(kit, view, sheet_scale())) for view in kit.views]


def ceiling_fit(
    kit: CeilingKit, view: CeilingView, papers: Sequence[Paper]
) -> tuple[float, Paper, list[list[Panel]]] | None:
    """The scale, paper and blocks of a ceiling view on the tabs of a room file, a list of blocks
    per tab: the view whole at CEILING_SCALE on one page of the smallest of papers it fits; else
    whole at the set's scale; else, if the drawing alone does not fit a page at CEILING_SCALE,
    cut into the fewest parts (up to MAX_PARTS, cut lines across the longer side first, the
    cheapest cuts first: ceiling_parts.cut_options) that each fit one page at CEILING_SCALE, all
    on the smallest paper that takes every part. None — the drawing fits but not with its legend
    and table, or no parts fit: the view goes as on the elevations sheets, page by page."""
    lang = kit.plan.language
    drawn: dict[float, list[Panel]] = {}
    for scale in dict.fromkeys((CEILING_SCALE, sheet_scale())):
        drawn[scale] = view_blocks(kit, view, scale)
        whole = _one_page([drawn[scale]], papers)
        if whole is not None:
            return scale, whole, [drawn[scale]]
    if _one_page([drawn[CEILING_SCALE][:1]], papers) is not None:
        # The drawing fits a page at 1:20, its legend and table beside it do not: parts would
        # each be as large as the room (a small bathroom in three); page by page instead
        return None
    marks = bundle_marks(view, kit.wiring, kit.paths, kit.bundles, CEILING_SCALE, lang)
    size = view.size
    axes = ("x", "y") if size.x >= size.y else ("y", "x")
    for parts in range(2, MAX_PARTS + 1):
        found: list[tuple[int, float, list[list[Panel]]]] = []
        for axis in axes:
            for cost, at in cut_options(view, kit.wiring, kit.paths, axis, parts):
                tabs = [
                    view_blocks(kit, part, CEILING_SCALE, marks)
                    for part in split_view(view, kit.wiring, axis, at)
                ]
                paper = _one_page(tabs, papers)
                if paper is not None:
                    found.append((papers.index(paper), cost, tabs))
                    break
        if found:
            k, _, tabs = min(found, key=lambda t: (t[0], t[1]))
            return CEILING_SCALE, papers[k], tabs
    return None


def _one_page(tabs: Sequence[Sequence[Panel]], papers: Sequence[Paper]) -> Paper | None:
    """The first of papers on which the blocks of every tab take one page."""
    for paper in papers:
        size = page_size(paper)
        if all(_pages(blocks, size) == 1 for blocks in tabs):
            return paper
    return None


def _pages(blocks: Sequence[Panel], size: tuple[float, float]) -> int | None:
    pages = paginate(blocks, *size)
    return len(pages) if pages is not None else None


def _mounting_panels(wiring: Wiring, elec: Electrical, lang: Language) -> list[Panel]:
    """Installer notes for this project's variant, the fixings by the drawing and the bend radii
    (for print; the viewer shows them in the side panel, epd/side.mounting_side_tables)."""
    conduit = elec.conduit_level
    title = mounting_text("title", lang)
    out = [notes_panel([title, *mounting_notes(elec, lang)], width=ELEV_NOTES_W)]
    table = fixings_table(wiring, conduit, lang)
    if table is not None:
        reserve = mounting_text("reserve", lang, pct=round(PRACTICE.reserve * 100))
        out.append(stacked(table_panel(table), notes_panel([reserve], width=table.width)))
    bends = bends_table(wiring, lang)
    if bends is not None:
        out.append(table_panel(bends))
    return out
