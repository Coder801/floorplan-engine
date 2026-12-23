"""Cable fixing norms (mounting.py): the largest gap between fixings by surface, in conduit or bare
(decision 2026-12-23: no farther apart, closer is fine), the offset from a bend, the bend radii of a
bare cable and the reserve for misfires. A profile: the studio practice based on DBN; a strict "by
DBN" one only with clause references."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from floorplan_engine.model.texts import Language

Surface = Literal["ceiling", "wall", "floor"]
SURFACES: tuple[Surface, ...] = ("ceiling", "wall", "floor")


@dataclass(frozen=True)
class MountingNorms:
    key: str
    steps: Mapping[Surface, float]  # mm: the largest gap between fixings by surface, bare cable
    conduit_steps: Mapping[Surface, float]  # mm: the same for conduit
    offset: float  # mm: from a bend, box, flush box or the panel to the nearest fixing
    bare_bend: float  # mm: the standard bend radius of a cable without conduit (one cable)
    bend_factor: float  # smallest flat cable bend radius, in cable thicknesses
    reserve: float  # fixings lost to misfires and bent nails, share
    source: Mapping[Language, str]  # where the values come from, for the sheet

    def step(self, surface: Surface, in_conduit: bool) -> float:
        """The largest gap between fixings on this surface, in conduit or bare."""
        return (self.conduit_steps if in_conduit else self.steps)[surface]


# Studio practice (answers 2026-11-11): fixings no farther apart than 500 mm everywhere (decision
# 2026-12-23; 2026-11-17: a 300 mm step overhead crowded the ceiling); conduit is stiffer, on a
# wall up to 550 mm (2026-11-12); a cable
# without conduit turns at 70 mm (decision 2026-11-18, was 150), a thick one at no less than 10
# thicknesses (for the studio cables up to 3×6 that is no more than 70)
PRACTICE = MountingNorms(
    key="practice",
    steps={"ceiling": 500.0, "wall": 500.0, "floor": 500.0},
    conduit_steps={"ceiling": 500.0, "wall": 550.0, "floor": 500.0},
    offset=50.0,
    bare_bend=70.0,
    bend_factor=10.0,
    reserve=0.1,
    source={"ru": "практика студии на основе ДБН", "uk": "практика студії на основі ДБН"},
)
