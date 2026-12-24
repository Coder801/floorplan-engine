"""Ceiling view on the "Elevations" sheets (drawing/ceilings.py) with its fixing rows
(drawing/ceiling_rows.py), line marks and bundle leaders (drawing/ceiling_marks.py) and its
legend (drawing/ceiling_legend.py) on a synthetic room."""

from __future__ import annotations

from typing import Any

from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString
from shapely.geometry import box as shape_box

from floorplan_engine.drawing.ceiling_room import Pen
from floorplan_engine.drawing.ceiling_rows import MARK_INK
from floorplan_engine.drawing.ceilings import _place, ceiling_panel
from floorplan_engine.drawing.clashes import Clash, hit, view_clashes
from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import E_ELEV, M_FIX, WIRE_INK, new_document
from floorplan_engine.drawing.mounting import lane_turns
from floorplan_engine.drawing.views import ElevationPanel
from floorplan_engine.drawing.wire_style import ceiling_looks
from floorplan_engine.drawing.wiring import cable_layer, lay_out
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.electrical.ceiling_parts import part_drops, part_rows, split_view
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.colors import group_families
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
from floorplan_engine.electrical.panel import line_classes
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import Vec, room_geometries
from floorplan_engine.model.schema import Electrical
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_ceilings import DOOR, WALLS, _elec, _points


def _drawn(
    elec: Electrical | None = None,
    scale: float = 40.0,
    cut: tuple[str, list[float], int] | None = None,
) -> tuple[Any, RoughIn, dict[str, str], dict[str, Any], ElevationPanel, Paperspace]:
    """The first ceiling view of the WALLS room drawn at 1:scale (with cut — axis, cut lines,
    part index — its part, ceiling_parts.split_view): the view, the fixing rows, the cable layers
    and looks, the panel, the sheet."""
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    elec = elec if elec is not None else _elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    view = ceiling_views(plan, contours, elec, wiring)[0]
    paths, bundles = lay_out(wiring)
    turns = lane_turns(wiring, paths, elec.conduit_level)
    rough = fixing_layout(plan, contours, elec, wiring)
    classes = line_classes(plan, elec)
    layers = {r.id: cable_layer(r, classes) for r in wiring.runs}
    looks: dict[str, Any] = dict(ceiling_looks(wiring.runs, group_families(elec)))
    rows = rough.room_rows(view.room, view.plane)
    drops = rough.view_drops(view)
    if cut is not None:
        axis, at, k = cut
        view = split_view(view, wiring, axis, at)[k]
        rows, drops = part_rows(rows, view), part_drops(drops, view)
    rooms = room_geometries(plan, contours)
    panel = ceiling_panel(
        view, wiring, paths, turns, layers, looks, rows, drops, scale, "ru", bundles, rooms
    )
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


def test_fixing_rows_are_pale_marks_without_labels() -> None:
    """On the view a row is its dashed axis and a filled square per pad
    spot, pale; no row number "Р3", no "×2"; the only text of a row is its step on the line,
    "шаг 500", part of the row (no rows table beside the view)."""
    _, rough, _, _, _, psp = _drawn(scale=25.0)
    row_texts = [e for e in psp.query("TEXT") if (object_id(e) or ("",))[0] in ("frow", "fix")]
    assert row_texts and all(object_id(e)[0] == "frow" for e in row_texts)  # type: ignore[index]
    assert all(e.dxf.text.startswith("шаг ") for e in row_texts)
    assert not any(e.dxf.text.startswith(("Р", "×")) for e in psp.query("TEXT"))
    pads = [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "fix"]
    assert len(pads) == sum(len(r.spots) for r in rough.rows)
    assert {e.dxf.true_color for e in pads} == {MARK_INK}
    axes = [e for e in psp.query("LINE") if (object_id(e) or ("",))[0] == "frow"]
    assert axes and all(e.dxf.layer == M_FIX.name for e in axes)
    # the axes under the cables: over a single cable they cut it into dashes
    order = list(psp)
    cables = [k for k, e in enumerate(order) if (object_id(e) or ("",))[0] == "lane"]
    rows = [
        k
        for k, e in enumerate(order)
        if (object_id(e) or ("",))[0] == "frow" and e.dxftype() == "LINE"
    ]
    assert max(rows) < min(cables)
    drops = [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "clamp"]
    assert len(drops) == len(rough.drops)


