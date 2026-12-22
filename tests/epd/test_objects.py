"""Object cards for viewer hints: meaningful line names and data from the model."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.electrical.floor_heating import with_heating
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.epd.artifact import export_artifact
from floorplan_engine.epd.electrical_cards import wire_titles
from floorplan_engine.epd.objects import describe_objects, page_objects
from floorplan_engine.model.furniture import Furniture, solid_spots
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan
from floorplan_engine.sheets.document import build_project_document
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan

RECT = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]


def _pt(pid: str, kind: str, offset: float, group: str, **extra: Any) -> dict[str, Any]:
    return {"id": pid, "room": "r", "type": kind, "wall": "w3", "offset": offset,
            "height": 300, "group": group, **extra}  # fmt: skip


def _model() -> tuple[Plan, Any, Electrical, Wiring]:
    plan = make_plan(RECT, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(
        {
            "points": [
                _pt("s1", "socket", 500, "QF2", count=2, note="у дивана"),
                _pt("s2", "socket", 1500, "QF2"),
                _pt("s3", "socket", 2500, "QF3"),  # a group's single point comes from the panel
            ],
            "board": {"room": "r", "wall": "w1", "offset": 500, "height": 1700},
        }
    )
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return plan, contours, elec, wiring


def test_wire_titles_say_where_from_and_to() -> None:
    plan, _, elec, wiring = _model()
    titles = set(wire_titles(plan, elec, wiring).values())
    assert "QF2: ЩР → К1" in titles  # panel → box
    assert "QF2: К1 → Розетка с заземлением, Комната" in titles  # box → point
    assert "QF3: ЩР → Розетка с заземлением, Комната" in titles  # straight from the panel
    assert not any("wire_" in t for t in titles)


def test_wire_card_has_group_cable_and_lengths() -> None:
    plan, contours, elec, wiring = _model()
    run = next(r for r in wiring.runs if r.target == "s3")
    card = describe_objects(plan, contours, elec, wiring)[f"wire:{run.id}"]
    rows = dict(card.rows)
    assert rows["Автомат (группа)"] == "QF3"
    assert rows["Кабель"] == "3x2.5 — допущение"  # no cable type in the model
    assert rows["Откуда"] == "ЩР" and rows["Трасса"] == "по потолку"
    assert rows["Длина"].startswith(f"{run.length_mm / 1000:.1f}".replace(".", ","))


def test_wire_and_box_brief_cards_say_only_where() -> None:
    plan, contours, elec, wiring = _model()
    cards = describe_objects(plan, contours, elec, wiring)
    run = next(r for r in wiring.runs if r.target == "s3")
    brief = cards[f"wire:{run.id}"].brief
    assert brief is not None and brief.title == "ЩР → Розетка с заземлением, Комната"
    assert [k for k, _ in brief.rows] == ["Откуда", "Куда", "Трасса"]  # no group, cable, length
    box = cards["box:box_1"]
    assert box.brief is not None and box.brief.title == box.title
    assert [k for k, _ in box.brief.rows] == ["Помещение", "Высота"]
    assert box.as_dict()["brief"] == box.brief.as_dict()
    assert "brief" not in cards["point:s1"].as_dict()


def test_socket_card_names_the_block_and_carries_its_scheme() -> None:
    plan, contours, elec, wiring = _model()
    cards = describe_objects(plan, contours, elec, wiring)
    s1 = cards["point:s1"]
    point = next(p for p in elec.points if p.id == "s1")
    assert "2-постовая" in s1.title
    # the number from the sheet, not the model id
    assert "№" in s1.title and "s1" not in s1.title
    assert (
        s1.block is not None
        and s1.block["posts"] == 2
        and s1.block["y"] == round(point.height or 0)
    )
    assert s1.block["wall"] in cards
    assert s1.block["items"] == [{"type": "socket", "posts": 2, "own": True}]
    assert s1.as_dict()["block"] == s1.block
    assert "block" not in cards["room:r"].as_dict()


def test_point_box_board_cards() -> None:
    plan, contours, elec, wiring = _model()
    cards = describe_objects(plan, contours, elec, wiring)
    s1 = dict(cards["point:s1"].rows)
    assert s1["Постов"] == "2" and s1["Примечание"] == "у дивана"
    assert s1["Питание"] == "коробка К1, Комната" and s1["Автомат (группа)"] == "QF2"
    box = dict(cards["box:box_1"].rows)
    assert box["Линий"] == "3: 1 от щита, 2 к точкам"
    board = dict(cards["board:board"].rows)
    assert board["Автоматы"] == "QF2, QF3"
    assert dict(cards["room:r"].rows)["Площадь"] == "12,00 м²"
    assert dict(cards["wall:r.w1"].rows)["Длина"] == "3000 мм"


def test_label_card_lists_its_points() -> None:
    plan, contours, elec, wiring = _model()
    cards = describe_objects(plan, contours, elec, wiring)
    out = page_objects({"label:s1,s2", "point:s3", "unknown:x"}, cards, "ru")
    assert set(out) == {"label:s1,s2", "point:s3"}
    rows = out["label:s1,s2"]["rows"]
    assert isinstance(rows, list) and [r[0] for r in rows] == ["s1", "s2"]


def test_epd_pages_carry_only_their_objects(tmp_path: Path) -> None:
    plan, contours, elec, wiring = _model()
    doc = build_project_document(plan, contours, elec)
    path = export_artifact(
        doc, plan, tmp_path / "p.epd", describe_objects(plan, contours, elec, wiring)
    )
    with zipfile.ZipFile(path) as zf:
        pages = [json.loads(zf.read(f"pages/0{k}.json")) for k in (1, 2, 3)]
    for page in pages:
        drawn = {i["o"] for i in page["items"] if "o" in i}
        assert set(page["objects"]) <= drawn  # cards only for what is drawn
    assert not any(k.startswith("wire:") for k in pages[0]["objects"])  # not on the wiring plan
    assert any(k.startswith("wire:") for k in pages[2]["objects"])


def test_frame_card_shows_every_point_of_the_frame() -> None:
    """Decision 2026-11-13: the hint of a point draws the whole frame it stands in (sockets,
    a switch, internet at one spot), with the point itself marked."""
    plan, contours, elec, _ = _model()
    s1 = next(p for p in elec.points if p.id == "s1")
    spot = {"room": s1.room, "wall": s1.wall, "offset": s1.offset, "height": s1.height}
    extra = [
        ElectricalPoint.model_validate({**spot, "id": "kx", "type": "switch", "group": s1.group}),
        ElectricalPoint.model_validate({**spot, "id": "ix", "type": "data"}),
    ]
    elec = elec.model_copy(update={"points": [*elec.points, *extra]})
    cards = describe_objects(plan, contours, elec, None)
    frame = cards["point:ix"].block
    assert frame is not None and frame["posts"] == 4
    items: Any = frame["items"]
    assert [(i["type"], i["posts"], i["own"]) for i in items] == [
        ("socket", 2, False),
        ("switch", 1, False),
        ("data", 1, True),  # low voltage stands last, to the right
    ]
    switch = cards["point:kx"].block
    assert switch is not None
    keys: Any = switch["items"]
    assert [i["own"] for i in keys] == [False, True, False]
    assert switch["x"] == frame["x"] and switch["wall"] == frame["wall"]
    assert isinstance(frame["length"], int) and frame["length"] > frame["x"]  # type: ignore[operator]
    assert all("keys" not in i for i in items)  # one key: no key in the item


def test_frame_card_names_two_keys_of_a_switch() -> None:
    """The face of the frame in the hint draws a two-key switch with a split key (2026-12-22)."""
    plan, contours, elec, _ = _model()
    s1 = next(p for p in elec.points if p.id == "s1")
    spot = {"room": s1.room, "wall": s1.wall, "offset": s1.offset, "height": s1.height}
    two = ElectricalPoint.model_validate(
        {**spot, "id": "kx", "type": "switch", "group": s1.group, "keys": 2}
    )
    elec = elec.model_copy(update={"points": [*elec.points, two]})
    frame = describe_objects(plan, contours, elec, None)["point:kx"].block
    assert frame is not None
    items: Any = frame["items"]
    assert items[-1] == {"type": "switch", "posts": 1, "own": True, "keys": 2}


def test_lone_thermostat_card_shows_its_frame() -> None:
    """A floor heating thermostat alone on the wall still gets the frame scheme in its hint."""
    plan, contours, elec, _ = _model()
    s1 = next(p for p in elec.points if p.id == "s1")
    reg = ElectricalPoint.model_validate(
        {"room": s1.room, "wall": s1.wall, "offset": (s1.offset or 0) + 500,
         "height": 1300, "id": "tx", "type": "thermostat", "group": s1.group}
    )  # fmt: skip
    elec = elec.model_copy(update={"points": [*elec.points, reg]})
    cards = describe_objects(plan, contours, elec, None)
    frame = cards["point:tx"].block
    assert frame is not None and frame["posts"] == 1 and frame["y"] == 1300
    assert frame["items"] == [{"type": "thermostat", "posts": 1, "own": True}]


@pytest.mark.usefixtures("heating_released")
def test_floor_heating_page_has_its_zone_card(tmp_path: Path) -> None:
    from floorplan_engine.epd.objects import heating_cards

    plan = make_plan([{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}])
    _, contours = validate_plan(plan)
    reg = {"id": "t1", "room": "r", "type": "thermostat", "wall": "w4", "offset": 500}
    elec = Electrical.model_validate(
        {
            "points": [reg | {"height": 900}],
            "floor_heating": [{"id": "fh1", "room": "r", "thermostat": "t1"}],
        }
    )
    cards = heating_cards(plan, contours, elec)
    assert list(cards) == ["heating:fh1"] and cards["heating:fh1"].title == "ТП1 — Комната"
    doc = build_project_document(plan, contours, elec)
    path = export_artifact(doc, plan, tmp_path / "p.epd", describe_objects(plan, contours, elec))
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        (entry,) = [p for p in manifest["pages"] if p.get("stage") == "floor_heating"]
        page = json.loads(zf.read(entry["file"]))
    assert set(page["objects"]) == {"heating:fh1", "point:t1"}


@pytest.mark.usefixtures("heating_released")
def test_furniture_cards_and_the_zone_card_says_what_is_cut(tmp_path: Path) -> None:
    from floorplan_engine.epd.objects import furniture_cards, heating_cards

    plan = make_plan([{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}])
    _, contours = validate_plan(plan)
    furniture = Furniture.model_validate(
        {
            "items": [
                {"id": "k", "room": "r", "kind": "kitchen", "at": [0, 0], "size": [600, 3000]},
                {
                    "id": "b",
                    "room": "r",
                    "kind": "bed",
                    "at": [2000, 500],
                    "size": [1600, 2000],
                    "note": "у окна",
                },
            ]
        }
    )
    cards = furniture_cards(plan, furniture)
    assert cards["furniture:k"].title == "Кухня — k"
    assert dict(cards["furniture:k"].rows) == {
        "Помещение": "Комната",
        "Размер": "600 × 3000 мм",
        "Основание": "глухая, на цоколе (по типу, допущение)",
        "Тёплый пол": "под ней не кладётся",
    }
    assert dict(cards["furniture:b"].rows)["Тёплый пол"] == "не мешает"
    assert dict(cards["furniture:b"].rows)["Примечание"] == "у окна"
    reg = {"id": "t1", "room": "r", "type": "thermostat", "wall": "w4", "offset": 500}
    elec = with_heating(
        plan,
        contours,
        Electrical.model_validate({"points": [reg | {"height": 900, "note": "ТП 9 м²"}]}),
        furniture=solid_spots(furniture),
    )
    (card,) = heating_cards(plan, contours, elec).values()
    rows = dict(card.rows)
    assert rows["Зона"] == "по регулятору (допущение)" and rows["По проекту"] == "9 м²"
    assert rows["Без кабеля"] == "k" and list(rows)[-1] == "Без кабеля"
    doc = build_project_document(plan, contours, elec, furniture=furniture)
    objects = describe_objects(plan, contours, elec, furniture=furniture)
    path = export_artifact(doc, plan, tmp_path / "p.epd", objects)
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        stages = {p.get("stage"): json.loads(zf.read(p["file"])) for p in manifest["pages"]}
    for stage in ("plan", "floor_heating"):
        assert {"furniture:k", "furniture:b"} <= set(stages[stage]["objects"])
    assert not any(k.startswith("furniture:") for k in stages["electrical"]["objects"])


# Card texts by language: furniture title and rows, zone rows with the typical-size fixture
CARD_TEXTS: dict[str, dict[str, str]] = {
    "ru": {
        "title": "Кухня — k",
        "room": "Помещение",
        "heating": "Тёплый пол",
        "solid": "под ней не кладётся",
        "zone": "Зона",
        "auto": "по регулятору (допущение)",
        "fixtures": "Сантехприборы",
        "typical": "wc — типовой размер (допущение)",
        "cut": "Без кабеля",
    },
    "uk": {
        "title": "Кухня — k",
        "room": "Приміщення",
        "heating": "Тепла підлога",
        "solid": "під ними не кладеться",
        "zone": "Зона",
        "auto": "за регулятором (припущення)",
        "fixtures": "Сантехприлади",
        "typical": "wc — типовий розмір (припущення)",
        "cut": "Без кабелю",
    },
}


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_furniture_and_zone_cards_by_language(lang: str) -> None:
    from floorplan_engine.epd.objects import furniture_cards, heating_cards
    from floorplan_engine.model.plumbing import Plumbing
    from floorplan_engine.plumbing.floor_spots import heating_spots

    words = CARD_TEXTS[lang]
    walls = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
    plan = make_plan(walls).model_copy(update={"language": lang})
    _, contours = validate_plan(plan)
    item = {"id": "k", "room": "r", "kind": "kitchen", "at": [0, 0], "size": [600, 3000]}
    furniture = Furniture.model_validate({"items": [item]})
    rows = dict(furniture_cards(plan, furniture)["furniture:k"].rows)
    assert furniture_cards(plan, furniture)["furniture:k"].title == words["title"]
    assert rows[words["room"]] == "Комната" and rows[words["heating"]] == words["solid"]
    # A WC by its typical size and a real obstacle: only the WC is named as an assumption
    plumbing = Plumbing.model_validate(
        {
            "fixtures": [{"id": "wc", "room": "r", "type": "wc", "wall": "w2", "offset": 2000}],
            "obstacles": [{"id": "box", "room": "r", "type": "box", "rect": [3500, 0, 3900, 400]}],
        }
    )
    reg = {"id": "t1", "room": "r", "type": "thermostat", "wall": "w4", "offset": 500}
    elec = with_heating(
        plan,
        contours,
        Electrical.model_validate({"points": [reg | {"height": 900}]}),
        heating_spots(plan, contours, plumbing),
        solid_spots(furniture),
    )
    (card,) = heating_cards(plan, contours, elec).values()
    zone = dict(card.rows)
    assert zone[words["zone"]] == words["auto"]
    assert zone[words["fixtures"]] == words["typical"] and zone[words["cut"]] == "k"
