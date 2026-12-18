"""Panel weak spots (panel.py): by group (breaker above the cable, a heavy load in a shared
group, no selectivity), supply and backup, and the master switch contactors.
"""

from __future__ import annotations

from collections.abc import Sequence

from floorplan_engine.electrical.loads import PanelGroup
from floorplan_engine.electrical.master import CONTACTOR_A
from floorplan_engine.electrical.panel_parts import BoardPanel, Warning, both
from floorplan_engine.electrical.panel_text import amps, kw
from floorplan_engine.electrical.phases import PHASES, UNBALANCE, phase_loads, unbalance
from floorplan_engine.electrical.ratings import CABLE_LIMITS, current, rating_for
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.schema import Electrical


def contactor_current(
    groups: Sequence[PanelGroup], demand: float, three: bool, limit: float
) -> float:
    """Design current through a master switch contactor: of its groups with the demand factor
    of the flat; on three phases, of the most loaded phase; at most limit, the main breaker."""
    loads = phase_loads(groups) if three else {}
    top = max(loads.values()) if loads else sum(g.power for g in groups)
    return min(current(top * demand), limit)


def weak_spots(panel: BoardPanel, relay: bool, npe: bool | None = True) -> list[Warning]:
    """Panel weak spots: by group first, then supply and backup."""
    out: list[Warning] = []
    for g in panel.groups:
        b = g.breaker
        if g.split_of is not None and g.group == g.split_of:
            msg = both(
                "w_split", g=g.group, n=sum(1 for x in panel.groups if x.split_of == g.group)
            )
            out.append(Warning("major", msg, g.group))
        if g.current > b.rating and len(g.loads) == 1:
            ld, i = g.loads[0], amps(g.current)
            need = rating_for(g.current)
            msg = both("w_single", g=g.group, what=ld.title, i=i, r=b.rating, need=need)
            out.append(Warning("major", msg, g.group))
        elif g.current > b.rating:
            msg = both("w_overload", g=g.group, i=amps(g.current), r=b.rating)
            out.append(Warning("major", msg, g.group))
        if g.section is None:  # a mark the code cannot read ("ВВГнг" without a section)
            out.append(Warning("minor", both("w_no_cable", g=g.group, c=g.cable), g.group))
        elif g.section in CABLE_LIMITS:
            rec, top = CABLE_LIMITS[g.section]
            c = g.cable
            if b.rating > top:
                out.append(
                    Warning("major", both("w_cable", g=g.group, r=b.rating, c=c, m=top), g.group)
                )
            elif b.rating > rec:
                out.append(
                    Warning(
                        "minor", both("w_cable_soft", g=g.group, r=b.rating, c=c, m=rec), g.group
                    )
                )
        heavy = [ld for ld in g.loads if ld.heavy]
        if heavy and len(g.loads) > 1:
            for ld in heavy:
                out.append(
                    Warning(
                        "major",
                        both("w_heavy_shared", g=g.group, what=ld.title, p=kw(ld.power)),
                        g.group,
                    )
                )
        if b.rating >= panel.input.rating:
            out.append(
                Warning(
                    "major", both("w_select", g=g.group, r=b.rating, i=panel.input.rating), g.group
                )
            )
    assumed = [g.group for g in panel.groups if g.cable_assumed]
    if assumed:  # one note for the panel, not one per group: the tables mark each cable with *
        out.append(Warning("minor", both("w_cables_assumed", n=len(assumed))))
    calc_a = panel.design_current
    loads = panel.phase_loads
    # The design current rests on the demand factor: assumed by the code — a question to the
    # supply terms (minor); set by the studio (panel.demand) and still above the input — major
    over = {
        "i": amps(calc_a),
        "r": panel.input.rating,
        "k": f"{panel.demand:.2f}".replace(".", ","),
        "p": kw(panel.installed),
    }
    severity = "minor" if panel.demand_assumed else "major"
    if loads and calc_a > panel.input.rating:
        worst = max(PHASES, key=lambda p: (loads[p], p))
        out.append(Warning(severity, both("w_total_phase", ph=worst, **over)))
    elif calc_a > panel.input.rating:
        out.append(Warning(severity, both("w_total", **over)))
    if loads and unbalance(loads) > UNBALANCE:
        spread = " · ".join(f"{p} {kw(loads[p])}" for p in PHASES)
        msg = both("w_unbalance", s=spread, k=round(unbalance(loads) * 100))
        out.append(Warning("minor", msg))
    if panel.power_limit is not None and panel.calculated / 1000 > panel.power_limit:
        out.append(
            Warning("major", both("w_power", p=kw(panel.calculated), lim=f"{panel.power_limit:g}"))
        )
    if panel.input.assumed:
        out.append(Warning("minor", both("w_input_assumed", r=panel.input.rating)))
    if not relay:
        out.append(Warning("minor", both("w_no_relay")))
    if panel.backup is not None:
        res = panel.reserve_peak
        if panel.backup_power is None:
            out.append(Warning("minor", both("w_backup_unknown", p=kw(res))))
        elif res / 1000 > panel.backup_power:
            out.append(Warning("major", both("w_backup", p=kw(res), lim=f"{panel.backup_power:g}")))
        if panel.backup in ("plug", "station"):
            out.append(Warning("minor", both(f"w_{panel.backup}")))
    if panel.backup == "inverter" and not npe:
        out.append(Warning("major", both("w_npe_unknown" if npe is None else "w_npe_no")))
    if panel.dc is not None and panel.dc.voltage_assumed:
        dc = panel.dc
        out.append(Warning("minor", both("w_battery", v=dc.voltage, a=amps(dc.current))))
    return out


def master_spots(panel: BoardPanel, elec: Electrical) -> list[Warning]:
    """Master switch weak spots: a contactor below the design current of its groups; by the rule
    (no master_off), a group the switch leaves on for one load while it feeds others too."""
    out: list[Warning] = []
    if not panel.master:
        return out
    for d in panel.devices:
        if d.kind is DeviceKind.CONTACTOR:
            cut = [g for g in panel.groups if g.group in d.feeds]
            amps_ = contactor_current(cut, panel.demand, d.poles == 4, panel.input.rating)
            if amps_ > CONTACTOR_A[-1]:
                r = CONTACTOR_A[-1]
                out.append(Warning("major", both("w_master_overload", i=amps(amps_), r=r)))
    if elec.panel.master_off:
        return out
    for g in panel.groups:
        keep = [ld for ld in g.loads if ld.keep_on]
        if not g.master and keep and len(g.loads) > len(keep):
            what = ", ".join(dict.fromkeys(ld.title for ld in keep))
            out.append(Warning("minor", both("w_master_mixed", g=g.group, what=what), g.group))
    return out
