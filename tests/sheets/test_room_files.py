"""Room files for the installer (sheets/room_files.py): a room with electrical gets its plan, its
ceiling and its walls as tabs; a room without gets nothing; the model has no plumbing."""

from __future__ import annotations

from typing import Any

from ezdxf.document import Drawing

from floorplan_engine.drawing.layers import A_SHEET, FLOOR_HEATING_LAYERS, PLUMBING_LAYERS
from floorplan_engine.drawing.titleblock import format_candidates
from floorplan_engine.electrical.colors import LOW_VOLTAGE
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.geometry import room_geometries
from floorplan_engine.model.scale import DEFAULT_SCALE, drawing_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.sheets.layout import SheetSpec
from floorplan_engine.sheets.room_files import (
    RoomTab,
    room_documents,
    room_electrical,
    room_files,
    room_line_kinds,
    wall_papers,
)
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_flat


def _point(pid: str, kind: str, wall: str, offset: float, height: float, group: str) -> Any:
    return {"id": pid, "room": "kitchen", "type": kind, "wall": wall, "offset": offset,
            "height": height, "group": group}  # fmt: skip


def flat_elec() -> Electrical:
    """Electrical in the kitchen only (make_flat): the panel, a light with its switch, sockets."""
    return Electrical.model_validate(
        {
            "points": [
                {"id": "l1", "room": "kitchen", "type": "downlight", "ceiling": [1500, 1250]}
                | {"group": "QF1"},
                _point("k1", "switch", "w3", 300, 900, "QF1"),
                _point("s1", "socket", "w2", 1500, 300, "QF2"),
                _point("s2", "socket", "w4", 1500, 300, "QF2"),
            ],
            "board": {"room": "kitchen", "wall": "w3", "offset": 1500, "height": 1700},
        }
    )


def _documents(plan: Plan, elec: Electrical) -> dict[str, tuple[list[str], set[str], Any]]:
    """Room → its tabs, the model layers in use and the plan viewport's centre."""
    _, contours = validate_plan(plan)
    out: dict[str, tuple[list[str], set[str], Any]] = {}
    with drawing_scale(DEFAULT_SCALE):
        wiring = box_wiring(plan, contours, elec)
        for room, doc in room_documents(plan, contours, elec, wiring):
            out[room] = (_tabs(doc), {e.dxf.layer for e in doc.modelspace()}, _centre(doc))
    return out


def _tabs(doc: Drawing) -> list[str]:
    return [layout.name for layout in doc.layouts if layout.name != "Model"]


def _centre(doc: Drawing) -> Any:
    [vp] = [v for v in doc.paperspace(_tabs(doc)[0]).query("VIEWPORT") if v.dxf.status != 1]
    return vp.dxf.view_center_point


def test_a_room_with_electrical_gets_its_plan_ceiling_and_walls() -> None:
    plan = make_flat()
    docs = _documents(plan, flat_elec())
    assert list(docs) == ["kitchen"]  # the bathroom has no electrical: no file
    tabs, layers, centre = docs["kitchen"]
    assert tabs[:2] == ["План", "Потолок"]
    walls = tabs[2:]
    assert walls and all(t.startswith("Стена ") for t in walls)
    assert len(set(tabs)) == len(tabs)
    # Plan only with the electrical stage: nothing of plumbing or floor heating in the model
    absent = {s.name for s in (*PLUMBING_LAYERS, *FLOOR_HEATING_LAYERS) if s is not A_SHEET}
    assert not layers & absent
    assert {"E-SOCKET", "A-WALL"} <= layers
    # The plan tab looks at the kitchen, not at the whole flat
    _, contours = validate_plan(plan)
    [kitchen] = [g for g in room_geometries(plan, contours) if g.room.id == "kitchen"]
    xs = [c.x for c in kitchen.corners]
    assert abs(centre.x - (min(xs) + max(xs)) / 2) < 1.0


def test_tabs_follow_the_project_language() -> None:
    plan = make_flat().model_copy(update={"language": "uk"})
    tabs, _, _ = _documents(plan, flat_elec())["kitchen"]
    assert tabs[:2] == ["План", "Стеля"] and tabs[2].startswith("Стіна ")


def test_room_files_describe_the_stamp_and_the_view() -> None:
    plan = make_flat()
    _, contours = validate_plan(plan)
    elec = flat_elec()
    with drawing_scale(DEFAULT_SCALE):
        files = room_files(plan, contours, elec, box_wiring(plan, contours, elec))
    [kitchen] = files
    first = kitchen.sheets[0]
    assert first.image.startswith("Кухня: электрика и проводка М 1:")
    assert isinstance(first.spec, SheetSpec) and first.spec.view_box is not None
    assert kitchen.sheets[1].image == "Кухня: потолок, линии и крепления"
    assert kitchen.sheets[2].image.startswith("Кухня: развёртка стены ")