def test_conduit_clips_are_rings() -> None:
    """In conduit on the ceiling a spot is a ring (a clip), not a filled square."""
    _, rough, _, _, _, psp = _drawn(_elec(_points(), conduit="ceiling"))
    rings = [e for e in psp.query("CIRCLE") if (object_id(e) or ("",))[0] == "fix"]
    assert rings and len(rings) == sum(len(r.spots) for r in rough.rows)
    assert not [e for e in psp.query("HATCH") if (object_id(e) or ("",))[0] == "fix"]


def _boxes_overlap(psp: Paperspace, clash: Clash) -> bool:
    """A box label on the square of another box that its own square overlaps (crowded at 1:100:
    the squares are the same size on the sheet whatever the scale, so close boxes overlap, and
    no label fits off the neighbour)."""
    if not clash.other.startswith("vbox:"):
        return False
    squares = {
        e.dxf.text: (e.dxf.insert.x, e.dxf.insert.y)
        for e in psp.query("TEXT")
        if (object_id(e) or ("",))[0] == "vbox"
    }
    if clash.text not in squares:
        return False
    other = next(
        (e.dxf.insert.x, e.dxf.insert.y)
        for e in psp.query("TEXT")
        if object_id(e) == tuple(clash.other.split(":", 1))
    )
    x, y = squares[clash.text]
    return bool(abs(x - other[0]) < BOX_SIZE_MM and abs(y - other[1]) < BOX_SIZE_MM)


def test_labels_never_clash_and_radii_go_only_where_free() -> None:
    """No text of the view lies on another text, a box, a line end or a
    fixing mark (drawing/clashes.py), at the set's scale and crowded at 1:100; a turn radius is
    signed only where it is free, so crowded there are fewer of them; the box labels go over every
    white square, not under the next box, and the scales under them."""
    for scale in (40.0, 100.0):
        _, _, _, _, _, psp = _drawn(scale=scale)
        assert [c for c in view_clashes(psp) if not _boxes_overlap(psp, c)] == [], scale
    radii = {
        scale: [e for e in _drawn(scale=scale)[5].query("TEXT") if e.dxf.text.startswith("R")]
        for scale in (40.0, 100.0)
    }
    assert len(radii[100.0]) <= len(radii[40.0])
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
    pen = Pen(psp, Vec(0, 0), 0.0, 0.0, 1.0)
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
    pen = Pen(psp, Vec(0, 0), 0.0, 0.0, 1.0)
    c = Vec(50.0, 50.0)
    taken: list[tuple[float, float, float, float]] = []
    assert _place("↓67 · QF8", c, 0.7, taken, pen, LineString([(0, 0), (1, 1)]), (0, 0, 51, 100))
    assert taken[-1][2] <= 51


def test_room_has_walls_with_thickness_and_the_door() -> None:
    """The walls are filled light as on the plan, the door is cut in them
    with its leaf and swing; the wall codes are larger than the labels and do not overlap; the
    heading is larger still."""
    from floorplan_engine.drawing.ceiling_room import CODE_MM, LABEL_MM, WALL_FILL
    from floorplan_engine.drawing.ceilings import TITLE_MM

    view, _, _, _, _, psp = _drawn(scale=25.0)
    fills = [
        e
        for e in psp.query("HATCH")
        if object_id(e) == ("elevation", "r.ceiling") and e.dxf.true_color == WALL_FILL
    ]
    assert len(fills) == 1
    swing = [
        e
        for e in psp.query("LWPOLYLINE")
        if isinstance(e, LWPolyline)
        and object_id(e) == ("elevation", "r.ceiling")
        and len(e) > 10
        and not e.closed
    ]
    assert swing  # the door arc: a polyline of many pieces
    texts = {e.dxf.text: e for e in psp.query("TEXT")}
    assert {w.code for w in view.walls} <= set(texts)
    assert all(texts[w.code].dxf.height == CODE_MM for w in view.walls)
    title = next(e for e in psp.query("TEXT") if "План прокладки кабелей" in e.dxf.text)
    assert title.dxf.height == TITLE_MM > CODE_MM > LABEL_MM
    labels = [e for e in psp.query("TEXT") if e.dxf.text.startswith(("QF", "↓"))]
    assert labels and all(e.dxf.height >= LABEL_MM for e in labels)


