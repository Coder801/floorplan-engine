"""Blocks the stage sheets share (sheets/stages.py, sheets/elevation_sheets.py): note lines in
small type, the legend in columns, the estimate with its price notes, block variants as panels.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace

from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.electrical import LegendRow, draw_legend, legend_size
from floorplan_engine.drawing.layers import A_TEXT, TEXT_SMALL_MM, add_text, text_width, wrap
from floorplan_engine.drawing.schedules import estimate_table
from floorplan_engine.electrical.estimate import Estimate
from floorplan_engine.electrical.pricing import Prices, price_notes
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language
from floorplan_engine.sheets.layout import Panel, in_row, stacked, table_panel

ELEV_NOTES_W = 160.0  # width of the elevations explanation, sheet mm
NOTE_STEP = TEXT_SMALL_MM * 1.8
MIDDLE_LEFT = TextEntityAlignment.MIDDLE_LEFT
LEGEND_MIN_ROWS = 3  # rows per legend column, at least


def variant_panels(
    variants: Iterable[tuple[float, float, Callable[[Paperspace, Vec], None]]],
) -> tuple[Panel, ...]:
    """Block variants (width, height, drawing from the top-left corner) as sheet panels."""
    return tuple(Panel(w, h, draw) for w, h, draw in variants)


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


def estimate_panel(
    est: Estimate, prices: Prices | None, language: Language, title: str | None = None
) -> Panel:
    """A stage's estimate on its sheet (a bill of quantities without a price list) and under it
    the price sources (pricing.price_notes) when priced; title — a custom title (plumbing)."""
    priced = prices is not None and prices.priced
    sheet = estimate_table(est, language, priced=priced, title=title)
    estimate = table_panel(sheet)
    if prices is not None and priced:
        lines = price_notes(est, prices, language)
        if lines:
            estimate = stacked(estimate, notes_panel(lines, width=sheet.width))
    return estimate
