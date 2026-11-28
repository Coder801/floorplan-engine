"""Single-line diagram of the panel as SVG, from the panel page of a built .epd (key `panel`,
docs/epd-format.md, «Щит в лицо»), for the estimate report: the classic panel form, top down.

Layout: the grid comes in at the top left through the input and the voltage relay(s) to the
main bus; top right is the design block — installed power, demand factor, design power and
current, supply (230 V one phase or 400 V three), earthing system, input breaker. Everything
else hangs off a bus as a column, left to right:
- the surge protector (`spd`) — its own branch from the main bus down to earth;
- groups: a breaker or an RCBO straight from the bus, or an RCD over its own bus with the
  breakers it feeds;
- a master-switch contactor: the groups it cuts (`master`) hang off a lower bus behind it,
  the rest stay before it; its control breaker SF1 (electrical/master.CONTROL_ID) is a control
  circuit, not a line: it ends in the coil of the contactor(s), with no cable and no column;
- backup (`external`, `reserve`): the inverter feed QS2 drops from the main bus to the
  inverter U1, its output QS3 goes to input II of the bypass switch SA1 (or the ATS KM1), input I
  comes straight from the main bus; a generator without a feed comes in at a plug terminal.
  The switch feeds the backup bus with its groups and its own contactor; on the way is the
  N–PE link of backup mode (`npe_relay`): drawn solid when the model has it, dashed with "?"
  when it is not known or absent — RCDs on backup do not trip without it.
Under the columns is the table: number (with the group colour, as on the plan; red with "!"
when the calculation has a major warning for the group), device (what it is with its poles,
the rating), cable (mark, section and length from the wiring), installed power, current and
purpose (read top down, from one top line); light rules part the columns. Values the
calculation assumed carry "*" (ASSUMED), as in the viewer. A panel wider than the page goes
on in more tiers, each in its own frame with its own table; a bus that goes on from the tier
above comes in dashed from the left; a tier never splits an RCD or the backup block.

Symbols after IEC 60617: breaker — contact with a cross, RCD — contact with a sensing box,
RCBO — both, contactor — contact with a half-circle, its coil — a narrow box, changeover — a
blade between contacts I and II, voltage relay — box "U", surge protector — box with a
varistor stroke to earth, inverter — box "= / ~". Drawn in mm, plain SVG with the text in the
page font; the same panel always gives the same SVG.

The slots and tiers are laid out by single_line_layout.py, the SVG writer and device symbols are
in single_line_svg.py, the table under the columns in single_line_table.py.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from floorplan_engine.electrical.estimate.texts import format_number
from floorplan_engine.epd.single_line_layout import (
    BACKUP,
    BACKUP_CUT,
    CHAIN_KINDS,
    LABELS_W,
    MAIN,
    MAIN_CUT,
    Levels,
    Slot,
    bus_slots,
    split_tiers,
    tier_levels,
)
from floorplan_engine.epd.single_line_svg import (
    ALERT,
    ASSUMED,
    DEVICE_H,
    INK,
    MUTED,
    PAD,
    SMALL,
    TEXT,
    PanelInfo,
    Svg,
    kind_name,
    n,
    symbol,
)
from floorplan_engine.epd.single_line_table import draw_table
from floorplan_engine.model.texts import Language

CHAIN_X = 7.0  # the input line
CHAIN_STEP = 14.0  # a shared device in the chain with its lead
BUS = 0.8  # buses
CABLE = 0.9  # outgoing cables, in the group colour


def single_line_svgs(
    panel: dict[str, Any],
    grid: str,
    headings: dict[str, str],
    width: float,
    language: Language = "ru",
    lengths: dict[str, str] | None = None,
) -> list[str]:
    """The diagram of panel (the `panel` key of the panel page) as SVG strings, one framed
    tier each, at most width mm wide (unless one slot is wider) and sized in mm. grid is the
    caption of the input line; headings — the table rows by key (group, device, cable, power,
    current, purpose); language — of the captions; lengths — cable length per group, m, as the
    wiring sheet writes it ("51,6"), none — the cable row has no length."""
    devices: list[dict[str, Any]] = list(panel.get("devices") or [])
    info = PanelInfo(
        groups=panel.get("groups") or {},
        lengths=lengths or {},
        flagged=frozenset(
            str(w["group"])
            for w in panel.get("warnings") or []
            if w.get("severity") == "major" and w.get("group")
        ),
        input_assumed=bool((panel.get("input") or {}).get("assumed")),
        contactors=tuple(d["id"] for d in devices if d["kind"] == "contactor"),
        npe=panel.get("npe_relay"),
        language=language,
    )
    chain = [d for d in devices if d["kind"] in CHAIN_KINDS]
    slots = bus_slots(devices, panel.get("external"))
    svgs: list[str] = []
    begun: set[str] = set()
    tiers = split_tiers(slots, width - 2 * PAD - LABELS_W)
    # Every tier in a frame of the same width: the widest tier's
    frame = LABELS_W + max(sum(s.width for s in t) for t in tiers)
    for i, tier in enumerate(tiers):
        top = 12.0 + len(chain) * CHAIN_STEP if i == 0 else 6.0
        levels = tier_levels(top, tier, first=i == 0)
        out = Svg(info)
        if i == 0:
            _chain(out, chain, grid, top)
            _design(out, panel, frame)
            begun.add(MAIN)
        _tier(out, tier, levels, begun, first=i == 0)
        draw_table(out, tier, levels, headings)
        svgs.append(out.svg(frame, levels.height))
    return svgs


def assumed_any(panel: dict[str, Any]) -> bool:
    """Whether the diagram carries an ASSUMED mark: the input, a device or a group value."""
    groups: dict[str, dict[str, Any]] = panel.get("groups") or {}
    return (
        bool((panel.get("input") or {}).get("assumed"))
        or bool((panel.get("totals") or {}).get("demand_assumed"))
        or any(d.get("assumed") for d in panel.get("devices") or [])
        or any(
            g.get(k)
            for g in groups.values()
            for k in ("assumed", "cable_assumed", "purpose_assumed")
        )
    )


def _chain(out: Svg, chain: Sequence[dict[str, Any]], grid: str, bus: float) -> None:
    """The input from the top down to the bus, the shared devices on it, captions right."""
    x = CHAIN_X
    out.text(x - 2.0, 3.0, grid, bold=True)
    y = 7.0
    for d in chain:
        out.line(x, y, x, y + CHAIN_STEP - DEVICE_H)
        y += CHAIN_STEP - DEVICE_H
        symbol(out, d, x, y)
        out.caption(x + 5.0, y, d)
        y += DEVICE_H
    out.line(x, y, x, bus)


def _design(out: Svg, panel: dict[str, Any], right: float) -> None:
    """The design block at the top right: loads, supply, earthing, the input breaker."""
    lang = out.language
    totals = panel.get("totals") or {}

    def t(key: str) -> str:
        return TEXT[key][lang]

    def kw(watts: object) -> str:
        return format_number(float(str(watts)) / 1000, 1)

    lines: list[str] = []
    if totals:
        lines.append(
            f"{t('installed')} {kw(totals.get('installed', 0))} {t('kw')} · "
            f"{t('demand')} {format_number(float(totals.get('demand', 0)), 2)}"
            f"{ASSUMED if totals.get('demand_assumed') else ''} · "
            f"{t('calculated')} {kw(totals.get('calculated', 0))} {t('kw')} · "
            f"{t('current')} {format_number(float(totals.get('current', 0)), 1)} {t('a')}"
        )
    supply = t("three_phase") if panel.get("phases") == 3 else t("one_phase")
    earthing = str(panel.get("earthing") or "TN-C-S")
    label = str((panel.get("input") or {}).get("label") or "")
    star = ASSUMED if out.info.input_assumed else ""
    lines.append(f"{supply} · {earthing} · {t('input')} {label}{star}".rstrip(" ·"))
    for i, line in enumerate(lines):
        out.text(right, 3.0 + i * 4.0, line, anchor="end", bold=i == 0)


def _tier(
    out: Svg,
    tier: Sequence[Slot],
    lv: Levels,
    begun: set[str],
    first: bool,
) -> None:
    """Buses, branches, breakers and cable ends of one tier; begun — buses with taps in the
    tiers above (they come in dashed from the left), updated."""
    x = LABELS_W
    taps: dict[str, list[float]] = {}

    def tap(bus: str, at: float) -> None:
        taps.setdefault(bus, []).append(at)

    for s in tier:
        centre = x + s.width / 2
        y = lv.buses[s.bus]
        if s.kind == "contactor":
            cx = x + 6.0
            cut = MAIN_CUT if s.bus == MAIN else BACKUP_CUT
            tap(s.bus, cx)
            out.line(cx, y, cx, y + 4.0)
            symbol(out, s.device, cx, y + 4.0)
            out.caption(cx + 5.0, y + 4.0, s.device)
            out.line(cx, y + 4.0 + DEVICE_H, cx, lv.buses[cut])
            tap(cut, cx)
        elif s.kind == "control":
            cx = x + 4.0
            tap(s.bus, cx)
            _control(out, s.device, cx, y)
        elif s.kind == "block":
            _backup(out, s, x, lv, tap)
        elif s.kind == "spd":
            tap(s.bus, centre)
            _spd(out, s.device, centre, y)
        elif s.kind == "rcd":
            tap(s.bus, centre)
            out.line(centre, y, centre, lv.rcd)
            symbol(out, s.device, centre, lv.rcd)
            out.caption(centre - 3.6, lv.rcd, s.device, anchor="end")
            out.line(centre, lv.rcd + DEVICE_H, centre, lv.sub)
            xs = [cx for cx, _ in s.columns(x)]
            if xs:
                out.line(min(xs[0], centre), lv.sub, max(xs[-1], centre), lv.sub, width=BUS)
                out.dot(centre, lv.sub)
            for fx, d in zip(xs, s.feeds, strict=True):
                _group(out, d, fx, lv.sub, lv)
        else:
            tap(s.bus, centre)
            _group(out, s.device, centre, y, lv)
        x += s.width
    for bus, xs in taps.items():
        y = lv.buses[bus]
        start = min(xs)
        if first and bus == MAIN:  # the main bus starts at the input
            start = CHAIN_X
        elif bus in begun:  # it goes on from the tier above: dashed in from the left
            out.line(LABELS_W - 6.0, y, start, y, width=BUS, dash=True)
        out.line(start, y, max(xs), y, width=BUS)
        for cx in xs:
            out.dot(cx, y)
        begun.add(bus)


def _control(out: Svg, device: dict[str, Any], x: float, bus: float) -> None:
    """The master-switch control circuit: its breaker, then a thin line to the contactor coil
    (a narrow box), captioned with the contactors it drives; no cable, no table column."""
    top = bus + 4.0
    out.line(x, bus, x, top)
    symbol(out, device, x, top)
    out.caption(x + 4.0, top, device)
    coil = top + DEVICE_H + 6.0
    out.line(x, top + DEVICE_H, x, coil)
    out.rect(x - 1.5, coil, 3.0, 5.0)
    ids = ", ".join(out.info.contactors)
    out.text(x + 4.0, coil + 1.6, ids, SMALL, bold=True)
    out.text(x + 4.0, coil + 4.6, TEXT["coil"][out.language], SMALL, colour=MUTED)
    out.line(x, coil + 5.0, x, coil + 7.0)
    for i, half in enumerate((1.6, 1.0, 0.4)):  # the coil returns to N: a short earth-like stub
        out.line(x - half, coil + 7.0 + i * 0.8, x + half, coil + 7.0 + i * 0.8)


def _backup(out: Svg, s: Slot, x: float, lv: Levels, tap: Any) -> None:
    """Feed → inverter → output → input II of the switch, input I from the main bus, the
    switch output down through the N–PE link of backup mode to the backup bus."""
    top = lv.buses[MAIN]
    xf, xs = x + 10.0, x + 27.0  # the inverter line, the switch
    contact = top + 38.0  # the switch inputs
    feed, source, output, switch = (s.block[k] for k in ("feed", "source", "output", "switch"))
    y = top
    if feed is not None:
        tap(MAIN, xf)
        out.line(xf, y, xf, y + 3.0)
        symbol(out, feed, xf, y + 3.0)
        out.caption(xf - 3.6, y + 3.0, feed, anchor="end")
        y += 3.0 + DEVICE_H
    if source["kind"] == "inverter":
        out.line(xf, y, xf, top + 14.0)
        out.rect(xf - 4.0, top + 14.0, 8.0, 9.0)
        out.path(f"M{n(xf - 4.0)} {n(top + 23.0)}L{n(xf + 4.0)} {n(top + 14.0)}")
        out.text(xf - 1.8, top + 16.6, "=", SMALL, anchor="middle")
        out.text(xf + 1.8, top + 20.6, "~", SMALL + 0.4, anchor="middle")
        out.text(xf - 5.0, top + 16.8, source["id"], anchor="end", bold=True)
        out.text(xf - 5.0, top + 20.2, kind_name(source, out.language), SMALL, anchor="end")
        y = top + 23.0
    else:  # a generator plugged in by hand: a terminal
        out.circle(xf, top + 20.0, 1.2, fill="#ffffff")
        out.text(xf - 2.6, top + 18.3, source["id"], anchor="end", bold=True)
        out.text(xf - 2.6, top + 21.7, kind_name(source, out.language), SMALL, anchor="end")
        y = top + 21.2
    if output is not None:
        out.line(xf, y, xf, top + 26.0)
        symbol(out, output, xf, top + 26.0)
        out.caption(xf - 3.6, top + 26.0, output, anchor="end")
        y = top + 26.0 + DEVICE_H
    out.line(xf, y, xf, contact)
    out.line(xf, contact, xs - 2.5, contact)
    # Input I straight from the main bus
    tap(MAIN, xs + 2.5)
    out.line(xs + 2.5, top, xs + 2.5, contact)
    # The switch: contacts I (right) and II (left), the blade on I, the output down
    pivot = contact + 8.0
    out.line(xs - 2.5, contact, xs - 2.5, contact + 1.5)
    out.line(xs + 2.5, contact, xs + 2.5, contact + 1.5)
    out.line(xs, pivot, xs + 2.3, contact + 1.9)
    out.circle(xs, pivot, 0.5, fill="#ffffff")
    out.text(xs - 2.5, contact - 2.2, "II", SMALL, anchor="middle", colour=MUTED)
    out.text(xs + 4.6, contact - 2.2, "I", SMALL, anchor="middle", colour=MUTED)
    out.caption(xs + 4.0, contact + 1.5, switch)
    # The N–PE link of backup mode on the way to the backup bus: a box across the line, solid
    # when the model has it, dashed with "?" when not known, with a stroke when absent
    npe_y = pivot + 4.0
    out.line(xs, pivot + 0.5, xs, npe_y)
    npe = out.info.npe
    out.rect(xs - 4.5, npe_y, 9.0, 4.0, dash=npe is not True)
    out.text(xs, npe_y + 2.0, "N–PE" if npe is not None else "N–PE?", SMALL - 0.4, "middle")
    if npe is False:
        out.line(xs - 4.5, npe_y + 4.0, xs + 4.5, npe_y, stroke=ALERT, width=0.5)
    key = "npe_yes" if npe else "npe_no" if npe is False else "npe_unknown"
    out.text(xs + 5.5, npe_y + 2.0, TEXT[key][out.language], SMALL, colour=MUTED)
    out.line(xs, npe_y + 4.0, xs, lv.buses[BACKUP])
    tap(BACKUP, xs)


def _spd(out: Svg, device: dict[str, Any], x: float, bus: float) -> None:
    """The surge protector branch: from the bus through the protector down to earth."""
    y = bus + 4.0
    out.line(x, bus, x, y)
    out.rect(x - 2.2, y, 4.4, 7.0)
    out.path(f"M{n(x - 2.2)} {n(y + 5.6)}L{n(x + 2.2)} {n(y + 1.4)}L{n(x + 3.2)} {n(y + 1.4)}")
    out.caption(x - 3.4, y - 0.5, device, anchor="end")
    earth = y + 12.0
    out.line(x, y + 7.0, x, earth)
    for i, half in enumerate((2.4, 1.6, 0.8)):
        out.line(x - half, earth + i * 0.9, x + half, earth + i * 0.9)


def _group(out: Svg, device: dict[str, Any], x: float, top: float, lv: Levels) -> None:
    """A group column: from its bus to the breaker, the breaker, the cable in group colour."""
    out.line(x, top, x, lv.breaker)
    symbol(out, device, x, lv.breaker)
    group = out.info.groups.get(str(device.get("group") or ""), {})
    colour = str(group.get("color") or INK)
    out.line(x, lv.breaker + DEVICE_H, x, lv.end, stroke=colour, width=CABLE)
    arrow = f"M{n(x - 1.3)} {n(lv.end - 1.8)}L{n(x)} {n(lv.end)}L{n(x + 1.3)} "
    out.path(arrow + n(lv.end - 1.8), stroke=colour, width=CABLE)
