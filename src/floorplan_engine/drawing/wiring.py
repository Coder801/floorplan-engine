"""Wiring drawing through junction boxes and the cable table for its sheet.

The calculation is in wiring.py; here is only what goes into the DXF: boxes, cable lines and the
"group → cable type → length" table (where a label goes and its text are wiring_labels.py, the
notes under the table and the CSV schedules wiring_tables.py). Lines, boxes and labels are in one
ink, the kind of a line is told by its weight and pattern (wire_style.py),
the group by its mark.

Cables whose routes lie on one line run as a bundle: each has its own lane offset by LANE_MM
on the sheet (lanes), overlapping cables never share a lane; a bundle is at most BAND_MM wide
and does not run onto walls: next to a wall it shifts away from it, and the step shrinks only
if the space between walls is less than the bundle needs (clearance). A line is cut into
pieces where the set of cables does not change (bundles); each piece gets one label on the
bundle, in a frame with a white background over the cables (beside the bundle if no spot on it
is free), in the wiring ink: piece length in m,
and the number of cables if more than one: "L2,0 ×3". A stack of flat cables on one pad
(bundles.lane_numbers) lies in one lane, so it is drawn as one line; where
the piece has a stack and more than one lane, the label gives the cables of each lane, "L2,0 ×5
(3+2)". The cables of a shared conduit are one line too, with their
numbers in square brackets: "L2,0 ×5 [3+2]". The label is tagged wire_len with the
lines of its bundle: the viewer shows it only while one of them is selected.
At a wall point there is a drop "↓h1,9", at the panel a rise "↑h1,0"; floor routes (own
layer, dash-dot) are the other way round: a rise from the floor to the point "↑h0,3", a drop
at the panel "↓h1,7". Bundles are computed separately for ceiling and floor. A turn is drawn
round with the radius the cable takes, as on the ceiling views (mounting.lane_turns: the inner cable
of a bundle at its radius, the others concentric); a turn of a cable without sizes (low voltage)
gets a small FILLET_MM.
A cable pass through a wall (wiring.holes) is a rectangle through the wall across the lanes of
its lines, its own object (pass_marks), with its mark "P1" beside it (pass_labels: off a face
of the rectangle in a room or past an end along the wall, where free); labels keep off it, its
card is epd/pass_card.py.
Each line from the panel (and a leg whose cable differs from it) is marked with its group and
cable "QF3 3×1,5" beside it (wiring_marks.py), every group at least once.
A label is never placed over other routes, boxes, points or other labels: the bundle itself,
then both sides, at several spots along the piece are tried; if nothing fits there is no
label (the length is in the table and the log). Lengths come from the original route
(wiring.py): lane shifts and rounding do not change them.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ezdxf.colors import RGB
from ezdxf.layouts.layout import Modelspace
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    BOX_TEXT_MM,
    W_BOX,
    W_CABLES,
    W_TEXT,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.mounting import lane_turns, rounded
from floorplan_engine.drawing.wire_style import LW_BOX, SOLID, run_look
from floorplan_engine.drawing.wiring_labels import LENGTH_MM, VERT, Labels, length_label, metres
from floorplan_engine.drawing.wiring_marks import draw_marks
from floorplan_engine.electrical.anchors import SYMBOL_DEPTH, symbol_key
from floorplan_engine.electrical.boxes import BOX_SIZE_MM, box_center, box_square
from floorplan_engine.electrical.bundles import Bundle, lane_paths
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.mounting_conduits import plan_in_conduit, plane_fits
from floorplan_engine.electrical.panel import OTHER_LINE, LineClass
from floorplan_engine.electrical.wiring_model import Hole, Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet
from floorplan_engine.model.schema import Conduit, Electrical

FILLET_MM = 1.5  # corner radius on the sheet of a cable without sizes (low voltage)
WHITE = 0xFFFFFF
PASS_KIND = "pass"  # object type of a cable pass, its id is Hole.key
LENGTH_KIND = "wire_len"  # object type of a length label, its id is the bundle lines with ","
ROUTE_CLEAR_MM = 0.6  # point labels keep this far off a cable line, on the sheet (route_areas)


def draw_wiring(
    msp: Modelspace,
    wiring: Wiring,
    elec: Electrical,
    classes: dict[str, LineClass],
    keep_off: Sequence[BaseGeometry] = (),
) -> list[str]:
    """classes: what each group is (panel.line_classes), it gives the cable layer. Labels go
    by priority, each taking its spot from the next: drops at the points, the rise at the panel,
    line marks "QF3 3×1,5" (wiring_marks), bundle lengths. keep_off: areas the labels keep off if
    they can, the point labels of the electrical sheet: the sockets view shows both (2026-12-05);
    a label with no other spot still goes there, the printed wiring sheet loses nothing.
    Returns the groups no line mark found room for (none on a sheet with any space)."""
    families = group_families(elec)
    layers = [cable_layer(r, classes) for r in wiring.runs]
    paths, plane_bundles = lay_out(wiring)
    labels = Labels(paths)
    for area in keep_off:
        labels.avoid(area)
    size = sheet(BOX_SIZE_MM)
    for b in wiring.boxes:
        labels.block(Point(box_center(b.anchor, size).as_tuple()).buffer(size))
    walls = {p.id: sheet(SYMBOL_DEPTH[symbol_key(p)]) for p in elec.points if p.wall is not None}
    passes = pass_marks(wiring, paths)
    for _, frame in passes:
        labels.block(frame)
    marks = pass_labels(passes, labels)
    _draw_runs(msp, wiring, paths, layers, labels, families, walls)
    _draw_board_rises(msp, wiring, paths, labels)
    missing = draw_marks(msp, wiring, paths, plane_bundles, layers, labels)
    _draw_bundle_lengths(msp, wiring, plane_bundles, layers, labels)
    _draw_passes(msp, passes, marks)
    _draw_boxes(msp, wiring)
    return missing


PASS_REACH_MM = 400.0  # how far along the wall the lanes of one pass are looked for, model mm
PASS_PAD_MM = 0.8  # the pass mark reaches this far past its outer lanes, on the sheet
PASS_DEPTH_MM = 1.0  # the pass mark is at least this thick across the wall, on the sheet


def pass_marks(wiring: Wiring, paths: Sequence[Sequence[Vec]]) -> list[tuple[Hole, Polygon]]:
    """The mark of each cable pass on the sheet: a rectangle through the wall at the pass, across
    the drawn lanes of its lines (lanes shift the cables off the route) with PASS_PAD_MM on each
    side, as thick as the wall. A pass with no spot (no rooms) gets none."""
    lane = {r.id: paths[k] for k, r in enumerate(wiring.runs)}
    out: list[tuple[Hole, Polygon]] = []
    for h in wiring.holes:
        if h.at is None or h.along is None:
            continue
        at, u = h.at, h.along
        n = u.left()
        axis = LineString(
            [(at - u * PASS_REACH_MM).as_tuple(), (at + u * PASS_REACH_MM).as_tuple()]
        )
        spots = [0.0]
        for rid in h.runs:
            path = lane.get(rid, ())
            if len(path) < 2:
                continue
            cut = axis.intersection(LineString([p.as_tuple() for p in path]))
            for piece in getattr(cut, "geoms", [cut]):
                for x, y in getattr(piece, "coords", []):
                    spots.append((Vec(x, y) - at).dot(u))
        pad = sheet(PASS_PAD_MM)
        lo, hi = min(spots) - pad, max(spots) + pad
        half = max(h.wall_mm, sheet(PASS_DEPTH_MM)) / 2
        corners = [
            at + u * a + n * b for a, b in ((lo, -half), (hi, -half), (hi, half), (lo, half))
        ]
        out.append((h, Polygon([c.as_tuple() for c in corners])))
    return out


def pass_labels(
    passes: Sequence[tuple[Hole, Polygon]], labels: Labels
) -> dict[str, tuple[Vec, float]]:
    """Spot of each pass mark "P1" by Hole.key: the centre and angle of the text, horizontal;
    off a face of the rectangle first (in a room, not on the wall hatch), then past an end along
    the wall; no free spot — none
    (the card still carries the mark). Placed before the other labels: the mark is the pass's
    name on the sheet."""
    out: dict[str, tuple[Vec, float]] = {}
    gap = sheet(PASS_LABEL_GAP_MM)
    for h, frame in passes:
        if not h.label or h.along is None:
            continue
        mid = Vec(frame.centroid.x, frame.centroid.y)
        u, n = h.along, h.along.left()
        corners = [Vec(x, y) - mid for x, y in frame.exterior.coords]
        half_u = max(abs(c.dot(u)) for c in corners)
        half_n = max(abs(c.dot(n)) for c in corners)
        w, t = sheet(text_width(h.label, LENGTH_MM)) / 2, sheet(LENGTH_MM) / 2
        spots = []
        for d, half in ((n, half_n), (n * -1, half_n), (u, half_u), (u * -1, half_u)):
            # the text box reaches w along X and t along Y from its centre: off by its extent in d
            reach = abs(d.x) * w + abs(d.y) * t
            spots.append((mid + d * (half + gap + reach), Vec(1.0, 0.0)))
        placed = labels.place(h.label, spots)
        if placed is not None:
            _, at, angle = placed
            out[h.key] = (at, angle)
    return out


PASS_LABEL_GAP_MM = 0.6  # the pass mark keeps this far off its rectangle, on the sheet


def _draw_passes(
    msp: Modelspace,
    passes: Sequence[tuple[Hole, Polygon]],
    marks: dict[str, tuple[Vec, float]],
) -> None:
    """Cable passes: a rectangle through the wall over the lines that cross it and its mark, in
    the wiring ink;
    what goes through, from where to where, is in its card in the viewer (epd.pass_card). Power
    passes are on the box layer, low-voltage ones on the low-voltage cable layer: each view
    shows the passes of its lines."""
    for h, frame in passes:
        layer = (
            W_BOX.name
            if h.circuit == "power"
            else W_CABLES[("low", False, h.route == "floor")].name
        )
        attribs = {
            "layer": layer,
            "true_color": WIRE_INK,
            "lineweight": LW_BOX,
            "linetype": SOLID,
        }
        with tagged(msp, PASS_KIND, h.key):
            msp.add_lwpolyline(list(frame.exterior.coords)[:-1], close=True, dxfattribs=attribs)
            if h.key in marks:
                at, angle = marks[h.key]
                add_text(msp, h.label, at, LENGTH_MM, layer, angle, color=WIRE_INK)


def route_areas(wiring: Wiring, classes: dict[str, LineClass], light: bool) -> list[BaseGeometry]:
    """Cable lines as drawn (lay_out) with a margin, for the point labels to keep off
    (2026-12-05): the electrical views lay the wiring sheet's lines over the point labels. light
    picks the lines of the lighting view (W-CABLE-LIGHT…), else the rest: sockets, appliances,
    low voltage."""
    paths, _ = lay_out(wiring)
    margin = sheet(ROUTE_CLEAR_MM)
    return [
        LineString([p.as_tuple() for p in path]).buffer(margin)
        for run, path in zip(wiring.runs, paths, strict=True)
        if len(path) > 1 and cable_layer(run, classes).startswith(LIGHT_CABLE) == light
    ]


LIGHT_CABLE = "W-CABLE-LIGHT"  # the layers of lighting lines (layers.W_CABLES)


def lay_out(wiring: Wiring) -> tuple[list[list[Vec]], list[Bundle]]:
    """Line paths with lane shifts and bundle pieces (bundles.lane_paths)."""
    return lane_paths(wiring.runs, wiring.free, plane_fits(wiring.conduit))


def turned(wiring: Wiring, paths: Sequence[Sequence[Vec]], conduit: Conduit) -> list[list[Vec]]:
    """The lanes as drawn: every corner round, with the radius the cable takes
    (mounting.lane_turns) or FILLET_MM on the sheet for a cable without sizes."""
    fillets = lane_turns(wiring, paths, conduit).fillets
    small = sheet(FILLET_MM)
    out: list[list[Vec]] = []
    for k, path in enumerate(paths):
        radii = {i: fillets.get((k, i), small) for i in range(1, len(path) - 1)}
        out.append(rounded(path, radii))
    return out


def cable_layer(run: Run, classes: dict[str, LineClass]) -> str:
    """Layer of a line: low-voltage by its circuit, the rest by what its group is; a 12 V LED line
    from the panel is low voltage, but lighting, so it goes by its group."""
    low = run.circuit == "low" and not run.led
    line = LineClass("low", False) if low else classes.get(run.group, OTHER_LINE)
    return W_CABLES[(line.purpose, line.rcd, run.route == "floor")].name


def _draw_runs(
    msp: Modelspace,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    layers: Sequence[str],
    labels: Labels,
    families: dict[str, str],
    walls: dict[str, float],
) -> None:
    """Lines with rounded corners and a drop (a rise for floor routes) at the point; the drop label
    is on the line's layer, it goes away with the line. families: colour family of each group
    (colors.group_families), it gives the line weight (wire_style). walls: wall point id → symbol
    depth (model
    mm); a line that goes down (up) to such a point is drawn right up to the wall face, not to the
    symbol tip (feedback 2026-11-17), the route and its length stay as they are."""
    for k, run in enumerate(wiring.runs):
        floor = run.route == "floor"
        look = run_look(run, families)
        attribs: dict[str, object] = {
            "layer": layers[k],
            "true_color": WIRE_INK,
            "lineweight": look.lineweight,
            "linetype": look.linetype,
        }
        with tagged(msp, "wire", run.id):
            drawn = _to_walls(paths[k], walls, run)
            msp.add_lwpolyline(fillet(drawn, sheet(FILLET_MM)), format="xyb", dxfattribs=attribs)
            if run.rise_end_mm > 0 and not run.target.startswith("box_"):
                arrow = "↑" if floor else "↓"
                placed = labels.place_end(
                    paths[k], f"{arrow}{VERT}{metres(run.rise_end_mm)}", at_end=True
                )
                if placed is not None:
                    text, at, angle = placed
                    add_text(msp, text, at, LENGTH_MM, layers[k], angle, color=WIRE_INK)


def _to_walls(path: Sequence[Vec], walls: dict[str, float], run: Run) -> list[Vec]:
    """The path with its point ends carried on along the last (first) piece by the symbol depth:
    the route reaches a wall point at the symbol tip, the cable goes on to the wall."""
    out = list(path)
    if len(out) < 2:
        return out
    if run.rise_end_mm > 0 and run.target in walls:
        out[-1] = _extend(out[-2], out[-1], walls[run.target])
    if run.rise_start_mm > 0 and run.source in walls:
        out[0] = _extend(out[1], out[0], walls[run.source])
    return out


def _extend(before: Vec, end: Vec, by: float) -> Vec:
    d = end - before
    n = d.length()
    return end if n == 0 else end + d * (by / n)


def _draw_bundle_lengths(
    msp: Modelspace,
    wiring: Wiring,
    plane_bundles: Sequence[Bundle],
    layers: Sequence[str],
    labels: Labels,
) -> None:
    """Label for a bundle piece: length in m and the number of cables if more than one. On the
    layer of the bundle's first line, in the wiring ink."""
    for bundle in plane_bundles:
        runs = [wiring.runs[k] for k in bundle.runs]
        in_conduit = plan_in_conduit(runs[0].route, wiring.conduit)
        text = length_label(bundle.length, len(runs), [len(st) for st in bundle.stacks], in_conduit)
        placed = labels.place_bundle(text, bundle)
        if placed is None:
            continue
        (text, at, angle), frame = placed
        # on a cable layer, not W-TEXT: the viewer enlarges *-TEXT labels on screen, the text
        # would grow out of its frame and read as another font
        layer = layers[bundle.runs[0]]
        # its own object, not the line's: the viewer shows the label only with a selected line
        # of the bundle; the DXF, the print and the album keep them all
        with tagged(msp, LENGTH_KIND, ",".join(r.id for r in runs)):
            _draw_frame(msp, frame, layer, WIRE_INK)
            add_text(msp, text, at, LENGTH_MM, layer, angle, color=WIRE_INK)


