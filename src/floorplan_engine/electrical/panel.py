"""Panel front view: panel set by scheme and backup, group devices, weak spots, DIN rows,
load list (out/panel-loads.csv).

Model calculation only, no drawing (drawing is in drawing/panel.py; for the viewer,
epd/panel_data.py). Loads and group breakers are in electrical/loads.py, stage questions in
electrical/panel_questions.py, labels in electrical/panel_text.py. The panel data is in
panel_parts.py, rails, enclosure and busbars in panel_rails.py, the battery and LED boxes in
panel_boxes.py, weak spots in panel_checks.py, device names and titles in panel_names.py.

- Panel set by scheme (`panel.scheme`, decision 2026-10-27): economy has the main switch,
  voltage relay and groups, wet zones and floor heating under one RCD; standard (decision
  2026-11-16) puts wet groups, groups with a water appliance and three-phase groups on their
  own RCBOs, the other power groups on breakers under up to three shared RCDs of the bus (floor
  heating, the sockets of the private zone, of the public zone), lighting on plain breakers
  (with an rcd in the model — on its own RCBO); premium adds a surge protector, all groups on
  RCBOs, curve B (curve C for motor loads). Which group is protected is loads.rcd_of, which
  shared RCD it sits under is loads.shared_rcd_key; rcd from the model wins. A shared RCD is
  40 A, or 63 A when the design current of its groups or its largest breaker is above 40 A
  (`shared_rcd_rating`); groups above 63 A take a second RCD of the same kind ("… (2)",
  `_rcd_parts`); each bus and each master switch part has its own. A shared RCD that would
  protect a single group is not set: that group gets its own RCBO instead (decision 2026-11-29:
  one device instead of an RCD and a breaker). A voltage relay is in every scheme (decision
  2026-11-01).
- Backup (`panel.backup`) is independent of the scheme: if unset, a hybrid inverter is
  assumed and a question is asked. The switch depends on the source: a hybrid inverter
  switches grid and battery itself, so a bypass switch; an inverter without its own switching
  (`inverter: basic`) gets an ATS; a generator gets a changeover switch; the inverter output
  has its own breaker (QS3). An N–PE link in backup mode (`npe_relay`) that is unset or absent
  is a weak spot: RCDs will not trip on backup. The backup bus carries lighting, fridge,
  router, boiler, pump, gates, kitchen sockets.
- Weak spots: a breaker larger than the cable can carry, a heavy load in a shared group,
  design current above the main breaker, no selectivity, backup smaller than the load.
- Battery box (`DcBox`) goes with a hybrid inverter as a separate box next to it: battery
  breaker by discharge current, breakers and DC surge protectors for solar strings
  (`panel.pv_strings`); without data, battery voltage is 48 V and inverter power 5 kW, as
  assumptions. Backup groups stay in the main panel, behind the ATS or switch.
- Three-phase supply (`panel.phases: 3`, decision 2026-11-08): main switch 3P+N, a voltage
  relay per phase (KV1–KV3: a lost phase cuts only its own groups), surge protector 3P+N;
  groups by phase (electrical/phases.py), a three-phase appliance on its 3P breaker (RCBO
  3P+N). The backup source has one phase: the backup bus, the inverter feed and output, the ATS
  or switch are on the phase of the backup bus. Weak spots by phase: a phase above the main
  breaker, a spread of the phases, a three-phase appliance listed for the backup bus.
- Master switch (`panel.master`, decision 2026-11-09; electrical/master.py): a contactor per
  bus (KM2 on the main one, KM3 behind the ATS or switch) with the groups it cuts after the
  ones it does not, a control breaker SF1 (on the backup bus if there is one, so the switch
  works on backup); contactor rating by the design current of its groups.
- LED supplies in the panel (`led_supply: board`, decision 2026-11-13; electrical/led_supply.py)
  stand in a box of their own under it (`LedBox`): a DIN supply per LED output by its strip
  power (strip not described — STRIP_DEFAULT_M, an assumption and a remark), fed by the
  breaker of the output's group; the 12 V line to the output is sized by the voltage drop.
- Enclosure is a real catalogue panel (`panel.enclosure`, or the smallest with 12-module
  rails that fits the devices; 18-module rails only when asked, decision 2026-11-13): rails by
  device kind (`panel_rows`), a device is never split between rails and never sticks out of
  the enclosure; if no 12-module panel takes them, an on-site enclosure with 12-module rails
  and a remark (decision 2026-12-21: never more than 12 modules on a rail by itself).
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from floorplan_engine.electrical.loads import (
    SHARED_RCD_KEYS,
    Breaker,
    Kind,
    PanelGroup,
    panel_groups,
    phases_of,
    shared_rcd_key,
)
from floorplan_engine.electrical.master import CONTACTOR_A, CONTROL_A, CONTROL_ID
from floorplan_engine.electrical.panel_boxes import build_dc, build_led_box, led_spots
from floorplan_engine.electrical.panel_checks import contactor_current, master_spots, weak_spots
from floorplan_engine.electrical.panel_names import (
    color_of,
    device_about,
    device_full_name,
    device_name,
    grid_text,
    panel_title,
    rcd_purpose,
)
from floorplan_engine.electrical.panel_parts import (
    OTHER_LINE,
    BoardPanel,
    DcBox,
    Device,
    LedBox,
    LineClass,
    LinePurpose,
    Warning,
    both,
)
from floorplan_engine.electrical.panel_rails import choose_enclosure, din_rows
from floorplan_engine.electrical.panel_text import text
from floorplan_engine.electrical.phases import PHASES, assign_phases
from floorplan_engine.electrical.ratings import SOCKETS_A, demand_factor
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.schema import Electrical, ElectricalPoint, PanelScheme, Plan, PointType
from floorplan_engine.model.texts import Language

# Re-exported: drawing/ and epd/ import the panel data, names and rails from here
__all__ = [
    "OTHER_LINE",
    "BoardPanel",
    "DcBox",
    "Device",
    "LedBox",
    "LineClass",
    "color_of",
    "device_about",
    "device_full_name",
    "device_name",
    "din_rows",
    "grid_text",
    "panel_title",
    "rcd_purpose",
]

INPUT_A = 63  # main breaker when the model has none (assumption, decision 2026-10-27)
RCD_A = 40  # shared RCD: wet zones and floor heating in economy; floor heating, zones in standard
RCD_RATINGS = (RCD_A, 63)  # shared RCD ratings, A (shared_rcd_rating)
# Label key of a shared RCD by its key (loads.SHARED_RCD_KEYS); "wet" is by its groups
RCD_TITLES = {"floor": "rcd_heating", "private": "rcd_private", "public": "rcd_public"}


MODE_SCHEME: dict[str, PanelScheme] = {
    "economy": "economy",
    "standard": "standard",
    "proper": "premium",
}


def scheme_of(elec: Electrical) -> PanelScheme:
    if elec.panel.scheme is not None:
        return elec.panel.scheme
    return MODE_SCHEME[elec.mode]


def backup_of(elec: Electrical) -> tuple[str | None, bool]:
    """Backup and whether it is an assumption: unset means a hybrid inverter (decision
    2026-10-27).
    """
    b = elec.panel.backup
    if b is None:
        return "inverter", True
    return (None if b == "none" else b), False


def _group_devices(
    groups: Sequence[PanelGroup], scheme: PanelScheme, reserve: bool, lang: Language, rcds: int
) -> list[Device]:
    """Group devices of one bus: the protected groups on their own get RCBOs, the rest breakers;
    then the groups behind the shared RCDs (loads.shared_rcd_key: wet zones and floor heating in
    economy; floor heating, the private zone and the public zone in standard), each RCD with its
    breakers under it, in SHARED_RCD_KEYS order. A shared RCD left with a single group is not
    set: the group takes its own RCBO (decision 2026-11-29). A three-phase group gets a 3P
    breaker or a 3P+N RCBO, never a shared RCD."""
    out: list[Device] = []
    under: dict[str, list[PanelGroup]] = {}
    for g in groups:
        key = shared_rcd_key(scheme, g)
        if key is not None:
            under.setdefault(key, []).append(g)
            continue
        out.append(_own_device(g, reserve))
    for key in SHARED_RCD_KEYS:
        parts = _rcd_parts(under.get(key, []), scheme)
        out += [_own_device(part[0], reserve) for part in parts if len(part) == 1]
        for n, part in enumerate((part for part in parts if len(part) > 1), 1):
            rcds += 1
            rcd_label = f"{shared_rcd_rating(part)} А 30 мА"
            title = text(_shared_rcd_title(key, part), lang) + (f" ({n})" if n > 1 else "")
            feeds = tuple(g.group for g in part)
            phase = part[0].phase  # one unit on a three-phase panel (phases.py)
            out.append(
                Device(
                    f"QD{rcds}", DeviceKind.RCD, rcd_label, title, None, feeds, True, reserve,
                    phase=phase,
                )
            )  # fmt: skip
            for g in part:
                out.append(
                    Device(
                        g.group,
                        DeviceKind.BREAKER,
                        g.breaker.label,
                        g.purpose,
                        g.group,
                        (),
                        g.breaker.assumed,
                        reserve,
                        phase=g.phase,
                    )
                )
    return out


def _own_device(g: PanelGroup, reserve: bool) -> Device:
    """The device of a group not under a shared RCD: an RCBO if it is protected, else a breaker;
    a three-phase group 3P (breaker) or 3P+N (RCBO)."""
    kind = DeviceKind.DIFF if g.rcd is not None else DeviceKind.BREAKER
    label = g.breaker.label + (f" {g.rcd}" if g.rcd else "")
    poles = (4 if g.rcd is not None else 3) if g.three_phase else 0
    label += f" {poles}P" if poles else ""
    return Device(
        g.group,
        kind,
        label,
        g.purpose,
        g.group,
        (),
        g.breaker.assumed,
        reserve,
        poles=poles,
        phase=g.phase,
    )


def _rcd_parts(groups: Sequence[PanelGroup], scheme: PanelScheme) -> list[list[PanelGroup]]:
    """Groups of one shared RCD split into as many RCDs as the largest rating takes: in standard
    greedily in order, a new RCD once the design current of a part would pass RCD_RATINGS[-1];
    economy keeps one RCD as before."""
    if not groups:
        return []
    if scheme != "standard":
        return [list(groups)]
    parts: list[list[PanelGroup]] = [[]]
    for g in groups:
        if parts[-1] and sum(x.current for x in parts[-1]) + g.current > RCD_RATINGS[-1]:
            parts.append([])
        parts[-1].append(g)
    return parts


def _shared_rcd_title(key: str, groups: Sequence[PanelGroup]) -> str:
    """Label key of a shared RCD: in standard by its key (floor heating, a zone); in economy wet
    zones, and floor heating when it feeds one."""
    if key in RCD_TITLES:
        return RCD_TITLES[key]
    if all(g.heating for g in groups):
        return "rcd_heating"
    return "rcd_wet_heating" if any(g.heating for g in groups) else "rcd_wet"


def shared_rcd_rating(groups: Sequence[PanelGroup]) -> int:
    """Shared RCD rating: RCD_A, or the next of RCD_RATINGS when the design current of its groups
    (their sum, no demand factor) or its largest breaker is above it."""
    need = max(sum(g.current for g in groups), max(g.breaker.rating for g in groups))
    return next((r for r in RCD_RATINGS if r >= need), RCD_RATINGS[-1])


def _bus_devices(
    groups: Sequence[PanelGroup], scheme: PanelScheme, reserve: bool, lang: Language, rcds: int
) -> list[Device]:
    """Group devices of one bus: the groups the master switch leaves on, then those behind its
    contactor (each part with its own shared RCDs in economy and standard: an RCD is never split
    by a contactor)."""
    kept = _group_devices([g for g in groups if not g.master], scheme, reserve, lang, rcds)
    rcds += sum(1 for d in kept if d.kind is DeviceKind.RCD)
    cut = _group_devices([g for g in groups if g.master], scheme, reserve, lang, rcds)
    return kept + [replace(d, master=True) for d in cut]


def _master_devices(
    groups: Sequence[PanelGroup],
    demand: float,
    three: bool,
    backup: bool,
    limit: float,
    lang: Language,
) -> list[Device]:
    """Contactors of the master switch: KM2 on the main bus, KM3 on the backup bus, each only if
    it has groups to cut; a three-phase main one is 4P."""
    out: list[Device] = []
    for reserve, name in ((False, "KM2"), (True, "KM3")):
        cut = [g for g in groups if g.master and g.reserved is reserve]
        if not cut:
            continue
        amps_ = contactor_current(cut, demand, three and not reserve, limit)
        rating = next((r for r in CONTACTOR_A if r >= amps_), CONTACTOR_A[-1])
        poles = 4 if three and not reserve else 0
        key = "master_contactor_reserve" if reserve and backup else "master_contactor"
        out.append(
            Device(
                name,
                DeviceKind.CONTACTOR,
                f"{rating} А {poles or 2}P",
                text(key, lang),
                feeds=tuple(g.group for g in cut),
                reserve=reserve,
                poles=poles,
                phase="3P" if poles else None,
                master=True,
            )
        )
    return out


def build_panel(plan: Plan, elec: Electrical) -> BoardPanel | None:
    """Panel from the model; None if there are no groups."""
    lang = plan.language
    setup = elec.panel
    scheme = scheme_of(elec)
    backup, backup_assumed = backup_of(elec)
    phases = phases_of(elec)
    groups = panel_groups(plan, elec, scheme, backup is not None)
    if not groups:
        return None
    if phases == 3:
        groups = assign_phases(groups, elec, scheme)
    installed = sum(g.power for g in groups)
    # Demand factor from the studio (panel.demand) or by installed power, an assumption
    demand = setup.demand if setup.demand is not None else demand_factor(installed / 1000)
    inp = Breaker("C", setup.input or INPUT_A, setup.input is None)
    # Voltage relay in every scheme (decision 2026-11-01): protects both the flat and the
    # inverter input from a lost neutral
    relay = setup.voltage_relay if setup.voltage_relay is not None else True
    spd = setup.spd if setup.spd is not None else scheme == "premium"
    # ATS only for an inverter without its own switching; a hybrid one switches grid and
    # battery itself, so it gets a bypass switch; a plug-in generator is started by hand: a
    # changeover switch
    ats = setup.ats if setup.ats is not None else backup == "inverter" and setup.inverter == "basic"

    three = phases == 3
    poles = 4 if three else 0
    title = text("input", lang)
    devices = [Device("QS1", DeviceKind.INPUT, f"{inp.label} {poles or 2}P", title, poles=poles)]
    if relay:  # on three phases a relay per phase: a lost phase cuts only its own groups
        label = f"{inp.rating} А"
        for k, ph in enumerate(PHASES if three else (None,), 1):
            title = text("relay", lang) + (f" {ph}" if ph else "")
            devices.append(Device(f"KV{k}", DeviceKind.RELAY, label, title, phase=ph))
    if spd:
        label = "T2 20 кА" + (" 4P" if three else "")
        devices.append(Device("FV1", DeviceKind.SPD, label, text("spd", lang), poles=poles))
    main = [g for g in groups if not g.reserved]
    reserved = [g for g in groups if g.reserved]
    master = any(g.master for g in groups)
    contactors = _master_devices(groups, demand, three, backup is not None, inp.rating, lang)
    # The main bus contactor after the shared devices; the backup one heads the backup bus
    devices += [d for d in contactors if not d.reserve]
    # The control circuit is on the backup bus if there is one: the switch works on backup too
    control = Device(
        CONTROL_ID,
        DeviceKind.BREAKER,
        f"B{CONTROL_A}",
        text("master_control", lang),
        reserve=backup is not None,
    )
    if master and backup is None:
        devices.append(control)
    devices += _bus_devices(main, scheme, False, lang, 0)
    if backup is not None:
        if backup == "inverter":
            devices.append(
                Device("QS2", DeviceKind.FEED, f"C{SOCKETS_A * 2} 2P", text("inverter_feed", lang))
            )
        if ats:
            devices.append(Device("KM1", DeviceKind.ATS, "АВР", text("ats", lang), reserve=True))
        else:
            key = "bypass" if backup == "inverter" else "changeover"
            devices.append(
                Device("SA1", DeviceKind.CHANGEOVER, "I-0-II", text(key, lang), reserve=True)
            )
        if backup == "inverter":  # inverter output has its own breaker before the ATS or switch
            devices.append(
                Device("QS3", DeviceKind.OUTPUT, f"C{SOCKETS_A * 2} 2P", text("inverter_out", lang))
            )
        rcds = sum(1 for d in devices if d.kind is DeviceKind.RCD)
        if master:
            devices.append(control)
        devices += [d for d in contactors if d.reserve]
        devices += _bus_devices(reserved, scheme, True, lang, rcds)
        if three:  # the backup source has one phase: its devices are on the backup bus phase
            phase = next((g.phase for g in reserved), PHASES[0])
            backup_ids = {"QS2", "KM1", "SA1", "QS3", "KM3", CONTROL_ID}
            devices = [replace(d, phase=phase) if d.id in backup_ids else d for d in devices]

    devices = [replace(d, brand=setup.brand) for d in devices]
    panel = BoardPanel(
        scheme,
        backup,
        backup_assumed,
        tuple(groups),
        tuple(devices),
        inp,
        installed,
        demand,
        (),
        setup.power,
        setup.backup_power,
        phases=phases,
        phases_assumed=setup.phases is None,
        demand_assumed=setup.demand is None,
    )
    enclosure, rows, fit_note = choose_enclosure(panel.devices, setup.enclosure)
    dc = build_dc(elec, lang) if backup == "inverter" else None
    led = build_led_box(plan, elec)
    panel = replace(panel, enclosure=enclosure, rows=tuple(tuple(r) for r in rows), dc=dc, led=led)
    warnings = weak_spots(panel, relay, setup.npe_relay)
    if three:
        # A three-phase appliance listed for the backup bus: the backup source has one phase
        for g in groups:
            if g.three_phase and (g.split_of or g.group) in setup.reserve:
                warnings.append(Warning("major", both("w_reserve_3p", g=g.group), g.group))
    warnings += master_spots(panel, elec)
    if led is not None:
        warnings += led_spots(led)
    if fit_note is not None:
        warnings.append(fit_note)
    return replace(panel, warnings=tuple(warnings))


# An appliance, not sockets
_OUTPUT_TYPES = frozenset({PointType.OUTLET, PointType.FAN, PointType.THERMOSTAT})


def line_purpose(group: PanelGroup, points: dict[str, ElectricalPoint]) -> LinePurpose:
    """Light, an appliance (heavy, only outputs, or one named point: "холодильник") or sockets."""
    if group.kind is Kind.LIGHT:
        return "light"
    powered = [points[ld.point] for ld in group.loads if ld.point in points]
    named = len(powered) == 1 and bool(powered[0].note)
    outputs = bool(powered) and all(p.type in _OUTPUT_TYPES for p in powered)
    return "device" if group.kind is Kind.HEAVY or named or outputs else "socket"


def line_classes(plan: Plan, elec: Electrical) -> dict[str, LineClass]:
    """What each group is, for the cable layers: by the panel, so RCDs follow the scheme."""
    panel = build_panel(plan, elec)
    points = {p.id: p for p in elec.points}
    groups = panel.groups if panel is not None else ()
    return {g.group: LineClass(line_purpose(g, points), g.rcd is not None) for g in groups}


def reserve_groups(panel: BoardPanel, model: Electrical) -> dict[str, list[PanelGroup]]:
    """Groups of the model with their panel lines (QF1 → QF1, QF1.2; QF8 → QF8, QF8.2), in panel
    order: panel.reserve holds model groups, which do not change with the wiring variant, and a
    group goes on the backup bus with all its lines (lines.split_by_lines)."""
    names = {p.group for p in model.points if p.group} | {c.group for c in model.cables if c.group}
    out: dict[str, list[PanelGroup]] = {}
    for g in panel.groups:
        name = g.group
        while name not in names and "." in name:
            name = name.rsplit(".", 1)[0]
        out.setdefault(name, []).append(g)
    return out


def write_loads(panel: BoardPanel, path: Path) -> Path:
    """Load list as CSV: group, device, point, room, load, power and where it comes from (source
    from the model, typical as an assumption)."""
    devices = {d.group: d for d in panel.devices if d.group}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "group",
                "device",
                "cable",
                "point",
                "room",
                "consumer",
                "count",
                "watts",
                "power_from",
            ]
        )
        for g in panel.groups:
            label = devices[g.group].label if g.group in devices else g.breaker.label
            for ld in g.loads:
                w.writerow(
                    [
                        g.group,
                        label,
                        g.cable,
                        ld.point,
                        ld.room,
                        ld.title,
                        ld.count,
                        f"{ld.power:g}",
                        "typical" if ld.assumed else "source",
                    ]
                )
    return path
