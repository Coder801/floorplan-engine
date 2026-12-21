"""LED on the lighting sheet (decision 2026-12-21, docs/led.md stage 3), layer L-LED: where a strip
is fed (a filled triangle at each feed point: the near end, both ends, or the ends and joints of
its pieces), the class of the strip along it ("COB 24В 10Вт/м", "*" — the class is an
assumption) and, with the supply at the strip (led_supply "room"), the supply "БП" next to its LED
output. Numbers come from electrical/led_supply.py.

A feed mark and the class label belong to the strip (`led_strip:<id>`), the supply to its output
(`point:<id>`): the viewer shows their cards, no new object types. The areas of the marks are
obstacles for the point numbers of the sheet (lighting.draw_lighting).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ezdxf.layouts.layout import Modelspace
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.electrical import LED_INSET_MM
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import L_LED, add_text, text_width
from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.led_supply import StripFeed, output_loads
from floorplan_engine.model.geometry import RoomGeometry, Vec
from floorplan_engine.model.led_catalog import STRIP_CLASSES
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.schema import Electrical, LedStrip, Plan
from floorplan_engine.model.texts import Language

FEED_LEN = 1.8  # feed triangle: from the strip into the room, sheet mm
FEED_HALF = 0.9  # half its base, sheet mm
LABEL_GAP = 1.2  # class label: from the strip into the room, in text heights
LABEL_MM = 1.5  # class label text height, sheet mm
LABEL_STEPS = 4  # class label: how many times it may step further into the room
PSU_W = 4.0  # supply box along the wall, sheet mm
PSU_H = 2.4  # supply box into the room, sheet mm
PSU_GAP = 1.0  # from the output symbol to the box, sheet mm
PSU_TEXT = {"ru": "БП", "uk": "БЖ"}
ASSUMED_NOTE = {
    "ru": "* — класс LED-ленты не из проекта, взят по правилу (допущение): уточните модель ленты",
    "uk": "* — клас LED-стрічки не з проєкту, взято за правилом (припущення): уточніть модель "
    "стрічки",
}


@dataclass(frozen=True)
class StripMarks:
    """What the sheet draws for one strip."""

    strip: str
    feeds: tuple[tuple[Vec, Vec], ...]  # (point on the strip, into the room)
    label: str
    label_at: Vec
    angle: float  # degrees, along the wall
    assumed: bool


@dataclass(frozen=True)
class SupplyMark:
    """A supply at the strip, next to its LED output."""

    point: str
    corners: tuple[Vec, Vec, Vec, Vec]
    center: Vec
    angle: float


def class_label(f: StripFeed) -> str:
    """ "COB 24В 10Вт/м": the class of a strip as the sheet shows it."""
    tech = STRIP_CLASSES[f.kind].tech
    return f"{tech} {f.voltage}В {f.w_per_m:g}Вт/м".replace(".", ",")


def _feed_offsets(strip: LedStrip, f: StripFeed) -> list[float]:
    """Wall offsets of the feed points of a strip."""
    if f.feed == "one":
        return [strip.start if f.near == "start" else strip.end]
    step = (strip.end - strip.start) / f.pieces
    return [strip.start + step * k for k in range(f.pieces + 1)]


def strip_marks(
    plan: Plan,
    elec: Electrical,
    geoms: Mapping[str, RoomGeometry],
    avoid: Sequence[BaseGeometry] = (),
) -> list[StripMarks]:
    """Feed points, class label and its place for every strip of the model: the label goes into
    the room from the strip, a text height further at a time (at most LABEL_STEPS) while it lies
    on something of avoid (supplies, point symbols, labels of other strips)."""
    taken = list(avoid)
    feeds = {f.strip: f for ld in output_loads(elec, plan) for f in ld.feeds if f.strip}
    out: list[StripMarks] = []
    for strip in elec.led_strips:
        f = feeds.get(strip.id)
        if f is None or strip.room not in geoms:
            continue
        seg = geoms[strip.room].contour.segment(strip.wall)
        inset = seg.inward * sheet(LED_INSET_MM)
        marks = tuple((seg.point_at(x) + inset, seg.inward) for x in _feed_offsets(strip, f))
        mid = seg.point_at((strip.start + strip.end) / 2) + inset
        label = class_label(f) + ("*" if f.kind_assumed else "")
        at = mid + seg.inward * sheet(LABEL_MM * (1 + LABEL_GAP))
        for k in range(LABEL_STEPS + 1):
            spot = at + seg.inward * sheet(LABEL_MM * 1.5 * k)
            if not any(_label_area(label, spot, seg.angle_deg).intersects(t) for t in taken):
                at = spot
                break
        taken.append(_label_area(label, at, seg.angle_deg))
        out.append(StripMarks(strip.id, marks, label, at, seg.angle_deg, f.kind_assumed))
    return out


def _label_area(label: str, at: Vec, angle: float) -> BaseGeometry:
    half = text_width(label, LABEL_MM) / 2
    rad = math.radians(angle)
    along = Vec(math.cos(rad), math.sin(rad)) * sheet(half)
    up = along.left().unit() * sheet(LABEL_MM * 0.7)
    corners = (at - along - up, at + along - up, at + along + up, at - along + up)
    return Polygon([v.as_tuple() for v in corners])


def supply_marks(plan: Plan, elec: Electrical, anchors: Mapping[str, Anchor]) -> list[SupplyMark]:
    """Supplies at the strip (place "room"), beside their LED output, into the room."""
    out: list[SupplyMark] = []
    for ld in output_loads(elec, plan):
        a = anchors.get(ld.point)
        if ld.place != "room" or a is None or a.inward is None or a.wall_dir is None:
            continue
        c = a.pos + a.inward * (a.depth + sheet(PSU_GAP + PSU_H / 2))
        u, v = a.wall_dir * sheet(PSU_W / 2), a.inward * sheet(PSU_H / 2)
        corners = (c - u - v, c + u - v, c + u + v, c - u + v)
        angle = math.degrees(math.atan2(a.wall_dir.y, a.wall_dir.x))
        out.append(SupplyMark(ld.point, corners, c, angle))
    return out


def supply_areas(supplies: Sequence[SupplyMark]) -> list[BaseGeometry]:
    return [Polygon([v.as_tuple() for v in m.corners]) for m in supplies]


def _triangle(at: Vec, inward: Vec) -> list[Vec]:
    side = inward.left() * sheet(FEED_HALF)
    base = at + inward * sheet(FEED_LEN)
    return [at, base + side, base - side]


def mark_areas(strips: Sequence[StripMarks], supplies: Sequence[SupplyMark]) -> list[BaseGeometry]:
    """Where the marks are: the point numbers keep off them."""
    out: list[BaseGeometry] = []
    for s in strips:
        out += [Polygon([v.as_tuple() for v in _triangle(p, n)]) for p, n in s.feeds]
        out.append(_label_area(s.label, s.label_at, s.angle))
    out += supply_areas(supplies)
    return out


def draw_led_marks(
    msp: Modelspace,
    strips: Sequence[StripMarks],
    supplies: Sequence[SupplyMark],
    language: Language,
) -> None:
    """Feed triangles and class labels of the strips, supply boxes at the outputs (layer L-LED)."""
    attribs = {"layer": L_LED.name}
    for s in strips:
        with tagged(msp, "led_strip", s.strip):
            for p, n in s.feeds:
                tri = _triangle(p, n)
                hatch = msp.add_hatch(dxfattribs=attribs)
                hatch.paths.add_polyline_path([v.as_tuple() for v in tri], is_closed=True)
                msp.add_lwpolyline([v.as_tuple() for v in tri], close=True, dxfattribs=attribs)
            add_text(msp, s.label, s.label_at, LABEL_MM, L_LED.name, s.angle)
    for m in supplies:
        with tagged(msp, "point", m.point):
            pts = [v.as_tuple() for v in m.corners]
            msp.add_lwpolyline(pts, close=True, dxfattribs=attribs)
            add_text(msp, PSU_TEXT[language], m.center, LABEL_MM, L_LED.name, m.angle)