def _draw_frame(msp: Modelspace, frame: BaseGeometry, layer: str, color: int) -> None:
    """White background over the cables and an outline in the label colour (drawn after the
    lines, so it covers them)."""
    x0, y0, x1, y1 = frame.bounds
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    _white_back(msp, corners, layer)
    # solid on a dashed cable layer (low voltage, the screed)
    attribs = {"layer": layer, "true_color": color, "linetype": SOLID}
    msp.add_lwpolyline(corners, close=True, dxfattribs=attribs)


def _draw_board_rises(
    msp: Modelspace, wiring: Wiring, paths: Sequence[Sequence[Vec]], labels: Labels
) -> None:
    """At the panel: a rise to the ceiling "↑" and a drop to the floor "↓", one label per plane."""
    for route, arrow in (("ceiling", "↑"), ("floor", "↓")):
        board = next(
            (
                k
                for k, r in enumerate(wiring.runs)
                if r.source == "board" and r.rise_start_mm and r.route == route
            ),
            None,
        )
        if board is None:
            continue
        rise = wiring.runs[board].rise_start_mm
        placed = labels.place_end(paths[board], f"{arrow}{VERT}{metres(rise)}", at_end=False)
        if placed is not None:
            text, at, angle = placed
            with tagged(msp, "board", "board"):
                add_text(msp, text, at, LENGTH_MM, W_TEXT.name, angle, color=WIRE_INK)


