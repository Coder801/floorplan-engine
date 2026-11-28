"""The table under the columns of the single-line diagram (single_line.py): number (with the
group colour, as on the plan; red with "!" when the calculation has a major warning for the
group), device (what it is with its poles, the rating), cable (mark, section and length from the
wiring), installed power, current and purpose (read top down, from one top line); light rules
part the columns.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from typing import Any

from floorplan_engine.electrical.estimate.items import cable_title
from floorplan_engine.electrical.estimate.texts import format_number
from floorplan_engine.epd.single_line_layout import COL, LABELS_W, TABLE, Levels, Slot
from floorplan_engine.epd.single_line_svg import (
    ALERT,
    ASSUMED,
    INK,
    MUTED,
    RULE,
    SMALL,
    TEXT,
    Svg,
    kind_name,
)

CHARS_PER_LINE = 34  # purpose, read top down
PURPOSE_LINES = 3


def draw_table(
    out: Svg,
    tier: Sequence[Slot],
    lv: Levels,
    headings: dict[str, str],
) -> None:
    """The rows under the columns: headings on the left, a cell per column, light rules
    between the columns."""
    columns: list[tuple[float, dict[str, Any]]] = []
    x = LABELS_W
    for s in tier:
        columns += s.columns(x)
        x += s.width
    y = lv.table
    bottom = y + sum(h for _, h in TABLE)
    centres = [cx for cx, _ in columns]
    for left, right in itertools.pairwise(centres):
        out.line((left + right) / 2, y, (left + right) / 2, bottom, stroke=RULE, width=0.3)
    if centres:
        edge = min(LABELS_W, centres[0] - COL / 2)
        out.line(edge, y, edge, bottom, stroke=RULE, width=0.3)
    out.line(0, y, x, y, stroke=RULE, width=0.3)
    for key, h in TABLE:
        heading = headings.get(key, "").upper()
        out.text(0.5, y + min(h / 2, 3.5), heading, SMALL, colour=MUTED, bold=True)
        for cx, d in columns:
            _cell(out, key, d, cx, y, h)
        y += h
        if key != TABLE[-1][0]:
            out.line(0, y, x, y, stroke=RULE, width=0.3)


def _cell(out: Svg, key: str, device: dict[str, Any], x: float, y: float, h: float) -> None:
    mid = y + h / 2
    name = str(device.get("group") or "")
    group = out.info.groups.get(name, {})
    if key == "group":
        flagged = name in out.info.flagged
        colour = str(group.get("color") or RULE)
        out.rect(x - 5.5, y + 0.6, 11.0, 1.0, fill=colour, line=False)
        number = (name or str(device["id"])) + (" !" if flagged else "")
        out.text(x, mid + 0.6, number, anchor="middle", bold=True, colour=ALERT if flagged else INK)
    elif key == "device":
        # What it is with its poles, then the rating, then the rest of the label (the leakage)
        out.text(x, y + 2.4, kind_name(device, out.language), SMALL - 0.3, anchor="middle")
        top, _, rest = out.label(device).partition(" ")
        out.text(x, y + 6.0, top, anchor="middle")
        out.text(x, y + 9.3, rest, SMALL, anchor="middle", colour=MUTED)
    elif key == "cable":
        cable = str(group.get("cable") or "")
        if cable:
            # Mark and section as the estimate writes them ("ВВГнг 3×2,5"), then the length
            mark, _, section = cable_title(cable).rpartition(" ")
            star = ASSUMED if group.get("cable_assumed") else ""
            out.text(x, y + 2.4, mark, SMALL, anchor="middle", colour=MUTED)
            out.text(x, y + 5.6, section + star, SMALL + 0.2, anchor="middle")
            length = out.info.lengths.get(name)
            if length:
                out.text(x, y + 8.8, f"{length} {TEXT['m'][out.language]}", SMALL, "middle")
    elif key in ("power", "current") and group.get(key) is not None:
        value = format_number(float(group[key]), 0 if key == "power" else 1)
        if key == "power" and group.get("assumed"):
            value += ASSUMED
        out.text(x, mid, value, SMALL + 0.2, anchor="middle")
    elif key == "purpose":
        # Read top down, every column from the same top line; the first line is the right one
        purpose = str(group.get("purpose") or device.get("title") or "")
        lines = wrap_purpose(purpose + (ASSUMED if group.get("purpose_assumed") else ""))
        step = 3.6
        first = x + (len(lines) - 1) * step / 2
        for i, line in enumerate(lines):
            out.text(first - i * step, y + 2.0, line, down=True)


def wrap_purpose(value: str) -> list[str]:
    """Purpose in lines of CHARS_PER_LINE at word breaks, at most PURPOSE_LINES, then «…»."""
    lines: list[str] = []
    for word in value.split():
        if lines and len(lines[-1]) + 1 + len(word) <= CHARS_PER_LINE:
            lines[-1] += " " + word
        else:
            lines.append(word)
    if len(lines) > PURPOSE_LINES:
        lines = lines[:PURPOSE_LINES]
        lines[-1] = lines[-1][: CHARS_PER_LINE - 1].rstrip() + "…"
    return lines
