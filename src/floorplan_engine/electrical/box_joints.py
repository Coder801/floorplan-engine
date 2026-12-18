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
- only 2- and 3-core cable on site (decision 2026-12-18; the yellow-green core is only ever PE):
  a two-key, a pass and a cross switch from a box take two 2x1.5 (SWITCH_PAIR_MARK, an
  assumption, box_switch_mark; a line of several cables, wiring_model.cable_parts) unless the
  group cable is a single one with enough cores (four, five for a cross switch: then as before,
  brown, black, grey, blue in that order, PE yellow-green). No PE goes to such a switch (a
  mechanism with no metal needs none). A traveller pair takes a cable of its own (from the
  last), the other wires two by two the first ones (core_list), in each cable brown first, then
  blue marked brown; an unused core is spare:
  - two-key — brown L, blue key 1 / brown key 2, blue spare;
  - pass switch A — brown L, blue spare / brown T1, blue T2; pass switch B — brown the switched
    phase to the light, blue spare / brown T1, blue T2 (with cross switches: T1', T2');
  - cross switch — brown T1, blue T2 (in, from A's side) / brown T1', blue T2' (out, to B's
    side).
  Through boxes each switch of a set (pass switches A and B, the cross switches between them,
  decision 2026-12-18: light from three places and more, switch_links.pass_sets,
  traveller_order) has a line of its own from the box (wiring_links._Group.room_links), the
  travellers are joined in the box: A's T1, T2 with the first cross switch's T1, T2, its T1',
  T2' with the next one's T1, T2 (with two cross switches and more: `key` — the pair number
  from 1, on the cores and the joints of the travellers of such a set), the last pair with B's
  T1', T2'; without a cross switch A's T1, T2 with B's.

Which light is on which switch — switch_links (from controls or assumed: the joint is then
assumed). Which key of a two-key switch takes which light the model does not say: the first
cable of its lights in the box (by point order) is key 1, the rest key 2, always assumed.

Nothing is invented: a core with nothing to join to stays in the box isolated (spare), and the
case that cannot be wired honestly is a warning by code — a switch and its light in different
boxes (switched_elsewhere: a 3-core cable between boxes has no core for the switched phase or
the travellers), a light with no switch (unswitched), a light several switches claim
(many_switches: the first by point order whose line comes from this box takes it), a switch
with no light (no_light), an unused key (spare_key), three pass switches or more on one light
and no cross one (cross_needed: the middle ones must be cross switches), too few cores for what
the line carries (too_few_cores). A cross switch whose light has not exactly two pass switches
is an error of the model check (validation/electrical._check_cross): here its set is not wired
and gets no warning of its own. A box whose cables are not single-phase power with a known
number of cores gets no calculation (None).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from floorplan_engine.electrical.boxes import BOX_BRANCHES
from floorplan_engine.electrical.switch_links import (
    chain_ok,
    cross_needed,
    pass_sets,
    switch_links,
    traveller_order,
)
from floorplan_engine.electrical.wiring_context import LAMP_TYPES
from floorplan_engine.electrical.wiring_model import (
    CABLE_JOIN,
    JunctionBox,
    Run,
    Wiring,
    cable_parts,
)
from floorplan_engine.model.schema import (
    SWITCH_TYPES,
    TRAVELLER_TYPES,
    Electrical,
    ElectricalPoint,
    PointType,
)

Color = Literal["brown", "blue", "yellow_green", "black", "grey"]
Role = Literal["L", "N", "PE", "SW", "T1", "T2", "T1'", "T2'"]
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
PHASE_ROLES = frozenset({"L", "SW", "T1", "T2", "T1'", "T2'"})
TRAVELLER_ROLES = frozenset({"T1", "T2", "T1'", "T2'"})
ROLE_ORDER: dict[Role, int] = {
    "L": 0,
    "N": 1,
    "PE": 2,
    "SW": 3,
    "T1": 4,
    "T2": 5,
    "T1'": 6,
    "T2'": 7,
}
FOUR_CORES = 4  # a two-key or a pass switch from a box: two switched wires or two travellers
FIVE_CORES = 5  # a cross switch from a box: two travellers in, two out
# Only 2- and 3-core cable on site (decision 2026-12-18): a switch with three or four wires from
# a box takes two 2-core cables (an assumption): L and key 1 / key 2 of a two-key one, L / T1 and
# T2 of pass switch A, the switched phase / T1 and T2 of B, T1 and T2 / T1' and T2' of a cross one
PAIR_MARK = "2x1.5"
SWITCH_PAIR_MARK = CABLE_JOIN.join((PAIR_MARK, PAIR_MARK))


