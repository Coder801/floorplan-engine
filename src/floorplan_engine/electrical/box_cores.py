"""Cores of a junction box (decisions 2026-11-28, 2026-12-18): what box_joints.py returns
(cores, core ends, joints, warnings), the number of cores from a cable type and which colour of
a cable line carries which role (L, N, PE, a switched wire, a traveller). Which core joins which
is box_joints.py.

Core colours (the user's decision, 2026-11-28), in this order in a cable:
- 2 cores — brown, blue; 3 — brown (L), blue (N), yellow-green (PE);
- 4 — brown, black, grey, yellow-green; 5 — brown, black, grey, blue, yellow-green.

A phase role takes brown first, then black, grey, blue (marked with brown heat shrink); N takes
blue, PE yellow-green whenever the cable has it; a core with no role is spare. A line of several
2-core cables (only 2- and 3-core cable on site, decision 2026-12-18) carries each traveller
pair in a cable of its own, from the last, and the other roles two by two in the first ones.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from floorplan_engine.electrical.wiring_model import cable_parts

Color = Literal["brown", "blue", "yellow_green", "black", "grey"]
Role = Literal["L", "N", "PE", "SW", "T1", "T2", "T1'", "T2'"]
RoleKey = tuple[Role, int | None]  # a role and, for a switched wire or a traveller pair, its key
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


def line_core_list(ns: Sequence[int], roles: Sequence[RoleKey]) -> tuple[list[Core], bool]:
    """The cores of a line of cables with ns cores each (line_cores): of one cable
    (cable_colors), or of several (split_roles); and whether some role found no core
    (too_few_cores)."""
    if len(ns) == 1:
        return cable_colors(roles, ns[0], 0)
    per, short = split_roles(ns, roles)
    out: list[Core] = []
    for c, (n, part) in enumerate(zip(ns, per, strict=True)):
        got, missed = cable_colors(part, n, c)
        out += got
        short = short or missed
    return out, short


def split_roles(ns: Sequence[int], roles: Sequence[RoleKey]) -> tuple[list[list[RoleKey]], bool]:
    """Roles by cable of a line of several (2- and 3-core only on site, decision 2026-12-18):
    each traveller pair (T1 with T2, T1' with T2' of one key) in a cable of its own, from the
    last; the other roles two by two in the first ones; and whether some role found no cable."""
    per: list[list[RoleKey]] = [[] for _ in ns]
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
    return per, short


def cable_colors(roles: Sequence[RoleKey], n: int, cable: int) -> tuple[list[Core], bool]:
    """Colours of one cable to the roles (PE always to yellow-green when the cable has it): N
    → blue, the first phase role → brown, the next → black, grey, blue (marked brown); the
    rest spare. A 2-core cable to a switch has no PE (decision 2026-12-18: a switch with no
    metal needs none). Also whether some role found no core."""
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
    return [got.get(c, Core(c, None, cable=cable)) for c in CORE_COLORS[n]], short
