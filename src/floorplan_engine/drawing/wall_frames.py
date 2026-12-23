"""Points on a wall elevation (drawing/elevations.py): each frame in its
real size at the view's scale, so the installer sees what goes where.

A mechanism (socket, switch, internet, TV, floor heating controller) stands in a frame: its
outline FRAME_MM high, a post wider for every further post (electrical/frames.POST_PITCH_MM);
in every post the flush box Ø68 (frames.BOX_HALF_MM) as a thin circle, and inside it the face
of the mechanism, so the kinds read apart without the table:

- socket: two pins and the earth contacts above and below;
- switch: a rocker; pass switch: a rocker halved across; cross switch: a rocker with both
  diagonals;
- internet: an RJ45 jack (a square with a latch); TV: a coax socket (a ring and a dot);
- floor heating controller: a square face with a round dial.

A point without a flush box is an output: a wall light is a ring with a cross (as on the plan),
another output (a cable to an appliance, a fan, a 12 V LED output) a ring with a dot. The outlets
of the far side of the wall are faint, frames and boxes only. Every frame, ring and face is in
sheet mm; the boxes they take are returned (labels keep off them, the clash count sees them).
"""

from __future__ import annotations

from collections.abc import Callable

from ezdxf.colors import RGB
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.electrical.elevation_views import PointView
from floorplan_engine.electrical.frames import MECHANISMS
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import LIGHT_TYPES, PointType

FRAME_MM = 80.0  # outer side of a one-post frame, mm
LW_FRAME = 35
LW_BOX = 9
LW_FACE = 18
BOX_INK = 0x9A9288  # the flush box under the face
Box = tuple[float, float, float, float]


class FacePen:
    """Draws on the sheet in sheet mm on one layer in one colour."""

    def __init__(self, psp: Paperspace, layer: str, color: int) -> None:
        self.psp, self.layer, self.color = psp, layer, color

    def _attribs(self, lw: int, color: int | None = None) -> dict[str, object]:
        return {
            "layer": self.layer,
            "lineweight": lw,
            "true_color": self.color if color is None else color,
            "linetype": "Continuous",
        }

    def rect(self, b: Box, lw: int = LW_FACE, white: bool = False) -> None:
        pts = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
        if white:
            back = self.psp.add_hatch(dxfattribs={"layer": self.layer, "true_color": 0xFFFFFF})
            back.set_solid_fill(rgb=RGB(255, 255, 255))
            back.paths.add_polyline_path(pts, is_closed=True)
        self.psp.add_lwpolyline(pts, close=True, dxfattribs=self._attribs(lw))

    def circle(self, c: Vec, r: float, lw: int = LW_FACE, color: int | None = None) -> None:
        self.psp.add_circle(c.as_tuple(), r, dxfattribs=self._attribs(lw, color))

    def line(self, a: Vec, b: Vec, lw: int = LW_FACE) -> None:
        self.psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=self._attribs(lw))

    def dot(self, c: Vec, r: float) -> None:
        hatch = self.psp.add_hatch(dxfattribs={"layer": self.layer, "true_color": self.color})
        hatch.set_solid_fill(rgb=RGB((self.color >> 16) & 255, (self.color >> 8) & 255,
                                     self.color & 255))  # fmt: skip
        hatch.paths.add_edge_path().add_arc(c.as_tuple(), r, 0, 360)


def frame_box(centre: Vec, posts: int, scale: float, pitch: float, r: float) -> Box:
    """The outline of a frame of `posts` posts round its middle on the sheet: FRAME_MM high, a
    pitch wider per post; never tighter than the flush boxes drawn in it."""
    half_h = max(FRAME_MM / 2 / scale, r * 1.15)
    half_w = half_h + pitch * (posts - 1) / 2
    return (centre.x - half_w, centre.y - half_h, centre.x + half_w, centre.y + half_h)


