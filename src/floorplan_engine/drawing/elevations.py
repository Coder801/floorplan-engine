"""Wall elevation on the sheet (electrical/elevations.py → sheet block), drawn directly on the sheet
at the view's scale. The view reads as a working drawing, the installer marks
the wall by it without the viewer (as the ceiling views, drawing/ceilings.py).

The heading as on an engineering sheet: "Спальня — стена 8.B. Развёртка   М 1:20" in large type,
under it the size, "вид изнутри" and what is behind the wall. The wall: the clean floor a thick
line, the ceiling and the corners thinner; the openings with their reveals (a door its leaf with
the lines to the hinges, a window its frame, mullion and sill).

Points (drawing/wall_frames.py): each frame in its real size, the flush boxes Ø68 in it and the
face of each mechanism (socket, switch, internet…), an output a ring; the number of the point
beside it (as on the electrical sheet), what it is in the table of points beside the view
(drawing/wall_table.py). The outlets of the far side faint, with their numbers.

Cables in the wiring ink, each kind by its weight and pattern as on the
ceiling (wire_style.ceiling_look), those of one drop side by side; a turn past an opening an arc
of its bend radius, signed only when it is not the usual one of the wall (usual_radius: in the
notes). Marks and fixings (drawing/wall_marks.py): "QF3 3×1,5" along a single drop, a leader and
a shelf at a drop of several cables, the fixings pale strokes with the step "крок 450" on the
line. Chases a pale band under everything.

Dimensions (drawing/wall_dims.py): chains under the floor from the left corner, the heights from
the clean floor on the right, the level marks "±0,000" and of the ceiling on the left. No label
lies on another label or a frame (counted by drawing/clashes.wall_clashes in the tests and
scripts/check_layout.py).

The whole view is the object "elevation:<room>.<wall>": the viewer pages the walls by it (the
viewer draws a wall from the .epd data, elevations.elevation_data; the primitives are for print
and PNG).
"""

from __future__ import annotations

import itertools
from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from ezdxf.colors import RGB
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString
from shapely.ops import unary_union

from floorplan_engine.drawing.ceiling_marks import Board
from floorplan_engine.drawing.ceiling_room import CODE_MM, LABEL_MM, Pen
from floorplan_engine.drawing.elevation_cables import bend_labels, cable_turns, frame_x, quarter_arc
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import BOX_TEXT_MM, E_ELEV, add_text, text_width
from floorplan_engine.drawing.views import (
    BACK,
    BOX,
    DARK,
    GREY,
    LIGHT,
    LW_FLOOR,
    LW_THIN,
    LW_WALL,
    ElevationPanel,
)
from floorplan_engine.drawing.wall_dims import (
    LEVEL_ROOM,
    chain_rows,
    chains_height,
    draw_chains,
    draw_heights,
    draw_levels,
    heights_width,
    level_text,
    levels_width,
)
from floorplan_engine.drawing.wall_frames import (
    FacePen,
    draw_post,
    frame_box,
    has_frame,
    post_centres,
)
from floorplan_engine.drawing.wall_marks import (
    Lane,
    draw_drop_marks,
    draw_fixing,
    draw_step,
    place_label,
)
from floorplan_engine.drawing.wall_table import WallLinks
from floorplan_engine.drawing.wire_style import LW_BOX, SOLID, WireLook
from floorplan_engine.electrical.elevations import WallElevation, behind_text
from floorplan_engine.electrical.frames import BOX_HALF_MM, POST_PITCH_MM
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.point_numbers import ranges
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

CHASE = 0xECE8E1  # a chase: a pale band under the cables
WATER = {"cold": 0x1F77B4, "hot": 0xD62728, "sewer": 0x8C564B}  # as on the "Plumbing" sheet
CHASE_MM, WIDE_CHASE_MM = 30.0, 50.0  # chase width for one or two cables, for more
LW_CEILING = 35
LW_OPENING = 35
REVEAL_MM = 60.0  # the reveal of an opening (its frame) on the view, mm
SILL_MM = 50.0  # a window sill goes past the opening either side, mm
HANDLE_MM = 1000.0  # door handle above the floor: a mark on the drawing, not a size
HANDLE_INSET_MM, HANDLE_END_MM = 60.0, 180.0  # handle from the free edge of the leaf
CABLE_PITCH_SHEET = 1.2  # cables of one drop side by side on the sheet, mm
LW_CABLE = 15  # cables along the wall without a look of their own, 1/100 mm
DEFAULT_LOOK = WireLook(SOLID, LW_CABLE)
CABLE_OUT = 2.0  # a cable from the ceiling or floor goes on past the wall edge, sheet mm
MIN_SYMBOL = 1.0  # flush box radius on the sheet, not less than this, mm

