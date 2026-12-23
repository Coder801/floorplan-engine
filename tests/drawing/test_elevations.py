"""Wall elevation on the sheet (drawing/elevations.py) on the synthetic room of
tests/electrical/test_elevations.py: the heading with the scale, frames in their real size,
faces by kind, cables in the ceiling looks with their marks, no label over another."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.entities.text import Text
from ezdxf.filemanagement import new as ezdxf_new
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.clashes import wall_clashes
from floorplan_engine.drawing.elevations import _sub, _title, elevation_panel, usual_radius
from floorplan_engine.drawing.layers import LOW_LINETYPE, WIRE_INK, new_document
from floorplan_engine.drawing.wall_table import wall_links
from floorplan_engine.drawing.wire_style import ceiling_looks
from floorplan_engine.drawing.wiring import cable_layer
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.elevation_views import CableView, WallElevation
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_elevations import DOOR, SOCKETS, WALLS, _elec


def _wall(points: list[dict[str, Any]], wired: bool = False) -> tuple[WallElevation, Any, Any]:
    """Wall w2 of the room with these points; with wiring, the wiring and the electrical."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(points)
    wiring = box_wiring(plan, contours, elec) if wired else None
    (e,) = [x for x in wall_elevations(plan, contours, elec, wiring) if x.wall == "w2"]
    return e, wiring, elec


def _drawn(e: WallElevation, scale: float = 20, **kw: Any) -> Paperspace:
    psp = new_document().layouts.new("t")
    elevation_panel(e, scale, "ru", **kw).draw(psp, Vec(0, 0))
    return psp


