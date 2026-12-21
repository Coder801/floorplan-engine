"""Panel rails (panel.py): devices by enclosure rail and by kind (shared, breakers, RCBOs), the
enclosure from the catalogue, the comb busbars and the plain DIN rows of the device table.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import groupby

from floorplan_engine.electrical.panel_parts import BoardPanel, Device, Warning, both
from floorplan_engine.model.panel_catalog import (
    ENCLOSURE_BY_ARTICLE,
    ENCLOSURES,
    DeviceKind,
    Enclosure,
    fitted_enclosure,
)

# Shared devices go in this order on their rail; then the breaker rails (and RCDs), below
# them the RCBO rails (double busbar L + N)
COMMON_KINDS = (
    DeviceKind.INPUT,
    DeviceKind.RELAY,
    DeviceKind.SPD,
    DeviceKind.CHANGEOVER,
    DeviceKind.ATS,
    DeviceKind.OUTPUT,
    DeviceKind.FEED,
    DeviceKind.CONTACTOR,
)


def row_kind(d: Device) -> str:
    """Device rail: common for shared devices, double for RCBOs, single for the rest."""
    if d.kind in COMMON_KINDS:
        return "common"
    return "double" if d.kind is DeviceKind.DIFF else "single"


def rcd_blocks(devices: Sequence[Device]) -> list[list[Device]]:
    """Devices in order as blocks: a shared RCD with the breakers right behind it that it feeds
    is one block, any other device a block of its own."""
    out: list[list[Device]] = []
    feeds: tuple[str, ...] = ()
    for d in devices:
        if d.kind is DeviceKind.RCD:
            out.append([d])
            feeds = d.feeds
        elif feeds and d.kind is DeviceKind.BREAKER and d.group in feeds:
            out[-1].append(d)
        else:
            out.append([d])
            feeds = ()
    return out


def panel_rows(devices: Sequence[Device], per_row: int) -> list[list[Device]] | None:
    """Devices by enclosure rail: shared, breakers, RCBOs, each kind from its own rail, in order
    within a kind (main first, then backup); a device is never split between rails. A shared RCD
    and its breakers (rcd_blocks) stay on one rail: a block that does not fit the rest of a rail
    starts a new one; only a block wider than a rail is split, device by device.
    None if a device is wider than a rail."""
    rows: list[list[Device]] = []
    for kind in ("common", "single", "double"):
        devs = [d for d in devices if row_kind(d) == kind]
        if kind == "common":
            devs.sort(key=lambda d: COMMON_KINDS.index(d.kind))
        used = per_row + 1
        for block in rcd_blocks(devs):
            width = sum(d.modules for d in block)
            if width <= per_row and used + width > per_row:
                rows.append([])
                used = 0
            for d in block:
                if d.modules > per_row:
                    return None
                if used + d.modules > per_row:
                    rows.append([])
                    used = 0
                rows[-1].append(d)
                used += d.modules
    return rows


BUSBAR_MODULES = 54  # a comb busbar is bought as a 1 m bar and cut on site


def busbar_runs(panel: BoardPanel) -> list[tuple[int, int]]:
    """Comb busbar pieces of the group rails as (poles, modules): they join the devices from
    above instead of wire jumpers. A piece is a run of neighbours on one rail fed together: main
    and backup apart, the groups behind the master switch contactor apart, the breakers under a
    shared RCD on a piece of their own (fed from its output). Breaker rails take a phase comb,
    RCBO rails a double one (L + N); on a three-phase panel the main bus takes all three phases,
    the backup bus and a shared RCD stay on one. A lone device is wired, not combed; shared
    devices (input, relay, ATS…) are joined by jumpers."""
    under = {g: d.id for d in panel.devices if d.kind is DeviceKind.RCD for g in d.feeds}

    def fed(d: Device) -> tuple[bool, bool, str | None]:
        rcd = under.get(d.group or "") if d.kind is DeviceKind.BREAKER else None
        return d.reserve, d.master, rcd

    out: list[tuple[int, int]] = []
    for row in panel.rows:
        if not row or row_kind(row[0]) == "common":
            continue
        double = row_kind(row[0]) == "double"
        for (reserve, _, rcd), run in groupby(row, key=fed):
            devices = list(run)
            if len(devices) < 2:
                continue
            three = panel.phases == 3 and not reserve and rcd is None
            poles = (3 if three else 1) + (1 if double else 0)
            out.append((poles, sum(d.modules for d in devices)))
    return out


def busbars(panel: BoardPanel) -> dict[int, int]:
    """1 m comb busbars to buy, by poles: the pieces (busbar_runs) are cut from as few bars as
    they fit in, longest first; an offcut goes to the next piece."""
    out: dict[int, int] = {}
    for poles in sorted({p for p, _ in busbar_runs(panel)}):
        left: list[int] = []  # modules left in each bar
        for modules in sorted((m for p, m in busbar_runs(panel) if p == poles), reverse=True):
            while modules > 0:  # a piece longer than a bar takes whole bars first
                k = next(
                    (k for k, free in enumerate(left) if free >= min(modules, BUSBAR_MODULES)), None
                )
                if k is None:
                    left.append(BUSBAR_MODULES)
                    k = len(left) - 1
                cut = min(modules, left[k])
                left[k] -= cut
                modules -= cut
        out[poles] = len(left)
    return out


def choose_enclosure(
    devices: Sequence[Device], article: str | None = None
) -> tuple[Enclosure, list[list[Device]], Warning | None]:
    """Enclosure and devices by its rails. If an article is given and the devices fit, use it;
    otherwise the smallest catalogue panel with 12-module rails they fit in (fewer modules, then
    lower), with a remark if the given one did not fit. A rail never takes more than 12 modules
    by itself (decision 2026-12-21, replaces 2026-11-25 "18-module rails before an on-site
    box"): wider rails only when asked for by article. If no such panel takes them, an on-site
    enclosure with 12-module rails (more rails, not wider ones) and a remark."""
    asked = ENCLOSURE_BY_ARTICLE.get(article) if article else None
    narrow = min(e.per_row for e in ENCLOSURES)
    order = sorted(
        (e for e in ENCLOSURES if e.per_row == narrow), key=lambda e: (e.modules, e.height)
    )
    if asked is not None:
        order.insert(0, asked)
    for enc in order:
        rows = panel_rows(devices, enc.per_row)
        if rows is not None and len(rows) <= enc.rows:
            note = None
            if asked is not None and enc is not asked:
                note = Warning("major", both("w_enclosure", a=asked.article, b=enc.article))
            return enc, rows, note
    # On-site enclosure: rails of 12 modules too, more rails instead of wider ones; wider only
    # for a device that does not fit such a rail
    per_row = max(narrow, *(d.modules for d in devices))
    rows = panel_rows(devices, per_row) or [list(devices)]
    total = sum(d.modules for d in devices)
    note = Warning("major", both("w_enclosure_none", m=total, n=narrow))
    return fitted_enclosure(len(rows), per_row), rows, note


def ceil_div(a: int, b: int) -> int:
    return -(-a // b)


def row_modules(devices: Sequence[Device]) -> int:
    """Modules per rail: 12 if four rails are enough, otherwise 18 or 24."""
    total = sum(d.modules for d in devices)
    return next((n for n in (12, 18, 24) if ceil_div(total, n) <= 4), 24)


def din_rows(devices: Sequence[Device], per_row: int | None = None) -> list[list[Device]]:
    """Devices on DIN rails in order; a device is never split between rails, the backup bus starts
    on a new rail."""
    if per_row is None:
        per_row = row_modules(devices)
    rows: list[list[Device]] = [[]]
    used = 0
    reserve = False
    for d in devices:
        fresh = d.reserve and not reserve  # backup bus starts on its own rail
        reserve = reserve or d.reserve
        if (used + d.modules > per_row or fresh) and rows[-1]:
            rows.append([])
            used = 0
        rows[-1].append(d)
        used += d.modules
    return rows
