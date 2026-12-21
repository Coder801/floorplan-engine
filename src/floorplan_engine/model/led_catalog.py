"""LED strip classes and supply series (decision 2026-12-21, docs/led.md): the reference a strip
is computed by when the source names no model. A class, not a brand: brands and article numbers
go in only from a manufacturer's datasheet (catalogue rule); until then the numbers are
assumptions (reference for the check: COB 24 V and SMD 2835 24 V lines of the market leaders,
supplies — DIN-rail and sealed 24 V series).

- `StripClass.feed_m` — the longest piece fed from one end: longer, the far end dims and the
  feed overheats; up to two such lengths — fed from both ends, longer — split into pieces.
- Default class: a strip under the ceiling (its output above CEILING_ABOVE) is the bright COB,
  the rest the furniture COB; 12 V only when the source says so.
- Supplies: in the LED box of the panel ("board") — the DIN-rail series of
  panel_catalog.LED_PSU_MODULES; at the strip ("room") — a sealed series of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from floorplan_engine.model.panel_catalog import LED_PSU_MODULES

StripKind = Literal["cob_24_10", "cob_24_15", "smd_24_5", "cob_12_10"]
StripVoltage = Literal[12, 24]
SupplyPlace = Literal["board", "room"]


@dataclass(frozen=True)
class StripClass:
    kind: StripKind
    tech: str  # "COB", "SMD 2835": the line on the card
    voltage: StripVoltage  # V
    w_per_m: float  # W/m (assumption until a datasheet)
    feed_m: float  # longest piece fed from one end, m (assumption until a datasheet)


STRIP_CLASSES: dict[StripKind, StripClass] = {
    # COB, a solid line without dots: furniture, shelves, niches, plinth, mirror
    "cob_24_10": StripClass("cob_24_10", "COB", 24, 10.0, 5.0),
    # COB, bright: cornice, ceiling niche — main or reflected light
    "cob_24_15": StripClass("cob_24_15", "COB", 24, 15.0, 5.0),
    # SMD 2835, an accent: steps, floor, weak accents
    "smd_24_5": StripClass("smd_24_5", "SMD 2835", 24, 4.8, 10.0),
    # COB 12 V: only if the source says 12 V
    "cob_12_10": StripClass("cob_12_10", "COB", 12, 10.0, 2.5),
}
DEFAULT_KIND: StripKind = "cob_24_10"
CEILING_KIND: StripKind = "cob_24_15"
VOLTAGE_KIND: dict[int, StripKind] = {24: DEFAULT_KIND, 12: "cob_12_10"}  # source gives only V
CEILING_ABOVE = 2400.0  # an output above this, mm, lights from under the ceiling (assumption)

# Supply ratings, W, by where the supply stands (assumption: typical series)
PSU_SERIES: dict[SupplyPlace, tuple[int, ...]] = {
    "board": tuple(sorted(LED_PSU_MODULES)),  # DIN rail in the LED box of the panel
    "room": (20, 35, 60, 100, 150),  # sealed (IP67), at the strip: furniture, ceiling hatch
}


def default_kind(output_height: float | None, voltage: int | None = None) -> StripKind:
    """Strip class when the source names none: by the voltage if it gives one, otherwise under
    the ceiling (output above CEILING_ABOVE) the bright COB, else the furniture COB."""
    if voltage is not None and voltage != 24:
        return VOLTAGE_KIND[voltage]
    if output_height is not None and output_height > CEILING_ABOVE:
        return CEILING_KIND
    return DEFAULT_KIND