def _white_back(msp: Modelspace, corners: Sequence[tuple[float, ...]], layer: str) -> None:
    """A solid white fill over the lines under a label or a box."""
    hatch = msp.add_hatch(dxfattribs={"layer": layer, "true_color": WHITE})
    hatch.set_solid_fill(rgb=RGB(255, 255, 255))
    hatch.paths.add_polyline_path(corners, is_closed=True)


def _draw_boxes(msp: Modelspace, wiring: Wiring) -> None:
    """Boxes: a white square at the wall (on the ceiling, on the axes at the box point) over
    the lines, with its "JB1" label inside (2026-11-18), outline and label in the wiring ink
    (2026-12-10); what goes in and out of a box is in its card in the viewer (epd.box_card)."""
    size = sheet(BOX_SIZE_MM)
    for b in wiring.boxes:
        corners = list(box_square(b.anchor, size).exterior.coords)[:-1]
        with tagged(msp, "box", b.id):
            _white_back(msp, corners, W_BOX.name)
            attribs = {"layer": W_BOX.name, "true_color": WIRE_INK, "lineweight": LW_BOX}
            msp.add_lwpolyline(corners, close=True, dxfattribs=attribs)
            add_text(
                msp, b.label, box_center(b.anchor, size), BOX_TEXT_MM, W_BOX.name, color=WIRE_INK
            )


def fillet(path: Sequence[Vec], radius: float) -> list[tuple[float, float, float]]:
    """Polyline vertices (x, y, bulge) with rounded corners: the arc touches both pieces; on a short
    piece the radius is smaller, each piece gives the arc at most half its length."""
    if len(path) < 3:
        return [(p.x, p.y, 0.0) for p in path]
    out: list[tuple[float, float, float]] = [(path[0].x, path[0].y, 0.0)]
    for a, p, b in zip(path, path[1:], path[2:], strict=False):
        d_in, d_out = p - a, b - p
        if d_in.length() < 1e-9 or d_out.length() < 1e-9:
            continue
        u, v = d_in.unit(), d_out.unit()
        turn = math.atan2(u.cross(v), u.dot(v))  # turn angle, signed: + is left
        if abs(turn) < 1e-6:
            continue  # straight: no vertex needed
        tangent = min(radius * math.tan(abs(turn) / 2), d_in.length() / 2, d_out.length() / 2)
        start, end = p - u * tangent, p + v * tangent
        out.append((start.x, start.y, math.tan(turn / 4)))
        out.append((end.x, end.y, 0.0))
    out.append((path[-1].x, path[-1].y, 0.0))
    return out