def test_no_wiring_still_gives_the_plan_and_the_walls() -> None:
    plan = make_flat()
    _, contours = validate_plan(plan)
    with drawing_scale(DEFAULT_SCALE):
        [kitchen] = room_files(plan, contours, flat_elec(), None)
    tabs = [s.tab for s in kitchen.sheets]
    assert tabs[0] == "План" and "Потолок" not in tabs


def test_room_legends_list_only_what_is_on_the_room_plan() -> None:
    """A room's legend: the symbols of its own points and panel only; the line kinds of the lines
    that cross it (a line from the kitchen's panel into the bathroom is on both plans)."""
    plan = make_flat()
    _, contours = validate_plan(plan)
    data = {"id": "d1", "room": "bath", "type": "data", "wall": "w2", "offset": 1000, "height": 300}
    elec = flat_elec()
    elec = Electrical.model_validate(
        elec.model_dump(exclude_none=True) | {"points": [*elec.model_dump()["points"], data]}
    )
    geometry = {g.room.id: g for g in room_geometries(plan, contours)}
    with drawing_scale(DEFAULT_SCALE):
        wiring = box_wiring(plan, contours, elec)
        kitchen, bath = room_electrical(elec, "kitchen"), room_electrical(elec, "bath")
        assert [p.id for p in bath.points] == ["d1"] and bath.board is None
        assert "d1" not in {p.id for p in kitchen.points} and kitchen.board is not None
        assert room_line_kinds(elec, bath, wiring, geometry["bath"]) == {LOW_VOLTAGE}
        kinds = room_line_kinds(elec, kitchen, wiring, geometry["kitchen"])
        assert LOW_VOLTAGE in kinds and len(kinds) > 1  # the data line leaves the kitchen panel


def test_a_wall_tab_is_its_wall_at_the_largest_scale_of_its_paper() -> None:
    """A wall's tab: its view, table and legend at the largest scale on the
    smallest of its papers, no larger than the file's; the plan tab is the same on any paper."""
    plan = make_flat()
    _, contours = validate_plan(plan)
    elec = flat_elec()
    with drawing_scale(DEFAULT_SCALE):
        wiring = box_wiring(plan, contours, elec)
        [kitchen] = room_files(plan, contours, elec, wiring)
        plan_tab, *_, wall = kitchen.sheets
        a1 = ("A1", 841.0, 594.0)
        papers = format_candidates("auto")
        assert plan_tab.own is None
        assert plan_tab.on(a1, papers) == [RoomTab(plan_tab.tab, plan_tab.image, a1, plan_tab.spec)]
        assert wall.own is not None and wall.tab.startswith("Стена ")
        assert len(wall.spec.spill) == 3  # the view, the table of points, the legend
        [tab] = wall.on(a1, papers)
        assert tab.tab == wall.tab and tab.image == wall.image
        assert tab.spec.spill[0].width > wall.spec.spill[0].width  # the view at 1:10, not 1:25
        assert tab.paper in wall_papers(papers, a1)
        assert tab.paper[1] * tab.paper[2] < a1[1] * a1[2]
        assert wall.on(("A3", 420.0, 297.0), papers)[0].paper[0] == "A3"  # never larger


def test_a_ceiling_too_large_for_a_sheet_takes_a_tab_per_part() -> None:
    """A ceiling whose drawing does not fit a page at 1:20 and that fits whole at 1:25 neither
    goes in parts at 1:20, a tab each: "Потолок, часть 1", the title block "…, часть 1 из 2".
    Fitting whole it is one "Потолок" tab; its drawing fitting a page but not with its legend, the
    file's paper page by page as before."""
    plan = make_flat()
    _, contours = validate_plan(plan)
    elec = flat_elec()
    with drawing_scale(DEFAULT_SCALE):
        wiring = box_wiring(plan, contours, elec)
        [kitchen] = room_files(plan, contours, elec, wiring)
        ceiling = kitchen.sheets[1]
        assert ceiling.tab == "Потолок" and ceiling.own is not None
        a3 = ("A3", 420.0, 297.0)
        [whole] = ceiling.on(a3, format_candidates("auto"))
        assert (whole.tab, whole.image) == (ceiling.tab, ceiling.image)
        # Low: the drawing alone at 1:20 is taller than the page, at 1:25 too wide with its legend
        narrow = [("T", 430.0, 245.0)]
        tabs = ceiling.on(narrow[0], narrow)
        n = len(tabs)
        assert n >= 2
        assert [t.tab for t in tabs] == [f"Потолок, часть {k}" for k in range(1, n + 1)]
        assert [t.image for t in tabs] == [
            f"Кухня: потолок, линии и крепления, часть {k} из {n}" for k in range(1, n + 1)
        ]
        assert {t.paper for t in tabs} == {narrow[0]}
        # The drawing fits at 1:20, not with its legend: no parts (a small room in three), the
        # file's paper page by page
        tall = ("T", 305.0, 305.0)
        [fallback] = ceiling.on(tall, [tall])
        assert fallback.tab == "Потолок" and fallback.paper == tall