def has_frame(kind: PointType) -> bool:
    """A mechanism in a flush box has a frame; an output has none."""
    return kind in MECHANISMS


def post_centres(p: PointView, c: Vec, pitch: float) -> list[Vec]:
    """The middles of a point's own posts on the sheet; c is its block's middle."""
    first = c.x + p.slot * pitch - pitch * (p.posts - 1) / 2
    return [Vec(first + k * pitch, c.y) for k in range(p.posts)]


def draw_post(pen: FacePen, kind: PointType, c: Vec, r: float, faint: bool = False) -> None:
    """One post: the flush box and the face of a mechanism, or an output's ring."""
    if not has_frame(kind):
        pen.circle(c, r, LW_FRAME)
        if faint:
            return
        if kind in LIGHT_TYPES and kind is not PointType.LED_OUTPUT:
            d = r * 0.7
            pen.line(Vec(c.x - d, c.y - d), Vec(c.x + d, c.y + d))
            pen.line(Vec(c.x - d, c.y + d), Vec(c.x + d, c.y - d))
        else:
            pen.dot(c, r * 0.28)
        return
    pen.circle(c, r, LW_BOX, None if faint else BOX_INK)
    if faint:
        return
    FACES.get(kind, _socket)(pen, c, r)


def _socket(pen: FacePen, c: Vec, r: float) -> None:
    for side in (-1.0, 1.0):
        pen.dot(Vec(c.x + side * 0.38 * r, c.y), 0.12 * r)
        y = c.y + side * 0.72 * r
        pen.line(Vec(c.x - 0.22 * r, y), Vec(c.x + 0.22 * r, y))


def _rocker(pen: FacePen, c: Vec, r: float) -> Box:
    b = (c.x - 0.45 * r, c.y - 0.62 * r, c.x + 0.45 * r, c.y + 0.62 * r)
    pen.rect(b)
    return b


def _switch(pen: FacePen, c: Vec, r: float) -> None:
    _rocker(pen, c, r)


def _pass_switch(pen: FacePen, c: Vec, r: float) -> None:
    b = _rocker(pen, c, r)
    pen.line(Vec(b[0], c.y), Vec(b[2], c.y))


def _cross_switch(pen: FacePen, c: Vec, r: float) -> None:
    b = _rocker(pen, c, r)
    pen.line(Vec(b[0], b[1]), Vec(b[2], b[3]))
    pen.line(Vec(b[0], b[3]), Vec(b[2], b[1]))


def _data(pen: FacePen, c: Vec, r: float) -> None:
    pen.rect((c.x - 0.42 * r, c.y - 0.3 * r, c.x + 0.42 * r, c.y + 0.36 * r))
    pen.rect((c.x - 0.16 * r, c.y - 0.5 * r, c.x + 0.16 * r, c.y - 0.3 * r))


def _tv(pen: FacePen, c: Vec, r: float) -> None:
    pen.circle(c, 0.5 * r)
    pen.dot(c, 0.14 * r)


def _thermostat(pen: FacePen, c: Vec, r: float) -> None:
    pen.rect((c.x - 0.6 * r, c.y - 0.6 * r, c.x + 0.6 * r, c.y + 0.6 * r))
    pen.circle(c, 0.32 * r)


FACES: dict[PointType, Callable[[FacePen, Vec, float], None]] = {
    PointType.SOCKET: _socket,
    PointType.SWITCH: _switch,
    PointType.PASS_SWITCH: _pass_switch,
    PointType.CROSS_SWITCH: _cross_switch,
    PointType.DATA: _data,
    PointType.TV: _tv,
    PointType.THERMOSTAT: _thermostat,
}


def face_kind(kind: PointType) -> str:
    """The legend row of a point kind: its face, or an output (a light, another output)."""
    if kind in FACES:
        return str(kind)
    if kind in LIGHT_TYPES and kind is not PointType.LED_OUTPUT:
        return "light"
    return "output"
