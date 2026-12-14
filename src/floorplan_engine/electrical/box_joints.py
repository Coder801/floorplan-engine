"""Joints in junction boxes by conductor (decisions 2026-11-28): which core of which cable joins
which, by colour. One calculation for the box card in the viewer (epd/box_card.box_card, key
"wires") and the crimp sleeves of the estimate (estimate.quantities.quantities: a sleeve per
joint of two wires and more), so the drawing and the estimate cannot drift apart.

Core colours (the user's decision, 2026-11-28), in this order in a cable:
- 2 cores — brown, blue; 3 — brown (L), blue (N), yellow-green (PE);
- 4 — brown, black, grey, yellow-green; 5 — brown, black, grey, blue, yellow-green.

What each cable of a box carries (decision 2026-11-28):
- the feed in, a feed on to the next box, a socket, an appliance output: L, N, PE straight
  through;
- a light or a LED output, and a fan output a switch names in `controls`: brown — the switched
  phase from its switch (its key), blue N, yellow-green PE (a fan no switch names takes L
  straight through, as an appliance output);
- a one-key switch on 3x1.5: brown — the phase to the switch, blue — the switched phase back to
  the box, its ends marked with brown heat shrink (remark "brown"), yellow-green PE (joined to
  the common PE in the box); a switch that feeds its lights itself (a set of wall lights over it,
  decision 2026-12-14, wiring_links._Group.switch_feed): L, N, PE straight through, the lights
  are joined in its flush box;
- a two-key switch and a pass switch from a box take a 4x1.5 cable (an assumption, as
  light_chains.TWO_KEY_MARK, box_switch_mark) unless the group cable already has four cores or
  more: two-key — brown L, black key 1, grey key 2, yellow-green PE; pass switch A — brown L,
  black T1, grey T2, yellow-green PE; pass switch B — black T1, grey T2, brown the switched
  phase to the light, yellow-green PE. Through boxes each pass switch of a pair has a line of
  its own from the box (box → A and box → B, wiring_links._Group.room_links), the travellers are
  joined in the box. There is no cross switch type in the model.

Which light is on which switch — switch_links (from controls or assumed: the joint is then
assumed). Which key of a two-key switch takes which light the model does not say: the first
cable of its lights in the box (by point order) is key 1, the rest key 2, always assumed.

Nothing is invented: a core with nothing to join to stays in the box isolated (spare), and the
case that cannot be wired honestly is a warning by code — a switch and its light in different
boxes (switched_elsewhere: a 3-core cable between boxes has no core for the switched phase or
the travellers), a light with no switch (unswitched), a light several switches claim
(many_switches: the first by point order whose line comes from this box takes it), a switch
with no light (no_light), an unused key (spare_key), three pass switches or more on one light
(cross_needed: no cross switch type), too few cores for what the line carries
(too_few_cores). A box whose cables are not single-phase power with a known number of cores
gets no calculation (None).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from floorplan_engine.electrical.light_chains import TWO_KEY_MARK, pass_sets
from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.electrical.wiring_context import LAMP_TYPES
from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
from floorplan_engine.model.schema import SWITCH_TYPES, Electrical, ElectricalPoint, PointType

Color = Literal["brown", "blue", "yellow_green", "black", "grey"]
Role = Literal["L", "N", "PE", "SW", "T1", "T2"]
WarningCode = Literal[
    "switched_elsewhere",
    "unswitched",
    "many_switches",
    "no_light",
    "spare_key",
    "cross_needed",
    "too_few_cores",
]

# Core colours by the number of cores (decision 2026-11-28)
CORE_COLORS: dict[int, tuple[Color, ...]] = {
    2: ("brown", "blue"),
    3: ("brown", "blue", "yellow_green"),
    4: ("brown", "black", "grey", "yellow_green"),
    5: ("brown", "black", "grey", "blue", "yellow_green"),
}
# A phase wire after the brown one: black, grey, then blue marked with brown heat shrink
NEXT_PHASE: tuple[Color, ...] = ("black", "grey", "blue")
PHASE_COLORS = frozenset({"brown", "black", "grey"})
PHASE_ROLES = frozenset({"L", "SW", "T1", "T2"})
ROLE_ORDER: dict[Role, int] = {"L": 0, "N": 1, "PE": 2, "SW": 3, "T1": 4, "T2": 5}
FOUR_CORES = 4  # a two-key or a pass switch from a box: two switched wires or two travellers


@dataclass(frozen=True)
class Core:
    """One core of a cable in the box: its colour, what it carries (None — spare, isolated) and,
    for a switched wire, the key; remark — the heat shrink colour when the core works not by its
    own colour (a blue switched wire is marked brown)."""

    color: Color
    role: Role | None
    key: int | None = None
    remark: Color | None = None


@dataclass(frozen=True)
class End:
    """A core end in the box: the run and the core colour."""

    run: str
    color: Color


@dataclass(frozen=True)
class BoxJoint:
    """One joint of two wires or more: L, N, PE, a switched wire SW of a switch key, or a
    traveller T1 / T2 of a pass switch pair (switch — its pass switch A)."""

    role: Role
    ends: tuple[End, ...]
    key: int | None = None
    switch: str | None = None  # point id
    assumed: bool = False  # the key → light link is an assumption


@dataclass(frozen=True)
class BoxWarning:
    code: WarningCode
    switch: str | None = None  # point id
    point: str | None = None  # point id of a light or of the line short of cores
    key: int | None = None


@dataclass(frozen=True)
class BoxWires:
    """The cores of each cable of a box (the feed first, then the cables out), the joints in the
    order L, N, PE, SW by switch point order and key, T1, T2, the spare cores and the
    warnings."""

    box: str
    cores: tuple[tuple[str, tuple[Core, ...]], ...]  # run id → cores in colour order
    joints: tuple[BoxJoint, ...]
    spare: tuple[End, ...]
    warnings: tuple[BoxWarning, ...] = ()

    @property
    def sleeves(self) -> int:
        """Crimp sleeves: one per joint (each has two wires or more)."""
        return len(self.joints)


def cores(mark: str) -> int | None:
    """Number of cores from a cable type: "3x1.5" → 3, "NYM 5х2,5" → 5; None if unreadable or
    not in CORE_COLORS."""
    m = re.search(r"(\d+)\s*[xх×]\s*\d", mark)
    n = int(m.group(1)) if m else 0
    return n if n in CORE_COLORS else None


def needs_four_cores(p: ElectricalPoint) -> bool:
    """A two-key switch or a pass switch: two switched wires or two travellers besides L."""
    return p.type is PointType.PASS_SWITCH or (p.type is PointType.SWITCH and p.keys == 2)


def box_switch_mark(p: ElectricalPoint, mark: str, assumed: bool) -> tuple[str, bool]:
    """Cable type of a line from a junction box to a point (decision 2026-11-28): a two-key or a
    pass switch takes TWO_KEY_MARK (4x1.5, an assumption) unless the group cable already has
    four cores or more; anything else keeps the group's."""
    if needs_four_cores(p) and (cores(mark) or 0) < FOUR_CORES:
        return TWO_KEY_MARK, True
    return mark, assumed