@dataclass(frozen=True)
class Core:
    """One core of a cable in the box: its colour, what it carries (None — spare, isolated) and,
    for a switched wire, the key; remark — the heat shrink colour when the core works not by its
    own colour (a blue switched wire is marked brown)."""

    color: Color
    role: Role | None
    key: int | None = None
    remark: Color | None = None
    cable: int = 0  # which cable of a line of several (cable_parts), from 0


@dataclass(frozen=True)
class End:
    """A core end in the box: the run, the core colour and, in a line of several cables
    (cable_parts), which cable from 0."""

    run: str
    color: Color
    cable: int = 0


@dataclass(frozen=True)
class BoxJoint:
    """One joint of two wires or more: L, N, PE, a switched wire SW of a switch key, or a
    traveller T1 / T2 (from pass switch A) or T1' / T2' (on to pass switch B) of a pass switch
    set (switch — its pass switch A; key — the traveller pair number in a set with two cross
    switches or more, else None)."""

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
    not in CORE_COLORS. A line of several cables (cable_parts) — None: see line_cores."""
    if len(cable_parts(mark)) > 1:
        return None
    m = re.search(r"(\d+)\s*[xх×]\s*\d", mark)
    n = int(m.group(1)) if m else 0
    return n if n in CORE_COLORS else None


def line_cores(mark: str) -> tuple[int, ...] | None:
    """Cores of each cable of a line (cable_parts): "2x1.5+2x1.5" → (2, 2); None if any is
    unreadable."""
    out = tuple(cores(p) for p in cable_parts(mark))
    return None if any(n is None for n in out) else tuple(n for n in out if n is not None)


def needs_four_cores(p: ElectricalPoint) -> bool:
    """A two-key switch or a pass switch: two switched wires or two travellers besides L."""
    return p.type is PointType.PASS_SWITCH or (p.type is PointType.SWITCH and p.keys == 2)


def box_switch_mark(p: ElectricalPoint, mark: str, assumed: bool) -> tuple[str, bool]:
    """Cable type of a line from a junction box to a point (decisions 2026-11-28, 2026-12-18): a
    two-key, a pass or a cross switch takes two 2-core cables (SWITCH_PAIR_MARK, an assumption:
    only 2- and 3-core cable on site) unless the group cable is a single one with enough cores
    (four, five for a cross switch); anything else keeps the group's."""
    n = cores(mark) or 0
    if p.type is PointType.CROSS_SWITCH and n < FIVE_CORES:
        return SWITCH_PAIR_MARK, True
    if needs_four_cores(p) and n < FOUR_CORES:
        return SWITCH_PAIR_MARK, True
    return mark, assumed


def box_joints(
    wiring: Wiring, elec: Electrical, order: Mapping[str, int] | None = None
) -> dict[str, BoxWires | None]:
    """Joints by conductor of every junction box, by box id in wiring order; None for a box
    without a calculation (no feed, a cable type without a known number of cores, low voltage).
    order — point numbers (point_numbers.number_points) for the order of switches; without it,
    the model order."""
    return _Joints(wiring, elec, order or {}).all()


SET_BRANCHES_MAX = BOX_BRANCHES - 1  # a box keeps an entry for the feed on to the next one


def set_notes(
    boxes: Sequence[JunctionBox], runs: Sequence[Run], elec: Electrical
) -> list[tuple[str, str]]:
    """A light from several places that alone takes more than SET_BRANCHES_MAX branches of its
    box (decision 2026-12-18): it is not split (its travellers join only in one box,
    wiring_links.room_boxes), so the box is the largest and the report says so; (box id, text)."""
    switches = [p for p in elec.points if p.type in SWITCH_TYPES]
    on: dict[str, list[str]] = {s.id: [] for s in switches}
    for lk in switch_links(elec):
        if lk.switch in on:
            on[lk.switch] = list(lk.targets)
    labels = {b.id: b.label for b in boxes}
    out: list[tuple[str, str]] = []
    for g in pass_sets(switches, on):
        if len(g) < 2:
            continue
        ids = {s.id for s in g} | {t for s in g for t in on[s.id]}
        per_box: dict[str, int] = {}
        for r in runs:
            if r.source in labels and r.target in ids:
                per_box[r.source] = per_box.get(r.source, 0) + 1
        for b, n in per_box.items():
            if n > SET_BRANCHES_MAX:
                names = ", ".join(s.id for s in g)
                out.append(
                    (
                        b,
                        f"коробка {labels[b]}: свет из нескольких мест ({names}) со своим "
                        f"светом — {n} веток из коробки, больше {SET_BRANCHES_MAX}; набор не "
                        "делится (перекидные соединяются только в одной коробке): "
                        "коробка большего размера, проверьте, поместятся ли соединения",
                    )
                )
    return out


