"""Junction box card: the cable in and the cables out, in the order the viewer draws them, the
joints by core (wires); the joints card of a flush box (splice_card)."""

from __future__ import annotations

import json
from dataclasses import replace

from floorplan_engine.electrical.anchors import Anchor
from floorplan_engine.electrical.box_joints import box_joints
from floorplan_engine.electrical.point_numbers import number_points
from floorplan_engine.electrical.splices import back_box_joints
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
from floorplan_engine.epd.box_card import box_card, box_places, splice_card
from floorplan_engine.epd.objects import describe_objects
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import Electrical, ElectricalPoint, PointType
from floorplan_engine.model.wall_names import wall_names
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan, room_wiring, wall_point

RECT = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
PATH = (Vec(0, 0), Vec(1000, 0))


def _box(n: int) -> JunctionBox:
    return JunctionBox(f"box_{n}", f"К{n}", "r", "QF1", Anchor(Vec(0, 0), None, None, 0.0))


def _run(rid: str, source: str, target: str, plan_mm: float = 1000.0) -> Run:
    return Run(rid, "QF1", "3x1.5", False, source, target, PATH, plan_mm, 0.0, 0.0, 0.0)


def _point(pid: str, kind: str) -> ElectricalPoint:
    return ElectricalPoint.model_validate(
        {"id": pid, "room": "r", "type": kind, "wall": "w1", "offset": 500, "height": 300,
         "group": "QF1"}
    )  # fmt: skip


def test_box_card_cable_in_and_out_boxes_then_points_by_number() -> None:
    boxes = (_box(1), _box(2), _box(10))
    runs = (
        _run("wire_1", "board", "box_1", 3940.0),  # 3.94 m → 3.9
        _run("wire_2", "box_1", "p_late"),
        _run("wire_3", "box_1", "box_10"),
        _run("wire_4", "box_1", "p_early", 1550.0),
        _run("wire_5", "box_1", "box_2"),
    )
    wiring = Wiring(2700.0, False, boxes, runs)
    points = {"p_late": _point("p_late", "switch"), "p_early": _point("p_early", "socket")}
    numbers = {"p_late": 7, "p_early": 3}
    names = {"board": "ЩР", "box_2": "К2", "box_10": "К10", "p_late": "Вимикач, Коридор"}
    card = box_card(boxes[0], wiring, numbers, points, lambda e: names.get(e, e))
    assert card["label"] == "К1" and card["size"] == "100×100"
    assert card["mm"] == [100, 100] and "round" not in card
    assert card["in"] == {
        "key": "wire:wire_1",
        "from": "ЩР",
        "from_key": "board",
        "group": "QF1",
        "mark": "3x1.5",
        "length_m": 3.9,
    }
    out = card["out"]
    assert isinstance(out, list)
    assert [c["to_key"] for c in out] == [
        "box:box_2",
        "box:box_10",
        "point:p_early",
        "point:p_late",
    ]
    assert [c["kind"] for c in out] == ["box", "box", "point", "point"]
    assert [c["number"] for c in out] == [None, None, 3, 7]
    assert [c["point_type"] for c in out] == [None, None, "socket", PointType.SWITCH.value]
    assert out[3] == {
        "key": "wire:wire_2",
        "to": "Вимикач, Коридор",
        "to_key": "point:p_late",
        "kind": "point",
        "point_type": "switch",
        "number": 7,
        "group": "QF1",
        "mark": "3x1.5",
        "length_m": 1.0,
    }
    assert out[2]["length_m"] == 1.6  # 1.55 m, rounded to 0.1


def test_box_card_fed_by_another_box_and_box_without_feed() -> None:
    boxes = (_box(1), _box(2))
    wiring = Wiring(2700.0, False, boxes, (_run("wire_1", "box_1", "box_2"),))
    card = box_card(boxes[1], wiring, {}, {}, lambda e: {"box_1": "К1"}[e])
    cable_in = card["in"]
    assert isinstance(cable_in, dict)
    assert cable_in["from"] == "К1" and cable_in["from_key"] == "box:box_1"
    assert card["out"] == []
    first = box_card(boxes[0], wiring, {}, {}, lambda e: {"box_2": "К2"}[e])
    assert first["in"] is None