TITLE_MM = 3.5
SUB_MM = 2.0
HEAD = TITLE_MM + 1.2 + SUB_MM + 3.0  # heading above the wall
NUMBER_MM = CODE_MM  # point numbers: larger than the dimensions, they are what the table names


def usual_radius(e: WallElevation) -> float:
    """The usual bend radius of the wall's turns, mm: the one most of its cables take (the
    smaller of equally many); without turns the bare cable's norm. It is in the notes; a turn with
    another radius is signed on the view."""
    radii = Counter(round(c.radius) for c in e.cables if c.x1 is not None and c.radius)
    if not radii:
        return PRACTICE.bare_bend
    return float(min(radii, key=lambda r: (-radii[r], r)))


def elevation_panel(
    e: WallElevation,
    scale: float,
    language: Language,
    looks: Mapping[str, WireLook] | None = None,
    cable_layers: Mapping[str, str] | None = None,
    links: WallLinks | None = None,
) -> ElevationPanel:
    """Elevation of wall e on the sheet at 1:scale; draw is from the block's top-left corner.
    looks: the weight and pattern of each line by its id (wire_style.ceiling_looks), thin and
    solid without; cable_layers: the layer of each line (wiring.cable_layer), as on the plan: the
    viewer recolours W-CABLE-* for its theme, E-ELEV without; links: the marks of the lines
    (without them the cables are not signed)."""
    w, h = e.length / scale, e.top / scale
    left = levels_width(_levels(e))
    right = heights_width([s for _, s in _heights(e)])
    rows = chain_rows(e)
    width = max(
        left + w + right,
        text_width(_title(e, scale, language), TITLE_MM),
        text_width(_sub(e, language), SUB_MM),
    )
    height = _head(e, scale) + h + chains_height(len(rows))

    def draw(psp: Paperspace, top_left: Vec) -> None:
        with tagged(psp, "elevation", e.key):
            _draw(psp, e, scale, language, top_left, left, looks or {}, cable_layers or {},
                  links or WallLinks())  # fmt: skip

    return ElevationPanel(width, height, draw)


def _head(e: WallElevation, scale: float) -> float:
    """Room above the wall: the heading, and the ceiling's level mark if it stands at the top."""
    return HEAD + max(0.0, LEVEL_ROOM - (e.top - e.height) / scale)


def _title(e: WallElevation, scale: float, language: Language) -> str:
    code = e.name.code if e.name is not None else e.wall
    return tr("elev_view_title", language, room=e.room_name, code=code, scale=f"{scale:g}")


def _sub(e: WallElevation, language: Language) -> str:
    """Second line: the size, which side the view is from and what is behind the wall. A shared
    partition has two elevations, and each names the other."""
    return tr(
        "elev_view_sub",
        language,
        w=f"{e.length:.0f}",
        h=f"{e.height:.0f}",
        behind=behind_text(e, language),
    )


def _levels(e: WallElevation) -> list[str]:
    return [level_text(0.0), level_text(e.height) + ("*" if e.height_assumed else "")]


def _heights(e: WallElevation) -> list[tuple[float, str]]:
    """The heights on the right: points, boxes, panel, water and the opening edges, mm."""
    ys = set(e.heights())
    for o in e.openings:
        ys |= {float(round(o.y1))} | ({float(round(o.y0))} if o.y0 > 0.5 else set())
    return [(y, f"{y:.0f}") for y in sorted(ys) if 0 < y <= e.top]


