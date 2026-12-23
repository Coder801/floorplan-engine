"""The elevations sheets at the end of the set (decision 2026-11-18): "Electrical elevations" (each
room's ceiling with its lines and fixing rows before its walls, the table of the rows' binding
right after the view — decision 2026-12-22, instead of the rough-in sheets — and the installer
notes) and "Plumbing elevations", each with only its own walls and items, page by page.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from floorplan_engine.drawing.ceiling_bundles import bundle_marks, bundles_table
from floorplan_engine.drawing.ceiling_legend import ceiling_legend
from floorplan_engine.drawing.ceilings import ceiling_panel
from floorplan_engine.drawing.elevations import ElevationPanel, elevation_panel
from floorplan_engine.drawing.mounting import bends_table, fixings_table, lane_turns
from floorplan_engine.drawing.wire_style import WireLook, ceiling_looks, run_looks
from floorplan_engine.drawing.wiring import cable_layer, lay_out
from floorplan_engine.electrical.ceilings import CeilingView, ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.elevation_views import (
    WallElevation,
    WaterMap,
    electrical_walls,
    plumbing_walls,
)
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.electrical.mounting import mounting_notes
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour, room_geometries
from floorplan_engine.model.scale import sheet_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.sheets.layout import Panel, SheetSpec, stacked, table_panel
from floorplan_engine.sheets.stage_panels import ELEV_NOTES_W, notes_panel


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
    notes: list[Panel] = [notes_panel([tr("elev_notes", lang)], width=ELEV_NOTES_W)]
    if wiring is not None:
        notes += _mounting_panels(wiring, elec, lang)
    return _elevations_spec(
        plan, walls, notes, ceilings, "tab_elevations", "elevations_image", looks, layers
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
) -> SheetSpec:
    """Elevations sheets: the notes, then room by room its ceilings and walls, page by page;
    looks and cable_layers: the cable lines as on the wiring sheet (wire_style.run_looks,
    wiring.cable_layer)."""
    scale = sheet_scale()
    blocks: list[Panel] = []
    for room in plan.rooms:
        blocks += ceilings.get(room.id, [])
        blocks += [
            wall_block(e, scale, plan.language, looks, cable_layers)
            for e in walls
            if e.room == room.id
        ]
    nothing: Callable[[float, float], Panel | None] = lambda w, h: None  # noqa: E731
    return SheetSpec(tab, image, (), body=nothing, wide=True, spill=(*notes, *blocks), paged=True)


def _panel(block: ElevationPanel) -> Panel:
    return Panel(block.width, block.height, block.draw)


def cable_looks(
    plan: Plan, elec: Electrical, wiring: Wiring
) -> tuple[dict[str, WireLook], dict[str, str]]:
    """The cable lines as on the wiring sheet: the look (wire_style.run_looks) and the layer
    (wiring.cable_layer) of each line by its id."""
    looks = run_looks(wiring.runs, group_families(elec))
    classes = line_classes(plan, elec)
    return looks, {r.id: cable_layer(r, classes) for r in wiring.runs}


def wall_block(
    e: WallElevation,
    scale: float,
    language: Language,
    looks: Mapping[str, WireLook] | None = None,
    cable_layers: Mapping[str, str] | None = None,
) -> Panel:
    """The elevation of one wall as a sheet block (drawing.elevations.elevation_panel)."""
    return _panel(elevation_panel(e, scale, language, looks, cable_layers))


def ceiling_blocks(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    wiring: Wiring,
    cable_layers: Mapping[str, str],
) -> list[tuple[CeilingView, list[Panel]]]:
    """Ceiling views room by room in plan order (a floor route plane after the ceiling) at the
    set's scale, each with its fixing rows, then its legend and notes (decision 2026-12-23), the
    table of its dense bundles "Пучки" (ceiling_bundles.bundles_table, 2026-12-23): the page flow
    puts them under the view or in the next column, never over it. No table of the rows' binding
    (2026-12-23, it replaced the decision of 2026-12-22): the step is signed on the lines, the
    spots are in the viewer's cards and out/fixings.csv. The lines look as on a ceiling view
    (wire_style.ceiling_looks), not as on the wiring sheet. The elevations sheets and the room
    files (sheets/room_files.py) share them."""
    lang = plan.language
    conduit = elec.conduit_level
    paths, bundles = lay_out(wiring)
    families = group_families(elec)
    looks = ceiling_looks(wiring.runs, families)
    rooms = room_geometries(plan, contours)
    turns = lane_turns(wiring, paths, conduit)
    rough = fixing_layout(plan, contours, elec, wiring)
    out: list[tuple[CeilingView, list[Panel]]] = []
    for view in ceiling_views(plan, contours, elec, wiring):
        rows = rough.room_rows(view.room, view.plane)
        drops = rough.view_drops(view)
        block = ceiling_panel(
            view,
            wiring,
            paths,
            turns,
            cable_layers,
            looks,
            rows,
            drops,
            sheet_scale(),
            lang,
            bundles,
            rooms,
        )
        marks = bundle_marks(view, wiring, paths, bundles, sheet_scale(), lang)
        legend = ceiling_legend(
            view, wiring, bundles, turns, rows, drops, families, conduit, lang, bool(marks)
        )
        blocks = [_panel(block), _panel(legend)]
        marked = bundles_table(view, marks, lang)
        if marked is not None:
            blocks.append(table_panel(marked))
        out.append((view, blocks))
    return out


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
