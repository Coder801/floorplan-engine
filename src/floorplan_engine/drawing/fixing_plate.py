"""The drawing surface of a rough-in plate (drawing/fixings.py, decisions 2026-12-20): the room
(or its fragment) at 1:scale in sheet mm from the plate's top-left corner, the operations that
draw it with the object each belongs to, the labels' areas taken so far; and the sizes shared by
the plate and its rulers (drawing/fixing_rulers.py).

The plate: margin, the left ruler band, the wall codes, the room, the wall codes, margin across;
margin, the heading, the wall codes, the room, the wall codes, the bottom ruler band, margin down.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ezdxf.colors import RGB, int2rgb
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.base import BaseLayout
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.elevations import SIDE_GAP, TITLE_GAP, TITLE_H
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    R_MARK,
    TEXT_ROOM_MM,
    TEXT_SMALL_MM,
    add_text,
    text_width,
)
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.fixing_parts import RoomPart
from floorplan_engine.model.geometry import Vec

LABEL_MM = TEXT_ROOM_MM  # a row binding: one GOST size above the small labels
SMALL_MM = TEXT_SMALL_MM  # "×2", the drops, the wall codes, the rulers
SIDE_MM = TEXT_SMALL_MM
HEAD = TITLE_H + SIDE_GAP + SIDE_MM + TITLE_GAP  # the heading above the room
CODE_GAP = 1.2  # from the outer face of a wall to its code, sheet mm
CODE_PAD = CODE_GAP + 2 * SMALL_MM  # room around the walls for the codes
PAD_MM = 1.6  # side of a pad mark, sheet mm
GAP_MM = 0.8  # from a mark or an axis to its label

Op = Callable[[Paperspace, Vec], None]  # draws with the plate's top-left corner
Band = tuple[float, float]  # the ruler bands: left width, bottom height, sheet mm
NO_BAND: Band = (0.0, 0.0)


class Plate:
    """Drawing operations of one plate in sheet mm from its top-left corner, with the object each
    belongs to; the labels' areas taken so far. band: the ruler bands left and below the room."""

    def __init__(
        self,
        view: CeilingView,
        part: RoomPart,
        scale: float,
        margin: float,
        band: Band = NO_BAND,
    ) -> None:
        self.view, self.part, self.scale, self.margin, self.band = view, part, scale, margin, band
        x0, _, _, y1 = part.clip.bounds
        self.x0, self.y1 = x0, y1
        self.ops: list[tuple[str | None, Op]] = []
        self.key: str | None = None
        self.labels: list[Polygon] = []  # the areas of the labels placed so far

    def at(self, p: Vec) -> Vec:
        """Model mm → sheet mm from the top-left corner of the plate."""
        k = 1 / self.scale
        m = self.margin
        return Vec(
            m + self.band[0] + CODE_PAD + (p.x - self.x0) * k,
            -HEAD - m - CODE_PAD - (self.y1 - p.y) * k,
        )

    def add(self, op: Op) -> None:
        self.ops.append((self.key, op))

    def poly(
        self, pts: Sequence[Vec], layer: str, lw: int, color: int, close: bool = False
    ) -> None:
        attribs = {"layer": layer, "lineweight": lw, "true_color": color}
        local = [p.as_tuple() for p in pts]

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_lwpolyline(
                [(x + o.x, y + o.y) for x, y in local], close=close, dxfattribs=attribs
            )

        self.add(op)

    def line(self, a: Vec, b: Vec, layer: str, lw: int, color: int | None = None) -> None:
        attribs: dict[str, object] = {"layer": layer, "lineweight": lw}
        if color is not None:
            attribs["true_color"] = color

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_line((a + o).as_tuple(), (b + o).as_tuple(), dxfattribs=attribs)

        self.add(op)

    def circle(self, c: Vec, r: float, layer: str, color: int, lw: int) -> None:
        attribs = {"layer": layer, "true_color": color, "lineweight": lw}

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_circle((c + o).as_tuple(), r, dxfattribs=attribs)

        self.add(op)

    def fill(self, pts: Sequence[Vec], layer: str, color: int) -> None:
        def op(psp: Paperspace, o: Vec) -> None:
            fill_shape(psp, [(p.x + o.x, p.y + o.y) for p in pts], layer, color)

        self.add(op)

    def text(
        self,
        s: str,
        c: Vec,
        size: float,
        color: int,
        angle: float = 0.0,
        align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
        layer: str = R_MARK.name,
    ) -> None:
        def op(psp: Paperspace, o: Vec) -> None:
            add_text(psp, s, c + o, size, layer, angle, align, color=color, scale=1.0)

        self.add(op)

    def take(self, area: Polygon, taken: list[BaseGeometry]) -> None:
        """A label's area: what other labels keep off."""
        taken.append(area)
        self.labels.append(area)

    def draw(self, psp: Paperspace, top_left: Vec) -> None:
        for key, op in self.ops:
            if key is None:
                op(psp, top_left)
                continue
            with tagged(psp, *key.split(":", 1)):
                op(psp, top_left)


def fill_shape(
    layout: BaseLayout, corners: Sequence[tuple[float, float]], layer: str, color: int
) -> None:
    """A solid shape."""
    fill = layout.add_hatch(dxfattribs={"layer": layer, "true_color": color})
    fill.set_solid_fill(rgb=RGB(*int2rgb(color)))
    fill.paths.add_polyline_path(corners, is_closed=True)


def label_rect(c: Vec, s: str, size: float, angle: float) -> Polygon:
    """The area of a label centred at c, sheet mm."""
    w, h = text_width(s, size), size * 1.35
    if abs(angle) % 180 > 45:
        w, h = h, w
    return box(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)


def fits(area: Polygon, keep_off: Sequence[BaseGeometry], room: BaseGeometry) -> bool:
    """The area lies in room and touches nothing of keep_off."""
    return room.contains(area) and not any(area.intersects(t) for t in keep_off)
