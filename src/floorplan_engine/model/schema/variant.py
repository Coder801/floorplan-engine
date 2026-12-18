"""Wiring options: the choices of electrical.yaml and of the wiring variant picked in the
viewer (variant.yaml, Variant), what a mode gives without its own choice, and the manual
wiring edits (wiring.yaml, WiringFile)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from floorplan_engine.model.schema.base import StrictModel
from floorplan_engine.model.schema.plan import CEILING_MAX, CEILING_MIN

# Electrical layout (decision 2026-10-25): economy has fewer breakers, low budget;
# standard gives lights and sockets of each room their own group; proper is "done right"
ElectricalMode = Literal["economy", "standard", "proper"]
WireRoute = Literal["ceiling", "floor"]
# boxes: through junction boxes; loop: sockets daisy chained through their flush boxes
Distribution = Literal["boxes", "loop"]
# right angles, the shortest path (on ceiling and floor), or right angles along the room axes on
# the ceiling (decision 2026-12-18, electrical/axes.py): one box line and an axis per drop
WirePath = Literal["right", "shortest", "axes"]
Plaster = Literal["after", "before"]  # cable laid after the plaster, in chases, or before it
# LED power supply (decision 2026-11-11): at the strip, 230 V from the room box; or on a DIN rail
# in the panel, a 12 V line of its own from the panel to each LED output
LedSupply = Literal["room", "board"]
# Light wiring (decision 2026-11-11): through junction boxes, or in a chain without boxes: panel →
# switch → its lights one after another, with a loop at each ceiling light
LightWiring = Literal["boxes", "chain"]
# Conduit besides the floor, where it is always (decision 2026-11-08): none — bare cable on the
# ceiling; ceiling — the ceiling part; walls — the ceiling part and the drops in the walls
Conduit = Literal["none", "ceiling", "walls"]
# Daisy chain drop in conduit (decision 2026-11-11): separate — the cable in and the cable out of a
# point each in its own conduit (two conduits, a wide chase); shared — both in one conduit of a
# larger diameter (one narrow chase, one row of clips). Only where the drops are in conduit
LoopConduit = Literal["separate", "shared"]


def mode_path(mode: ElectricalMode) -> WirePath:
    """Path of a mode without its own choice: economy saves cable, the others run along the room
    axes (decision 2026-12-18: all builds along the axes unless chosen otherwise)."""
    return "shortest" if mode == "economy" else "axes"


def mode_conduit(mode: ElectricalMode) -> Conduit:
    """Conduit of a mode without its own choice: only premium (proper), on the ceiling."""
    return "ceiling" if mode == "proper" else "none"


CONDUIT_KEY: dict[Conduit, str] = {"none": "-bare", "ceiling": "-conduit", "walls": "-walls"}


def old_conduit(value: object) -> object:
    """conduit before 2026-11-08 was yes or no for the ceiling: true is ceiling, false none."""
    if isinstance(value, bool):
        return "ceiling" if value else "none"
    return value


class WireEdit(StrictModel):
    """Line route dragged in the viewer: points in model mm, from source to target.
    from / to are a check: if the line with this id now goes differently, the edit is not applied.
    Slanted pieces only in economy: checked by the build (wiring_routes.manual_runs)."""

    from_: str = Field(alias="from", description="board или id коробки")
    to: str = Field(description="id коробки или точки")
    path: list[tuple[float, float]] = Field(min_length=2)


class BoxEdit(StrictModel):
    """Spot of a junction box moved in the viewer, model mm. A wall box gets a point on its wall.
    room and group are a check: if the box with this id is now a different one, the edit is
    not applied."""

    room: str
    group: str
    at: tuple[float, float]


class WiringEdits(StrictModel):
    """wiring.yaml: wiring edits from the viewer: lines and boxes by wiring sheet id.
    Everything else is built automatically; loads and the panel do not move."""

    wires: dict[str, WireEdit] = Field(default_factory=dict)
    boxes: dict[str, BoxEdit] = Field(default_factory=dict)


class Variant(StrictModel):
    """variant.yaml: the wiring variant chosen in the viewer (docs/wiring-variants.md): mode, route
    and distribution, and from the setup wizard the path and the conduit, on top of what
    the mode gives (None: as in the mode). Points come from the project and do not change between
    variants. Ceiling height (mm) is an edit from the "Overview" page: it is applied on top of
    room.yaml, the original is not changed. plaster, rough_light, panel_labels, insulation_test,
    protection_test and loop_conduit are how the job is done, not how the cable runs: they apply
    to every variant and are not in the key, so route edits stay (None: as in
    electrical.yaml)."""

    mode: ElectricalMode = "standard"
    route: WireRoute = "ceiling"
    distribution: Distribution = "boxes"
    path: WirePath | None = None
    conduit: Conduit | None = None
    light_wiring: LightWiring = "boxes"
    led_supply: LedSupply = "room"
    plaster: Plaster | None = None
    rough_light: bool | None = None
    panel_labels: bool | None = None
    insulation_test: bool | None = None
    protection_test: bool | None = None
    loop_conduit: LoopConduit | None = None
    ceiling_height: float | None = Field(default=None, ge=CEILING_MIN, le=CEILING_MAX)

    @property
    def wire_path(self) -> WirePath:
        return self.path or mode_path(self.mode)

    @property
    def conduit_level(self) -> Conduit:
        return mode_conduit(self.mode) if self.conduit is None else self.conduit

    _conduit = field_validator("conduit", mode="before")(old_conduit)

    @property
    def key(self) -> str:
        """Key such as "economy-floor-boxes": the key for this variant's route edits in
        wiring.yaml. An option differing from its mode is added ("standard-floor-boxes-shortest",
        "economy-ceiling-loop-conduit", "proper-ceiling-boxes-bare",
        "standard-ceiling-boxes-walls"); one equal to the mode is not, so a mode keeps its key
        however it was chosen. Light in a chain adds "-chain", LED supplies in the panel "-led":
        their lines change the routes."""
        key = f"{self.mode}-{self.route}-{self.distribution}"
        if self.wire_path != mode_path(self.mode):
            key += f"-{self.wire_path}"
        if self.conduit_level != mode_conduit(self.mode):
            key += CONDUIT_KEY[self.conduit_level]
        if self.light_wiring == "chain":
            key += "-chain"
        if self.led_supply == "board":
            key += "-led"
        return key


class WiringFile(StrictModel):
    """wiring.yaml: route edits by variant (variants: {variant key: edits}). Top-level wires and
    boxes are edits written before variants existed: they belong to the "as in project"
    variant (variants.default_variant)."""

    wires: dict[str, WireEdit] = Field(default_factory=dict)
    boxes: dict[str, BoxEdit] = Field(default_factory=dict)
    variants: dict[str, WiringEdits] = Field(default_factory=dict)

    def edits_for(self, key: str, default_key: str) -> WiringEdits | None:
        """Variant edits; the default variant also gets the pre-variant edits."""
        edits = self.variants.get(key)
        if key == default_key and (self.wires or self.boxes):
            base = edits or WiringEdits()
            edits = WiringEdits(
                wires={**self.wires, **base.wires}, boxes={**self.boxes, **base.boxes}
            )
        return edits if edits is not None and (edits.wires or edits.boxes) else None
