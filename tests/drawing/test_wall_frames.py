"""Points on a wall elevation (drawing/wall_frames.py): a frame in its real
size by the number of posts, a flush box per post, a face by kind, an output without a frame."""

from __future__ import annotations

from floorplan_engine.drawing.layers import new_document
from floorplan_engine.drawing.wall_frames import (
    FacePen,
    draw_post,
    face_kind,
    frame_box,
    has_frame,
    post_centres,
)
from floorplan_engine.electrical.elevation_views import PointView
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import PointType


def test_frame_grows_a_pitch_per_post() -> None:
    c = Vec(0, 0)
    one, three = frame_box(c, 1, 10, 7.1, 3.4), frame_box(c, 3, 10, 7.1, 3.4)
    assert (one[2] - one[0], one[3] - one[1]) == (8.0, 8.0)  # 80 mm at 1:10
    assert round(three[2] - three[0], 6) == round(8.0 + 2 * 7.1, 6)


def test_posts_of_a_point_in_a_shared_frame() -> None:
    """A two-post socket right of a switch in a three-post frame: its posts are the two right."""
    p = PointView("s", 1, PointType.SOCKET, 1000, 300, posts=2, slot=0.5, block=3)
    assert [round(v.x, 6) for v in post_centres(p, Vec(10, 0), 2.0)] == [10.0, 12.0]


def test_faces_and_outputs() -> None:
    assert has_frame(PointType.SOCKET) and has_frame(PointType.THERMOSTAT)
    assert not has_frame(PointType.SCONCE) and not has_frame(PointType.OUTLET)
    assert face_kind(PointType.PASS_SWITCH) == "pass_switch"
    assert face_kind(PointType.SCONCE) == "light"
    assert face_kind(PointType.FAN) == face_kind(PointType.LED_OUTPUT) == "output"

    def drawn(kind: PointType, faint: bool = False) -> list[str]:
        psp = new_document().layouts.new("t")
        draw_post(FacePen(psp, "0", 0), kind, Vec(0, 0), 1.7, faint)
        return sorted(e.dxftype() for e in psp)

    faces = {k: tuple(drawn(k)) for k in (PointType.SOCKET, PointType.SWITCH,
             PointType.PASS_SWITCH, PointType.CROSS_SWITCH, PointType.DATA, PointType.TV,
             PointType.THERMOSTAT, PointType.SCONCE, PointType.OUTLET)}  # fmt: skip
    assert len(set(faces.values())) == len(faces)  # every kind reads apart
    assert drawn(PointType.SOCKET, faint=True) == ["CIRCLE"]  # the far side: the box only