def box_joints(
    wiring: Wiring, elec: Electrical, order: Mapping[str, int] | None = None
) -> dict[str, BoxWires | None]:
    """Joints by conductor of every junction box, by box id in wiring order; None for a box
    without a calculation (no feed, a cable type without a known number of cores, low voltage).
    order — point numbers (point_numbers.number_points) for the order of switches; without it,
    the model order."""
    return _Joints(wiring, elec, order or {}).all()


Driver = tuple[str, int]  # (switch point id, key)


@dataclass
class _Joints:
    """What all boxes share: points, switch links, pass sets, the order of points."""

    wiring: Wiring
    elec: Electrical
    order: Mapping[str, int]
    by_id: dict[str, ElectricalPoint] = field(init=False)
    links: dict[str, tuple[tuple[str, ...], bool]] = field(init=False)
    pairs: dict[str, tuple[str, ...]] = field(init=False)  # pass switch → its set, by order
    index: dict[str, int] = field(init=False)  # model order
    next_lamps: dict[str, list[str]] = field(init=False)  # light → the lights its cable goes on to

    def __post_init__(self) -> None:
        self.by_id = {p.id: p for p in self.elec.points}
        self.index = {p.id: k for k, p in enumerate(self.elec.points)}
        self.next_lamps = {}
        for r in self.wiring.runs:
            if r.source in self.by_id and r.target in self.by_id:
                self.next_lamps.setdefault(r.source, []).append(r.target)
        self.links = {lk.switch: (lk.targets, lk.assumed) for lk in switch_links(self.elec)}
        switches = [p for p in self.elec.points if p.type in SWITCH_TYPES]
        on = {s.id: list(self.links.get(s.id, ((), False))[0]) for s in switches}
        self.pairs = {}
        for g in pass_sets(switches, on):
            ids = tuple(sorted((s.id for s in g), key=self.pos))
            for s in ids:
                self.pairs[s] = ids

    def pos(self, pid: str) -> tuple[int, int]:
        n = len(self.index)
        return self.order.get(pid, n + 1), self.index.get(pid, n)

    def chain(self, head: str) -> set[str]:
        """A light and the lights its cable goes on to (a light set, wiring_links._lamp_runs)."""
        out, todo = set(), [head]
        while todo:
            p = todo.pop()
            if p not in out:
                out.add(p)
                todo += self.next_lamps.get(p, [])
        return out

    def all(self) -> dict[str, BoxWires | None]:
        return {b.id: self.box(b) for b in self.wiring.boxes}

    def switched(self, pid: str) -> bool:
        """A cable to it carries a switched phase: a light or a LED output, or a fan output that
        a switch turns on."""
        p = self.by_id.get(pid)
        if p is None:
            return False
        return p.type in LAMP_TYPES or (p.type is PointType.FAN and bool(self.controllers(pid)))

    def controllers(self, lamp: str) -> list[str]:
        """Switches whose links take the light, by point order."""
        found = [s for s, (targets, _) in self.links.items() if lamp in targets]
        return sorted(found, key=self.pos)

    def box(self, b: JunctionBox) -> BoxWires | None:
        feed = next((r for r in self.wiring.runs if r.target == b.id), None)
        outs = [r for r in self.wiring.runs if r.source == b.id]
        if feed is None or not self.supported(feed, outs):
            return None
        return _Box(self, b, feed, outs).build()

    def supported(self, feed: Run, outs: Sequence[Run]) -> bool:
        """Single-phase power with known cores: 2 or 3 cores to the feed, boxes, sockets and
        lights; a switch takes any number from CORE_COLORS."""
        for r in [feed, *outs]:
            n = cores(r.mark)
            if n is None or r.circuit != "power" or r.led:
                return False
            p = self.by_id.get(r.target)
            if n > 3 and (p is None or p.type not in SWITCH_TYPES):
                return False
        return True


