"""Stages on sheets: the model of all stages at the current scale (draw_stages) and what goes
on each stage's sheet: schedules, legend, notes, wall elevations, panel front view.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Modelspace, Paperspace
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.ceilings import ceiling_panel, fixing_bands
from floorplan_engine.drawing.electrical import (
    LegendRow,
    draw_electrical,
    draw_legend,
    legend_rows,
    legend_size,
    wiring_legend_rows,
)
from floorplan_engine.drawing.elevations import ElevationPanel, elevation_panel
from floorplan_engine.drawing.floor_heating import draw_floor_heating, heating_table
from floorplan_engine.drawing.furniture import draw_furniture
from floorplan_engine.drawing.general_notes import notes_variants
from floorplan_engine.drawing.heating_legend import heating_legend_variants
from floorplan_engine.drawing.layers import (
    A_DIMS,
    A_DOOR,
    A_SILL,
    A_TEXT,
    A_VPORT,
    A_WALL,
    A_WIND,
    ALL_LAYERS,
    E_BOARD,
    E_DATA,
    E_LED,
    E_LIGHT,
    E_SOCKET,
    E_SWITCH,
    ELECTRICAL_LAYERS,
    F_FURN,
    FLOOR_HEATING_LAYERS,
    LIGHTING_LAYERS,
    PLUMBING_LAYERS,
    TEXT_SMALL_MM,
    WIRING_LAYERS,
    add_text,
    new_document,
    text_width,
    wrap,
)
from floorplan_engine.drawing.lighting import draw_lighting, lighting_model, switch_table
from floorplan_engine.drawing.mounting import bends_table, fixings_table, lane_turns
from floorplan_engine.drawing.panel import draw_panel_front, fit_panel
from floorplan_engine.drawing.panel_table import devices_table, panel_notes
from floorplan_engine.drawing.plan import RoomArea, draw_plan
from floorplan_engine.drawing.plan_legend import plan_legend_variants
from floorplan_engine.drawing.plumbing import draw_plumbing, fixtures_table, pipes_table
from floorplan_engine.drawing.plumbing_legend import legend_variants
from floorplan_engine.drawing.schedules import (
    estimate_table,
    groups_table,
    points_table,
)
from floorplan_engine.drawing.symbols import define_blocks
from floorplan_engine.drawing.tables import Table, draw_table, room_schedule
from floorplan_engine.drawing.wire_style import SYMBOL_GREY, WireLook, run_looks
from floorplan_engine.drawing.wiring import cable_layer, draw_wiring, lay_out, route_areas
from floorplan_engine.drawing.wiring_tables import wiring_notes
from floorplan_engine.electrical.boxes import BOX_SIZE_MM, box_square
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.colors import group_colors, group_families
from floorplan_engine.electrical.elevation_views import (
    WallElevation,
    WaterMap,
    electrical_walls,
    plumbing_walls,
)
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.estimate import build_estimate
from floorplan_engine.electrical.floor_heating import RELEASED as HEATING_RELEASED
from floorplan_engine.electrical.floor_heating import heating_zones
from floorplan_engine.electrical.general_notes import general_notes
from floorplan_engine.electrical.mounting import mounting_notes
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.panel import build_panel, line_classes
from floorplan_engine.electrical.panel_parts import BoardPanel
from floorplan_engine.electrical.pricing import Prices, price_notes
from floorplan_engine.electrical.splices import DEFAULT_SPLICE, splice_cells
from floorplan_engine.electrical.wiring import box_wiring, estimate_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.furniture import Furniture
from floorplan_engine.model.geometry import Contour, Vec
from floorplan_engine.model.plumbing import Plumbing
from floorplan_engine.model.scale import sheet, sheet_scale
from floorplan_engine.model.schema import LIGHT_TYPES, Electrical, Plan, WiringEdits
from floorplan_engine.model.texts import Language, tr
from floorplan_engine.plumbing.estimate import build_estimate as plumbing_estimate
from floorplan_engine.plumbing.estimate import text as plumbing_estimate_text
from floorplan_engine.plumbing.floor_spots import spot_names
from floorplan_engine.plumbing.network_model import Network
from floorplan_engine.plumbing.rows import plumbing_notes, water_views
from floorplan_engine.sheets.layout import (
    Panel,
    SheetSpec,
    beside,
    in_row,
    stacked,
    table_panel,
)

ELEV_NOTES_W = 160.0  # width of the elevations explanation, sheet mm
# What each sheet's viewport shows; furniture (F_FURN) is on the plan and floor heating sheets
PLAN_SHEET_LAYERS = (A_WALL, A_DOOR, A_WIND, A_SILL, A_DIMS, A_TEXT, F_FURN)
ELECTRICAL_SHEET_LAYERS = (A_WALL, A_DOOR, A_WIND, *ELECTRICAL_LAYERS)
# Lighting: walls, lights and switches, links and their numbers; no sockets, panel or groups
LIGHTING_SHEET_LAYERS = (A_WALL, A_DOOR, A_WIND, E_SWITCH, E_LIGHT, E_LED, *LIGHTING_LAYERS)
# Wiring: walls, point symbols and panel, boxes and cables; no routes or electrical sheet labels
WIRING_SHEET_LAYERS = (
    A_WALL,
    A_DOOR,
    A_WIND,
    E_SOCKET,
    E_SWITCH,
    E_LIGHT,
    E_DATA,
    E_LED,
    E_BOARD,
    *WIRING_LAYERS,
)
# Point symbols and the panel on the wiring sheet in grey (2026-12-10): the cables are its subject
WIRING_TINTS = tuple(
    (spec.name, SYMBOL_GREY) for spec in (E_SOCKET, E_SWITCH, E_LIGHT, E_DATA, E_LED, E_BOARD)
)
# Mounting: the wiring sheet plus fixing strokes on the lines
# Plumbing: walls, openings, pipes, fixtures, risers, obstacles; no electrical
PLUMBING_SHEET_LAYERS = (A_WALL, A_DOOR, A_WIND, *PLUMBING_LAYERS)
# Floor heating: walls, openings, furniture, zones, cable, sensor, controllers
FLOOR_HEATING_SHEET_LAYERS = (A_WALL, A_DOOR, A_WIND, F_FURN, *FLOOR_HEATING_LAYERS)
NOTE_STEP = TEXT_SMALL_MM * 1.8
MIDDLE_LEFT = TextEntityAlignment.MIDDLE_LEFT


def schedule_panel(plan: Plan, areas: dict[str, RoomArea]) -> Panel:
    table = room_schedule(plan, areas)
    return table_panel(table)


LEGEND_MIN_ROWS = 3  # rows per legend column, at least


def legend_columns(rows: Sequence[LegendRow]) -> tuple[Panel, ...]:
    """Bottom row variants: the legend (heading, then rows) split into columns of k rows. The
    smaller k, the wider and lower the row; the lowest one that fits is used. Only the icon and
    what it means: counts are in "Points", which colour is which group in "Groups"."""
    title, body = rows[0], list(rows[1:])
    blank = replace(title, text="", step=0.0)  # continuation: no heading, rows level

    def panel(rows: list[LegendRow]) -> Panel:
        width, height = legend_size(rows)
        return Panel(width, height, lambda psp, top_left: draw_legend(psp, rows, top_left))

    def columns(k: int) -> list[Panel]:
        chunks = [body[i : i + k] for i in range(0, len(body), k)] or [[]]
        return [panel([title if n == 0 else blank, *chunk]) for n, chunk in enumerate(chunks)]

    return tuple(
        in_row(columns(k)) for k in range(LEGEND_MIN_ROWS, max(len(body), LEGEND_MIN_ROWS) + 1)
    )


def groups_panel(
    plan: Plan,
    elec: Electrical,
    wiring: Wiring,
    board: BoardPanel | None,
    extra: Sequence[str] = (),
) -> Panel | None:
    """The "Groups" (breaker and power from the "Panel" sheet, cable and length from wiring) with
    notes: about built purposes and assumptions, then extra (wiring calculation)."""
    built = groups_table(plan, elec, wiring, board)
    if built is None:
        return None
    table, notes = built
    lines = [*notes, *extra]
    panel = table_panel(table)
    return stacked(panel, notes_panel(lines, width=table.width)) if lines else panel


def points_spec(
    plan: Plan, elec: Electrical, splices: Mapping[str, str] | None = None
) -> SheetSpec | None:
    """The "Points" sheet (decision 2026-10-28): numbers on the electrical plan → kind, height,
    count, and the joint in the flush box (splices, decision 2026-11-25). The table takes the
    plan's place, in columns if it is too tall."""
    table = points_table(plan, elec, splices)
    if table is None:
        return None

    def body(width: float, height: float) -> Panel | None:
        for k in range(1, len(table.rows) + 1):
            per = -(-len(table.rows) // k)
            parts = [
                replace(table, rows=table.rows[i : i + per], title=table.title if i == 0 else "")
                for i in range(0, len(table.rows), per)
            ]
            if max(t.height for t in parts) > height:
                continue
            panels = [Panel(t.width, t.height, _table_draw(t)) for t in parts]
            out = panels[0]
            for p in panels[1:]:
                out = beside(out, p)
            return out if out.width <= width else None
        return None

    spill = (table_panel(table),)
    return SheetSpec("tab_points", "points_image", (), (), body=body, wide=True, spill=spill)


def _table_draw(table: Table) -> Callable[[Paperspace, Vec], None]:
    return lambda psp, tl: draw_table(psp, table, tl)


def notes_panel(lines: Sequence[str], width: float | None = None) -> Panel:
    """Note lines in small type; width wraps them by words to this width."""
    if width is not None:
        lines = [part for line in lines for part in wrap(line, width, TEXT_SMALL_MM)]
    notes_w = max(text_width(t, TEXT_SMALL_MM) for t in lines)
    notes_h = len(lines) * NOTE_STEP

    def draw_notes(psp: Paperspace, top_left: Vec) -> None:
        for k, text in enumerate(lines):
            at = Vec(top_left.x, top_left.y - (k + 0.5) * NOTE_STEP)
            add_text(psp, text, at, TEXT_SMALL_MM, A_TEXT.name, align=MIDDLE_LEFT, scale=1.0)

    return Panel(notes_w, notes_h, draw_notes)


def wiring_panels(
    plan: Plan,
    wiring: Wiring,
    elec: Electrical,
    language: Language,
    prices: Prices | None = None,
    quantities: Wiring | None = None,
    board: BoardPanel | None = None,
) -> tuple[Panel, Panel]:
    """The "Groups" with wiring calculation notes, and under them the electrical estimate (prices
    from the list on top of the price service, pricing.Prices) or a bill of quantities (prices None,
    no prices): a stage's estimate sits on its sheet. Cable by type with margin comes first in
    the estimate; there is no separate cable type table here. quantities is the wiring for
    estimate quantities (wiring.estimate_wiring); None means the same as on the sheet; board is
    the panel set ("Panel" sheet): breakers and group power, the panel in the estimate."""
    cables = groups_panel(plan, elec, wiring, board, wiring_notes(wiring, language))
    assert cables is not None  # there is wiring, so there are groups
    priced = prices is not None and prices.priced
    est = build_estimate(quantities or wiring, elec, prices or Prices(), language, board)
    sheet = estimate_table(est, language, priced=priced)
    estimate = table_panel(sheet)
    if prices is not None and priced:
        lines = price_notes(est, prices, language)
        if lines:
            estimate = stacked(estimate, notes_panel(lines, width=sheet.width))
    return cables, estimate


def draw_stages(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical | None,
    prices: Prices | None = None,
    edits: WiringEdits | None = None,
    plumbing: tuple[Plumbing, Network] | None = None,
    furniture: Furniture | None = None,
) -> tuple[Drawing, list[SheetSpec]]:
    """Model of all stages at the current scale and sheet descriptions (without the sheets
    themselves). plumbing is plumbing and its network (plumbing/network.build_network): the
    "Plumbing" sheet comes right after the electrical sheets, before the point schedule and the
    elevations. furniture (furniture.yaml) is drawn on its layer, seen on the plan and the floor
    heating sheets."""
    doc = new_document((*ALL_LAYERS, A_VPORT))
    define_blocks(doc)
    msp = doc.modelspace()
    areas = draw_plan(msp, plan, contours)
    if furniture is not None:
        draw_furniture(msp, plan, furniture)
    plan_legends = tuple(Panel(w, h, draw) for w, h, draw in plan_legend_variants(plan))
    specs = [
        SheetSpec(
            "tab_plan",
            "plan_image",
            PLAN_SHEET_LAYERS,
            (schedule_panel(plan, areas),),
            legends=plan_legends,
        )
    ]
    if elec is not None:
        wiring = box_wiring(plan, contours, elec, edits)
        classes = line_classes(plan, elec)
        # The point numbers keep off the junction boxes (white squares on the wiring sheet) and
        # off the cable lines the views lay over them (2026-12-05)
        size = sheet(BOX_SIZE_MM)
        boxes = [box_square(b.anchor, size) for b in wiring.boxes] if wiring is not None else []
        routes = route_areas(wiring, classes, light=False) if wiring is not None else []
        lit = route_areas(wiring, classes, light=True) if wiring is not None else []
        point_labels = draw_electrical(msp, plan, contours, elec, boxes, routes)
        has_points = points_table(plan, elec) is not None
        lines = general_notes(plan, elec, build_panel(plan, elec), points_sheet=has_points)

        def notes(key: str) -> tuple[Panel, ...]:
            title = tr("notes_title", plan.language)
            return tuple(Panel(w, h, draw) for w, h, draw in notes_variants(title, lines, key))

        specs.append(
            SheetSpec(
                "tab_electrical",
                "electrical_image",
                ELECTRICAL_SHEET_LAYERS,
                legends=legend_columns(legend_rows(elec, plan.language)),
                notes=notes("electrical"),
            )
        )
        lighting = lighting_spec(msp, plan, contours, elec, lit)
        if lighting is not None:
            specs.append(lighting)
        if wiring is not None:
            draw_wiring(msp, wiring, elec, classes, point_labels)
            specs.append(
                SheetSpec(
                    "tab_wiring",
                    "wiring_image",
                    WIRING_SHEET_LAYERS,
                    wiring_panels(
                        plan,
                        wiring,
                        elec,
                        plan.language,
                        prices,
                        estimate_wiring(plan, contours, elec, edits),
                        build_panel(plan, elec),
                    ),
                    legends=legend_columns(wiring_legend_rows(elec, plan.language)),
                    notes=notes("wiring"),
                    tints=WIRING_TINTS,
                )
            )
        board = panel_spec(plan, elec)
        if board is not None:
            specs.append(board)
        # No floor heating sheet until the next release (floor_heating.RELEASED)
        heating = (
            floor_heating_spec(msp, plan, contours, elec, plumbing[0] if plumbing else None)
            if HEATING_RELEASED
            else None
        )
        if heating is not None:
            specs.append(heating)
    if plumbing is not None:
        specs.append(plumbing_spec(msp, plan, *plumbing, prices))
    if elec is not None:
        # The point schedule is an appendix at the end: stage sheet numbers do not change
        method = (prices.splice if prices is not None else None) or DEFAULT_SPLICE
        points = points_spec(plan, elec, splice_cells(wiring, elec, method, plan.language))
        if points is not None:
            specs.append(points)
        # Wall elevations also at the end, as many sheets as needed: electrical (each room's
        # ceiling with its lines and fixings goes before its walls), then plumbing
        water = water_views(*plumbing) if plumbing is not None else None
        specs += elevations_specs(plan, contours, elec, wiring, water)
    return doc, specs


def plumbing_spec(
    msp: Modelspace, plan: Plan, plumbing: Plumbing, net: Network, prices: Prices | None
) -> SheetSpec:
    """The "Plumbing" sheet: pipes, fixtures, risers, obstacles; on the right "Fixtures" with notes
    (assumptions, weak spots), "Pipes" and the plumbing estimate; the legend by the title block."""
    draw_plumbing(msp, plan, plumbing, net)
    lang = plan.language
    tables: list[Panel] = []
    fixtures = fixtures_table(plan, plumbing, net)
    notes = plumbing_notes(plan, plumbing, net)
    if fixtures is not None:
        panel = table_panel(fixtures)
        tables.append(stacked(panel, notes_panel(notes, width=fixtures.width)))
    elif notes:
        tables.append(notes_panel(notes, width=ELEV_NOTES_W))
    pipes = pipes_table(plan, net)
    if pipes is not None:
        tables.append(table_panel(pipes))
    priced = prices is not None and prices.priced
    est = plumbing_estimate(net, plumbing, prices or Prices(), lang)
    if est.lines:
        title = plumbing_estimate_text("sheet_title" if priced else "sheet_volumes", lang)
        sheet = estimate_table(est, lang, priced=priced, title=title)
        estimate = table_panel(sheet)
        if prices is not None and priced:
            lines = price_notes(est, prices, lang)
            if lines:
                estimate = stacked(estimate, notes_panel(lines, width=sheet.width))
        tables.append(estimate)
    legends = tuple(Panel(w, h, draw) for w, h, draw in legend_variants(lang))
    return SheetSpec(
        "tab_plumbing", "plumbing_image", PLUMBING_SHEET_LAYERS, tuple(tables), legends=legends
    )


def floor_heating_spec(
    msp: Modelspace,
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    plumbing: Plumbing | None = None,
) -> SheetSpec | None:
    """The "Floor heating" sheet, after the panel: zones, the cable as a serpentine, sensor and
    cold lead, the zones table with the assumptions under it; plumbing names the fixtures cut out
    of the floor. No zones, no sheet."""
    zones = heating_zones(plan, contours, elec)
    if not zones:
        return None
    names = spot_names(plumbing, plan.language) if plumbing is not None else {}
    draw_floor_heating(msp, plan, contours, elec, zones, names)
    built = heating_table(plan, elec, zones)
    assert built is not None
    table, notes = built
    panel = stacked(table_panel(table), notes_panel(notes, width=table.width))
    legends = tuple(Panel(w, h, draw) for w, h, draw in heating_legend_variants(plan.language))
    return SheetSpec(
        "tab_floor_heating",
        "floor_heating_image",
        FLOOR_HEATING_SHEET_LAYERS,
        (panel,),
        legends=legends,
    )


def lighting_spec(
    msp: Modelspace,
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical,
    routes: Sequence[BaseGeometry] = (),
) -> SheetSpec | None:
    """The "Lighting" sheet, right after electrical: switch links and the "Switches" table, a
    legend of lights only. No lights, no sheet."""
    if not any(p.type in LIGHT_TYPES for p in elec.points):
        return None
    draw_lighting(msp, plan, contours, elec, routes)
    lang = plan.language
    tables: list[Panel] = []
    built = switch_table(plan, elec)
    if built is not None:
        table, notes = built
        panel = table_panel(table)
        tables.append(stacked(panel, notes_panel(notes, width=table.width)) if notes else panel)
    return SheetSpec(
        "tab_lighting",
        "lighting_image",
        LIGHTING_SHEET_LAYERS,
        tables=tuple(tables),
        legends=legend_columns(legend_rows(lighting_model(elec), lang)),
    )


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
    the drawing and the bend radii. No walls with electrical items and no ceilings, no sheets."""
    ceilings = _ceiling_blocks(plan, contours, elec, wiring) if wiring is not None else {}
    if not walls and not ceilings:
        return None
    lang = plan.language
    notes: list[Panel] = [notes_panel([tr("elev_notes", lang)], width=ELEV_NOTES_W)]
    if wiring is not None:
        notes += _mounting_panels(wiring, elec, lang)
    looks = run_looks(wiring.runs, group_families(elec)) if wiring is not None else {}
    classes = line_classes(plan, elec)
    layers = {r.id: cable_layer(r, classes) for r in wiring.runs} if wiring is not None else {}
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
            _panel(elevation_panel(e, scale, plan.language, looks, cable_layers))
            for e in walls
            if e.room == room.id
        ]
    nothing: Callable[[float, float], Panel | None] = lambda w, h: None  # noqa: E731
    return SheetSpec(tab, image, (), body=nothing, wide=True, spill=(*notes, *blocks), paged=True)


def _panel(block: ElevationPanel) -> Panel:
    return Panel(block.width, block.height, block.draw)


def _ceiling_blocks(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> dict[str, list[Panel]]:
    """Ceiling views by room (a floor route plane after the ceiling) at the set's scale."""
    lang = plan.language
    conduit = elec.conduit_level
    paths, plane_bundles = lay_out(wiring)
    turns = lane_turns(wiring, paths, conduit)
    spots = fixing_bands(wiring, plane_bundles, conduit)
    classes = line_classes(plan, elec)
    cable_layers = {r.id: cable_layer(r, classes) for r in wiring.runs}
    looks = run_looks(wiring.runs, group_families(elec))
    out: dict[str, list[Panel]] = {}
    for view in ceiling_views(plan, contours, elec, wiring):
        block = ceiling_panel(
            view, wiring, paths, turns, cable_layers, looks, spots, sheet_scale(), lang
        )
        out.setdefault(view.room, []).append(_panel(block))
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


def panel_spec(plan: Plan, elec: Electrical) -> SheetSpec | None:
    """The "Panel" sheet: the panel front view centred in the plan section, devices with load and
    weak spots on the right. No groups, no sheet."""
    panel = build_panel(plan, elec)
    if panel is None:
        return None
    lang = plan.language
    colors = group_colors(elec)
    name = elec.board.name if elec.board is not None else "ЩР"

    def body(width: float, height: float) -> Panel | None:
        fit = fit_panel(panel, width, height)
        if fit is None:
            return None
        return Panel(
            fit.width,
            fit.height,
            lambda psp, tl: draw_panel_front(psp, panel, fit, tl, colors, name, lang),
        )

    table = devices_table(panel, lang, colors)
    tables = stacked(
        table_panel(table),
        notes_panel(panel_notes(panel, lang), width=table.width),
    )
    return SheetSpec("tab_panel", "panel_image", (), (tables,), body=body)
