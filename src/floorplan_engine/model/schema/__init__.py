"""Pydantic models of the input YAML: room.yaml (plan) and electrical.yaml (electrical).

Conventions:
- all sizes in millimetres;
- room walls are listed clockwise along the inner outline, starting at `origin` (the
  bottom-left inner corner); the first wall goes up by default;
- `turn` is the room's inner angle between a wall and the next one:
  90 is a normal corner, 270 the reflex corner of an L-shaped room, 180 means the wall goes on
  straight;
- every object has a stable `id`: a wall is unique within its room; a room, opening, point,
  cable, LED strip within the project. Walls are referenced by `id`, not by number: the
  number changes when a wall is added or removed, the `id` does not.

The models live by part: `base` (StrictModel, ID_PATTERN), `plan` (room.yaml, studio.yaml),
`electrical` (electrical.yaml), `panel` (groups and the panel setup), `variant` (wiring options,
variant.yaml, wiring.yaml); everything is imported from here, `floorplan_engine.model.schema`.
"""

from __future__ import annotations

from floorplan_engine.model.schema.base import ID_PATTERN, StrictModel
from floorplan_engine.model.schema.electrical import (
    CEILING_ONLY_TYPES,
    CEILING_TYPES,
    LIGHT_TYPES,
    SWITCH_TYPES,
    SWITCHED_TYPES,
    TRAVELLER_TYPES,
    Board,
    Cable,
    CableChannel,
    Electrical,
    ElectricalPoint,
    FloorHeating,
    HeatingExclude,
    LedStrip,
    MediaBox,
    PointType,
)
from floorplan_engine.model.schema.panel import Earthing, Group, PanelScheme, PanelSetup, Phase
from floorplan_engine.model.schema.plan import (
    CEILING_MAX,
    CEILING_MIN,
    Opening,
    OpeningType,
    Plan,
    Room,
    SheetFormat,
    SheetInfo,
    Signature,
    Studio,
    Wall,
    WallMaterial,
    Zone,
)
from floorplan_engine.model.schema.variant import (
    CONDUIT_KEY,
    BoxEdit,
    Conduit,
    Distribution,
    ElectricalMode,
    LedSupply,
    LightWiring,
    LoopConduit,
    Plaster,
    Variant,
    WireEdit,
    WirePath,
    WireRoute,
    WiringEdits,
    WiringFile,
    mode_conduit,
    mode_path,
    old_conduit,
)

__all__ = [
    "CEILING_MAX",
    "CEILING_MIN",
    "CEILING_ONLY_TYPES",
    "CEILING_TYPES",
    "CONDUIT_KEY",
    "ID_PATTERN",
    "LIGHT_TYPES",
    "SWITCHED_TYPES",
    "SWITCH_TYPES",
    "TRAVELLER_TYPES",
    "Board",
    "BoxEdit",
    "Cable",
    "CableChannel",
    "Conduit",
    "Distribution",
    "Earthing",
    "Electrical",
    "ElectricalMode",
    "ElectricalPoint",
    "FloorHeating",
    "Group",
    "HeatingExclude",
    "LedStrip",
    "LedSupply",
    "LightWiring",
    "LoopConduit",
    "MediaBox",
    "Opening",
    "OpeningType",
    "PanelScheme",
    "PanelSetup",
    "Phase",
    "Plan",
    "Plaster",
    "PointType",
    "Room",
    "SheetFormat",
    "SheetInfo",
    "Signature",
    "StrictModel",
    "Studio",
    "Variant",
    "Wall",
    "WallMaterial",
    "WireEdit",
    "WirePath",
    "WireRoute",
    "WiringEdits",
    "WiringFile",
    "Zone",
    "mode_conduit",
    "mode_path",
    "old_conduit",
]
