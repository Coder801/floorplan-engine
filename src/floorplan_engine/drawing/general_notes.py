"""General notes block on a sheet ("Общие указания", decision 2026-11-28): a heading and
numbered lines with a hanging indent, in small type, by the legend (sheets/layout.fit_bottom).
The lines come from the model (electrical/general_notes.py). Variants differ by the line width
the text wraps to; the layout takes the widest that fits beside the legend.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import E_TEXT, TEXT_DIM_MM, TEXT_SMALL_MM, text_width, wrap
from floorplan_engine.drawing.plan import add_text
from floorplan_engine.model.geometry import Vec

NOTES_WIDTHS_MM = (180.0, 150.0, 120.0, 100.0, 80.0)  # wrap widths, widest first, sheet mm
NOTES_STEP_MM = TEXT_SMALL_MM * 1.8  # line pitch, as the notes under tables
NOTES_TITLE_GAP_MM = 1.0  # between the heading and the first line, sheet mm

NotesDraw = Callable[[Paperspace, Vec], None]
NoteRow = tuple[str, str]  # number ("1." or "" for a wrapped part) and text


def _rows(lines: Sequence[str], width: float, indent: float) -> list[NoteRow]:
    out: list[NoteRow] = []
    for k, line in enumerate(lines, start=1):
        parts = wrap(line, width - indent, TEXT_SMALL_MM)
        out += [(f"{k}." if n == 0 else "", part) for n, part in enumerate(parts)]
    return out


def _size(title: str, rows: Sequence[NoteRow], indent: float) -> tuple[float, float]:
    width = max(
        text_width(title, TEXT_DIM_MM),
        *(indent + text_width(text, TEXT_SMALL_MM) for _, text in rows),
    )
    return width, TEXT_DIM_MM + NOTES_TITLE_GAP_MM + len(rows) * NOTES_STEP_MM


def _draw(
    psp: Paperspace, tl: Vec, *, title: str, rows: Sequence[NoteRow], indent: float, key: str
) -> None:
    left = TextEntityAlignment.MIDDLE_LEFT
    with tagged(psp, "notes", key):
        at = Vec(tl.x, tl.y - TEXT_DIM_MM / 2)
        add_text(psp, title, at, TEXT_DIM_MM, E_TEXT.name, align=left, scale=1.0)
        y = tl.y - TEXT_DIM_MM - NOTES_TITLE_GAP_MM
        for number, text in rows:
            mid = y - NOTES_STEP_MM / 2
            if number:
                add_text(
                    psp, number, Vec(tl.x, mid), TEXT_SMALL_MM, E_TEXT.name, align=left, scale=1.0
                )
            add_text(
                psp,
                text,
                Vec(tl.x + indent, mid),
                TEXT_SMALL_MM,
                E_TEXT.name,
                align=left,
                scale=1.0,
            )
            y -= NOTES_STEP_MM


def notes_variants(
    title: str, lines: Sequence[str], key: str
) -> list[tuple[float, float, NotesDraw]]:
    """Block variants (width, height, drawing from the top-left corner, sheet mm), widest
    first; key tags the block (ids.py: notes:<key>). No lines, no variants."""
    if not lines:
        return []
    indent = text_width(f"{len(lines)}. ", TEXT_SMALL_MM)
    out: list[tuple[float, float, NotesDraw]] = []
    seen: list[list[NoteRow]] = []
    for width in NOTES_WIDTHS_MM:
        rows = _rows(lines, width, indent)
        if rows in seen:
            continue
        seen.append(rows)
        w, h = _size(title, rows, indent)

        def draw(psp: Paperspace, tl: Vec, rows: list[NoteRow] = rows) -> None:
            _draw(psp, tl, title=title, rows=rows, indent=indent, key=key)

        out.append((w, h, draw))
    return out