Driver = tuple[str, int]  # (switch point id, key)


@dataclass
class _Joints:
    """What all boxes share: points, switch links, pass sets, the order of points."""

    wiring: Wiring
    elec: Electrical
    order: Mapping[str, int]
    by_id: dict[str, ElectricalPoint] = field(init=False)
    links: dict[str, tuple[tuple[str, ...], bool]] = field(init=False)
    pairs: dict[str, tuple[str, ...]] = field(init=False)  # pass/cross switch → its set: A, …, B
    ok: dict[str, bool] = field(init=False)  # pass/cross switch → its set wires (chain_ok)
    need_cross: dict[str, bool] = field(init=False)  # pass switch → cross_needed of its set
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
        self.pairs, self.ok, self.need_cross = {}, {}, {}
        for g in pass_sets(switches, on):
            ids = tuple(s.id for s in traveller_order(g, lambda s: self.pos(s.id)))
            for s in ids:
                self.pairs[s] = ids
                self.ok[s] = chain_ok(g)
                self.need_cross[s] = cross_needed(g)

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
            ns = line_cores(r.mark)
            if ns is None or r.circuit != "power" or r.led:
                return False
            p = self.by_id.get(r.target)
            if (max(ns) > 3 or len(ns) > 1) and (p is None or p.type not in SWITCH_TYPES):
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
    pass_local: dict[str, tuple[str, ...]] = field(default_factory=dict)  # A → (A, …, B)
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
            if j.ok.get(s, False) and set(ids) <= here:
                self.pass_local[ids[0]] = ids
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
                if j.by_id[s].type in TRAVELLER_TYPES and len(ids) > 1:
                    if ids not in candidates:
                        candidates.append(ids)
                else:
                    candidates.append((s,))
            if not candidates:
                self.warn(BoxWarning("unswitched", point=head))
                continue
            if len(candidates) > 1:
                self.warn(BoxWarning("many_switches", point=head))
            for c in (c for c in candidates if j.need_cross.get(c[0], False)):
                self.warn(BoxWarning("cross_needed", switch=c[0]))
            usable = [c for c in candidates if self.usable(c)]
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

    def usable(self, ids: tuple[str, ...]) -> bool:
        """A switch on its own (not a lone cross one) or a set that wires (chain_ok)."""
        if len(ids) == 1:
            return self.j.by_id[ids[0]].type is not PointType.CROSS_SWITCH
        return self.j.ok.get(ids[0], False)

    def switch_cores(self, r: Run, p: ElectricalPoint) -> None:
        """The cores of a switch line (module docstring) and its warnings."""
        j, s = self.j, p.id
        if any(j.switched(t) for t in j.next_lamps.get(s, ())):  # it feeds its lights itself
            self.core_list(r.id, r.mark, [("L", None), ("N", None)], s)
            return
        ids = j.pairs.get(s, (s,))
        roles: list[tuple[Role, int | None]]
        if p.type in TRAVELLER_TYPES and len(ids) > 1:
            k = ids.index(s)

            # The traveller pair between ids[n - 1] and ids[n]: T1 / T2 the first, T1' / T2' the
            # rest; the pair number only in a set with two cross switches or more
            def pair(n: int) -> list[tuple[Role, int | None]]:
                key = n if len(ids) > 3 else None
                return [("T1", key), ("T2", key)] if n == 1 else [("T1'", key), ("T2'", key)]

            if not j.ok.get(s, False):
                if j.need_cross.get(s, False):
                    self.warn(BoxWarning("cross_needed", switch=ids[0]))
                roles = [("L", None)]
            elif ids[0] not in self.pass_local:
                self.warn(BoxWarning("switched_elsewhere", switch=s))
                roles = [("L", None)]
            elif k == 0:  # A: the phase in, the travellers
                roles = [("L", None), *pair(1)]
            elif k == len(ids) - 1:  # B: the switched phase out, the travellers
                roles = [("SW", 1), *pair(k)]
                self.check_keys(p, 1)
            else:  # a cross switch: the travellers in and out
                roles = [*pair(k), *pair(k + 1)]
        elif p.type is PointType.CROSS_SWITCH:  # a lone cross switch: the model check's error
            roles = []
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
        """The cores of a line: of one cable (cable_colors), or of several (2- and 3-core only on
        site, decision 2026-12-18): each traveller pair (T1 with T2, T1' with T2' of one key) in a
        cable of its own, from the last; the other roles two by two in the first ones; roles with
        no cable left — too_few_cores."""
        ns = line_cores(mark)
        assert ns is not None  # supported()
        if len(ns) == 1:
            self.cores[rid] = self.cable_colors(roles, ns[0], point, 0)
            return
        per: list[list[tuple[Role, int | None]]] = [[] for _ in ns]
        pairs = list(dict.fromkeys((r.endswith("'"), k) for r, k in roles if r in TRAVELLER_ROLES))
        rest = [rk for rk in roles if rk[0] not in TRAVELLER_ROLES]
        short = False
        slot = len(ns) - len(pairs)
        for n, (tail, key) in enumerate(pairs):
            if slot + n < 0:
                short = True
                continue
            per[slot + n] += [rk for rk in roles if rk[0] in TRAVELLER_ROLES
                              and (rk[0].endswith("'"), rk[1]) == (tail, key)]  # fmt: skip
        for k, rk in enumerate(rest):
            c = k // 2
            if c >= max(slot, 0) or c >= len(ns):
                short = True
                continue
            per[c].append(rk)
        if short and point is not None:
            self.warn(BoxWarning("too_few_cores", point=point))
        out: list[Core] = []
        for c, (n, part) in enumerate(zip(ns, per, strict=True)):
            out += self.cable_colors(part, n, point, c)
        self.cores[rid] = out

    def cable_colors(
        self, roles: Sequence[tuple[Role, int | None]], n: int, point: str | None, cable: int
    ) -> list[Core]:
        """Colours of one cable to the roles (PE always to yellow-green when the cable has it): N
        → blue, the first phase role → brown, the next → black, grey, blue (marked brown); the
        rest spare. A 2-core cable to a switch has no PE (decision 2026-12-18: a switch with no
        metal needs none)."""
        free = list(CORE_COLORS[n])
        got: dict[Color, Core] = {}

        def take(color: Color, role: Role, key: int | None) -> None:
            free.remove(color)
            remark: Color | None = None
            if role in PHASE_ROLES and color not in PHASE_COLORS:
                remark = "brown"
            got[color] = Core(color, role, key, remark, cable)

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
        return [got.get(c, Core(c, None, cable=cable)) for c in CORE_COLORS[n]]

    def joints(self) -> BoxWires:
        """Ends grouped into joints; a group of one end goes to spare."""
        j = self.j
        groups: dict[tuple[Role, str, int], list[End]] = {}
        spare: list[End] = []
        lamp_runs = set(self.drivers)
        for rid, cs in self.cores.items():
            run_target = next((r.target for r in self.outs if r.id == rid), "")
            for c in cs:
                end = End(rid, c.color, c.cable)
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
                else:  # T1 / T2 / T1' / T2': by the set's switch A and the pair
                    a = j.pairs[run_target][0]
                    groups.setdefault((c.role, a, c.key or 0), []).append(end)

        def order(kv: tuple[tuple[Role, str, int], list[End]]) -> tuple[int, ...]:
            """L, N, PE, SW by switch and key, then the travellers by set, pair and role."""
            role, s, key = kv[0]
            rank = ROLE_ORDER["T1"] if role in TRAVELLER_ROLES else ROLE_ORDER[role]
            return (rank, *j.pos(s), key, ROLE_ORDER[role])

        out: list[BoxJoint] = []
        for (role, s, key), ends in sorted(groups.items(), key=order):
            if len(ends) < 2:
                spare += ends
                continue
            if role == "SW":
                assumed = self.assumed.get((s, key), False)
                out.append(BoxJoint(role, tuple(ends), key, s, assumed))
            elif role in TRAVELLER_ROLES:
                out.append(BoxJoint(role, tuple(ends), key or None, switch=s))
            else:
                out.append(BoxJoint(role, tuple(ends)))
        index = {rid: k for k, rid in enumerate(self.cores)}
        colors = {rid: [(c.cable, c.color) for c in cs] for rid, cs in self.cores.items()}
        spare.sort(key=lambda e: (index[e.run], colors[e.run].index((e.cable, e.color))))
        return BoxWires(
            self.b.id,
            tuple((rid, tuple(cs)) for rid, cs in self.cores.items()),
            tuple(out),
            tuple(spare),
            tuple(self.warnings),
        )
