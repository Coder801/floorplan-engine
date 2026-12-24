"""Wiring through boxes, the result: junction boxes (size, spot, ceiling or floor), cable lines
with lengths by part, wall chases, holes in openings; Wiring holds everything together for
the wiring sheet, estimate, elevations and 3D."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from shapely.geometry.base import BaseGeometry

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.floor_heating import HeatingZone
from floorplan_engine.electrical.switch_links import SwitchLink, switch_links
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Conduit, Electrical, WallMaterial

if TYPE_CHECKING:  # led_supply imports Wiring
    from floorplan_engine.electrical.led_supply import LedLoad

BOX_BELOW_CEILING = 200.0  # mm: from the ceiling to the box
BOX_ABOVE_FLOOR = 300.0  # mm: from the floor to the box for floor routes
CHASE_NARROW = 2  # up to this many cables a chase is narrow, more is wide
# A conduit is wider than a flat cable: a narrow chase takes one, two side by side need a wide one
CHASE_NARROW_CONDUIT = 1


Route = Literal["ceiling", "floor"]


Circuit = Literal["power", "low"]  # 230 V power and low-voltage


ChaseKey = tuple[str, str, Route, Circuit]  # room, wall, route plane, circuit

# A line of several cables (only 2- and 3-core cable on site): their marks
# joined by "+", "2x1.5+2x1.5"; the cables of a line go side by side along one route
CABLE_JOIN = "+"


def cable_parts(mark: str) -> tuple[str, ...]:
    """The cables of a line by its mark: "3x1.5" → ("3x1.5",), "2x1.5+2x1.5" → two."""
    return tuple(p.strip() for p in mark.split(CABLE_JOIN)) if CABLE_JOIN in mark else (mark,)


def cable_count(mark: str) -> int:
    """How many cables a line of this mark is (cable_parts)."""
    return len(cable_parts(mark))


@dataclass(frozen=True)
class JunctionBox:
    id: str
    label: str  # "JB1" on the drawing
    room: str
    group: str
    anchor: Anchor
    route: Route = "ceiling"
    wet: bool = False  # IP44 box inside a wet room (wet_rooms.py: only when outside has no spot)
    size: str = "100x100"  # size by number of lines (box_size), a BOX_SIZES key
    # The wet room whose points the box feeds when it stands outside it, by its door, in room
    # (box_spots.outside_spot); "" — the box feeds the points of room
    serves: str = ""

    @property
    def on_ceiling(self) -> bool:
        return self.anchor.inward is None

    @property
    def rise_mm(self) -> float:
        """From the box to the route plane, ceiling or floor; 0 for a ceiling box."""
        if self.on_ceiling:
            return 0.0
        return BOX_ABOVE_FLOOR if self.route == "floor" else BOX_BELOW_CEILING


@dataclass(frozen=True)
class Run:
    """One cable line: panel → box, panel → point, box → point, or point → point in a daisy
    chain."""

    id: str
    group: str
    mark: str
    mark_assumed: bool  # cable type not in the model, taken from the point types
    source: str  # board, a box id or, in a daisy chain, a point id
    target: str  # box or point id
    path: tuple[Vec, ...]
    plan_mm: float
    rise_start_mm: float  # from the line start (panel, box, point) to the ceiling or floor
    rise_end_mm: float  # along the wall from ceiling (floor) to line end; 0 for ceiling
    ends_mm: float
    route: Route = "ceiling"
    circuit: Circuit = "power"
    # Wall offset of the drop at the line end (start) when it goes down beside an opening, not
    # above the point (detours.py): the path ends (starts) there, the rise includes the turn
    # along the wall at the point height
    end_drop: float | None = None
    start_drop: float | None = None
    # The drop is a wall light's own (detours.slant_offset): beside its
    # axis, the last of it into the box at 45°, not along the wall at the point height
    end_slant: bool = False
    start_slant: bool = False
    # 12 V line from an LED supply in the panel (led_supply "board"): low voltage, but lighting;
    # its cross-section goes by the voltage drop (led_supply.section_for)
    led: bool = False
    # Between two wall points on one vertical (wiring_context.wall_jump): up
    # (down) the wall from one to the other in the chase, mm; the rises are 0 then
    jump_mm: float = 0.0
    # The line on one vertical into a wall light over a bedside frame split by circuit
    # (detours.light_feeds): its wall offset (the frame entry of the other end, along the light
    # line) and the light's id; the line goes along the wall there to as far past the
    # light as it is from its axis (on the route plane side) and into it at 45°. jump_mm counts
    # it all
    jump_entry: tuple[float, str] | None = None
    # The cable may lie in a stack of up to bundles.STACK_MAX on one pad of its plan route
    # (mounting_conduits.stackable): flat, bare, power, no heavy load, not
    # a 12 V LED line
    stack: bool = False
    # A line of a group with a heavy load (loads.heavy_groups): alone in its conduit, never in a
    # stack
    heavy: bool = False
    # A line of a socket group (loads.socket_groups): at most bundles.SOCKET_STACK_MAX socket
    # lines in one stack
    socket: bool = False

    @property
    def cables(self) -> int:
        """Cables of the line (cable_parts): 2 for "2x1.5+2x1.5"."""
        return cable_count(self.mark)

    @property
    def lay(self) -> Circuit:
        """Which cables the line lies with, in a chase, a wall hole and a conduit: a 12 V LED line
        from the panel goes with the power cables (its cable has 230 V
        insulation), internet and TV stay apart."""
        return "power" if self.led else self.circuit

    @property
    def vertical_mm(self) -> float:
        return self.rise_start_mm + self.rise_end_mm + self.jump_mm

    @property
    def length_mm(self) -> float:
        return self.plan_mm + self.vertical_mm + self.ends_mm


def line_starts(runs: Sequence[Run]) -> dict[str, str]:
    """For each line end, what the panel (or the low-voltage cabinet) feeds it through: a box,
    the head of a daisy chain, or the end itself."""
    source = {r.target: r.source for r in runs}

    def start(target: str) -> str:
        while source.get(target, "board") not in ("board", "media"):
            target = source[target]
        return target

    return {r.target: start(r.target) for r in runs}


@dataclass(frozen=True)
class Chase:
    """Wall chase from the ceiling down (route floor: from the floor up), past an opening with a
    turn along the wall (bend): kind is point (to points),
    board (at the panel), box (at a box), channel (a cable channel between two heights, span)."""

    kind: str
    room: str
    wall: str  # wall id; "" for a box
    offset: float  # from the wall start to the chase centre; 0 for a box
    length_mm: float
    cables: int
    targets: tuple[str, ...] = ()  # ids of points the chase cables go to
    route: Route = "ceiling"
    circuit: Circuit = "power"
    span: tuple[float, float] | None = None  # heights from the floor, low to high: only a channel
    conduit: bool = False  # the cables go down the chase in conduit (chases.with_conduit)
    material: WallMaterial | None = None  # wall material (chases.with_material); None — unknown
    # Cables out of the daisy chain points that go in the conduit of the cable in
    # (Electrical.loop_conduit "shared", chases.shared_rises): each is one conduit fewer
    pairs: int = 0
    # Past an opening (detours.py): the chase goes along the wall at height y to offset x after
    # its drop at offset; length_mm includes that turn
    bend: tuple[float, float] | None = None
    # The bend is a wall light's 45° entry (detours.slant_offset): the drop stops |x - offset|
    # short of height y and goes straight on to the point
    slant: bool = False

    # Cables that go with another cable of their line (a line of several cables, cable_parts):
    # in its conduit, not in one of their own
    doubled: int = 0

    @property
    def conduits(self) -> int:
        """Conduits down the chase: a line each, less those in a shared one."""
        return self.cables - self.pairs - self.doubled

    @property
    def wide(self) -> bool:
        if self.conduit:
            return self.conduits > CHASE_NARROW_CONDUIT
        return self.cables > CHASE_NARROW


@dataclass(frozen=True)
class Sleeve:
    """One cable pass through a wall (sleeves.py): a smooth rigid PVC
    sleeve, its outer Ø and the cross-section its cables take; the gap between them is sealed
    with firestop foam."""

    diameter: int  # outer Ø, mm (sleeves.SLEEVE_INNER)
    cables_mm2: float  # cross-section of its cables, mm²; a cable without sizes counts as 0
    runs: tuple[str, ...] = ()
    # A power cable with a cross-section but no known size (mounting.FLAT_CABLE: 3×10, 5×16): alone
    # in the sleeve of its conduit size (sleeves.fit_sleeves), to check against the cable
    by_section: bool = False


@dataclass(frozen=True)
class Hole:
    """Where routes pass through a wall: above a door or opening for ceiling routes, or through
    a drillable wall. Its cables go through cable passes side by side, one PVC sleeve each
    (sleeves: no large core-drilled hole, the cables one Ø40 does not hold
    go in the next pass), sealed with firestop foam; wall_mm is the wall thickness there."""

    passage: str  # door or opening id, "wall:…" for a drillable wall
    cables: int
    circuit: Circuit = "power"
    runs: tuple[str, ...] = ()
    wall_mm: float = 0.0  # wall thickness at the pass; 0 — unknown
    wall_assumed: bool = False  # room.yaml gives that wall no thickness: default_wall_thickness
    sleeves: tuple[Sleeve, ...] = ()  # the cable passes, sleeves.with_sleeves
    route: Route = "ceiling"  # under the ceiling or by the floor
    at: Vec | None = None  # the middle of where its lines cross the wall, mm of the model
    along: Vec | None = None  # the wall direction there, unit
    label: str = ""  # "P1" on the wiring sheet and in its card (chases.numbered_holes)

    @property
    def key(self) -> str:
        """Its object id on the sheets and in the viewer: power and low voltage at one passage are
        two passes."""
        return f"{self.passage}:{self.circuit}"


@dataclass(frozen=True)
class Wiring:
    ceiling_height: float
    height_assumed: bool  # ceiling height missing in room.yaml: 2700 by default
    boxes: tuple[JunctionBox, ...]
    runs: tuple[Run, ...]
    skipped: tuple[str, ...] = field(default=())  # points without a group
    chases: tuple[Chase, ...] = field(default=())
    holes: tuple[Hole, ...] = field(default=())
    # Rooms and openings (route_bands.free_area), so a bundle on the sheet does not run onto walls
    free: BaseGeometry | None = field(default=None, compare=False, repr=False)
    # Manual edits: applied "wire:id" and "box:id"; remarks are (path in wiring.yaml, text)
    edited: frozenset[str] = field(default=frozenset())
    edit_notes: tuple[tuple[str, str], ...] = field(default=())
    before_plaster: bool = False  # cable laid before the plaster: chases only with conduit
    # Cable drops along the walls, chased or not (the chases before before_plaster, without cable
    # channels): the elevations put the wall fixings on them
    drops: tuple[Chase, ...] = field(default=())
    # Lines whose rise from a chain point goes in the conduit of the cable coming in
    # (Electrical.loop_conduit "shared", chases.shared_rises): that rise has no conduit of its own
    shared_rises: frozenset[str] = field(default=frozenset())
    # Floor heating zones (floor_heating.py): heating cable, sensor and its conduit for the estimate
    heating: tuple[HeatingZone, ...] = field(default=(), compare=False, repr=False)
    # Boxes left on lines that do not go into them (box_spots.clear_boxes)
    # and boxes left inside a wet room (wet_rooms.wet_note): (box id, what
    # was done), warnings in the report
    box_notes: tuple[tuple[str, str], ...] = field(default=())
    # Where the cable goes into a wall mechanism's frame (frames.entries):
    # (point id, wall offset), at the side of the block, not above its middle
    entries: tuple[tuple[str, float], ...] = field(default=())
    # Where the cable goes in conduit (Electrical.conduit_level; on the floor always): the cables
    # of a shared conduit are drawn as one line (mounting_conduits.plane_fits)
    conduit: Conduit = "none"
    # Every LED output of the model (led_supply.output_loads): strips,
    # supply and feed, with the plan's walls — for the estimate, which has no plan
    led: tuple[LedLoad, ...] = field(default=(), compare=False, repr=False)
    # The lane lines of the room axes (path "axes", axes.RoomAxes.lines): a route piece on one
    # stays there, so a jog next to it is not a violation (wiring_checks.jog_findings)
    lanes: tuple[tuple[Vec, Vec], ...] = field(default=(), compare=False, repr=False)
    # The lines that keep to the room axes (wiring_context.Context.laned): their steps off a lane
    # the build puts onto it (axes.align_path), checked in wiring_checks.jog_findings
    laned: frozenset[str] = field(default=frozenset(), compare=False, repr=False)
    # What each switch turns on (switch_links, with the plan's zones): for
    # the box joints of the estimate and the cards, which have no plan; None — not built
    # (a wiring made by hand): switch_links without zones
    switches: tuple[SwitchLink, ...] | None = field(default=None, compare=False, repr=False)

    def switch_links(self, elec: Electrical) -> list[SwitchLink]:
        """What each switch turns on, as the build counted it (switches)."""
        return list(self.switches) if self.switches is not None else switch_links(elec, None)

    def entry(self, point: str, offset: float) -> float:
        """Wall offset of the cable drop to a point: its frame entry, else the point offset."""
        return dict(self.entries).get(point, offset)

    @property
    def chase_mm(self) -> float:
        return sum(c.length_mm for c in self.chases)

    def chase_length(self, wide: bool) -> float:
        """Length of narrow or wide chases, mm."""
        return sum(c.length_mm for c in self.chases if c.wide == wide)

    def by_mark(self) -> dict[str, float]:
        """Length by cable type, m, without margin; a line of several cables (cable_parts) counts
        each of them."""
        out: dict[str, float] = defaultdict(float)
        for r in self.runs:
            for part in cable_parts(r.mark):
                out[part] += r.length_mm / 1000
        return dict(sorted(out.items()))
