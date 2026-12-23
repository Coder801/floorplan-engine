"""What the views of the elevations sheets share (the wall elevations, drawing/elevations.py, and
the ceiling views, drawing/ceilings.py): the inks and line weights, the block a view is drawn as
(ElevationPanel) and how close labels of a scale spread out (spread)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.layers import WIRE_INK
from floorplan_engine.model.geometry import Vec

DARK = 0x29251F
GREY = 0x9A9288
LIGHT = 0xD9D3C8
BACK = 0xB0A99D  # outlets on the far side of the wall are drawn faint
BOX = WIRE_INK  # junction boxes and cables as on the wiring sheet

LW_FLOOR = 50
LW_WALL = 25
LW_THIN = 13
TICK = 1.2  # leader up to the bend of an ordinate value
JOG = 2.0  # the bend
ORD_GAP = 0.8  # between neighbouring values


@dataclass(frozen=True)
class ElevationPanel:
    """A view as a sheet block: draw draws it from its top-left corner, sheet mm."""

    width: float
    height: float
    draw: Callable[[Paperspace, Vec], None]


def spread(wanted: Sequence[float], gap: float, lo: float, hi: float) -> list[float]:
    """Label positions along an axis: as close to wanted as possible (ascending), at least gap
    apart, within lo…hi if they fit."""
    out: list[float] = []
    for w in wanted:
        out.append(max(w, lo, out[-1] + gap) if out else max(w, lo))
    if out and out[-1] > hi:
        out[-1] = hi
        for k in range(len(out) - 2, -1, -1):
            out[k] = min(out[k], out[k + 1] - gap)
    return out