def test_panel_size_follows_scale() -> None:
    e, _, _ = _wall([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    small, big = elevation_panel(e, 100, "ru"), elevation_panel(e, 50, "ru")
    assert big.width > small.width and big.height > small.height
    assert big.width >= 4000 / 50  # wall at scale


def test_heading_names_the_wall_the_scale_and_what_is_behind() -> None:
    e, _, _ = _wall([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    assert _title(e, 20, "ru") == "Комната — стена 1.B. Развёртка   М 1:20"
    assert _sub(e, "ru") == "4000 × 2700 мм · вид изнутри · за стеной: вне квартиры"
    texts = [t.dxf.text for t in _drawn(e).query("TEXT")]
    assert _title(e, 20, "ru") in texts
    assert "±0,000" in texts and "+2,700*" in texts  # the ceiling height is an assumption here


def test_frames_are_real_size_with_a_flush_box_per_post() -> None:
    """A frame is 80 mm high and a post pitch wider per post; every post has its Ø68 box."""
    e, _, _ = _wall(
        [
            {"id": "s1", "offset": 800, "height": 300, "count": 1, **SOCKETS},
            {"id": "s2", "offset": 2000, "height": 300, "count": 2, **SOCKETS},
            {"id": "s3", "offset": 3200, "height": 300, "count": 3, **SOCKETS},
        ]
    )
    psp = _drawn(e, 20)
    frames = sorted(
        round(b[2] - b[0], 2)
        for p in psp.query("LWPOLYLINE")
        if isinstance(p, LWPolyline) and p.closed and len(p) == 4
        for b in [_bounds(p)]
        if abs((b[3] - b[1]) - 80 / 20) < 0.01
    )
    assert frames == [4.0, round(4.0 + 71 / 20, 2), round(4.0 + 2 * 71 / 20, 2)]
    boxes = [c for c in psp.query("CIRCLE") if abs(c.dxf.radius - 34 / 20) < 1e-6]
    assert len(boxes) == 1 + 2 + 3


def _bounds(p: LWPolyline) -> tuple[float, float, float, float]:
    xs, ys = zip(*p.get_points("xy"), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def test_faces_tell_the_kinds_apart() -> None:
    """A socket (pins), a switch (a rocker), a thermostat (a square with a dial) and an output
    (a ring with a dot) draw different faces in the same frame."""
    wall = {"room": "r", "wall": "w2", "height": 1500, "group": "QF1"}

    def shapes(kind: str) -> tuple[int, int, int]:
        e, _, _ = _wall([{"id": "p1", "type": kind, "offset": 1000, **wall}])
        psp = _drawn(e)
        closed = [p for p in psp.query("LWPOLYLINE") if isinstance(p, LWPolyline) and p.closed]
        return len(closed), len(psp.query("CIRCLE")), len(psp.query("HATCH"))

    socket, switch, thermostat = shapes("socket"), shapes("switch"), shapes("thermostat")
    outlet = shapes("outlet")
    assert len({socket, switch, thermostat, outlet}) == 4
    assert thermostat[1] == switch[1] + 1  # the dial
    assert outlet[0] < socket[0]  # an output has no frame


def test_cables_are_drawn_in_the_ceiling_looks_and_marked() -> None:
    """Monochrome as on the ceiling (2026-12-23): sockets a thick solid line, low voltage a dash,
    in the wiring ink on the plan cable layers; a single drop signed "QF1 3×2,5" along it."""
    e, wiring, elec = _wall(
        [
            {**SOCKETS, "id": "s1", "offset": 1000, "height": 300},
            {"id": "d1", "room": "r", "wall": "w2", "type": "data", "offset": 2500, "height": 300},
        ],
        wired=True,
    )
    plan = make_plan(WALLS, [DOOR])
    looks = ceiling_looks(wiring.runs, group_families(elec))
    layers = {r.id: cable_layer(r, line_classes(plan, elec)) for r in wiring.runs}
    links = wall_links(elec, wiring, "ru")
    psp = _drawn(e, 20, looks=looks, cable_layers=layers, links=links)
    cables = [ln for ln in psp.query("LINE") if ln.dxf.true_color == WIRE_INK]
    assert cables and all(ln.dxf.layer.startswith("W-CABLE-") for ln in cables)
    assert {ln.dxf.lineweight for ln in cables} >= {50, 18}
    assert any(ln.dxf.linetype == LOW_LINETYPE for ln in cables)
    marks = [t for t in psp.query("TEXT") if t.dxf.text == "QF1 3×2,5"]
    assert marks and marks[0].dxf.rotation == 90.0
    assert wall_clashes(psp) == []
    bare = ezdxf_new().paperspace()
    elevation_panel(e, 20, "ru").draw(bare, Vec(0, 0))  # without looks: thin and solid
    wires = [ln for ln in bare.query("LINE") if ln.dxf.true_color == WIRE_INK]
    assert wires and all(ln.dxf.linetype == "BYLAYER" for ln in wires)
    assert not [t for t in bare.query("TEXT") if t.dxf.text == "QF1 3×2,5"]  # no links, no marks


def test_no_dashed_scales_across_the_wall() -> None:
    """2026-12-23: the dimensions are chains under the floor and heights on the right; nothing
    runs from a point across the wall to a scale."""
    e, _, _ = _wall([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    psp = _drawn(e, 20)
    floor = min(ln.dxf.start.y for ln in psp.query("LINE") if ln.dxf.lineweight == 50)
    across = [
        ln
        for ln in psp.query("LINE")
        if abs(ln.dxf.start.y - ln.dxf.end.y) < 1e-6
        and ln.dxf.start.y > floor + 1
        and abs(ln.dxf.end.x - ln.dxf.start.x) > 4000 / 20 / 2
    ]
    assert len(across) == 1  # the ceiling line only


def test_usual_radius_is_the_most_common_turn() -> None:
    e, _, _ = _wall([{"id": "s1", "offset": 1000, "height": 300, **SOCKETS}])
    assert usual_radius(e) == PRACTICE.bare_bend  # no turns: the norm
    turns = (
        CableView("a", "QF1", 100, 900, 900, x1=500, radius=90.0),
        CableView("b", "QF1", 200, 900, 900, x1=600, radius=90.0),
        CableView("c", "QF1", 300, 900, 900, x1=700, radius=120.0),
    )
    assert usual_radius(replace(e, cables=turns)) == 90.0


def test_labels_never_clash_on_a_crowded_wall() -> None:
    """A wall with frames of several posts close together, a sconce and low voltage: every
    label finds its place or is left out, none lies on another or on a frame."""
    wall = {"room": "r", "wall": "w2"}
    points: list[dict[str, Any]] = [
        {"id": "s1", "type": "socket", "offset": 700, "height": 300, "count": 3, "group": "QF2"},
        {"id": "k1", "type": "switch", "offset": 1000, "height": 900, "group": "QF1"},
        {"id": "c1", "type": "sconce", "offset": 1000, "height": 1700, "group": "QF1"},
        {"id": "d1", "type": "data", "offset": 1300, "height": 300},
        {"id": "s2", "type": "socket", "offset": 1500, "height": 300, "count": 2, "group": "QF3"},
        {"id": "s3", "type": "socket", "offset": 3600, "height": 1100, "group": "QF4"},
    ]
    elec: Electrical = _elec([{**wall, **p} for p in points])
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    (e,) = [x for x in wall_elevations(plan, contours, elec, wiring) if x.wall == "w2"]
    links = wall_links(elec, wiring, "ru")
    for scale in (10, 20, 25):
        psp = _drawn(e, scale, links=links)
        assert wall_clashes(psp) == [], scale
        numbers = {t.dxf.text for t in psp.query("TEXT") if isinstance(t, Text)}
        assert {"1", "2", "3"} & numbers or any("," in n or "–" in n for n in numbers)