def _draw(
    psp: Paperspace,
    e: WallElevation,
    scale: float,
    language: Language,
    top_left: Vec,
    left: float,
    looks: Mapping[str, WireLook],
    cable_layers: Mapping[str, str],
    links: WallLinks,
) -> None:
    x0 = top_left.x + left
    w = e.length / scale
    floor = top_left.y - _head(e, scale) - e.top / scale
    top = floor + e.top / scale
    ceil = floor + e.height / scale  # ceiling; higher only if a point is above the ceiling
    pen = Pen(psp, Vec(x0, floor), 0.0, 0.0, scale)
    at = pen.at

    r = max(BOX_HALF_MM / scale, MIN_SYMBOL)  # flush box Ø68
    pitch = max(POST_PITCH_MM / scale, 2 * r)
    in_frame = frame_x(e, scale, pitch)

    def on_wall(x: float, y: float) -> Vec:
        """Spot of a chase, cable or fixing: at a frame's side where the frame is drawn."""
        return Vec(x0 + in_frame(x), floor + y / scale)

    pen.label(_title(e, scale, language), Vec(top_left.x, top_left.y - TITLE_MM / 2), TITLE_MM)
    sub_at = Vec(top_left.x, top_left.y - TITLE_MM - 1.2 - SUB_MM / 2)
    pen.label(_sub(e, language), sub_at, SUB_MM, color=GREY)

    _chases(psp, e, scale, on_wall)
    wires, lanes = _cables(psp, e, scale, on_wall, looks, cable_layers)

    # Wall: the clean floor is thicker, the ends are room corners
    pen.line(Vec(x0, floor), Vec(x0 + w, floor), LW_FLOOR, DARK)
    pen.line(Vec(x0, ceil), Vec(x0 + w, ceil), LW_CEILING, DARK)
    pen.line(Vec(x0, floor), Vec(x0, top), LW_WALL, DARK)
    pen.line(Vec(x0 + w, floor), Vec(x0 + w, top), LW_WALL, DARK)
    outlines = _openings(pen, e)

    board = Board([], unary_union([*wires, *outlines]), (x0, floor, x0 + w, top))
    face = FacePen(psp, E_ELEV.name, DARK)
    if e.board is not None:
        bd = e.board
        a = at(Vec(bd.x - bd.width / 2, bd.y - bd.height / 2))
        b = at(Vec(bd.x + bd.width / 2, bd.y + bd.height / 2))
        face.rect((a.x, a.y, b.x, b.y), LW_WALL, white=True)
        centre = (a + b) * 0.5
        pen.label(bd.name, centre, LABEL_MM, align=TextEntityAlignment.MIDDLE_CENTER)
        board.taken.append((a.x, a.y, b.x, b.y))

    for bx in e.boxes:
        c = at(Vec(bx.x, bx.y))
        half = max(bx.size / 2 / scale, 1.2)
        box_pen = FacePen(psp, E_ELEV.name, BOX)
        box_pen.rect((c.x - half, c.y - half, c.x + half, c.y + half), LW_BOX, white=True)
        board.taken.append((c.x - half, c.y - half, c.x + half, c.y + half))
        fit = min(BOX_TEXT_MM, 2 * half * 0.8 / max(text_width(bx.label, 1.0), 1e-9))
        if fit >= 1.2:
            add_text(psp, bx.label, c, fit, E_ELEV.name, align=TextEntityAlignment.MIDDLE_CENTER,
                     color=BOX, scale=1.0)  # fmt: skip
        else:
            place_label(psp, bx.label, c, (half, half), board, E_ELEV.name, BOX)

    # The far side's outlets faint, under our own frames
    faint = FacePen(psp, E_ELEV.name, BACK)
    backs: list[tuple[str, Vec, tuple[float, float]]] = []
    for p in e.back:
        c = at(Vec(p.x, p.y))
        frame = frame_box(c, p.frame, scale, pitch, r)
        if has_frame(p.type):
            faint.rect(frame, LW_THIN)
        board.taken.append(frame)
        for post in post_centres(p, c, pitch):
            draw_post(faint, p.type, post, r, faint=True)
        backs.append((str(p.number), c, ((frame[2] - frame[0]) / 2, (frame[3] - frame[1]) / 2)))

    # Our frames: the outline over the cables on white, then the posts
    blocks: dict[tuple[float, float], tuple[list[int], Vec, tuple[float, float]]] = {}
    for p in e.points:
        c = at(Vec(p.x, p.y))
        key = (round(c.x, 2), round(c.y, 2))
        frame = frame_box(c, p.frame, scale, pitch, r)
        if key not in blocks:
            if has_frame(p.type):
                face.rect(frame, LW_WALL, white=True)
            board.taken.append(frame)
            blocks[key] = ([], c, ((frame[2] - frame[0]) / 2, (frame[3] - frame[1]) / 2))
        blocks[key][0].append(p.number)
        for post in post_centres(p, c, pitch):
            draw_post(face, p.type, post, r)
    for nums, c, extent in blocks.values():
        place_label(psp, ranges(nums), c, extent, board, E_ELEV.name, DARK, NUMBER_MM)

    _water(psp, e, scale, at, board, language)

    # The marks of the drops, the fixings with their step, the radii off the usual
    def layer_of(run: str) -> str:
        return cable_layers.get(run, E_ELEV.name)

    drops = [lanes[x] for x in sorted(lanes)]
    draw_drop_marks(psp, drops, links.marks, layer_of, board, language)
    _fixings(psp, e, on_wall, lanes, board, language)
    turns = cable_turns(e, _by_x(e), CABLE_PITCH_SHEET, scale, on_wall)
    for note, arc_mid in bend_labels(e, turns, usual_radius(e)):
        place_label(psp, note, arc_mid, (0.3, 0.3), board, E_ELEV.name, GREY, LABEL_MM)
    for number, c, extent in backs:
        place_label(psp, number, c, extent, board, E_ELEV.name, BACK, LABEL_MM)

    # Dimensions outside the wall
    draw_chains(pen, chain_rows(e), lambda x: x0 + x / scale, floor)
    draw_heights(pen, _heights(e), x0 + w, floor, scale, top + LABEL_MM)
    levels = _levels(e)
    draw_levels(pen, [(floor, levels[0]), (ceil, levels[1])], x0)


