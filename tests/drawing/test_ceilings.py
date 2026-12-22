"""Ceiling view on the "Elevations" sheets (drawing/ceilings.py) with its fixing rows
(drawing/ceiling_rows.py) on a synthetic room."""

from __future__ import annotations

from typing import Any

from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString

from floorplan_engine.drawing.ceilings import _Pen, _place, ceiling_panel
from floorplan_engine.drawing.clashes import hit, view_clashes
from floorplan_engine.drawing.elevations import ElevationPanel
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import E_ELEV, M_FIX, WIRE_INK, new_document
from floorplan_engine.drawing.mounting import lane_turns
from floorplan_engine.drawing.wire_style import run_looks
from floorplan_engine.drawing.wiring import cable_layer, lay_out
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def _drawn(
    elec: Electrical | None = None, scale: float = 40.0
) -> tuple[Any, RoughIn, dict[str, str], dict[str, Any], ElevationPanel, Paperspace]:
    """The first ceiling view of the WALLS room drawn at 1:scale: the view, the fixing rows, the
    cable layers and looks, the panel, the sheet."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = elec if elec is not None else _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    paths, _ = lay_out(wiring)
    turns = lane_turns(wiring, paths, elec.conduit_level)
    rough = fixing_layout(plan, contours, elec, wiring)
    classes = line_classes(plan, elec)
    layers = {r.id: cable_layer(r, classes) for r in wiring.runs}
    looks: dict[str, Any] = dict(run_looks(wiring.runs, group_families(elec)))
    rows = rough.room_rows(view.room, view.plane)
    drops = rough.view_drops(view)
    panel = ceiling_panel(view, wiring, paths, turns, layers, looks, rows, drops, scale, "ru")
    doc = new_document()
    psp = doc.layouts.new("t")
    panel.draw(psp, Vec(0, 0))
    return view, rough, layers, looks, panel, psp


def test_ceiling_is_one_elevation_object_with_layers() -> None:
    view, rough, layers, looks, panel, psp = _drawn()
    assert panel.width > view.size.x / 40 and panel.height > view.size.y / 40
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
    # and each fixing row, spot and wall drop (2026-12-22): hovering it shows its binding
    fixings = {
        *(tuple(r.key.split(":", 1)) for r in rough.rows),
        *(tuple(r.spot_key(s).split(":", 1)) for r in rough.rows for s in r.spots),
        *(tuple(d.key.split(":", 1)) for d in rough.drops),
    }
    assert rough.rows and rough.drops
    assert {i for i in ids if i is not None and i[0] in ("frow", "fix", "clamp")} == fixings
    assert ids <= {("elevation", "r.ceiling"), *dims, *lanes, *boxes, *fixings}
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


def _boxes(psp: Paperspace, kinds: tuple[str, ...]) -> list[tuple[str, tuple[float, ...]]]:
    """The texts of these object types with their boxes on the sheet, mm."""
    from floorplan_engine.drawing.layers import text_width

    out: list[tuple[str, tuple[float, ...]]] = []
    for e in psp.query("TEXT"):
        oid = object_id(e)
        if oid is None or oid[0] not in kinds:
            continue
        x, y = e.dxf.align_point.x, e.dxf.align_point.y
        w, h = text_width(e.dxf.text, e.dxf.height), e.dxf.height
        out.append((e.dxf.text, (x - w / 2, y - h / 2, x + w / 2, y + h / 2)))
    return out


def test_fixing_rows_are_marks_and_numbers_without_a_binding() -> None:
    """Decision 2026-12-22: on the view a row is its dashed axis, a filled square per pad spot and
    its number "Р3"; the binding is not on the drawing (it is in the table beside the view); no
    fixing stroke across the bundle any more. The labels do not overlap each other."""
    _, rough, _, _, _, psp = _drawn()
    numbers = [e.dxf.text for e in psp.query("TEXT") if (object_id(e) or ("",))[0] == "frow"]
    assert sorted(numbers) == sorted(r.label for r in rough.rows)
    assert not any("шаг" in e.dxf.text for e in psp.query("TEXT"))
    pads = [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "fix"]
    assert len(pads) == sum(len(r.spots) for r in rough.rows)
    axes = [e for e in psp.query("LINE") if (object_id(e) or ("",))[0] == "frow"]
    assert axes and all(e.dxf.layer == M_FIX.name for e in axes)
    drops = [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "clamp"]
    assert len(drops) == len(rough.drops)
    labels = _boxes(psp, ("frow", "fix"))
    for (sa, a), (sb, b) in ((p, q) for k, p in enumerate(labels) for q in labels[k + 1 :]):
        overlap = (
            a[0] < b[2] - 0.05 and b[0] < a[2] - 0.05 and a[1] < b[3] - 0.05 and b[1] < a[3] - 0.05
        )
        assert not overlap, (sa, sb)


def test_conduit_clips_are_rings() -> None:
    """In conduit on the ceiling a spot is a ring (a clip), not a filled square."""
    _, rough, _, _, _, psp = _drawn(_elec(_points(), conduit="ceiling"))
    rings = [e for e in psp.query("CIRCLE") if (object_id(e) or ("",))[0] == "fix"]
    assert rings and len(rings) == sum(len(r.spots) for r in rough.rows)
    assert not [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "fix"]


def test_labels_never_clash_and_radii_go_only_where_free() -> None:
    """Decision 2026-12-22: no text of the view lies on another text, a box, a line end or a
    fixing mark (drawing/clashes.py), at the set's scale and crowded at 1:100; a turn radius is
    signed only where it is free, so crowded there are fewer of them; the box labels go over every
    white square, not under the next box, and the scales under them."""
    for scale in (40.0, 100.0):
        _, _, _, _, _, psp = _drawn(scale=scale)
        assert view_clashes(psp) == [], scale
    radii = {
        scale: [e for e in _drawn(scale=scale)[5].query("TEXT") if e.dxf.text.startswith("R")]
        for scale in (40.0, 100.0)
    }
    assert radii[40.0] and len(radii[100.0]) <= len(radii[40.0])
    _, _, _, _, _, psp = _drawn()
    order = list(psp)
    squares = [
        k
        for k, e in enumerate(order)
        if (object_id(e) or ("",))[0] == "vbox" and e.dxftype() == "HATCH"
    ]
    labels = [
        k
        for k, e in enumerate(order)
        if (object_id(e) or ("",))[0] == "vbox" and e.dxftype() == "TEXT"
    ]
    assert squares and labels and max(squares) < min(labels)
    # the scales under the boxes: their dashes and spots do not cross a "К3"
    dims = [k for k, e in enumerate(order) if (object_id(e) or ("",))[0] == "dim"]
    assert dims and max(dims) < min(squares)


def test_end_label_goes_out_on_a_leader_or_not_at_all() -> None:
    """A line end label: beside its symbol if free; with the near places taken farther out on a
    thin leader; with nowhere free not drawn at all (never over another label)."""
    doc = new_document()
    psp = doc.layouts.new("t")
    pen = _Pen(psp, Vec(0, 0), 0.0, 0.0, 1.0)
    c = Vec(50.0, 50.0)
    assert _place("↓5 · QF1", c, 0.7, [], pen, LineString([(0, 0), (1, 1)]))
    assert len(psp.query("TEXT")) == 1 and not psp.query("LINE")
    near: list[tuple[float, float, float, float]] = [(c.x - 4, c.y - 4, c.x + 4, c.y + 4)]
    taken = [*near]
    assert _place("↓5 · QF1", c, 0.7, taken, pen, LineString([(0, 0), (1, 1)]))
    assert len(psp.query("TEXT")) == 2 and len(psp.query("LINE")) == 1  # the leader
    assert not any(hit(taken[-1], b) for b in near)
    crowded = [(-1e3, -1e3, 1e3, 1e3)]
    assert not _place("↓5 · QF1", c, 0.7, crowded, pen, LineString([(0, 0), (1, 1)]))
    assert len(psp.query("TEXT")) == 2 and crowded == [(-1e3, -1e3, 1e3, 1e3)]


def test_end_label_stays_on_the_room() -> None:
    """A line end by the wall: its label does not go out over the scales (out of the frame)."""
    doc = new_document()
    psp = doc.layouts.new("t")
    pen = _Pen(psp, Vec(0, 0), 0.0, 0.0, 1.0)
    c = Vec(50.0, 50.0)
    taken: list[tuple[float, float, float, float]] = []
    assert _place("↓67 · QF8", c, 0.7, taken, pen, LineString([(0, 0), (1, 1)]), (0, 0, 51, 100))
    assert taken[-1][2] <= 51
