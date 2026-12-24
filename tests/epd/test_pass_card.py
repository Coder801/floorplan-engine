"""Cable pass cards (pass_card.py): the wall, the spot on it, the sleeves and the cables."""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from floorplan_engine.epd.electrical_cards import electrical_cards
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.wall_names import wall_codes
from floorplan_engine.validation.plan import validate_plan
from tests.electrical.conftest import two_rooms_with_door, wiring_of


def _cards(plan: Plan, data: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(data)
    wiring = wiring_of(plan, elec)
    cards = electrical_cards(plan, elec, wiring, wall_codes(plan, contours), contours=contours)
    return wiring, {k: v for k, v in cards.items() if k.startswith("pass:")}


def _sockets(offsets: list[float], route: str | None = None) -> dict[str, Any]:
    """Sockets in b on its far wall, each its own group, the panel in a at y 300."""
    pts = [
        {
            "id": f"s{k}",
            "room": "b",
            "type": "socket",
            "wall": "w3",
            "offset": off,
            "height": 300,
            "group": f"QF{k + 1}",
        }
        for k, off in enumerate(offsets)
    ]
    data: dict[str, Any] = {
        "points": pts,
        "board": {"room": "a", "wall": "w1", "offset": 300, "height": 1700},
    }
    if route is not None:
        data["cables"] = [
            {"id": f"c{k}", "from": "board", "to": [p["id"]], "group": p["group"]}
            | {"cable": "3x2.5", "route": route}
            for k, p in enumerate(pts)
        ]
    return data


def test_wall_pass_card_has_wall_spot_sleeves_and_cables() -> None:
    plan = two_rooms_with_door()
    wiring, cards = _cards(plan, _sockets([2700], "floor"))
    (hole,) = wiring.holes
    card = cards[f"pass:{hole.key}"]
    rows = dict(card.rows)
    assert card.title == "Кабельная проходка P1"
    assert rows["Тип"] == "силовые кабели 230 В"
    assert set(rows["Стена"].split(" | ")) == {"1.C a", "2.A b"}
    assert rows["Положение"].endswith("мм до её конца")
    assert rows["Высота"] == "у пола, в стяжке"
    assert rows["Толщина"] == "100 мм"
    assert rows["Гильзы ПВХ"] == "Ø20 ×1; длина 120 мм"  # wall + 10 mm out on each side
    assert rows["Кабелей через проходку"] == "1"
    assert rows["QF1 · 3x2.5"] == "ЩР → Розетка с заземлением, b"
    # the short card: where the pass is
    assert card.brief is not None
    assert [r[0] for r in card.brief.rows] == ["Стена", "Положение", "Высота"]


def test_pass_card_carries_its_sleeves_for_the_drawing() -> None:
    plan = two_rooms_with_door()
    wiring, cards = _cards(plan, _sockets([2700], "floor"))
    (hole,) = wiring.holes
    data = cards[f"pass:{hole.key}"].as_dict()["sleeves"]
    run = wiring.runs[0]
    assert data == {
        "circuit": "power",
        "wall_mm": 100.0,
        "wall_assumed": False,
        "out_mm": 10.0,
        "items": [
            {
                "d": 20,
                "inner": 17.6,
                "by_section": False,
                "cables": [
                    {"key": f"wire:{run.id}", "group": "QF1", "mark": "3x2.5", "shapes": ["flat"]}
                ],
            }
        ],
    }


def test_sleeve_data_has_no_cable_sizes() -> None:
    """Studio cable sizes are internal: the drawing data gives only the cable shape."""
    plan = two_rooms_with_door()
    data = _sockets([300 + 350 * k for k in range(7)])
    data["board"]["offset"] = 1500
    wiring, cards = _cards(plan, data)
    (hole,) = wiring.holes
    items = cards[f"pass:{hole.key}"].as_dict()["sleeves"]["items"]
    assert [it["d"] for it in items] == [s.diameter for s in hole.sleeves]
    cables = [c for it in items for c in it["cables"]]
    assert len(cables) == 7
    assert all(set(c) == {"key", "group", "mark", "shapes"} for c in cables)


def test_door_pass_card_says_above_which_door() -> None:
    plan = two_rooms_with_door()
    data = _sockets([1500])
    data["board"]["offset"] = 1500
    wiring, cards = _cards(plan, data)
    (hole,) = wiring.holes
    assert dict(cards[f"pass:{hole.key}"].rows)["Высота"] == "под потолком, над дверью a_door_1"


def test_cables_go_by_sleeve_with_its_number() -> None:
    """Seven 3×2.5 do not fit one Ø40: the rows by sleeve, each with its number."""
    plan = two_rooms_with_door()
    data = _sockets([300 + 350 * k for k in range(7)])
    data["board"]["offset"] = 1500
    wiring, cards = _cards(plan, data)
    (hole,) = wiring.holes
    assert len(hole.sleeves) == 2
    rows = cards[f"pass:{hole.key}"].rows
    cables = [v for k, v in rows if k.startswith("QF")]
    assert len(cables) == 7
    numbers = [int(v.rsplit(" ", 1)[1]) for v in cables]
    assert numbers == sorted(numbers) and set(numbers) == {1, 2}


def test_assumed_wall_and_low_voltage() -> None:
    plan = two_rooms_with_door()
    wiring, _ = _cards(plan, _sockets([2700], "floor"))
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(_sockets([2700], "floor"))
    low = replace(wiring.holes[0], circuit="low", wall_assumed=True)
    cards = electrical_cards(
        plan, elec, replace(wiring, holes=(low,)), wall_codes(plan, contours), contours=contours
    )
    rows = dict(cards[f"pass:{low.key}"].rows)
    assert rows["Тип"] == "слаботочные кабели: интернет, ТВ"
    assert rows["Толщина"] == "100 мм (допущение)"


def test_no_pass_cards_without_rooms() -> None:
    plan = two_rooms_with_door()
    elec = Electrical.model_validate(_sockets([2700], "floor"))
    wiring = wiring_of(plan, elec)
    assert not [k for k in electrical_cards(plan, elec, wiring) if k.startswith("pass:")]


def test_wiring_page_carries_the_pass_its_card_and_chain(tmp_path: Path) -> None:
    """The .epd wiring page: the pass is drawn, carded and lights its lines on click."""
    from floorplan_engine.epd.artifact import export_artifact
    from floorplan_engine.epd.highlights import line_chains
    from floorplan_engine.epd.objects import describe_objects
    from floorplan_engine.sheets.document import build_project_document

    plan = two_rooms_with_door()
    _, contours = validate_plan(plan)
    elec = Electrical.model_validate(_sockets([2700], "floor"))
    wiring = wiring_of(plan, elec)
    doc = build_project_document(plan, contours, elec)
    objects = describe_objects(plan, contours, elec, wiring)
    path = export_artifact(doc, plan, tmp_path / "p.epd", objects, chains=line_chains(wiring))
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        pages = [json.loads(zf.read(p["file"])) for p in manifest["pages"]]
    (page,) = [p for p in pages if p.get("stage") == "wiring"]
    key = f"pass:{wiring.holes[0].key}"
    assert any(it.get("o") == key for it in page["items"])
    assert page["objects"][key]["title"] == "Кабельная проходка P1"
    assert page["chains"][key] == [key, f"wire:{wiring.runs[0].id}"]
