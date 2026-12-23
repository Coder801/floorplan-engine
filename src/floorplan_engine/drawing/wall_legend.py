"""Legend and notes of a wall elevation: a block beside the view and its table
of points (sheets/elevation_sheets.wall_blocks), as on the ceiling views (view_legend.py).

The legend shows only what is on this wall: the kinds of its cables (wire_style.ceiling_look; a
line from the screed dash-dot), the line mark and the bundle leader, the faces of its points
(drawing/wall_frames.py), the outlets of the far side, the boxes, the panel, the chases and the
fixings. The notes take their numbers from the code: the flush box and the post pitch
(electrical/frames.py), the fixing step and offset on a wall (electrical/mounting_norms.PRACTICE),
the usual bend radius of the wall's turns (elevations.usual_radius), the chase widths
(elevations.CHASE_MM, WIDE_CHASE_MM).
"""

from __future__ import annotations

from ezdxf.colors import RGB
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ceiling_legend import FAMILY_ORDER
from floorplan_engine.drawing.ceiling_rows import MARK_INK
from floorplan_engine.drawing.elevations import CHASE, CHASE_MM, WIDE_CHASE_MM, usual_radius
from floorplan_engine.drawing.layers import A_TEXT, FLOOR_LINETYPE, WIRE_INK
from floorplan_engine.drawing.view_legend import (
    SAMPLE_MM,
    Sample,
    attribs,
    box_sample,
    bundle_sample,
    legend_panel,
    line_sample,
    mark_sample,
)
from floorplan_engine.drawing.views import BACK, DARK, ElevationPanel
from floorplan_engine.drawing.wall_frames import (
    FRAME_MM,
    FacePen,
    draw_post,
    face_kind,
    has_frame,
)
from floorplan_engine.drawing.wall_table import WallLinks
from floorplan_engine.drawing.wire_style import WireLook, ceiling_family_look
from floorplan_engine.electrical.elevation_views import WallElevation
from floorplan_engine.electrical.frames import BOX_HALF_MM, POST_PITCH_MM
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import PointType
from floorplan_engine.model.texts import Language, tr

SAMPLE_SCALE = 20.0  # the faces in the legend as on a 1:20 view
FACE_ORDER = (
    str(PointType.SOCKET),
    str(PointType.SWITCH),
    str(PointType.PASS_SWITCH),
    str(PointType.CROSS_SWITCH),
    str(PointType.DATA),
    str(PointType.TV),
    str(PointType.THERMOSTAT),
    "light",
    "output",
)
FACE_TYPES = {
    "light": PointType.SCONCE,
    "output": PointType.OUTLET,
    **{str(t): t for t in PointType},
}


def wall_legend(
    e: WallElevation, links: WallLinks, language: Language, marked: bool = True
) -> ElevationPanel:
    """The legend of the wall and its notes; marked: the cables carry their marks."""
    return legend_panel(legend_rows(e, links, language, marked), wall_notes(e, language), language)


def legend_rows(
    e: WallElevation, links: WallLinks, language: Language, marked: bool = True
) -> list[tuple[str, Sample]]:
    """The legend rows of what is on the wall: caption and sample."""
    runs = {c.run for c in e.cables}
    present = {links.families[r] for r in runs if r in links.families}
    out: list[tuple[str, Sample]] = []
    for family in FAMILY_ORDER:
        if family in present:
            out.append((tr(f"wires_{family}", language), line_sample(ceiling_family_look(family))))
    if runs & links.floor:
        out.append((tr("wall_floor_line", language), line_sample(WireLook(FLOOR_LINETYPE, 25))))
    if marked and runs & set(links.marks):
        out.append((tr("ceiling_mark", language), mark_sample))
        by_x: dict[float, set[str]] = {}
        for c in e.cables:
            if c.x1 is None:
                by_x.setdefault(c.x, set()).add(c.run)
        if any(len(v) > 1 for v in by_x.values()):
            out.append((tr("wall_bundle", language), bundle_sample))
    faces = {face_kind(p.type) for p in e.points}
    for kind in FACE_ORDER:
        if kind in faces:
            out.append((tr(f"wall_face_{kind}", language), _face(FACE_TYPES[kind])))
    if e.back:
        out.append((tr("wall_back", language), _face(PointType.SOCKET, faint=True)))
    if e.boxes:
        out.append((tr("ceiling_box", language), box_sample))
    if e.chases:
        out.append((tr("wall_chase", language), _chase))
    if e.fixings:
        out.append((tr("wall_fixing", language), _fixing))
    return out


def wall_notes(e: WallElevation, language: Language) -> list[str]:
    """The notes of the wall, without numbers."""
    out = [tr("wall_note_dims", language)]
    if any(has_frame(p.type) for p in e.points):
        out.append(
            tr(
                "wall_note_frames",
                language,
                d=f"{2 * BOX_HALF_MM:g}",
                pitch=f"{POST_PITCH_MM:g}",
                h=f"{FRAME_MM:g}",
            )
        )
    if e.fixings:
        steps = sorted({PRACTICE.step("wall", f.conduit) for f in e.fixings})
        out.append(
            tr(
                "wall_note_step",
                language,
                offset=f"{PRACTICE.offset:g}",
                step=" / ".join(f"{s:g}" for s in steps),
            )
        )
    if any(c.radius is not None for c in e.cables):
        out.append(tr("ceiling_note_bend", language, r=f"{usual_radius(e):.0f}"))
    if e.chases:
        out.append(tr("wall_note_chase", language, n=f"{CHASE_MM:g}", wide=f"{WIDE_CHASE_MM:g}"))
    if e.height_assumed or any(o.assumed for o in e.openings):
        out.append(tr("wall_note_assumed", language))
    return out


def _face(kind: PointType, faint: bool = False) -> Sample:
    def draw(psp: Paperspace, at: Vec) -> None:
        c = Vec(at.x + SAMPLE_MM / 2, at.y)
        r = BOX_HALF_MM / SAMPLE_SCALE
        pen = FacePen(psp, A_TEXT.name, BACK if faint else DARK)
        if kind in (PointType.SCONCE, PointType.OUTLET):
            draw_post(pen, kind, c, r, faint)
            return
        h = FRAME_MM / 2 / SAMPLE_SCALE
        pen.rect((c.x - h, c.y - h, c.x + h, c.y + h), 25)
        draw_post(pen, kind, c, r, faint)

    return draw


def _chase(psp: Paperspace, at: Vec) -> None:
    x, h = at.x + SAMPLE_MM / 2, 1.0
    pts = [(x - h, at.y - 2.2), (x + h, at.y - 2.2), (x + h, at.y + 2.2), (x - h, at.y + 2.2)]
    hatch = psp.add_hatch(dxfattribs={"layer": A_TEXT.name, "true_color": CHASE})
    hatch.set_solid_fill(rgb=RGB((CHASE >> 16) & 255, (CHASE >> 8) & 255, CHASE & 255))
    hatch.paths.add_polyline_path(pts, is_closed=True)


def _fixing(psp: Paperspace, at: Vec) -> None:
    x = at.x + SAMPLE_MM / 2
    psp.add_line((x, at.y - 2.2), (x, at.y + 2.2), dxfattribs=attribs(50, WIRE_INK))
    for dy in (-1.2, 1.2):
        psp.add_line((x - 1.4, at.y + dy), (x + 1.4, at.y + dy), dxfattribs=attribs(25, MARK_INK))