def test_usual_radius_goes_to_the_notes_not_the_drawing() -> None:
    """A single cable's turn at the usual radius of the view is not signed; a bundle turn and a
    single turn off the usual one are."""
    from floorplan_engine.drawing.ceilings import _signed
    from floorplan_engine.drawing.mounting import Bend

    inner = shape_box(0, 0, 1000, 1000)
    single = Bend(Vec(500, 500), Vec(1, 0), ("a",), (70.0,))
    bundle = Bend(Vec(500, 500), Vec(1, 0), ("a", "b"), (70.0, 82.0))
    outside = Bend(Vec(2000, 500), Vec(1, 0), ("a", "b"), (70.0, 82.0))
    assert not _signed(single, inner, 70.0)
    assert _signed(single, inner, 115.0)
    assert _signed(bundle, inner, 70.0)
    assert not _signed(outside, inner, 70.0)


def test_end_label_names_the_group_only_without_a_mark() -> None:
    """The point numbers by the end; the group too only if a line of the end has no mark."""
    from floorplan_engine.drawing.ceilings import _end_label
    from floorplan_engine.electrical.ceilings import CeilingEnd

    drop = CeilingEnd("drop", Vec(0, 0), (5, 6, 7), ("QF1",), ("w",))
    assert _end_label(drop, groups=False) == "↓5–7"
    assert _end_label(drop) == "↓5–7 · QF1"
    board = CeilingEnd("board", Vec(0, 0), (), ("ЩР",), ("w",))
    assert _end_label(board, groups=False) == "ЩР"


def test_a_part_draws_its_piece_its_cut_lines_and_where_the_room_goes_on() -> None:
    """A part of the view (ceiling_parts.split_view): the heading names the part and, under it,
    the cut line and the tab the room goes on in; the cut line is drawn across the room with
    its letter at both ends; the cables stay in the part's window; no label clash."""
    from floorplan_engine.drawing.ceilings import CUT_MM, LW_CUT, part_tab

    whole = _drawn(scale=20.0)[4]
    view, _, layers, _, panel, psp = _drawn(scale=20.0, cut=("x", [2000.0], 0))
    assert view.part == 1 and view.cuts and view.window is not None
    texts = [e.dxf.text for e in psp.query("TEXT")]
    assert any("часть 1 из 2" in t and "М 1:20" in t for t in texts)
    assert f"Линия разреза А–А: продолжение на листе «{part_tab('ceiling', 2, 'ru')}»" in texts
    assert part_tab("ceiling", 2, "ru") == "Потолок, часть 2"
    letters = [e for e in psp.query("TEXT") if e.dxf.text == "А"]
    assert len(letters) == 2 and all(e.dxf.height == CUT_MM for e in letters)
    chain = [e for e in psp.query("LINE") if e.dxf.lineweight == LW_CUT]
    assert chain and len({round(e.dxf.start.x, 3) for e in chain}) == 1  # one line across
    assert panel.width < whole.width  # half the room
    # The cables of the part end at the cut: none goes right of the chain line
    cut_x = chain[0].dxf.start.x
    cables = [
        e
        for e in psp.query("LWPOLYLINE")
        if isinstance(e, LWPolyline) and e.dxf.layer in set(layers.values())
    ]
    assert cables and all(x <= cut_x + 1e-6 for e in cables for x, *_ in e.get_points())
    assert view_clashes(psp) == []
