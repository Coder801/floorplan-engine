"""Ceiling view on the "Elevations" sheets (drawing/ceilings.py) on a synthetic room."""

from __future__ import annotations

from floorplan_engine.drawing.ceilings import ceiling_panel, fixing_bands
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import E_ELEV, M_FIX, WIRE_INK, new_document
from floorplan_engine.drawing.mounting import lane_turns
from floorplan_engine.drawing.wire_style import run_looks
from floorplan_engine.drawing.wiring import cable_layer, lay_out
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def test_ceiling_is_one_elevation_object_with_layers() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    paths, plane_bundles = lay_out(wiring)
    turns = lane_turns(wiring, paths, elec.conduit_level)
    fixings = fixing_bands(wiring, plane_bundles, elec.conduit_level)
    classes = line_classes(plan, elec)
    layers = {r.id: cable_layer(r, classes) for r in wiring.runs}
    looks = run_looks(wiring.runs, group_families(elec))
    panel = ceiling_panel(view, wiring, paths, turns, layers, looks, fixings, 40.0, "ru")
    assert panel.width > view.size.x / 40 and panel.height > view.size.y / 40
    doc = new_document()
    psp = doc.layouts.new("t")
    panel.draw(psp, Vec(0, 0))
    entities = list(psp)
    # The view is one object (the viewer pages it with the walls), each scale value with its
    # leaders and spots another: hovering it lights what it measures
    ids = {object_id(e) for e in entities}
    assert ("elevation", "r.ceiling") in ids
    dims = {i for i in ids if i is not None and i[0] == "dim"}
    assert dims and all(i[1].startswith("r.ceiling.") for i in dims)
    # each line's lanes are an object of their own: its row in the side panel lights it
    lanes = {i for i in ids if i is not None and i[0] == "lane"}
    assert lanes == {("lane", f"r.ceiling.{rid}") for rid in view.runs}
    # so is each box with its label: a click shows its hint with the box scheme
    boxes = {i for i in ids if i is not None and i[0] == "vbox"}
    assert view.boxes and boxes == {("vbox", f"r.ceiling.{b.id}") for b in view.boxes}
    assert ids <= {("elevation", "r.ceiling"), *dims, *lanes, *boxes}
    # Layers the viewer switches: the room, the cables by purpose, the fixings
    drawn = {e.dxf.layer for e in entities}
    assert {E_ELEV.name, M_FIX.name} <= drawn and drawn & set(layers.values())
    texts = [e.dxf.text for e in psp.query("TEXT")]
    assert any("потолок" in t and "М 1:40" in t for t in texts)
    for e in psp.query("LINE"):
        for p in (e.dxf.start, e.dxf.end):
            assert -1 <= p.x <= panel.width + 1 and -panel.height - 1 <= p.y <= 1
    # The cables as on the wiring sheet (2026-12-10): in the wiring ink, each with its weight and
    # pattern; the line ends solid whatever the layer
    cables = [e for e in psp.query("LWPOLYLINE") if e.dxf.layer in set(layers.values())]
    assert cables and {e.dxf.true_color for e in cables} == {WIRE_INK}
    by_run = {object_id(e)[1].rsplit(".", 1)[1]: e for e in cables}  # type: ignore[index]
    for rid, e in by_run.items():
        assert (e.dxf.linetype, e.dxf.lineweight) == (looks[rid].linetype, looks[rid].lineweight)
    ends = [e for e in psp.query("CIRCLE") if e.dxf.layer in set(layers.values())]
    assert ends and all(e.dxf.linetype == "Continuous" for e in ends)
    # the end labels ("↓5 · QF1") on the line's cable layer too, in the wiring ink: the viewer
    # recolours W-CABLE-* for its theme
    labels = [t for t in psp.query("TEXT") if "QF" in t.dxf.text]
    assert labels and all(t.dxf.layer.startswith("W-CABLE-") for t in labels)
    assert {t.dxf.true_color for t in labels} == {WIRE_INK}
    # Boxes: the outline and the label in the wiring ink, not red
    square = [e for e in psp.query("LWPOLYLINE") if (object_id(e) or ("",))[0] == "vbox"]
    assert square and all(e.dxf.true_color == WIRE_INK and e.dxf.lineweight == 35 for e in square)
    assert all((object_id(e) or ("", ""))[0] == "lane" for e in cables)