def test_box_object_card_carries_box_in_its_epd_json() -> None:
    """End to end: the box:<id> card of a model has "box" next to its rows and brief."""
    plan = make_plan(RECT, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(
        {
            "points": [
                {"id": "s1", "room": "r", "type": "socket", "wall": "w3", "offset": 500,
                 "height": 300, "group": "QF2"},
                {"id": "s2", "room": "r", "type": "socket", "wall": "w3", "offset": 1500,
                 "height": 300, "group": "QF2"},
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
        }
    )  # fmt: skip
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None and wiring.boxes
    cards = describe_objects(plan, contours, elec, wiring)
    b = wiring.boxes[0]
    data = json.loads(json.dumps(cards[f"box:{b.id}"].as_dict(), ensure_ascii=False))
    assert data["rows"] and data["brief"]  # the rows stay
    box = data["box"]
    assert box["label"] == b.label
    assert box["in"]["from"] == "ЩР" and box["in"]["from_key"] == "board"
    assert box["in"]["key"] == f"wire:{next(r.id for r in wiring.runs if r.target == b.id)}"
    out = box["out"]
    assert {c["to_key"] for c in out} == {"point:s1", "point:s2"}
    assert [c["number"] for c in out] == sorted(c["number"] for c in out)
    assert all(c["to"] == "Розетка с заземлением, Комната" for c in out)
    assert all(c["point_type"] == "socket" and c["kind"] == "point" for c in out)
    # Where it stands: from the walls as on the rough-in sheet, the room outline from that origin
    place = box["place"]
    assert place["room"] == "Комната" and place["surface"] == "ceiling" and place["wall"] is None
    assert (place["x"], place["y"]) == (round(b.anchor.pos.x), round(b.anchor.pos.y))
    assert place["x_from"] and place["y_from"]
    assert sorted(map(tuple, place["outline"])) == [(0, 0), (0, 3000), (4000, 0), (4000, 3000)]
    assert place["side"] > 0
    # other cards have no "box"
    assert "box" not in cards["point:s1"].as_dict()


def test_box_places_box_on_a_wall_names_its_wall() -> None:
    """A box on a wall: surface "wall" and the wall code; its centre stands off the wall by half
    the side, as on the sheets."""
    plan = make_plan(RECT)
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(
        {"points": [{"id": "s1", "room": "r", "type": "socket", "wall": "w3", "offset": 500,
                     "height": 300, "group": "QF2"},
                    {"id": "s2", "room": "r", "type": "socket", "wall": "w3", "offset": 1500,
                     "height": 300, "group": "QF2"}],
         "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700}}
    )  # fmt: skip
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None and wiring.boxes
    seg = contours["r"].segments[0]
    mid = seg.point_at(seg.length / 2)
    on_wall = Anchor(mid, seg.outward * -1, seg.direction, 0.0)
    wiring = replace(wiring, boxes=(replace(wiring.boxes[0], anchor=on_wall),))
    place = box_places(plan, contours, elec, wiring)[wiring.boxes[0].id]
    codes = wall_names(plan, contours)
    assert place["surface"] == "wall" and place["wall"] == codes[("r", seg.id)].code
    assert isinstance(place["side"], int) and place["side"] > 0


def _chain() -> list[dict[str, object]]:
    """Light in a chain: panel → k2 → k1 → l1 (k2 feeds k1 from its flush box)."""
    return [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000], "group": "QF1"},
        wall_point("k1", "switch", 500, 900, "QF1"),
        wall_point("k2", "switch", 2500, 900, "QF1"),
    ]


def test_splice_card_cables_and_joints_of_a_feeding_switch() -> None:
    """A switch of a light chain that feeds another one (decision 2026-11-25): the method, the
    deep box, the cable in and out as in the box card, one device; L joins in, the device and
    the feed on (413), N and PE in and out (412); with crimps — one sleeve per conductor."""
    wiring, elec = room_wiring(_chain(), light_wiring="chain")
    fb = back_box_joints(wiring, elec)["k2"]
    points = {p.id: p for p in elec.points}
    numbers = {p.id: k for k, p in enumerate(elec.points, 1)}
    card = splice_card(fb, "wago", wiring, numbers, points, lambda e: f"name {e}")
    feed = next(r for r in wiring.runs if r.target == "k2")
    out = next(r for r in wiring.runs if r.source == "k2")
    assert card["method"] == "wago" and card["deep_mm"] == 60 and card["devices"] == 1
    assert card["in"] == {
        "key": f"wire:{feed.id}",
        "from": "name board",
        "from_key": "board",
        "group": "QF1",
        "mark": feed.mark,
        "length_m": round(feed.length_mm / 1000, 1),
    }
    assert [o["key"] for o in card["out"]] == [f"wire:{out.id}"]  # type: ignore[attr-defined]
    assert card["out"][0]["to_key"] == "point:k1"  # type: ignore[index]
    wire = f"wire:{out.id}"
    assert card["joints"] == [
        {"conductor": "L", "wires": 3, "out": [wire], "taps": 1, "clamps": ["413"], "sleeves": 0},
        {"conductor": "N", "wires": 2, "out": [wire], "taps": 0, "clamps": ["412"], "sleeves": 0},
        {"conductor": "PE", "wires": 2, "out": [wire], "taps": 0, "clamps": ["412"], "sleeves": 0},
    ]
    crimp = splice_card(fb, "crimp", wiring, numbers, points, str)
    assert all(j["clamps"] == [] and j["sleeves"] == 1 for j in crimp["joints"])  # type: ignore[attr-defined]


def test_point_card_carries_splice_and_its_row() -> None:
    """End to end: the point:<id> card of a joined flush box has the row "Соединение" and the
    splice key, method from describe_objects (the studio setting); a point without a joint —
    neither; sockets of a loop never have one."""
    sockets = [wall_point(f"s{k}", "socket", 300 + 900 * k, 300, "QF2") for k in range(3)]
    wiring, elec = room_wiring([*_chain(), *sockets], light_wiring="chain", distribution="loop")
    plan = make_plan(RECT, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    joints = back_box_joints(wiring, elec)
    assert set(joints) == {"k1", "k2"}
    cards = describe_objects(plan, contours, elec, wiring, splice="crimp")
    for p in elec.points:
        data = json.loads(json.dumps(cards[f"point:{p.id}"].as_dict(), ensure_ascii=False))
        rows = dict(data["rows"])
        if p.id in joints:
            assert data["splice"]["method"] == "crimp"
            n = len(joints[p.id].joints)
            assert rows["Соединение"] == f"гильзы ×{n}, глуб. ≥60"
        else:
            assert "splice" not in data and "Соединение" not in rows


def test_box_card_every_box_is_square_cornered() -> None:
    """Every box is square-cornered (decision 2026-11-28): the small one is 80×80, 150×110 keeps
    its proportions."""
    wiring = Wiring(2700.0, False, (), ())
    small = replace(_box(1), size="80")
    wide = replace(_box(2), size="150x110")
    card = box_card(small, wiring, {}, {}, lambda e: e)
    assert card["mm"] == [80, 80] and card["size"] == "80×80" and "round" not in card
    card = box_card(wide, wiring, {}, {}, lambda e: e)
    assert card["mm"] == [150, 110]


def test_box_card_wires_by_core_in_its_epd_json() -> None:
    """The box card carries "wires" (box_joints, decision 2026-11-28): cores by cable key, joints
    L, N, PE, SW with the switch key and the assumption, spare cores and warnings; a box without
    the calculation — null; the first test's box with no wires argument — null."""
    plan = make_plan(RECT, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(
        {
            "points": [
                {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000],
                 "group": "QF1"},
                wall_point("k1", "switch", 2500, 900, "QF1", controls=["l1"]),
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
        }
    )  # fmt: skip
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None and len(wiring.boxes) == 1
    b = wiring.boxes[0]
    data = json.loads(
        json.dumps(describe_objects(plan, contours, elec, wiring)[f"box:{b.id}"].as_dict())
    )
    numbers = number_points(plan, elec)
    out = {c["to_key"]: c for c in data["box"]["out"]}
    assert out["point:k1"]["to"] == "Выключатель, Комната"
    wires = data["box"]["wires"]
    key = {r.target: f"wire:{r.id}" for r in wiring.runs}
    assert wires["cores"][key["k1"]] == [
        {"color": "brown", "role": "L"},
        {"color": "blue", "role": "SW", "key": 1, "remark": "brown"},
        {"color": "yellow_green", "role": "PE"},
    ]
    assert wires["cores"][key[b.id]][1] == {"color": "blue", "role": "N"}
    assert [j["role"] for j in wires["joints"]] == ["L", "N", "PE", "SW"]
    assert wires["joints"][0] == {
        "role": "L",
        "ends": [{"cable": key[b.id], "color": "brown"}, {"cable": key["k1"], "color": "brown"}],
    }
    assert wires["joints"][3] == {
        "role": "SW",
        "key": 1,
        "switch": "point:k1",
        "assumed": False,
        "label": "Выключатель, Комната",  # as out[].to
        "number": numbers["k1"],
        "ends": [{"cable": key["k1"], "color": "blue"}, {"cable": key["l1"], "color": "brown"}],
    }
    assert wires["spare"] == [] and wires["warnings"] == []
    assert box_card(b, wiring, {}, {}, str)["wires"] is None  # no calculation given


def test_box_card_wires_spare_and_warnings() -> None:
    """A light with no switch: its brown and the phase in are spare, the warning names the light."""
    wiring, elec = room_wiring(
        [{"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000], "group": "QF1"}]
    )
    b = wiring.boxes[0]
    wires = box_card(b, wiring, {}, {}, str, box_joints(wiring, elec)[b.id])["wires"]
    assert isinstance(wires, dict)
    assert wires["warnings"] == [{"code": "unswitched", "point": "point:l1", "label": "l1"}]
    named = box_card(
        b, wiring, {"l1": 4}, {}, lambda e: "Світильник", box_joints(wiring, elec)[b.id]
    )
    assert named["wires"]["warnings"][0]["number"] == 4  # type: ignore[index]
    assert {e["color"] for e in wires["spare"]} == {"brown"} and len(wires["spare"]) == 2


def test_box_wires_of_a_cross_switch_set_number_the_cables_of_a_line() -> None:
    """Decision 2026-12-18: lines of two 2x1.5 to pass and cross switches — their cores and ends
    carry "part" (the cable of the line, from 1); the travellers T1' / T2' go to B through the
    cross switch; a line of one cable has no "part"."""
    points = [
        {"id": "l1", "room": "r", "type": "downlight", "ceiling": [1500, 2000], "group": "QF1"},
        wall_point("a", "pass_switch", 2500, 900, "QF1", controls=["l1"]),
        wall_point("c", "cross_switch", 1800, 900, "QF1", controls=["l1"]),
        wall_point("b", "pass_switch", 600, 900, "QF1", controls=["l1"]),
    ]
    wiring, elec = room_wiring(points)
    (b,) = wiring.boxes
    by_id = {p.id: p for p in elec.points}
    card = box_card(b, wiring, {}, by_id, lambda e: e, box_joints(wiring, elec)[b.id])
    wires = card["wires"]
    assert isinstance(wires, dict)
    run = {r.target: f"wire:{r.id}" for r in wiring.runs}
    cross = wires["cores"][run["c"]]
    assert [(c["role"], c["part"]) for c in cross] == [("T1", 1), ("T2", 1), ("T1'", 2), ("T2'", 2)]
    assert all("part" not in c for c in wires["cores"][run["l1"]])
    t1b = next(j for j in wires["joints"] if j["role"] == "T1'")
    assert t1b["switch"] == "point:a"
    assert {"cable": run["b"], "color": "brown", "part": 2} in t1b["ends"]