def _chases(
    psp: Paperspace, e: WallElevation, scale: float, on_wall: Callable[[float, float], Vec]
) -> None:
    """Chases go under everything else: a pale band, no outline."""
    for ch in e.chases:
        half = max((WIDE_CHASE_MM if ch.wide else CHASE_MM) / 2 / scale, 0.3)
        a, b = on_wall(ch.x, ch.y0), on_wall(ch.x, ch.y1)
        if ch.x1 is not None and ch.y1 != ch.y0:  # the 45° entry into a wall light
            c = on_wall(ch.x1, ch.y1)
            d = c - a
            n = d.left() * (half / max(d.length(), 1e-9))
            corners = [a + n, c + n, c - n, a - n]
        elif ch.x1 is not None:  # the turn past an opening, along the wall
            c = on_wall(ch.x1, ch.y0)
            lo, hi = min(a.x, c.x) - half, max(a.x, c.x) + half
            corners = [Vec(lo, a.y - half), Vec(hi, a.y - half), Vec(hi, a.y + half),
                       Vec(lo, a.y + half)]  # fmt: skip
        else:
            corners = [Vec(a.x - half, a.y), Vec(a.x + half, a.y), Vec(a.x + half, b.y),
                       Vec(a.x - half, b.y)]  # fmt: skip
        hatch = psp.add_hatch(dxfattribs={"layer": E_ELEV.name, "true_color": CHASE})
        hatch.set_solid_fill(rgb=RGB.from_hex(f"#{CHASE:06x}"))
        hatch.paths.add_polyline_path([p.as_tuple() for p in corners], is_closed=True)


def _by_x(e: WallElevation) -> dict[float, list[str]]:
    """The lines drawn at each drop, left to right: a shared conduit is one."""
    by_x: dict[float, list[str]] = {}
    for cable in e.cables:
        if cable.x1 is None and cable.line not in by_x.setdefault(cable.x, []):
            by_x[cable.x].append(cable.line)
    return by_x


