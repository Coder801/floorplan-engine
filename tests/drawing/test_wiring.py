"""Wiring sheet: route pieces along axes, small formatters, turns and wall ends."""

from __future__ import annotations

import pytest
from ezdxf.entities.lwpolyline import LWPolyline

from floorplan_engine.drawing.wiring import _to_walls, lay_out, turned
from floorplan_engine.electrical.bundles import Bundle, Segment, segments
from floorplan_engine.electrical.wiring_model import Circuit, Hole, Route, Run, Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet


def test_segments_axis_and_order_of_ends() -> None:
    path = [Vec(500, 0), Vec(100, 0), Vec(100, 300)]
    assert segments([path]) == [
        Segment(0, 0, "h", 0, 100, 500),
        Segment(0, 1, "v", 100, 0, 300),
    ]


def test_segments_number_runs_and_skip_diagonals() -> None:
    paths = [[Vec(0, 0), Vec(100, 100)], [Vec(0, 0), Vec(0, 50), Vec(80, 50)]]
    assert segments(paths) == [
        Segment(1, 0, "v", 0, 0, 50),
        Segment(1, 1, "h", 50, 0, 80),
    ]


@pytest.mark.parametrize(
    "path",
    [
        [],
        [Vec(0, 0)],
        [Vec(0, 0), Vec(0, 0)],
        [Vec(0, 0), Vec(1, 0)],  # no longer than the 1 mm tolerance
        [Vec(0, 0), Vec(0, 0.5)],
    ],
)
def test_segments_ignore_points_and_tiny_steps(path: list[Vec]) -> None:
    assert segments([path]) == []


def test_segments_fixed_coordinate_is_rounded() -> None:
    (seg,) = segments([[Vec(0, 99.6), Vec(200, 100.4)]])
    assert seg.axis == "h" and seg.fixed == 100


def test_bundle_length() -> None:
    assert Bundle("h", 0, 150, 900, (0, 1), (0.0, 30.0)).length == 750


def test_turned_rounds_a_cable_at_its_radius_and_low_voltage_small() -> None:
    """Wiring sheet turns: a bare 3x1.5 turns at 70 mm, as on the ceiling
    views; a cable without sizes (UTP) gets the small sheet fillet."""
    path = (Vec(0, 0), Vec(2000, 0), Vec(2000, 2000))
    far = tuple(p + Vec(0, 5000) for p in path)
    runs = (
        Run("a", "QF1", "3x1.5", False, "board", "a", path, 4000.0, 0.0, 0.0, 0.0),
        Run("u", "QF1", "UTP", False, "board", "u", far, 4000.0, 0.0, 0.0, 0.0),
    )
    wiring = Wiring(2700.0, False, (), runs)
    paths, _ = lay_out(wiring)
    drawn = turned(wiring, paths, "none")
    # the arc starts 70 mm before the corner on a right angle (tangent length = radius)
    assert drawn[0][1].x == pytest.approx(paths[0][1].x - 70.0)
    assert drawn[1][1].x == pytest.approx(paths[1][1].x - sheet(1.5))


def test_to_walls_carries_point_ends_on_to_the_wall() -> None:
    # point p1 at the wall y=0 (symbol tip 60 mm into the room) → point p2, a daisy chain
    path = (Vec(0, 60), Vec(0, 1000), Vec(500, 1000), Vec(500, 60))
    run = Run("w", "QF1", "3x1.5", False, "p1", "p2", path, 2000.0, 1900.0, 1900.0, 0.0)
    walls = {"p1": 60.0, "p2": 60.0}
    got = _to_walls(path, walls, run)
    want = [(0, 0), (0, 1000), (500, 1000), (500, 0)]
    assert [(v.x, v.y) for v in got] == [pytest.approx(w, abs=1e-9) for w in want]


def test_to_walls_keeps_boxes_ceiling_points_and_ends_without_a_drop() -> None:
    path = (Vec(0, 60), Vec(0, 1000))
    to_box = Run("w", "QF1", "3x1.5", False, "board", "box_1", path, 940.0, 0.0, 0.0, 0.0)
    assert _to_walls(path, {"p1": 60.0}, to_box) == list(path)
    no_drop = Run("w", "QF1", "3x1.5", False, "p1", "p2", path, 940.0, 0.0, 0.0, 0.0)
    assert _to_walls(path, {"p1": 60.0, "p2": 60.0}, no_drop) == list(path)


def test_route_areas_split_lighting_from_the_rest() -> None:
    """Cable lines for the point labels to keep off: the lighting sheet takes the light lines, the
    electrical sheet the rest (route_areas)."""
    from floorplan_engine.drawing.wiring import route_areas
    from floorplan_engine.electrical.panel_parts import LineClass

    def run(group: str, y: float) -> Run:
        path = (Vec(0, y), Vec(1000, y))
        return Run(group, group, "3x1.5", False, "board", group, path, 1000.0, 0.0, 0.0, 0.0)

    wiring = Wiring(2700.0, False, (), (run("QF1", 0), run("QF2", 500)))
    classes = {"QF1": LineClass("light", False), "QF2": LineClass("socket", False)}
    light = route_areas(wiring, classes, light=True)
    rest = route_areas(wiring, classes, light=False)
    assert len(light) == 1 and abs(light[0].centroid.y) < 1e-6
    assert len(rest) == 1 and abs(rest[0].centroid.y - 500) < 1e-6


