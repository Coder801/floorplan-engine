"""General notes of the electrical and wiring sheets ("Общие указания", decision 2026-11-28):
lines built from the model only, nothing invented.

Units and the floor datum, the ceiling height (marked if it is the default), the mounting
heights the points actually use (a range per kind: the model has no default height, every wall
point carries its own), the cable types by line purpose (panel groups, low-voltage cables
without a group; a type the code chose is marked *), the RCD protection by purpose (by the panel
scheme or the model), references to the "Points" and "Panel" sheets when the set has them, and
one fixed line with the norms. The sheet block is drawn by sheets/stages.py.
"""

from __future__ import annotations

from collections.abc import Sequence

from floorplan_engine.electrical.groups import ASSUMED
from floorplan_engine.electrical.panel import line_purpose
from floorplan_engine.electrical.panel_parts import BoardPanel, LinePurpose
from floorplan_engine.model.schema import SWITCH_TYPES, Electrical, Plan, PointType
from floorplan_engine.model.texts import Language, tr

PURPOSES: tuple[LinePurpose, ...] = ("light", "socket", "device", "low")


def _range(heights: Sequence[float]) -> str:
    """ "300" or "100–2200", mm."""
    lo, hi = min(heights), max(heights)
    return f"{lo:g}" if lo == hi else f"{lo:g}–{hi:g}"


def _heights(elec: Electrical, language: Language) -> list[str]:
    """Mounting height ranges of sockets and switches present in the model."""
    kinds = (("notes_h_socket", {PointType.SOCKET}), ("notes_h_switch", SWITCH_TYPES))
    out: list[str] = []
    for key, types in kinds:
        heights = [p.height for p in elec.points if p.type in types and p.height is not None]
        if heights:
            out.append(tr(key, language, h=_range(heights)))
    return out


def _cables(elec: Electrical, panel: BoardPanel | None) -> dict[LinePurpose, list[str]]:
    """Cable types by purpose, in panel order; low-voltage from cables without a group."""
    points = {p.id: p for p in elec.points}
    out: dict[LinePurpose, list[str]] = {}
    for g in panel.groups if panel is not None else ():
        marks = out.setdefault(line_purpose(g, points), [])
        for mark in (m.strip() for m in g.cable.split(",")):
            mark += ASSUMED if g.cable_assumed else ""
            if mark and mark not in marks:
                marks.append(mark)
    for c in elec.cables:
        if c.group is None and c.cable not in out.setdefault("low", []):
            out["low"].append(c.cable)
    return {p: out[p] for p in PURPOSES if out.get(p)}


def _rcd(elec: Electrical, panel: BoardPanel, language: Language) -> list[str]:
    """One line per leakage rating: the purposes it protects; a purpose with only some of its
    groups protected lists those groups."""
    points = {p.id: p for p in elec.points}
    by_purpose: dict[LinePurpose, list[str]] = {}
    for g in panel.groups:
        by_purpose.setdefault(line_purpose(g, points), []).append(g.group)
    ratings: dict[str, dict[LinePurpose, list[str]]] = {}
    for g in panel.groups:
        if g.rcd is not None:
            ratings.setdefault(g.rcd, {}).setdefault(line_purpose(g, points), []).append(g.group)
    out: list[str] = []
    for rating, purposes in ratings.items():
        items = []
        for purpose in PURPOSES:
            groups = purposes.get(purpose)
            if not groups:
                continue
            name = tr(f"notes_p_{purpose}", language)
            whole = groups == by_purpose[purpose]
            items.append(name if whole else f"{name} ({', '.join(groups)})")
        out.append(tr("notes_rcd", language, rcd=rating, items="; ".join(items)))
    return out


def general_notes(
    plan: Plan,
    elec: Electrical,
    panel: BoardPanel | None,
    *,
    points_sheet: bool,
) -> list[str]:
    """Numbered lines of the general notes in the project language (without numbers: the sheet
    numbers them). points_sheet: the set has the "Points" sheet; the "Panel" sheet is there
    when panel is not None."""
    lang = plan.language
    default = "" if "ceiling_height" in plan.model_fields_set else tr("wiring_default", lang)
    lines = [
        tr("notes_units", lang),
        tr("notes_ceiling", lang, h=f"{plan.ceiling_height:g}", default=default),
    ]
    heights = _heights(elec, lang)
    if heights:
        where = tr("notes_heights_where", lang, sheet=tr("tab_electrical", lang))
        where += tr("notes_heights_points", lang, sheet=tr("tab_points", lang)) * points_sheet
        lines.append(tr("notes_heights", lang, items=", ".join(heights)) + where)
    cables = _cables(elec, panel)
    if cables:
        items = [f"{tr(f'notes_p_{p}', lang)} — {', '.join(m)}" for p, m in cables.items()]
        line = tr("notes_cable", lang, items="; ".join(items))
        if any(m.endswith(ASSUMED) for marks in cables.values() for m in marks):
            line += f" ({tr('wiring_mark_note', lang)})"
        lines.append(line)
    if panel is not None:
        lines += _rcd(elec, panel, lang)
        lines.append(tr("notes_panel", lang, sheet=tr("tab_panel", lang)))
    lines.append(tr("notes_norms", lang))
    return lines