def _cables(
    psp: Paperspace,
    e: WallElevation,
    scale: float,
    on_wall: Callable[[float, float], Vec],
    looks: Mapping[str, WireLook],
    cable_layers: Mapping[str, str],
) -> tuple[list[LineString], dict[float, list[Lane]]]:
    """Cables along the wall, those of one drop side by side. A turn past
    an opening is an arc of its bend radius, one centre for the bundle.
    Returns the drawn lines (labels keep off them) and the lanes of each drop."""
    lane = CABLE_PITCH_SHEET
    by_x = _by_x(e)
    turns = cable_turns(e, by_x, lane, scale, on_wall)
    wires: list[LineString] = []
    lanes: dict[float, dict[str, Lane]] = {}

    def line(a: Vec, b: Vec, look: WireLook, layer: str) -> None:
        attribs = {"layer": layer, "lineweight": look.lineweight, "true_color": BOX}
        if look.linetype != SOLID or layer != E_ELEV.name:  # a cable layer may be dashed
            attribs["linetype"] = look.linetype
        psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=attribs)
        wires.append(LineString([a.as_tuple(), b.as_tuple()]))

    for cable in e.cables:
        look = looks.get(cable.run, DEFAULT_LOOK)
        layer = cable_layers.get(cable.run, E_ELEV.name)
        turn = turns.get((cable.run, cable.x))
        if cable.x1 is not None and cable.y1 != cable.y0:  # into a wall light at 45°
            line(on_wall(cable.x, cable.y0), on_wall(cable.x1, cable.y1), look, layer)
            continue
        if cable.x1 is not None:
            if turn is None:
                continue
            centre, radius, corner, end = turn
            arc = psp.add_arc(
                centre.as_tuple(),
                radius,
                *quarter_arc(corner - centre),
                dxfattribs={
                    "layer": layer,
                    "lineweight": look.lineweight,
                    "true_color": BOX,
                    "linetype": look.linetype,
                },
            )
            wires.append(LineString([(p.x, p.y) for p in arc.flattening(0.05)]))
            line(Vec(centre.x, corner.y), end, look, layer)
            continue
        dx = (by_x[cable.x].index(cable.line) - (len(by_x[cable.x]) - 1) / 2) * lane
        a, b = on_wall(cable.x, cable.y0), on_wall(cable.x, cable.y1)
        # The end on the route plane goes on past the wall: the cable runs on in the floor or
        # ceiling; the end at a turn stops where its arc starts
        lo = a.y - CABLE_OUT if cable.y0 <= 0.5 else a.y
        hi = b.y + CABLE_OUT if cable.y1 >= e.height - 0.5 else b.y
        if turn is not None:
            if turn[0].y > turn[2].y:
                lo = turn[0].y
            else:
                hi = turn[0].y
        line(Vec(a.x + dx, lo), Vec(b.x + dx, hi), look, layer)
        drop = lanes.setdefault(cable.x, {})
        had = drop.get(cable.line)
        if had is None:
            drop[cable.line] = Lane(a.x + dx, (cable.run,), max(a.y, lo), min(b.y, hi))
        elif cable.run not in had.runs:
            drop[cable.line] = Lane(had.x, (*had.runs, cable.run), had.lo, had.hi)
    out = {x: sorted(d.values(), key=lambda ln: ln.x) for x, d in lanes.items()}
    return wires, out


def _fixings(
    psp: Paperspace,
    e: WallElevation,
    on_wall: Callable[[float, float], Vec],
    lanes: Mapping[float, Sequence[Lane]],
    board: Board,
    language: Language,
) -> None:
    """A pale stroke across the drop at each fixing; the step on the line in its widest gap."""
    by_x: dict[float, list[float]] = {}
    for f in e.fixings:
        by_x.setdefault(f.x, []).append(f.y)
    for x, ys in sorted(by_x.items()):
        here = lanes.get(x, ())
        spot = on_wall(x, 0.0)
        x_lo = min((ln.x for ln in here), default=spot.x)
        x_hi = max((ln.x for ln in here), default=spot.x)
        heights = sorted(set(ys))
        sheet = [on_wall(x, y).y for y in heights]
        for y in sheet:
            draw_fixing(psp, x_lo, x_hi, y, E_ELEV.name, board)
        steps = [b - a for a, b in itertools.pairwise(heights)]
        draw_step(psp, x_lo - 0.9, x_hi + 0.9, sheet, steps, E_ELEV.name, board, language)


