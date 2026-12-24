"""What the viewer highlights on click: chains of keys on the plan, lighting and wiring sheets,
wall areas of the plan."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from floorplan_engine.epd.artifact import export_artifact
from floorplan_engine.epd.highlights import light_chains, plan_areas, plan_chains
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.sheets.document import build_project_document
from floorplan_engine.validation.plan import validate_plan
from tests.epd.test_objects import _model, _pt


def _two_rooms() -> Plan:
    """Rooms a and b share a partition with one door: a door in a, an opening in b."""

    def room(rid: str, x: float, inner: str, opening: dict[str, Any]) -> dict[str, Any]:
        walls = [
            {"id": f"w{k}", "length": 3000, **({"thickness": 100} if f"w{k}" == inner else {})}
            for k in range(1, 5)
        ]
        return {"id": rid, "name": rid, "origin": [x, 0], "walls": walls, "openings": [opening]}

    door = {"id": "a_door", "wall": "w3", "type": "door", "offset": 1000, "width": 800}
    gap = {"id": "b_gap", "wall": "w1", "type": "opening", "offset": 1200, "width": 800}
    return Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 200,
            "source": "text",
            "rooms": [room("a", 0, "w3", door), room("b", 3100, "w1", gap)],
        }
    )


def test_plan_chains_link_walls_openings_and_dimensions() -> None:
    plan = _two_rooms()
    _, contours = validate_plan(plan)
    chains = plan_chains(plan, contours)
    # A wall: its door, the opening on the other side and the dimensions of both sides
    wall = chains["wall:a.w3"]
    assert {"wall:a.w3", "wall:b.w1", "opening:a_door", "opening:b_gap"} <= set(wall)
    assert {"dimension:a.w3", "dimension:b.w1"} <= set(wall)
    assert chains["dimension:a.w3"] == wall  # a click on the dimension is the same
    assert len(wall) == len(set(wall))
    # An opening: both sides and their dimensions, without the rest of the wall
    assert set(chains["opening:b_gap"]) == {
        "opening:a_door",
        "opening:b_gap",
        "dimension:a.w3",
        "dimension:b.w1",
    }
    # An outer wall has nothing else
    assert chains["wall:a.w1"] == ["wall:a.w1", "dimension:a.w1"]
    # A room: all its walls with their dimensions
    room = chains["room:a"]
    assert {f"dimension:a.w{k}" for k in range(1, 5)} <= set(room)
    assert "dimension:b.w3" not in room


def test_plan_chains_take_the_other_side_of_a_partition_of_another_length() -> None:
    """A loggia behind a room: the partition is shorter on the loggia side and has other
    openings, so the sides do not mirror, but a click on either still shows both."""

    def room(rid: str, x: float, partition: int, side: float) -> dict[str, object]:
        lengths = [side, 3000, side, 3000]
        walls: list[dict[str, object]] = [
            {"id": f"w{n + 1}", "length": v} for n, v in enumerate(lengths)
        ]
        walls[partition - 1] |= {"thickness": 100}
        return {"id": rid, "name": rid, "origin": [x, 0], "walls": walls}

    plan = Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 200,
            "source": "text",
            "rooms": [room("a", 0, 3, 3000), room("b", 3100, 1, 2000)],
        }
    )
    _, contours = validate_plan(plan)
    chains = plan_chains(plan, contours)
    assert "wall:b.w1" in chains["wall:a.w3"]
    assert "wall:a.w3" in chains["wall:b.w1"]
    assert "wall:b.w1" not in chains["wall:a.w1"]


def _pylon_room() -> Plan:
    """A room with a pylon in the corner: the thick wall w1 covers the short top of the pylon w2."""
    walls = [
        {"id": "w1", "length": 1175, "thickness": 590, "turn": 270},
        {"id": "w2", "length": 430, "thickness": 160},
        {"id": "w3", "length": 934, "thickness": 160},
        {"id": "w4", "length": 2109, "thickness": 160},
        {"id": "w5", "length": 2109},
        {"id": "w6", "length": 1679},
    ]
    return Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 350,
            "source": "text",
            "rooms": [{"id": "r", "name": "r", "origin": [0, 0], "walls": walls}],
        }
    )


def test_wall_covered_by_its_neighbour_selects_with_it() -> None:
    plan = _pylon_room()
    _, contours = validate_plan(plan)
    areas = plan_areas(plan, contours)
    assert "wall:r.w2" not in areas and "wall:r.w1" in areas  # no hatching of its own
    chains = plan_chains(plan, contours)
    # The covering wall carries the dimension of the covered one, and the other way round
    assert "dimension:r.w2" in chains["wall:r.w1"]
    assert chains["dimension:r.w2"] == chains["wall:r.w1"]
    assert "dimension:r.w2" not in chains["wall:r.w5"]


def test_plan_page_gets_wall_areas_in_sheet_mm(tmp_path: Path) -> None:
    plan = _two_rooms()
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours)
    areas = {"wall:a.w1": [[(0.0, 0.0), (1000.0, 0.0), (1000.0, 1000.0)]], "wall:none": []}
    epd = export_artifact(doc, plan, tmp_path / "p.epd", plan_areas=areas)
    with zipfile.ZipFile(epd) as zf:
        page = json.loads(zf.read("pages/01.json"))
    k, tx, ty = page["model"]
    assert list(page["areas"]) == ["wall:a.w1"]  # only what is drawn
    assert page["areas"]["wall:a.w1"][0][1] == [round(k * 1000 + tx, 2), round(ty, 2)]


def test_plan_sheet_gets_only_drawn_chains(tmp_path: Path) -> None:
    plan = _two_rooms()
    _, contours = validate_plan(plan)
    doc = build_project_document(plan, contours)
    chains = {**plan_chains(plan, contours), "wall:a.w1": ["wall:a.w1", "dimension:nowhere"]}
    epd = export_artifact(doc, plan, tmp_path / "p.epd", plan_chains=chains)
    with zipfile.ZipFile(epd) as zf:
        pages = [json.loads(zf.read(n)) for n in zf.namelist() if n.startswith("pages/")]
    page = next(p for p in pages if p.get("stage") == "plan")
    assert page["chains"]["wall:a.w1"] == ["wall:a.w1"]
    # The opening side of the door and the second dimension are not drawn: only what is on the page;
    # neither is the far side of the partition (b.w1): the partition is drawn once, as a.w3, and
    # wall codes are not on the plan
    assert page["chains"]["wall:a.w3"] == ["wall:a.w3", "dimension:a.w3", "opening:a_door"]
    assert all("chains" not in p for p in pages if p.get("stage") != "plan")


def test_line_chains_select_whole_line() -> None:
    from floorplan_engine.epd.highlights import line_chains

    _, _, _, wiring = _model()
    chains = line_chains(wiring)
    via_box = next(r for r in wiring.runs if r.source.startswith("box_"))
    feed = next(r for r in wiring.runs if r.target == via_box.source)
    chain = chains[f"point:{via_box.target}"]
    assert chain == chains[f"wire:{via_box.id}"]  # a click on a point and on its line is the same
    assert f"wire:{feed.id}" in chain and f"box:{via_box.source}" in chain
    direct = next(r for r in wiring.runs if r.source == "board" and not r.target.startswith("box_"))
    assert chains[f"point:{direct.target}"] == [f"wire:{direct.id}", f"point:{direct.target}"]


def test_line_chains_daisy_chain_lights_way_up_only() -> None:
    from floorplan_engine.electrical.wiring_model import Run, Wiring
    from floorplan_engine.epd.highlights import line_chains
    from floorplan_engine.model.geometry import Vec

    def run(rid: str, source: str, target: str) -> Run:
        return Run(rid, "QF1", "3x2.5", False, source, target, (Vec(0, 0), Vec(1, 0)), 1, 0, 0, 0)

    wiring = Wiring(
        2700, False, (), (run("w1", "board", "a"), run("w2", "a", "b"), run("w3", "b", "c")),
        (), (), (), None, frozenset(), (),
    )  # fmt: skip
    chains = line_chains(wiring)
    assert set(chains["wire:w1"]) == {"wire:w1", "point:a"}
    assert set(chains["point:b"]) == {"wire:w2", "point:b", "point:a", "wire:w1"}
    assert set(chains["wire:w3"]) == {
        "wire:w3", "point:c", "wire:w2", "point:b", "wire:w1", "point:a",
    }  # fmt: skip


def test_line_chains_way_to_panel_without_branches() -> None:
    from floorplan_engine.electrical.anchors import Anchor
    from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
    from floorplan_engine.epd.highlights import line_chains
    from floorplan_engine.model.geometry import Vec

    def run(rid: str, source: str, target: str) -> Run:
        return Run(rid, "QF1", "3x1.5", False, source, target, (Vec(0, 0), Vec(1, 0)), 1, 0, 0, 0)

    def box(bid: str) -> JunctionBox:
        return JunctionBox(bid, bid, "r", "QF1", Anchor(Vec(0, 0), None, None, 0.0))

    # board → box_1 → box_2 → a → b → c, a → d (a branch of point a), box_1 → s (of box_1)
    runs = (
        run("w1", "board", "box_1"), run("w2", "box_1", "box_2"), run("w3", "box_2", "a"),
        run("w4", "a", "b"), run("w5", "b", "c"), run("w6", "box_1", "s"), run("w7", "a", "d"),
    )  # fmt: skip
    wiring = Wiring(
        2700, False, (box("box_1"), box("box_2")), runs, (), (), (), None, frozenset(), ()
    )
    chains = line_chains(wiring)
    way = {"wire:w1", "box:box_1", "wire:w2", "box:box_2", "wire:w3", "point:a"}
    for key in ("wire:w4", "point:b"):  # a click in the middle: up to the panel, nothing beyond
        assert chains[key][0] == "wire:w4"
        assert set(chains[key]) == way | {"wire:w4", "point:b"}
    assert set(chains["wire:w3"]) == way  # neither the branch a → d nor the chain a → b
    assert set(chains["wire:w6"]) == {"wire:w6", "point:s", "box:box_1", "wire:w1"}
    assert set(chains["box:box_2"]) == way  # the box: way up and its own lines
    assert set(chains["box:box_1"]) == {
        "box:box_1", "wire:w1", "wire:w2", "box:box_2", "wire:w6", "point:s",
    }  # fmt: skip


def test_line_groups_hold_group_lines_boxes_points() -> None:
    from floorplan_engine.epd.highlights import line_groups

    _, _, _, wiring = _model()
    groups = line_groups(wiring)
    assert set(groups) == {r.group for r in wiring.runs}
    for r in wiring.runs:
        assert f"wire:{r.id}" in groups[r.group]
        assert not any(f"wire:{r.id}" in keys for g, keys in groups.items() if g != r.group)
    assert all(f"box:{b.id}" in groups[b.group] for b in wiring.boxes)


def test_light_chains_bundle_switches_that_share_a_light() -> None:
    def ceiling(pid: str, x: float) -> dict[str, Any]:
        return {"id": pid, "room": "r", "type": "downlight", "ceiling": [x, 1500], "group": "QF1"}

    elec = Electrical.model_validate(
        {
            "points": [
                _pt("sw1", "pass_switch", 500, "QF1", height=900, controls=["d1", "d2"]),
                _pt("sw2", "pass_switch", 2500, "QF1", height=900, controls=["d1", "d2"]),
                _pt("sw3", "switch", 1500, "QF1", height=900, controls=["d3"]),
                ceiling("d1", 800),
                ceiling("d2", 1600),
                ceiling("d3", 2400),
            ],
        }
    )
    chains = light_chains(elec, None)
    both = chains["point:sw1"]
    assert both == [
        "point:sw1", "point:sw2", "switch_link:sw1", "switch_link:sw2",
        "light_set:d1,d2", "point:d1", "point:d2",
    ]  # fmt: skip
    assert all(chains[k] == both for k in both)  # a click on any of them shows all of it
    assert chains["switch_link:sw3"] == ["point:sw3", "switch_link:sw3", "point:d3"]


def test_a_strip_lights_its_switch_and_the_output_that_feeds_it() -> None:
    elec = Electrical.model_validate(
        {
            "points": [
                _pt("sw", "switch", 500, "QF1", height=900, controls=["o1"]),
                _pt("o1", "led_output", 1500, "QF1", height=2000),
            ],
            "led_strips": [{"id": "s1", "room": "r", "wall": "w3", "start": 0, "end": 1000}],
        }
    )
    chains = light_chains(elec, None)
    assert chains["led_strip:s1"] == ["point:sw", "switch_link:sw", "point:o1", "led_strip:s1"]


def test_line_chains_light_a_pass_and_its_lines() -> None:
    """A click on a cable pass lights the pass and every line through it."""
    from floorplan_engine.electrical.wiring_model import Hole, Run, Wiring
    from floorplan_engine.epd.highlights import line_chains
    from floorplan_engine.model.geometry import Vec

    def run(rid: str) -> Run:
        return Run(rid, "QF1", "3x1.5", False, "board", f"p_{rid}", (Vec(0, 0), Vec(1, 0)),
                   1.0, 0.0, 0.0, 0.0)  # fmt: skip

    hole = Hole("d1", 2, runs=("a", "b"))
    chains = line_chains(Wiring(2700.0, False, (), (run("a"), run("b"), run("c")), holes=(hole,)))
    assert chains["pass:d1:power"] == ["pass:d1:power", "wire:a", "wire:b"]