@dataclass
class _Box:
    """The cores and the joints of one box as they are built."""

    j: _Joints
    b: JunctionBox
    feed: Run
    outs: list[Run]
    cores: dict[str, list[Core]] = field(default_factory=dict)
    drivers: dict[str, Driver] = field(default_factory=dict)  # lamp run id → (switch, key)
    assumed: dict[Driver, bool] = field(default_factory=dict)
    pass_local: dict[str, tuple[str, str]] = field(default_factory=dict)  # A → (A, B)
    warnings: list[BoxWarning] = field(default_factory=list)
    lamps: set[str] = field(default_factory=set)  # the lights fed from the box, chains included

    def warn(self, w: BoxWarning) -> None:
        if w not in self.warnings:
            self.warnings.append(w)

    def build(self) -> BoxWires:
        j = self.j
        here = {r.target for r in self.outs}
        for r in self.outs:
            s = r.target
            ids = j.pairs.get(s, ())
            if len(ids) == 2 and set(ids) <= here:
                self.pass_local[ids[0]] = (ids[0], ids[1])
        self.assign_lamps(here)
        self.core_list(self.feed.id, self.feed.mark, [("L", None), ("N", None)], None)
        for r in self.outs:
            p = j.by_id.get(r.target)
            if p is not None and p.type in SWITCH_TYPES:
                self.switch_cores(r, p)
            elif p is not None and j.switched(p.id):
                drv = self.drivers.get(r.id)
                self.core_list(r.id, r.mark, [("SW", drv[1] if drv else None), ("N", None)], p.id)
            else:  # the next box, a socket, an appliance output: L, N, PE straight through
                self.core_list(r.id, r.mark, [("L", None), ("N", None)], r.target)
        return self.joints()

    def assign_lamps(self, here: set[str]) -> None:
        """Which switch key drives each light cable of the box (module docstring)."""
        j = self.j
        lamp_runs = [r for r in self.outs if j.switched(r.target)]
        lamp_runs.sort(key=lambda r: j.pos(r.target))
        for r in lamp_runs:
            self.lamps |= j.chain(r.target)
        driven: dict[str, list[str]] = {}
        for r in lamp_runs:
            head = r.target
            found = j.controllers(head)
            candidates: list[tuple[str, ...]] = []
            for s in found:
                ids = j.pairs.get(s, (s,))
                if j.by_id[s].type is PointType.PASS_SWITCH and len(ids) > 1:
                    if ids not in candidates:
                        candidates.append(ids)
                else:
                    candidates.append((s,))
            if not candidates:
                self.warn(BoxWarning("unswitched", point=head))
                continue
            if len(candidates) > 1:
                self.warn(BoxWarning("many_switches", point=head))
            for c in (c for c in candidates if len(c) > 2):
                self.warn(BoxWarning("cross_needed", switch=c[0]))
            usable = [c for c in candidates if len(c) <= 2]
            first = next((c for c in usable if set(c) <= here), None)
            if first is None:  # the switched phase cannot reach the box
                for s in (s for c in usable for s in c):
                    self.warn(BoxWarning("switched_elsewhere", switch=s))
                continue
            # A pair: the switched phase comes from pass switch B; a switch: from itself
            driven.setdefault(first[-1], []).append(r.id)
        for s, runs in driven.items():
            p = j.by_id[s]
            two = p.type is PointType.SWITCH and p.keys == 2
            link_assumed = any(j.links.get(x, ((), False))[1] for x in j.pairs.get(s, (s,)))
            for k, rid in enumerate(runs):
                key = 2 if two and k > 0 else 1
                self.drivers[rid] = (s, key)
                self.assumed[(s, key)] = link_assumed or two

    def switch_cores(self, r: Run, p: ElectricalPoint) -> None:
        """The cores of a switch line (module docstring) and its warnings."""
        j, s = self.j, p.id
        if any(j.switched(t) for t in j.next_lamps.get(s, ())):  # it feeds its lights itself
            self.core_list(r.id, r.mark, [("L", None), ("N", None)], s)
            return
        ids = j.pairs.get(s, (s,))
        roles: list[tuple[Role, int | None]]
        if p.type is PointType.PASS_SWITCH and len(ids) > 1:
            if len(ids) > 2:
                self.warn(BoxWarning("cross_needed", switch=ids[0]))
                roles = [("L", None)]
            elif ids[0] not in self.pass_local:
                self.warn(BoxWarning("switched_elsewhere", switch=s))
                roles = [("L", None)]
            elif s == ids[0]:  # A: the phase in, the travellers
                roles = [("L", None), ("T1", None), ("T2", None)]
            else:  # B: the switched phase out, the travellers
                roles = [("SW", 1), ("T1", None), ("T2", None)]
                self.check_keys(p, 1)
        else:  # a switch, or a pass switch with no partner working as a one-key one
            keys = p.keys if p.type is PointType.SWITCH else 1
            roles = [("L", None), *(("SW", k) for k in range(1, keys + 1))]
            self.check_keys(p, keys)
        self.core_list(r.id, r.mark, roles, s)

    def check_keys(self, p: ElectricalPoint, keys: int) -> None:
        used = {k for s, k in self.drivers.values() if s == p.id}
        if used:
            for k in range(1, keys + 1):
                if k not in used:
                    self.warn(BoxWarning("spare_key", switch=p.id, key=k))
            return
        ids = self.j.pairs.get(p.id, (p.id,))
        targets = {t for x in ids for t in self.j.links.get(x, ((), False))[0]}
        if targets & self.lamps:
            return  # its lights here went to another switch: many_switches on the light
        if targets:
            self.warn(BoxWarning("switched_elsewhere", switch=p.id))
        else:
            self.warn(BoxWarning("no_light", switch=p.id))

    def core_list(
        self, rid: str, mark: str, roles: Sequence[tuple[Role, int | None]], point: str | None
    ) -> None:
        """Colours to the roles (PE always to yellow-green when the cable has it): N → blue, the
        first phase role → brown, the next → black, grey, blue (marked brown); the rest spare."""
        n = cores(mark)
        assert n is not None  # supported()
        free = list(CORE_COLORS[n])
        got: dict[Color, Core] = {}

        def take(color: Color, role: Role, key: int | None) -> None:
            free.remove(color)
            remark: Color | None = None
            if role in PHASE_ROLES and color not in PHASE_COLORS:
                remark = "brown"
            got[color] = Core(color, role, key, remark)

        if "yellow_green" in free:
            take("yellow_green", "PE", None)
        short = False
        for role, key in [rk for rk in roles if rk[0] == "N"]:
            if "blue" in free:
                take("blue", role, key)
            else:
                short = True
        phase = [rk for rk in roles if rk[0] in PHASE_ROLES]
        for k, (role, key) in enumerate(phase):
            options: tuple[Color, ...] = ("brown",) if k == 0 else NEXT_PHASE
            color = next((c for c in options if c in free), None)
            if color is None:
                short = True
                continue
            take(color, role, key)
        if short and point is not None:
            self.warn(BoxWarning("too_few_cores", point=point))
        self.cores[rid] = [got.get(c, Core(c, None)) for c in CORE_COLORS[n]]

    def joints(self) -> BoxWires:
        """Ends grouped into joints; a group of one end goes to spare."""
        j = self.j
        groups: dict[tuple[Role, str, int], list[End]] = {}
        spare: list[End] = []
        lamp_runs = set(self.drivers)
        for rid, cs in self.cores.items():
            run_target = next((r.target for r in self.outs if r.id == rid), "")
            for c in cs:
                end = End(rid, c.color)
                if c.role is None:
                    spare.append(end)
                elif c.role in ("L", "N", "PE"):
                    groups.setdefault((c.role, "", 0), []).append(end)
                elif c.role == "SW":
                    if rid in lamp_runs:
                        s, key = self.drivers[rid]
                    elif run_target in j.by_id and j.by_id[run_target].type in SWITCH_TYPES:
                        # the switch end first, then its lights
                        groups.setdefault(("SW", run_target, c.key or 1), []).insert(0, end)
                        continue
                    else:  # a light no switch here drives
                        spare.append(end)
                        continue
                    groups.setdefault(("SW", s, key), []).append(end)
                else:  # T1 / T2: by the pair's switch A
                    a = j.pairs[run_target][0]
                    groups.setdefault((c.role, a, 0), []).append(end)
        out: list[BoxJoint] = []
        for (role, s, key), ends in sorted(
            groups.items(), key=lambda kv: (ROLE_ORDER[kv[0][0]], j.pos(kv[0][1]), kv[0][2])
        ):
            if len(ends) < 2:
                spare += ends
                continue
            if role == "SW":
                assumed = self.assumed.get((s, key), False)
                out.append(BoxJoint(role, tuple(ends), key, s, assumed))
            elif role in ("T1", "T2"):
                out.append(BoxJoint(role, tuple(ends), switch=s))
            else:
                out.append(BoxJoint(role, tuple(ends)))
        index = {rid: k for k, rid in enumerate(self.cores)}
        colors = {rid: [c.color for c in cs] for rid, cs in self.cores.items()}
        spare.sort(key=lambda e: (index[e.run], colors[e.run].index(e.color)))
        return BoxWires(
            self.b.id,
            tuple((rid, tuple(cs)) for rid, cs in self.cores.items()),
            tuple(out),
            tuple(spare),
            tuple(self.warnings),
        )