def _openings(pen: Pen, e: WallElevation) -> list[LineString]:
    """Openings with their reveals: the outline, a reveal inside it; a door the lines from the
    free side to the middle of its hinge side and the handle, a window its mullion and its sill.
    An opening of a typical height is grey with "*". Returns the outlines on the sheet."""
    at = pen.at
    out: list[LineString] = []
    for o in e.openings:
        a, b = at(Vec(o.x0, o.y0)), at(Vec(o.x1, o.y1))
        color = GREY if o.assumed else DARK
        rect = [a, Vec(b.x, a.y), b, Vec(a.x, b.y), a]
        pen.poly(rect, LW_OPENING, color)
        out.append(LineString([p.as_tuple() for p in rect]))
        inset = min(REVEAL_MM / pen.scale, (b.x - a.x) / 4, (b.y - a.y) / 4)
        bottom = a.y if o.kind == "door" else a.y + inset
        lo_l, lo_r = Vec(a.x + inset, bottom), Vec(b.x - inset, bottom)
        up_l, up_r = Vec(a.x + inset, b.y - inset), Vec(b.x - inset, b.y - inset)
        # A door's reveal is open at the floor: the leaf stands on it
        reveal = [lo_l, up_l, up_r, lo_r] if o.kind == "door" else [lo_l, lo_r, up_r, up_l, lo_l]
        pen.poly(reveal, LW_THIN, color)
        if o.kind == "window":
            mid = (a.x + b.x) / 2
            pen.line(Vec(mid, a.y + inset), Vec(mid, b.y - inset), LW_THIN, color)
            sill = SILL_MM / pen.scale
            pen.line(Vec(a.x - sill, a.y), Vec(b.x + sill, a.y), LW_WALL, color)
        elif o.kind == "door" and o.hinge is not None:
            # GOST: lines from the corners of the free side meet at the middle of the hinge side
            hinge_x, free_x = (a.x + inset, b.x - inset) if o.hinge == "start" else (
                b.x - inset, a.x + inset)  # fmt: skip
            mid_y = (a.y + b.y - inset) / 2
            pen.line(Vec(free_x, a.y), Vec(hinge_x, mid_y), LW_THIN, LIGHT)
            pen.line(Vec(free_x, b.y - inset), Vec(hinge_x, mid_y), LW_THIN, LIGHT)
            free, back = (o.x1, -1.0) if o.hinge == "start" else (o.x0, 1.0)
            grip = at(Vec(free + back * HANDLE_INSET_MM, HANDLE_MM))
            end = at(Vec(free + back * HANDLE_END_MM, HANDLE_MM))
            pen.line(grip, end, LW_WALL, DARK)
        if o.assumed:
            pen.label("*", Vec(b.x - 0.4, b.y - LABEL_MM), LABEL_MM,
                      align=TextEntityAlignment.MIDDLE_RIGHT)  # fmt: skip
    return out


def _water(
    psp: Paperspace,
    e: WallElevation,
    scale: float,
    at: Callable[[Vec], Vec],
    board: Board,
    language: Language,
) -> None:
    """Plumbing: the pipe rise from the floor in the network colour, a water outlet a filled
    circle, a drain a circle of the pipe diameter; the fixture number as on the "Plumbing" sheet
    (* = typical height)."""
    del language
    fixtures: dict[str, tuple[Vec, float, int, bool]] = {}
    for v in e.water:
        c = at(Vec(v.x, v.y))
        color = WATER[v.kind]
        rr = max(v.d / 2 / scale, MIN_SYMBOL) if v.kind == "sewer" else max(15.0 / scale, 0.6)
        floor = at(Vec(v.x, 0.0))
        psp.add_line(floor.as_tuple(), (c.x, c.y - rr),
                     dxfattribs={"layer": E_ELEV.name, "lineweight": LW_WALL,
                                 "true_color": color})  # fmt: skip
        if v.kind == "sewer":
            psp.add_circle(c.as_tuple(), rr, dxfattribs={"layer": E_ELEV.name,
                                                          "lineweight": LW_FLOOR,
                                                          "true_color": color})  # fmt: skip
        else:
            hatch = psp.add_hatch(dxfattribs={"layer": E_ELEV.name, "true_color": color})
            hatch.set_solid_fill(rgb=RGB.from_hex(f"#{color:06x}"))
            hatch.paths.add_edge_path().add_arc(c.as_tuple(), rr, 0, 360)
        board.taken.append((c.x - rr, c.y - rr, c.x + rr, c.y + rr))
        top_c, top_r, _, assumed = fixtures.get(v.fixture, (c, rr, v.number, v.assumed))
        if c.y >= top_c.y:
            top_c, top_r = c, rr
        fixtures[v.fixture] = (top_c, top_r, v.number, assumed or v.assumed)
    for c, rr, number, assumed in fixtures.values():
        label = f"{number}{'*' if assumed else ''}"
        place_label(psp, label, c, (rr, rr), board, E_ELEV.name, WATER["sewer"], LABEL_MM)
