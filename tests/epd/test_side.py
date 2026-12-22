"""Viewer side panel: sheet tables with rows linked to objects, sheet topic, drawing area on the
.epd page."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from floorplan_engine.drawing.tables import Column, Table
from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.epd.artifact import export_artifact
from floorplan_engine.epd.fixing_cards import fixing_cards, fixing_tables
from floorplan_engine.epd.objects import describe_objects
from floorplan_engine.epd.side import (
    STAGE_OBJECTS,
    drop_column,
    from_table,
    group_side_table,
    heating_side_table,
    legend_entries,
    side_legends,
    side_tables,
)
from floorplan_engine.model.schema import Electrical
from floorplan_engine.sheets.document import build_project_document, sheet_slug
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.epd.test_objects import _model


def test_sheet_slug_any_language() -> None:
    assert sheet_slug("03 Проводка") == "wiring"
    assert sheet_slug("02 Електрика") == "electrical"
    assert sheet_slug("07 Что-то") is None


def test_from_table_marks_sections_and_keeps_keys() -> None:
    t = Table(
        "T",
        (Column("№", 8.0), Column("Имя", 30.0, "left")),
        (("", "Материалы"), ("1", "Кабель")),
        total=("", "Всего"),
    )
    side = from_table(t, [(), ("wire:w1",)], ["примечание"])
    assert side.rows[0].section and not side.rows[1].section
    assert side.rows[1].keys == ("wire:w1",)
    assert side.align == ("center", "left")
    d = side.as_dict()
    assert d["total"] == ["", "Всего"] and d["notes"] == ["примечание"]
    assert "keys" not in side.rows[0].as_dict()


def test_drop_column_keeps_keys_and_total_label() -> None:
    t = Table(
        "T",
        (Column("Поз.", 8.0), Column("Назначение", 30.0, "left"), Column("P", 10.0)),
        (("QF1", "Свет", "0,5"),),
        total=("", "Установлена", "0,5"),
    )
    side = drop_column(from_table(t, [("device:QF1",)]), 1)
    assert side.columns == ("Поз.", "P") and side.align == ("center", "center")
    assert side.rows[0].cells == ("QF1", "0,5") and side.rows[0].keys == ("device:QF1",)
    assert side.total == ("Установлена", "0,5")


def test_side_tables_link_rows_to_objects() -> None:
    plan, contours, elec, wiring = _model()
    tables = side_tables(plan, contours, elec, wiring)
    assert set(tables) == {
        "plan",
        "electrical",
        "lighting",
        "wiring",
        "panel",
        "points",
        "estimate",
        "elevations",
    }
    # Room unfolds: the installer notes as a list (no columns), then the fixings and bend radii
    notes, *rest = tables["elevations"]
    assert notes.title == "Памятка монтажника" and not notes.columns and len(notes.notes) > 3
    assert rest[0].title == "Крепления по чертежу" and rest[0].notes
    # Wiring has only "Groups"; the estimate is separate ("Estimate" tab), there is no specification
    assert [t.title for t in tables["wiring"]] == ["Группы"]
    assert tables["estimate"][0].title.startswith("Ведомость объёмов")  # no price list
    assert not any("Спецификация" in t.title for t in tables["electrical"])
    assert [t.title for t in tables["panel"]][-1] != "Аппараты для закупки"
    rooms = tables["plan"][0]
    assert "room:r" in rooms.rows[0].keys and "wall:r.w1" in rooms.rows[0].keys
    assert rooms.rows[0].cells[2] == "12,00"  # 3 × 4 m, like the area field
    groups = {r.cells[0]: r.keys for r in tables["wiring"][0].rows}
    qf2 = {f"wire:{r.id}" for r in wiring.runs if r.group == "QF2"}
    assert qf2 <= set(groups["QF2"])
    assert not qf2 & set(groups["QF3"])
    # "Electrical": only "Points" (plan number → kind, height, count; a row leads to its points);
    # the legend is not a table but a badge on the drawing (side_legends)
    (points_t,) = tables["electrical"]
    assert any("point:s1" in r.keys for r in points_t.rows)
    # "Groups" are on the wiring sheet: a row leads to both the points and the lines of the group
    assert "point:s1" in groups["QF2"]
    assert not any(t.title.startswith("Групп") for t in tables["electrical"])


def test_panel_devices_in_sections_square_marker_off_line() -> None:
    plan, contours, elec, wiring = _model()
    devices = side_tables(plan, contours, elec, wiring)["panel"][0]
    sections = [r.cells[1] for r in devices.rows if r.section]
    assert sections == ["Ввод и резерв", "Линии групп", "Щит АКБ"]  # backup: inverter*
    by_id = {r.cells[0]: r for r in devices.rows if not r.section}
    assert by_id["QS1"].marker == "square" and by_id["QB1"].marker == "square"
    assert by_id["QF2"].marker is None and by_id["QF2"].color is not None  # group dot
    assert by_id["QF2"].as_dict().get("marker") is None
    assert by_id["QS3"].as_dict()["marker"] == "square"
    # The "Group lines" section has group devices only
    rows = list(devices.rows)
    start = next(k for k, r in enumerate(rows) if r.cells[1] == "Линии групп")
    end = next(k for k, r in enumerate(rows) if r.cells[1] == "Щит АКБ")
    assert all(r.color is not None for r in rows[start + 1 : end])
    # The tooltip of a device row: the full name and what it does, without abbreviations
    assert by_id["QS1"].as_dict()["hint"] == (
        "Вводной автоматический выключатель 2P: отключает весь щит; защищает ввод от перегрузки "
        "и короткого замыкания"
    )
    assert all(r.hint for r in devices.rows if not r.section)


def test_shared_rcd_row_hint_names_the_groups_it_protects() -> None:
    """The purpose column is not in the panel: the groups of a shared RCD are in its hint."""
    plan, contours, elec, wiring = _model()  # standard: the sockets under a shared RCD
    panel = build_panel(plan, elec)
    assert panel is not None
    rcd = next(d for d in panel.devices if d.id == "QD1")
    assert rcd.feeds == ("QF2", "QF3")
    devices = side_tables(plan, contours, elec, wiring)["panel"][0]
    row = next(r for r in devices.rows if r.cells[0] == rcd.id)
    assert row.hint is not None and row.hint.endswith(f"Защищает {', '.join(rcd.feeds)}")


def test_legend_entries_only_symbol_and_meaning() -> None:
    plan, _, elec, _ = _model()
    entries = legend_entries(elec, plan.language)
    assert [e.key for e in entries] == ["socket", "board"]
    assert entries[0].text == "Розетка с заземлением"
    assert not any("QF" in e.text or e.text.isdigit() for e in entries)  # no groups and no counts
    legends = side_legends(elec, plan.language)
    assert set(legends) == {"electrical", "lighting", "wiring", "floor_heating"}
    assert legends["floor_heating"][0].key == "fh_cable"  # as on the sheet
    assert legends["lighting"] == []  # no lights in the model
    assert [e.key for e in legends["wiring"]] == ["wires_sockets"]  # colour families only


def test_epd_page_has_view_stage_tables_and_theme_objects(tmp_path: Path) -> None:
    plan, contours, elec, wiring = _model()
    doc = build_project_document(plan, contours, elec)
    # The fixing rows' cards and tables, as pipeline/build.py adds them (2026-12-22)
    rough = fixing_layout(plan, contours, elec, wiring)
    objects = describe_objects(plan, contours, elec, wiring) | fixing_cards(rough, wiring, "ru")
    tables = side_tables(plan, contours, elec, wiring)
    tables["elevations"] = [*fixing_tables(rough, "ru"), *tables["elevations"]]
    path = export_artifact(
        doc, plan, tmp_path / "p.epd", objects, tables, legends=side_legends(elec, plan.language)
    )
    with zipfile.ZipFile(path) as zf:
        pages = [json.loads(zf.read(f"pages/0{k}.json")) for k in (1, 2, 3, 4)]
    # Electrical page legend: caption and icon primitives from the sheet; on the sheet these
    # primitives are no longer objects
    legend = {e["key"]: e for e in pages[1]["legend"]}
    assert set(legend) == {"socket", "board"} and "legend" not in pages[0]
    assert legend["socket"]["text"] == "Розетка с заземлением"
    assert all(
        e["items"] and all("d" in it and "o" not in it for it in e["items"])
        for e in legend.values()
    )
    assert not any(it.get("o", "").startswith("legend:") for it in pages[1]["items"])
    # No rough-in sheets (2026-12-22): their rows are on the ceiling views of the elevations
    assert [p["stage"] for p in pages] == ["plan", "electrical", "wiring", "panel"]
    for page in pages:
        x0, y0, x1, y1 = page["view"]
        assert 0 < x0 < x1 < page["size"][0] and 0 < y0 < y1 < page["size"][1]
        types = {k.partition(":")[0] for k in page["objects"]}
        assert types <= STAGE_OBJECTS[page["stage"]]
        assert page["tables"]
    assert not any(k.startswith("point:") for k in pages[2]["objects"])  # wiring: no points
    assert any(k.startswith("box:") for k in pages[2]["objects"])
    assert "device:QS1" in pages[3]["objects"] and "model" not in pages[3]
    assert "panel" not in pages[3]  # no panel data: sheet primitives only
    assert pages[2]["estimate"]["rows"]  # estimate on the wiring page
    with zipfile.ZipFile(path) as zf:
        names = [p["file"] for p in json.loads(zf.read("manifest.json"))["pages"]]
        elev = [
            page
            for page in (json.loads(zf.read(n)) for n in names)
            if page.get("stage") == "elevations"
        ]
    # The room's ceiling is one more elevation (viewer pager) with its card; the installer notes
    # for the side panel, after the rows table of the views on the page
    assert elev and all(any(t.get("notes") for t in p["tables"]) for p in elev)
    # The fixing rows on the ceiling (2026-12-22): rows, spots and drops with their binding
    # cards, the rows table only on a page with them drawn
    for page in elev:
        drawn = {it["o"] for it in page["items"] if "o" in it}
        keys = {k for t in page["tables"] for r in t["rows"] for k in r.get("keys", [])}
        assert {k for k in keys if k.startswith("frow:")} <= drawn
    fixed = {k: o for p in elev for k, o in p["objects"].items() if k.startswith("fix:")}
    assert fixed and all("fixing" in o for o in fixed.values())
    assert any(k.startswith("frow:") for p in elev for k in p["objects"])
    rows_tables = [t for p in elev for t in p["tables"] if t["title"].startswith("Ряды креплений")]
    assert rows_tables and rows_tables[0]["rows"][0]["keys"][0].startswith("frow:")
    keys = {it.get("o") for p in elev for it in p["items"]}
    assert "elevation:r.ceiling" in keys
    assert elev[0]["objects"]["elevation:r.ceiling"]["title"].endswith("потолок")
    # Ceiling scale values are objects with cards: hovering one lights what it measures
    dims = [k for p in elev for k in p["objects"] if k.startswith("dim:r.ceiling.")]
    assert dims and all(
        " мм от " in elev[0]["objects"][k]["title"] for k in dims if k in elev[0]["objects"]
    )
    # A box on the ceiling is an object of the view with the box card of the wiring sheet
    vboxes = {
        k: o for p in elev for k, o in p["objects"].items() if k.startswith("vbox:r.ceiling.")
    }
    assert vboxes
    key, card = next(iter(vboxes.items()))
    assert card == pages[2]["objects"][f"box:{key.rsplit('.', 1)[1]}"] and "box" in card
    assert "estimate" not in pages[1]


def test_group_table_moves_purpose_to_the_row_hint() -> None:
    plan, _, elec, wiring = _model()
    table = group_side_table(plan, elec, wiring, build_panel(plan, elec))
    assert table is not None
    assert "Назначение" not in table.columns and len(table.columns) == len(table.align)
    assert all(r.hint and r.group == r.cells[0] for r in table.rows)
    row = table.rows[0].as_dict()
    assert row["group"] == table.rows[0].cells[0] and row["hint"] == table.rows[0].hint
    assert table.total is not None and len(table.total) == len(table.columns)


def test_estimate_work_rows_carry_their_scope() -> None:
    plan, contours, elec, wiring = _model()
    table = side_tables(plan, contours, elec, wiring)["estimate"][0]
    cable = next(r for r in table.rows if len(r.cells) > 1 and r.cells[1] == "Прокладка кабеля")
    scope = cable.as_dict()["scope"]
    assert isinstance(scope, dict) and set(scope) == {"includes", "result"}
    assert "раскладка кабеля по трассе" in scope["includes"]
    # no "work outside the estimate" list (decision 2026-11-22)
    assert "outside" not in table.as_dict()
    # materials, section rows and totals have no scope
    material = next(r for r in table.rows if len(r.cells) > 1 and r.cells[1] == "Подрозетник")
    assert material.scope is None and "scope" not in material.as_dict()
    assert all(r.scope is None for r in table.rows if r.section)


def test_estimate_totals_have_no_guess_and_finish_materials_no_total() -> None:
    """Contract with the viewer: no "guess" flag any more (mock prices are gone, decision
    2026-11-27); finish materials are rows with a quantity and empty price and sum, and their
    section has no total row (the viewer and the report read totals by the shape of the row)."""
    from floorplan_engine.electrical.price_list import PriceList
    from floorplan_engine.electrical.pricing import Prices

    plan, contours, elec, wiring = _model()
    prices = Prices(PriceList.model_validate({"items": {"socket_box": 20}}))
    table = side_tables(plan, contours, elec, wiring, prices)["estimate"][0]
    rows = [r.as_dict() for r in table.rows]
    assert not any("guess" in r for r in rows)
    assert sum(1 for r in table.rows if r.cells[1] == "Итого") == 3
    heads = [k for k, r in enumerate(table.rows) if r.section]
    finish = next(k for k in heads if table.rows[k].cells[1] == "Чистовые материалы")
    following = table.rows[finish + 1 : next(k for k in heads if k > finish)]
    assert following and all(r.cells[0] and r.cells[-2:] == ("", "") for r in following)
    assert any("ведомость без цен" in n for n in table.notes)


def test_room_table_has_a_row_per_zone() -> None:
    """Zones that take every wall are rows of the room schedule (2026-11-11), each with its own
    walls."""
    from floorplan_engine.epd.side import room_table
    from floorplan_engine.model.schema import Plan
    from floorplan_engine.validation.plan import validate_plan

    walls = [{"id": f"w{k + 1}", "length": n} for k, n in enumerate((3000, 4000, 3000, 4000))]
    zones = [{"name": "Кухня", "walls": ["w1", "w2"]}, {"name": "Прихожая", "walls": ["w3", "w4"]}]
    room = {"id": "r", "name": "Кухня + прихожая", "walls": walls, "zones": zones}
    plan = Plan.model_validate(
        {"name": "тест", "default_wall_thickness": 120, "source": "text", "rooms": [room]}
    )
    _, contours = validate_plan(plan)
    table = room_table(plan, contours)
    assert [r.cells[1] for r in table.rows] == ["Кухня", "Прихожая"]
    assert table.rows[0].keys[:3] == ("zone:r.1", "wall:r.w1", "dimension:r.w1")
    assert "wall:r.w3" not in table.rows[0].keys


def test_heating_table_keeps_where_and_how_much_the_rest_is_the_hint() -> None:
    """Floor heating in the narrow panel: zone, room, heated area, cable, power; a row lights its
    zone and controller, the dropped values (pitch, W/m², lead…) are the row hint."""
    walls = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
    plan = make_plan(walls)
    _, contours = validate_plan(plan)
    reg = {"id": "t1", "room": "r", "type": "thermostat", "wall": "w4", "offset": 500}
    reg["height"] = 900
    elec = Electrical.model_validate(
        {"points": [reg], "floor_heating": [{"id": "fh1", "room": "r", "thermostat": "t1"}]}
    )
    table = heating_side_table(plan, contours, elec)
    assert table is not None
    assert table.columns == ("Зона", "Помещение", "Обогрев, м²", "Кабель, м", "P, Вт")
    (row,) = table.rows
    assert row.keys == ("heating:fh1", "point:t1")
    assert row.hint is not None and "Шаг, мм: " in row.hint and "Подводка, м: " in row.hint
    assert table.total is not None and table.total[0] == "Итого"
    assert table.notes  # the asterisks are explained
    assert side_tables(plan, contours, elec, None)["floor_heating"] == [table]
    assert heating_side_table(plan, contours, Electrical.model_validate({})) is None