def _pass_wiring(circuit: Circuit = "power", route: Route = "ceiling") -> Wiring:
    """Two lines through a 100 mm wall x 0…100 (the wall along y), one pass of both."""

    def run(rid: str, y: float) -> Run:
        path = (Vec(-1000, y), Vec(1000, y))
        return Run(rid, "QF1", "3x1.5", False, "board", rid, path, 2000.0, 0.0, 0.0, 0.0,
                   route=route, circuit=circuit)  # fmt: skip

    hole = Hole(
        "wall:0:ceiling:50,0",
        2,
        circuit=circuit,
        runs=("a", "b"),
        wall_mm=100.0,
        route=route,
        at=Vec(50, 0),
        along=Vec(0, 1),
    )
    return Wiring(2700.0, False, (), (run("a", 0), run("b", 200)), holes=(hole,))


def test_pass_mark_spans_the_wall_and_the_lanes_of_its_lines() -> None:
    """The pass rectangle: through the wall thickness, across the drawn lanes of its lines with a
    margin on both sides."""
    from floorplan_engine.drawing.wiring import PASS_PAD_MM, pass_marks

    wiring = _pass_wiring()
    paths, _ = lay_out(wiring)
    ((hole, frame),) = pass_marks(wiring, paths)
    assert hole is wiring.holes[0]
    x0, y0, x1, y1 = frame.bounds
    assert (x0, x1) == pytest.approx((0, 100))
    ys = [p.y for path in paths for p in path]
    assert y0 == pytest.approx(min(ys) - sheet(PASS_PAD_MM))
    assert y1 == pytest.approx(max(ys) + sheet(PASS_PAD_MM))


@pytest.mark.parametrize(
    ("circuit", "route", "layer"),
    [("power", "ceiling", "W-BOX"), ("low", "ceiling", "W-CABLE-LOW"),
     ("low", "floor", "W-CABLE-LOW-FLOOR")],
)  # fmt: skip
def test_pass_is_its_own_object_on_the_layer_of_its_view(
    circuit: Circuit, route: Route, layer: str
) -> None:
    """A pass is tagged pass:<passage>:<circuit>: power on the box layer, low voltage on its
    cable layer, solid, so every view shows the passes of its own lines."""
    from floorplan_engine.drawing.ids import object_id
    from floorplan_engine.drawing.layers import new_document
    from floorplan_engine.drawing.wiring import draw_wiring
    from floorplan_engine.model.schema import Electrical

    wiring = _pass_wiring(circuit, route)
    msp = new_document().modelspace()
    draw_wiring(msp, wiring, Electrical.model_validate({"points": []}), {})
    key = wiring.holes[0].key
    (mark,) = [e for e in msp.query("LWPOLYLINE") if object_id(e) == ("pass", key)]
    assert isinstance(mark, LWPolyline) and mark.closed
    assert mark.dxf.layer == layer and mark.dxf.linetype == "Continuous"


def test_pass_mark_is_beside_its_rectangle_in_the_same_object() -> None:
    """The mark "P1" is a text of the pass object, horizontal, off the rectangle but near it."""
    from dataclasses import replace

    from shapely.geometry import Point

    from floorplan_engine.drawing.ids import object_id
    from floorplan_engine.drawing.layers import new_document
    from floorplan_engine.drawing.wiring import draw_wiring, pass_marks
    from floorplan_engine.model.schema import Electrical

    wiring = _pass_wiring()
    wiring = replace(wiring, holes=(replace(wiring.holes[0], label="P1"),))
    msp = new_document().modelspace()
    draw_wiring(msp, wiring, Electrical.model_validate({"points": []}), {})
    key = wiring.holes[0].key
    (text,) = [e for e in msp.query("TEXT MTEXT") if object_id(e) == ("pass", key)]
    assert text.dxf.text == "P1"
    assert text.dxf.rotation == pytest.approx(0)
    ((_, frame),) = pass_marks(wiring, lay_out(wiring)[0])
    at = Point(text.dxf.align_point.x, text.dxf.align_point.y)
    assert not frame.contains(at)
    assert frame.distance(at) < sheet(10)


def test_pass_without_a_label_has_no_mark() -> None:
    from floorplan_engine.drawing.ids import object_id
    from floorplan_engine.drawing.layers import new_document
    from floorplan_engine.drawing.wiring import draw_wiring
    from floorplan_engine.model.schema import Electrical

    wiring = _pass_wiring()
    msp = new_document().modelspace()
    draw_wiring(msp, wiring, Electrical.model_validate({"points": []}), {})
    assert not [e for e in msp.query("TEXT MTEXT") if (object_id(e) or ("",))[0] == "pass"]


def test_pass_without_a_spot_is_not_drawn() -> None:
    from dataclasses import replace

    from floorplan_engine.drawing.wiring import pass_marks

    wiring = _pass_wiring()
    bare = replace(wiring, holes=(replace(wiring.holes[0], at=None),))
    assert pass_marks(bare, lay_out(bare)[0]) == []
