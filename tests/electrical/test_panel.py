"""Panel front view: loads, breakers, panel set by scheme and weak spots."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import yaml
from pydantic import ValidationError

from floorplan_engine.electrical.loads import (
    Breaker,
    Kind,
    cable_section,
    heavy_cable,
    parse_breaker,
    rating_for,
)
from floorplan_engine.electrical.panel import (
    build_panel,
    line_classes,
    reserve_groups,
    shared_rcd_rating,
)
from floorplan_engine.electrical.panel_names import (
    device_about,
    device_full_name,
    device_name,
    panel_title,
    rcd_purpose,
)
from floorplan_engine.electrical.panel_parts import BoardPanel, Device
from floorplan_engine.electrical.panel_questions import panel_questions
from floorplan_engine.electrical.panel_rails import (
    busbar_runs,
    busbars,
    choose_enclosure,
    din_rows,
    panel_rows,
    rcd_blocks,
)
from floorplan_engine.electrical.panel_text import ABOUT, FULL_NAME, TEXT
from floorplan_engine.epd.panel_data import panel_data, reserve_data
from floorplan_engine.model.intake import Stage
from floorplan_engine.model.panel_catalog import ENCLOSURES, DeviceKind
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.validation.assess import assess
from floorplan_engine.validation.validate import validate_project

ROOMS = [
    {
        "id": "k",
        "name": "Кухня",
        "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
    },
    {
        "id": "b",
        "name": "Санвузол",
        "origin": [4000, 0],
        "wet": True,
        "walls": [{"id": f"w{n}", "length": 2000} for n in range(1, 5)],
    },
]


def _plan() -> Plan:
    return Plan.model_validate(
        {"name": "T", "default_wall_thickness": 100, "source": "text", "rooms": ROOMS}
    )


def _pt(pid: str, kind: str, group: str, room: str = "k", **kw: Any) -> dict[str, Any]:
    return {
        "id": pid,
        "room": room,
        "type": kind,
        "wall": "w1",
        "offset": 500,
        "height": 300,
        "group": group,
        **kw,
    }


def test_line_classes_purpose_and_protection() -> None:
    """Light, sockets, appliances; premium puts every line under an RCBO."""
    points = [
        _pt("l1", "sconce", "QF1"),
        _pt("s1", "socket", "QF2"),
        _pt("s2", "socket", "QF2"),
        _pt("f1", "socket", "QF3", note="холодильник"),
        _pt("o1", "outlet", "QF4"),
        _pt("o2", "outlet", "QF4"),
        _pt("b1", "socket", "QF5"),  # one socket with no name is still a socket
    ]
    cables = {f"QF{k}": "ВВГнг 3x2.5" for k in range(1, 6)}
    lines = line_classes(_plan(), _elec(points, cables))
    assert {g: c.purpose for g, c in lines.items()} == {
        "QF1": "light",
        "QF2": "socket",
        "QF3": "device",
        "QF4": "device",
        "QF5": "socket",
    }
    assert {g for g, c in lines.items() if c.rcd} == {"QF2", "QF3", "QF4", "QF5"}  # no light
    economy = line_classes(_plan(), _elec(points, cables, panel={"scheme": "economy"}))
    assert not any(c.rcd for c in economy.values())
    premium = line_classes(_plan(), _elec(points, cables, panel={"scheme": "premium"}))
    assert all(c.rcd for c in premium.values())


def _ids(points: list[dict[str, Any]], group: str) -> list[str]:
    return [p["id"] for p in points if p["group"] == group]


def _elec(points: list[dict[str, Any]], cables: dict[str, str], **extra: Any) -> Electrical:
    return Electrical.model_validate(
        {
            "points": points,
            "board": {"room": "k", "wall": "w1", "offset": 2000, "height": 1700},
            "cables": [
                {
                    "id": f"c_{g}",
                    "from": "board",
                    "to": [p["id"] for p in points if p["group"] == g],
                    "group": g,
                    "cable": mark,
                }
                for g, mark in cables.items()
            ],
            **extra,
        }
    )


def test_parsers() -> None:
    assert cable_section("ВВГнг 3х2,5") == 2.5
    assert cable_section("3x1.5") == 1.5 and cable_section("кабель") is None
    assert parse_breaker("C16") == ("C", 16) and parse_breaker("b10") == ("B", 10)
    assert parse_breaker("16 А") == ("C", 16) and parse_breaker("—") is None
    assert rating_for(17.0) == 20 and rating_for(3.0, 10) == 10


def test_breakers_by_kind_light_10_sockets_16_heavy_by_current() -> None:
    elec = _elec(
        [
            {"id": "l1", "room": "k", "type": "downlight", "ceiling": [500, 500], "group": "QF1"},
            _pt("s1", "socket", "QF2", count=2),
            _pt("o1", "socket", "QF3", note="духовка"),
        ],
        {"QF1": "3x1.5", "QF2": "3x2.5", "QF3": "3x2.5"},
    )
    panel = build_panel(_plan(), elec)
    assert panel is not None
    g = {x.group: x for x in panel.groups}
    assert (g["QF1"].kind, g["QF1"].breaker.rating) == (Kind.LIGHT, 10)
    assert (g["QF2"].kind, g["QF2"].breaker.rating) == (Kind.SOCKETS, 16)
    assert g["QF2"].power == 200  # two 100 W posts, an assumption
    assert g["QF3"].kind is Kind.HEAVY and g["QF3"].breaker.rating == 16  # a 2.5 cable carries 16
    assert all(gr.breaker.assumed for gr in panel.groups)


def test_source_power_and_breaker_win_over_defaults() -> None:
    elec = _elec(
        [_pt("s1", "socket", "QF1", power=3000)],
        {"QF1": "3x1.5"},
        groups={"QF1": {"breaker": "C25"}},
    )
    panel = build_panel(_plan(), elec)
    assert panel is not None
    grp = panel.groups[0]
    assert grp.power == 3000 and not grp.assumed and grp.breaker.label == "C25"
    texts = [w.text["ru"] for w in panel.warnings]
    assert any("не защищает кабель 3x1.5" in t for t in texts)  # 25 A on 1.5 mm²


def test_overloaded_group_is_split_into_lines_and_asked() -> None:
    elec = _elec(
        [
            _pt("s1", "socket", "QF1", room="b", note="бойлер"),
            _pt("s2", "socket", "QF1", room="b", note="пральна машина"),
            _pt("s3", "socket", "QF1", room="b"),
        ],
        {"QF1": "3x2.5"},
        panel={"backup": "none"},
    )
    panel = build_panel(_plan(), elec)
    assert panel is not None
    lines = {g.group: g for g in panel.groups}
    assert set(lines) == {"QF1", "QF1.2"}
    assert {ld.point for ld in lines["QF1"].loads} == {"s2", "s3"}  # 2.2 + 0.1 kW
    assert [ld.point for ld in lines["QF1.2"].loads] == ["s1"]
    assert all(g.current <= g.breaker.rating and g.split_of == "QF1" for g in lines.values())
    qs = {q.id: q for q in panel_questions(elec, panel, "ru")}
    split = qs["panel_split_QF1"]
    assert split.severity == "major" and "дифавтомат" in split.text and "QF1.2" in split.text
    assert "panel_backup" not in qs  # backup is set


def test_single_heavy_load_over_breaker_asks_for_cable() -> None:
    elec = _elec(
        [_pt("h1", "outlet", "QF1", note="варильна поверхня"), _pt("s1", "socket", "QF2")],
        {"QF1": "3x4", "QF2": "3x2.5"},
        panel={"input": 25, "backup": "none"},
    )
    panel = build_panel(_plan(), elec)
    assert panel is not None
    g = next(x for x in panel.groups if x.group == "QF1")
    assert g.power == 7200 and g.split_of is None  # a single appliance is not split
    q = next(q for q in panel_questions(elec, panel, "ru") if q.id == "panel_cable_QF1")
    assert "3x6" in q.text and "32 А" in q.text
    texts = [w.text["ru"] for w in panel.warnings]
    assert any("больше вводного автомата 25 А" in t for t in texts)


def test_schemes_rcd_curve_relay_spd_ats() -> None:
    points = [
        _pt("s1", "socket", "QF1"),
        _pt("s2", "socket", "QF2", room="b"),
        _pt("s3", "socket", "QF4", room="b"),
        {"id": "l1", "room": "k", "type": "light", "ceiling": [500, 500], "group": "QF3"},
        _pt("a1", "outlet", "QF5", note="кондиціонер"),
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x2.5", "QF3": "3x1.5", "QF4": "3x2.5", "QF5": "3x2.5"}

    def build(scheme: str, **kw: Any) -> dict[str, Device]:
        elec = _elec(points, cables, panel={"scheme": scheme, "backup": "inverter", **kw})
        panel = build_panel(_plan(), elec)
        assert panel is not None
        return {d.id: d for d in panel.devices}

    eco = build("economy")
    assert "KV1" in eco and "FV1" not in eco  # relay in every scheme
    assert "SA1" in eco and "KM1" not in eco and eco["QS3"].kind is DeviceKind.OUTPUT
    rcd = next(d for d in eco.values() if d.kind is DeviceKind.RCD)
    assert set(rcd.feeds) == {"QF2", "QF4"}  # wet groups under one RCD
    assert eco["QF1"].kind is DeviceKind.BREAKER and eco["QF1"].label == "C16"
    std = build("standard")
    assert "KV1" in std and "FV1" not in std
    assert "SA1" in std and "KM1" not in std  # a hybrid switches itself: bypass switch
    assert "KM1" in build("standard", inverter="basic")  # no switching of its own: ATS
    assert "KM1" in build("economy", ats=True)  # explicitly set wins
    # standard (decision 2026-11-16): wet groups on RCBOs, the dry kitchen sockets and the air
    # conditioner under the public zone RCD, lighting on a plain breaker
    assert all(std[g].kind is DeviceKind.DIFF for g in ("QF2", "QF4"))
    assert std["QF3"].kind is DeviceKind.BREAKER and std["QF3"].label == "C10"
    assert std["QF1"].kind is std["QF5"].kind is DeviceKind.BREAKER
    shared = [d for d in std.values() if d.kind is DeviceKind.RCD]
    assert [(d.feeds, d.label, d.title) for d in shared] == [
        (("QF1", "QF5"), "40 А 30 мА", "УЗО розеток: общая зона")
    ]
    prem = build("premium")
    assert "KV1" in prem and "FV1" in prem
    assert all(prem[g].kind is DeviceKind.DIFF for g in ("QF1", "QF2", "QF3", "QF4", "QF5"))
    assert prem["QF1"].label.startswith("B16") and prem["QF3"].label.startswith("B10")
    assert prem["QF5"].label.startswith("C16")  # air conditioner: inrush current


def test_mode_maps_to_scheme_and_backup_defaults_to_inverter_with_question() -> None:
    points = [
        _pt("s1", "socket", "QF1", note="холодильник"),
        _pt("s2", "socket", "QF2", room="b"),
        {"id": "l1", "room": "k", "type": "light", "ceiling": [500, 500], "group": "QF3"},
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x2.5", "QF3": "3x1.5"}
    elec = _elec(points, cables, mode="proper")
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.scheme == "premium"
    assert panel.backup == "inverter" and panel.backup_assumed
    assert not panel.input.assumed or panel.input.rating == 63
    reserved = {g.group for g in panel.groups if g.reserved}
    assert reserved == {"QF1", "QF3"}  # kitchen: sockets and fridge; lighting; bathroom: no
    qs = {q.id: q for q in panel_questions(elec, panel, "ru")}
    assert qs["panel_backup"].target == "panel.backup" and qs["panel_backup"].options
    assert qs["panel_input"].assumption == 63
    assert "panel_reserve" in qs


def test_panel_questions_follow_project_language() -> None:
    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, mode="proper")
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.dc is not None
    ru = {q.id: q for q in panel_questions(elec, panel, "ru")}
    uk = {q.id: q for q in panel_questions(elec, panel, "uk")}
    assert ru.keys() == uk.keys() and {"panel_backup", "panel_npe", "panel_pv"} <= uk.keys()
    assert uk["panel_backup"].text != ru["panel_backup"].text
    assert uk["panel_backup"].option_labels["none"] == "Без резерву"
    for q in uk.values():
        shown = [q.text, *(q.option_labels or {}).values()]
        assert not re.search("[ыэъё]", " ".join(shown), re.IGNORECASE), q.id


def test_panel_texts_have_both_languages() -> None:
    assert all(set(by_language) == {"ru", "uk"} for by_language in TEXT.values())


def test_backup_plug_reserve_bus_and_warning() -> None:
    points = [
        _pt("s1", "socket", "QF1", note="холодильник"),
        _pt("s2", "socket", "QF2", room="b"),
        {"id": "l1", "room": "k", "type": "light", "ceiling": [500, 500], "group": "QF3"},
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x2.5", "QF3": "3x1.5"}
    setup = {"scheme": "economy", "backup": "plug", "backup_power": 0.2}
    panel = build_panel(_plan(), _elec(points, cables, panel=setup))
    assert panel is not None
    sa = next(d for d in panel.devices if d.id == "SA1")
    after = panel.devices[panel.devices.index(sa) + 1 :]
    assert {d.group for d in after if d.group} == {g.group for g in panel.groups if g.reserved}
    texts = [w.text["ru"] for w in panel.warnings]
    assert any("вилка-вилка" in t for t in texts)
    assert any("пик резервной шины" in t for t in texts)
    ats = build_panel(_plan(), _elec(points, cables, panel={**setup, "ats": True}))
    assert ats is not None and any(d.kind is DeviceKind.ATS for d in ats.devices)


def test_reserve_kinds_for_quick_picks() -> None:
    points = [
        _pt("s1", "socket", "QF1", note="холодильник"),
        {"id": "l1", "room": "k", "type": "light", "ceiling": [500, 500], "group": "QF2"},
        _pt("f1", "outlet", "QF2", note="вентилятор", power=40),  # bathroom light with its fan
        _pt("ac", "outlet", "QF3", note="кондиционер", power=1500),
        _pt("ov", "socket", "QF4", note="духовка", power=3500),
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x1.5", "QF3": "3x2.5", "QF4": "3x2.5"}
    elec = _elec(points, cables, panel={"backup": "plug", "backup_power": 3})
    panel = build_panel(_plan(), elec)
    assert panel is not None
    block = reserve_data(panel, elec)
    assert block is not None
    kinds = {g["id"]: g["kind"] for g in cast(list[dict[str, Any]], block["items"])}
    assert kinds == {"QF1": "sockets", "QF2": "light", "QF3": "heavy", "QF4": "heavy"}
    # Share in the design peak: the oven is the occasional appliance, the fridge is steady
    share = {g["id"]: (g["steady"], g["peak"]) for g in cast(list[dict[str, Any]], block["items"])}
    assert share["QF4"] == (0, 3500) and share["QF1"] == (300, 0)


def test_charging_station_comes_in_through_a_plug() -> None:
    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, panel={"backup": "station"})
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.dc is None
    assert any(d.id == "SA1" for d in panel.devices)
    assert any("Зарядная станция" in w.text["ru"] for w in panel.warnings)
    assert "panel_battery" not in {q.id for q in panel_questions(elec, panel, "ru")}
    external = cast(dict[str, str], panel_data(panel, {}, "ЩР", "ru")["external"])
    assert external["id"] == "XP1" and "зарядной станции" in external["title"]
    with pytest.raises(ValidationError):
        _elec([_pt("s1", "socket", "QF1")], {}, panel={"backup": "station", "pv_strings": 1})


def test_panel_data_carries_catalog_models_and_texts() -> None:
    elec = _elec([_pt("s1", "socket", "QF1", room="b")], {"QF1": "3x2.5"})
    panel = build_panel(_plan(), elec)
    assert panel is not None
    data = panel_data(panel, {"QF1": 0x4E79A7}, "ЩР", "uk")
    devices = data["devices"]
    assert isinstance(devices, list)
    qf1 = next(d for d in devices if d["id"] == "QF1")
    assert qf1["key"] == "device:QF1" and qf1["model"]["id"] == "generic.diff"
    assert qf1["model"]["width"] == 35.0  # 2 modules of 17.5 mm
    assert data["groups"]["QF1"]["color"] == "#4e79a7"  # type: ignore[index]
    assert "автомат на групу, резерв: інвертор*" in data["texts"]["title"]  # type: ignore[index]
    assert data["earthing"] == "TN-C-S" and data["npe_relay"] is None
    # Full name and what it does, in the project language (decision 2026-11-28)
    assert qf1["name"] == "Диференційний автомат 1P+N"
    assert qf1["about"] == "автомат і захист від витоку струму в одному корпусі"
    assert all(d["name"] and d["about"] for d in devices)
    dc = cast(dict[str, Any], data["dc"])
    assert dc["devices"][0]["name"].startswith("Автоматичний вимикач акумулятора")
    tn_s = panel_data(panel, {}, "ЩР", "uk", earthing="TN-S", npe_relay=True)
    assert tn_s["earthing"] == "TN-S" and tn_s["npe_relay"] is True


def test_answers_to_panel_questions_apply_to_model(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    plan = {"name": "T", "default_wall_thickness": 100, "source": "text", "rooms": ROOMS}
    points = [_pt("s1", "socket", "QF1", room="b")]
    elec = {
        "points": points,
        "board": {"room": "k", "wall": "w1", "offset": 2000, "height": 1700},
        "cables": [{"id": "c1", "from": "board", "to": ["s1"], "group": "QF1", "cable": "3x2.5"}],
    }
    (project / "room.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), "utf-8")
    (project / "electrical.yaml").write_text(yaml.safe_dump(elec, allow_unicode=True), "utf-8")
    report = validate_project(project)
    ids = {q.id for q in report.auto_questions}
    assert {"panel_backup", "panel_input", "panel_reserve"} <= ids
    answers = {"answers": {"panel_backup": "none", "panel_input": 40, "panel_xyz": 1}}
    (project / "answers.yaml").write_text(yaml.safe_dump(answers), "utf-8")
    report = validate_project(project)
    assert report.electrical is not None
    assert report.electrical.panel.backup == "none" and report.electrical.panel.input == 40
    states = report.question_states
    assert states["panel_backup"] == "answered" and states["panel_input"] == "answered"
    assert "panel_reserve" not in states  # no backup, no question
    assert not report.errors
    assert any(i.path == "answers.panel_xyz" for i in report.warnings)
    stages = {r.stage: r for r in assess(report)}
    assert stages[Stage.PANEL].status.builds


def test_backup_power_answer_keeps_fraction(tmp_path: Path) -> None:
    """The backup power is kW with a fraction: 3.6 stays 3.6, not 3; the question closes."""
    project = tmp_path / "p"
    project.mkdir()
    plan = {"name": "T", "default_wall_thickness": 100, "source": "text", "rooms": ROOMS}
    elec = {
        "points": [_pt("s1", "socket", "QF1", room="b")],
        "board": {"room": "k", "wall": "w1", "offset": 2000, "height": 1700},
        "panel": {"backup": "inverter"},
    }
    (project / "room.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), "utf-8")
    (project / "electrical.yaml").write_text(yaml.safe_dump(elec, allow_unicode=True), "utf-8")
    assert "panel_backup_power" in {q.id for q in validate_project(project).auto_questions}
    (project / "answers.yaml").write_text(yaml.safe_dump({"answers": {"panel_backup_power": 3.6}}))
    report = validate_project(project)
    assert report.electrical is not None and report.electrical.panel.backup_power == 3.6
    assert report.question_states["panel_backup_power"] == "answered"


def test_unknown_brand_is_an_error() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="нет в каталоге"):
        Electrical.model_validate({"panel": {"brand": "acme"}})


def test_din_rows_keep_devices_whole() -> None:
    elec = _elec(
        [_pt(f"s{k}", "socket", f"QF{k}") for k in range(1, 9)],
        {f"QF{k}": "3x2.5" for k in range(1, 9)},
    )
    panel = build_panel(_plan(), elec)
    assert panel is not None
    rows = din_rows(panel.devices, 12)
    assert all(sum(d.modules for d in r) <= 12 for r in rows)
    assert [d for r in rows for d in r] == list(panel.devices)


def _breakers(n: int, kind: DeviceKind = DeviceKind.BREAKER) -> list[Device]:
    return [Device(f"QF{k}", kind, "C16", "", group=f"QF{k}") for k in range(1, n + 1)]


def test_panel_rows_by_kind_never_wider_than_rail() -> None:
    common = [
        Device("KV1", DeviceKind.RELAY, "63 А", ""),
        Device("QS1", DeviceKind.INPUT, "C63 2P", ""),
    ]
    devices = common + _breakers(13) + _breakers(3, DeviceKind.DIFF)
    rows = panel_rows(devices, 12)
    assert rows is not None
    assert [d.id for d in rows[0]] == ["QS1", "KV1"]  # shared devices on their own rail, in order
    assert [len(r) for r in rows] == [2, 12, 1, 3]  # breakers 12 + 1, RCBOs separately
    assert all(sum(d.modules for d in r) <= 12 for r in rows)
    assert panel_rows([Device("KM1", DeviceKind.ATS, "АВР", "")], 3) is None  # wider than a rail


def _rcd(rid: str, *groups: str) -> Device:
    return Device(rid, DeviceKind.RCD, "40 А 30 мА", "УЗО розеток", feeds=groups)


def _under(*groups: str) -> list[Device]:
    return [Device(g, DeviceKind.BREAKER, "C16", "", group=g) for g in groups]


def test_rcd_blocks_join_an_rcd_with_its_breakers() -> None:
    devices = [*_breakers(2), _rcd("QD1", "QF5", "QF6"), *_under("QF5", "QF6", "QF7")]
    blocks = [[d.id for d in b] for b in rcd_blocks(devices)]
    assert blocks == [["QF1"], ["QF2"], ["QD1", "QF5", "QF6"], ["QF7"]]


def test_panel_rows_never_split_an_rcd_block_that_fits_a_rail() -> None:
    """An RCD and its breakers (5 modules) do not fit the 2 modules left after ten breakers:
    the block starts a new rail instead of leaving its RCD alone at the end (2026-11-28)."""
    block = [_rcd("QD1", "QF20", "QF21", "QF22"), *_under("QF20", "QF21", "QF22")]
    rows = panel_rows([*_breakers(10), *block, *_breakers(2)], 12)
    assert rows is not None
    assert [[d.id for d in r] for r in rows] == [
        [f"QF{k}" for k in range(1, 11)],
        ["QD1", "QF20", "QF21", "QF22", "QF1", "QF2"],
    ]
    # A block wider than a rail is split device by device, as before
    wide = [
        _rcd("QD1", *(f"QF{k}" for k in range(20, 32))),
        *_under(*(f"QF{k}" for k in range(20, 32))),
    ]
    rows = panel_rows([*_breakers(3), *wide], 12)
    assert rows is not None
    assert [sum(d.modules for d in r) for r in rows] == [12, 5]
    assert rows[0][3].id == "QD1"  # the wide block starts right after the breakers


def test_busbar_runs_of_an_rcd_block_moved_to_a_new_rail() -> None:
    """The block on a rail of its own: the RCD is wired from the bus (alone, no comb), its
    breakers on their own piece; the breakers before it keep theirs."""
    block = [_rcd("QD1", "QF20", "QF21", "QF22"), *_under("QF20", "QF21", "QF22")]
    devices = [*_breakers(10), *block]
    rows = panel_rows(devices, 12)
    assert rows is not None
    panel = _rails(*rows)
    assert busbar_runs(panel) == [(1, 10), (1, 3)]


def test_every_device_kind_has_a_full_name_and_what_it_does() -> None:
    """Decision 2026-11-28: the viewer explains each device without the trade abbreviations."""
    for kind in DeviceKind:
        assert set(FULL_NAME[kind]) == set(ABOUT[kind]) == {"ru", "uk"}, kind
    for key, names in FULL_NAME.items():
        for name in names.values():
            assert not re.search(r"\b(АВ|АВДТ|БП|БЖ|УЗИП|ПЗІП|АВР)\b", name), (key, name)
            assert not re.search(r"\b[BCD]\d+\b|\d+ А", name), (key, name)  # no rating
    breaker = Device("QF1", DeviceKind.BREAKER, "C16", "", group="QF1")
    assert device_full_name(breaker, "ru") == "Автоматический выключатель 1P"
    assert device_full_name(replace(breaker, poles=3), "uk") == "Автоматичний вимикач 3P"
    diff = Device("QF2", DeviceKind.DIFF, "C16 30 мА 4P", "", group="QF2", poles=4)
    assert device_full_name(diff, "ru") == "Дифференциальный автомат 3P+N"
    rcd = _rcd("QD1", "QF8", "QF9")
    assert device_full_name(rcd, "ru") == "УЗО (устройство защитного отключения) 2P"
    assert device_about(rcd, "ru").startswith("отключает свои группы при утечке тока")
    assert device_about(breaker, "ru") == "отключает линию при перегрузке и коротком замыкании"


def test_rcd_purpose_names_the_groups_it_protects() -> None:
    rcd = Device(
        "QD2", DeviceKind.RCD, "40 А 30 мА", "УЗО розеток: спальная зона", feeds=("QF8", "QF9")
    )
    assert rcd_purpose(rcd, "ru") == "УЗО розеток: спальная зона — защищает QF8, QF9"
    assert rcd_purpose(replace(rcd, title="ПЗВ розеток"), "uk") == "ПЗВ розеток — захищає QF8, QF9"
    relay = Device("KV1", DeviceKind.RELAY, "63 А", "Реле напряжения")
    assert rcd_purpose(relay, "ru") == "Реле напряжения"


def test_smallest_enclosure_that_fits() -> None:
    devices = [Device("QS1", DeviceKind.INPUT, "C63 2P", ""), *_breakers(10)]
    enc, rows, note = choose_enclosure(devices)
    assert enc.article == "VS212PD" and len(rows) == 2 and note is None
    assert (enc.width, enc.height) == (282.0, 377.0)
    enc, rows, note = choose_enclosure([*devices, *_breakers(14)])  # 24 breakers
    assert enc.article == "VS312PD"  # 3 × 12 has fewer modules than 2 × 18
    assert all(sum(d.modules for d in r) <= enc.per_row for r in rows)


def test_enclosure_takes_18_module_rails_before_an_on_site_box() -> None:
    # 16 modules of shared devices and 26 breakers fit 4 × 18 but not 4 × 12: one catalogue
    # panel with wider rails, no remark; more than 72 modules — an on-site box and a remark
    common = [
        Device("QS1", DeviceKind.INPUT, "C63 2P", ""),
        Device("KV1", DeviceKind.RELAY, "63 А", ""),
        Device("QS2", DeviceKind.FEED, "C32 2P", ""),
        Device("SA1", DeviceKind.CHANGEOVER, "I-0-II", ""),
        Device("QS3", DeviceKind.OUTPUT, "C32 2P", ""),
        Device("KM2", DeviceKind.CONTACTOR, "63 А 2P", ""),
        Device("KM3", DeviceKind.CONTACTOR, "25 А 2P", ""),
    ]
    devices = [*common, *_breakers(26)]
    enc, rows, note = choose_enclosure(devices)
    assert enc.article == "VS318PD" and note is None  # 3 × 18: the smallest that takes them
    assert all(sum(d.modules for d in r) <= 18 for r in rows)
    enc, _, note = choose_enclosure(devices, "VS418PD")  # asked: the same panel
    assert enc.article == "VS418PD" and note is None
    enc, rows, note = choose_enclosure([*common, *_breakers(70)])
    assert enc.per_row == 12 and not enc.article and note is not None  # on-site, more rails
    assert all(sum(d.modules for d in r) <= 12 for r in rows)


def test_asked_enclosure_and_fallbacks() -> None:
    devices = [Device("QS1", DeviceKind.INPUT, "C63 2P", ""), *_breakers(10)]
    enc, _, note = choose_enclosure(devices, "VS418PD")
    assert enc.article == "VS418PD" and note is None
    enc, _, note = choose_enclosure(devices, "VS112PD")  # does not fit: larger, with a remark
    assert enc.article == "VS212PD" and note is not None and "VS112PD" in note.text["ru"]
    many = [*devices, *_breakers(80)]
    enc, rows, note = choose_enclosure(many)  # fits nowhere: on-site enclosure
    assert not enc.article and enc.rows == len(rows) and note is not None
    assert enc.per_row == 12  # as narrow as the catalogue: more rails, not wider ones
    assert all(sum(d.modules for d in r) <= enc.per_row for r in rows)


def test_enclosure_catalog_is_hager_golf_and_goes_to_epd() -> None:
    assert {e.article for e in ENCLOSURES} >= {"VS112PD", "VS418PD"}
    assert all(e.per_row * 17.5 < e.width for e in ENCLOSURES)  # rail inside the enclosure
    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, panel={"enclosure": "VS218PD"})
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.enclosure is not None
    data = panel_data(panel, {}, "ЩР", "ru")
    enc = data["enclosure"]
    assert isinstance(enc, dict) and enc["title"] == "Hager Golf VS218PD" and enc["per_row"] == 18
    devices = data["devices"]
    assert isinstance(devices, list) and all("row" in d for d in devices)


def test_unknown_enclosure_is_an_error() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="щита «VX1» нет в каталоге"):
        Electrical.model_validate({"panel": {"enclosure": "VX1"}})


def test_inverter_gets_battery_box_with_assumptions_and_questions() -> None:
    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"})
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.backup == "inverter" and panel.dc is not None
    dc = panel.dc
    assert (dc.voltage, dc.voltage_assumed, dc.power) == (48, True, 5.0)
    assert dc.rating == 125 and dc.cable == 35  # 5 kW / 48 V ≈ 104 A → 125 A, 35 mm²
    assert [d.id for d in dc.devices] == ["QB1"]  # no solar panels
    assert dc.enclosure.article == "VS112PD"
    assert any("АКБ 48 В" in w.text["ru"] for w in panel.warnings)
    assert [d.id for d in panel.all_devices][-1] == "QB1"
    questions = {q.id: q for q in panel_questions(elec, panel, "ru")}
    assert {"panel_battery", "panel_pv", "panel_dc_place", "panel_backup_power"} <= set(questions)
    power = questions["panel_backup_power"]
    assert (power.target, power.unit, power.assumption) == ("panel.backup_power", "кВт", 5.0)
    assert power.text.startswith("Мощность инвертора")


def test_battery_box_from_source_with_pv_strings() -> None:
    setup = {"backup": "inverter", "backup_power": 8, "battery_voltage": 48, "pv_strings": 2}
    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, panel=setup)
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.dc is not None
    dc = panel.dc
    assert dc.rating == 200 and dc.cable == 70  # 8 kW / 48 V ≈ 167 A
    assert [d.id for d in dc.devices] == ["QB1", "QP1", "FP1", "QP2", "FP2"]
    assert (dc.enclosure.rows, dc.enclosure.per_row) == (2, 12)  # 13 modules: two rails of 12
    ids = {q.id for q in panel_questions(elec, panel, "ru")}
    assert "panel_battery" not in ids and "panel_pv" not in ids
    assert "panel_backup_power" not in ids  # given in the source
    data = panel_data(panel, {}, "ЩР", "ru")
    block = data["dc"]
    assert isinstance(block, dict) and block["pv_strings"] == 2
    assert block["battery"]["rating"] == 200
    assert block["texts"]["kwh"] == "кВт·ч"  # capacity unit in the project language
    uk = panel_data(panel, {}, "ЩР", "uk")["dc"]
    assert isinstance(uk, dict) and uk["texts"]["kwh"] == "кВт·год"


def test_no_battery_box_without_inverter() -> None:
    import pytest
    from pydantic import ValidationError

    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, panel={"backup": "plug"})
    panel = build_panel(_plan(), elec)
    assert panel is not None and panel.dc is None
    power = next(q for q in panel_questions(elec, panel, "uk") if q.id == "panel_backup_power")
    assert power.assumption is None and power.text.startswith("Потужність генератора")
    with pytest.raises(ValidationError, match="только с инвертором"):
        Electrical.model_validate({"panel": {"backup": "none", "pv_strings": 1}})


def test_inverter_output_breaker_and_npe_question() -> None:
    from floorplan_engine.validation.assess import severity

    elec = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"})
    panel = build_panel(_plan(), elec)
    assert panel is not None
    ids = [d.id for d in panel.devices]
    assert ids.index("QS3") == ids.index("SA1") + 1  # inverter output next to the switch
    assert any("N з PE" in w.text["uk"] and w.severity == "major" for w in panel.warnings)
    qs = {q.id: q for q in panel_questions(elec, panel, "ru")}
    assert severity(qs["panel_npe"]).value == "major"
    assert qs["panel_inverter"].options == ["hybrid", "basic"]
    answered = _elec([_pt("s1", "socket", "QF1")], {"QF1": "3x2.5"}, panel={"npe_relay": "no"})
    panel = build_panel(_plan(), answered)
    assert panel is not None
    assert any("контактор N–PE" in w.text["ru"] for w in panel.warnings)
    assert "panel_npe" not in {q.id for q in panel_questions(answered, panel, "ru")}


def _three_phase(**panel: Any) -> tuple[BoardPanel, Electrical]:
    points = [
        _pt("cook", "outlet", "QF1", note="варочная панель"),
        _pt("oven", "outlet", "QF2", note="духовка"),
        _pt("wash", "outlet", "QF3", room="b", note="стиральная машина"),
        _pt("s1", "socket", "QF4", count=4),
        _pt("l1", "light", "QF5"),
        _pt("l2", "light", "QF6", room="b"),
    ]
    elec = Electrical.model_validate(
        {"panel": {"phases": 3, "backup": "none", **panel}, "points": points}
    )
    built = build_panel(_plan(), elec)
    assert built is not None
    return built, elec


def test_three_phase_panel() -> None:
    """Three phases: main switch and surge protector 3P+N, a relay per phase, the cooktop on its
    3P breaker with a five-core cable, the other groups spread over the phases."""
    panel, elec = _three_phase(scheme="premium")
    by_id = {d.id: d for d in panel.devices}
    assert by_id["QS1"].label.endswith("4P") and by_id["QS1"].modules == 4
    assert [by_id[k].phase for k in ("KV1", "KV2", "KV3")] == ["L1", "L2", "L3"]
    assert by_id["FV1"].modules == 4
    cook = by_id["QF1"]
    assert cook.phase == "3P" and cook.label == "B16 30 мА 4P" and cook.modules == 4
    assert device_name(cook, "ru") == "Дифавтомат 3P+N B16 30 мА"
    groups = {g.group: g for g in panel.groups}
    assert groups["QF1"].current == pytest.approx(7200 / 230 / 3)
    assert {groups[g].phase for g in ("QF2", "QF3", "QF4", "QF5", "QF6")} <= {"L1", "L2", "L3"}
    assert groups["QF5"].phase != groups["QF6"].phase  # lighting on two phases
    assert len({groups[g].phase for g in ("QF2", "QF3", "QF4")}) == 3  # appliances spread out
    assert heavy_cable(elec, "QF1", [p for p in elec.points if p.group == "QF1"]) == "5x2.5"
    assert sum(panel.phase_loads.values()) == pytest.approx(panel.installed)
    assert "3 фазы, 400 В" in panel_title(panel, "ЩР", "ru")
    data = panel_data(panel, {}, "ЩР", "ru")
    assert data["phases"] == 3 and set(cast(dict[str, float], data["phase_loads"])) == {
        "L1",
        "L2",
        "L3",
    }


def test_device_name_rcd_by_rating_not_zone() -> None:
    """Three zone RCDs of one rating are one purchase line: the zone stays in the title."""
    rcd = Device(
        "QD2", DeviceKind.RCD, "40 А 30 мА", "УЗО розеток: общая зона", None, ("QF1",), True, False
    )
    assert device_name(rcd, "ru") == "УЗО 2P 40 А 30 мА"
    assert device_name(rcd, "uk") == "ПЗВ 2P 40 А 30 мА"
    assert device_name(rcd, "ru", short=True) == "УЗО 2P 40 А 30 мА"


def test_three_phase_weak_spots_and_questions() -> None:
    """The input question is per phase; a phase above the main breaker; a three-phase appliance
    listed for the backup bus; unset phases ask a question with one phase as the assumption."""
    panel, elec = _three_phase(input=16)
    texts = [w.text["ru"] for w in panel.warnings]
    assert any(t.startswith("Расчётный ток фазы") for t in texts)
    asked = {q.id: q for q in panel_questions(elec, panel, "ru")}
    assert "panel_phases" not in asked
    backup, _ = _three_phase(backup="plug", reserve=["QF1", "QF5"])
    assert any("трёхфазный прибор" in w.text["ru"] for w in backup.warnings)
    assert not next(g for g in backup.groups if g.group == "QF1").reserved
    reserve = {d.phase for d in backup.devices if d.reserve or d.id == "SA1"}
    assert len(reserve) == 1  # the backup source has one phase
    single = Electrical.model_validate({"points": [_pt("s1", "socket", "QF1")]})
    one = build_panel(_plan(), single)
    assert one is not None and one.phases == 1 and one.phase_loads == {}
    q = next(q for q in panel_questions(single, one, "ru") if q.id == "panel_phases")
    assert q.target == "panel.phases" and q.assumption == 1


def test_reserve_groups_gather_the_lines_of_a_model_group() -> None:
    def group(name: str) -> SimpleNamespace:
        return SimpleNamespace(group=name)

    lines = [group(n) for n in ("QF1", "QF1.2", "QF1.3", "QF2", "QF8.2", "QF8.2.2")]
    panel = cast(BoardPanel, SimpleNamespace(groups=lines))
    points = [group(n) for n in ("QF1", "QF2", "QF8.2")]
    model = cast(Electrical, SimpleNamespace(points=points, cables=[]))
    assert {k: [g.group for g in v] for k, v in reserve_groups(panel, model).items()} == {
        "QF1": ["QF1", "QF1.2", "QF1.3"],
        "QF2": ["QF2"],
        "QF8.2": ["QF8.2", "QF8.2.2"],  # a dot in the model's own group name stays
    }


def test_group_without_cable_gets_the_wiring_assumption() -> None:
    """No cable in the model: the panel takes the type the wiring lays (light 3x1.5, sockets
    3x2.5, a heavy load by its breaker), marks it as assumed and checks the breaker against it
    all the same; one note for the panel instead of one per group."""
    points = [
        _pt("l1", "light", "QF1", ceiling=[500, 500], height=None, wall=None, offset=None),
        _pt("s1", "socket", "QF2"),
        _pt("o1", "outlet", "QF3", note="духовой шкаф", power=3500),
        _pt("s2", "socket", "QF4"),
    ]
    panel = build_panel(_plan(), _elec(points, {"QF4": "ВВГнг 3x2.5"}))
    assert panel is not None
    groups = {g.group: g for g in panel.groups}
    assert [(groups[g].cable, groups[g].cable_assumed) for g in ("QF1", "QF2", "QF4")] == [
        ("3x1.5", True),
        ("3x2.5", True),
        ("ВВГнг 3x2.5", False),
    ]
    assert groups["QF3"].cable == heavy_cable(
        _elec(points, {}), "QF3", [p for p in _elec(points, {}).points if p.group == "QF3"]
    )
    assert groups["QF2"].section == 2.5 and groups["QF1"].section == 1.5
    texts = [w.text["ru"] for w in panel.warnings]
    assert not any("нет марки кабеля" in t or "не прочитать сечение" in t for t in texts)
    assert sum("приняты типовые" in t for t in texts) == 1
    assert any("(3 групп)" in t for t in texts)


def test_short_device_names_for_the_panel_table() -> None:
    """The panel table writes АВ / АВДТ, the estimate keeps the full names."""
    points = [_pt("s1", "socket", "QF1"), _pt("w1", "socket", "QF2", room="b")]
    economy = build_panel(_plan(), _elec(points, {}, panel={"scheme": "economy"}))
    standard = build_panel(_plan(), _elec(points, {}))
    assert economy is not None and standard is not None
    breaker = next(d for d in economy.devices if d.group == "QF1")
    assert device_name(breaker, "ru", short=True) == "АВ 1P C16"
    assert device_name(breaker, "ru") == "Автомат 1P C16"
    rcbo = next(d for d in standard.devices if d.group == "QF2")
    assert device_name(rcbo, "uk", short=True).startswith("АВДТ 1P+N C16")


def _rails(*rows: list[Device], phases: int = 1) -> BoardPanel:
    devices = tuple(d for r in rows for d in r)
    return cast(BoardPanel, SimpleNamespace(devices=devices, rows=rows, phases=phases))


def test_busbar_runs_follow_how_the_rails_are_fed() -> None:
    """A comb busbar piece per run of neighbours fed together: shared devices are joined by
    jumpers, a lone device is wired, backup and the groups under a shared RCD get their own
    pieces; RCBO rails take a double comb (L + N)."""
    common = [
        Device("QS1", DeviceKind.INPUT, "C63 2P", ""),
        Device("KV1", DeviceKind.RELAY, "", ""),
    ]
    main = _breakers(5)
    backup = [replace(d, id=f"QF{k}", group=f"QF{k}", reserve=True) for k, d in enumerate(main, 6)]
    rcd = Device("QD1", DeviceKind.RCD, "40 А 30 мА", "", feeds=("QF11", "QF12"))
    wet = [Device(f"QF{k}", DeviceKind.BREAKER, "C16", "", group=f"QF{k}") for k in (11, 12)]
    diffs = _breakers(3, DeviceKind.DIFF)
    lone = [Device("QF20", DeviceKind.DIFF, "C16", "", group="QF20", reserve=True)]
    panel = _rails(common, main + backup[:2], [*main[:1], rcd, *wet], diffs + lone)
    # 5 main + 2 backup; a breaker with the RCD (1 + 2 modules), two under the RCD; 3 RCBOs
    assert busbar_runs(panel) == [(1, 5), (1, 2), (1, 3), (1, 2), (2, 6)]
    assert busbars(panel) == {1: 1, 2: 1}  # all pieces are cut from one 1 m bar per kind
    assert busbar_runs(_rails(common)) == [] and busbars(_rails(common)) == {}


def test_busbars_three_phase_and_bars_by_length() -> None:
    main, backup = _breakers(12), [replace(d, reserve=True) for d in _breakers(4)]
    three = _rails(main, backup, _breakers(2, DeviceKind.DIFF), phases=3)
    # Main bus on three phases (RCBOs with N), the backup bus on one
    assert busbar_runs(three) == [(3, 12), (1, 4), (4, 4)]
    assert busbars(three) == {1: 1, 3: 1, 4: 1}
    # 5 rails of 12 modules: 60 modules do not fit a 54-module bar
    assert busbars(_rails(*[_breakers(12) for _ in range(5)])) == {1: 2}


def test_thermostat_line_is_an_appliance_and_heavy_for_the_backup_bus() -> None:
    """Floor heating is an appliance line (not sockets) and, like an air conditioner, a heavy
    one for the quick picks of the backup bus."""
    points = [
        _pt("t1", "thermostat", "QF1"),
        _pt("t2", "thermostat", "QF1"),
        _pt("s1", "socket", "QF2"),
        _pt("s2", "socket", "QF2"),
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x2.5"}
    lines = line_classes(_plan(), _elec(points, cables))
    assert {g: c.purpose for g, c in lines.items()} == {"QF1": "device", "QF2": "socket"}
    elec = _elec(points, cables, panel={"backup": "plug", "backup_power": 3})
    panel = build_panel(_plan(), elec)
    assert panel is not None
    heating = next(g for g in panel.groups if g.group == "QF1")
    assert heating.power == 3000 and heating.kind.value == "sockets"
    block = reserve_data(panel, elec)
    assert block is not None
    kinds = {g["id"]: g["kind"] for g in cast(list[dict[str, Any]], block["items"])}
    assert kinds == {"QF1": "heavy", "QF2": "sockets"}


def _protection_elec(scheme: str, **panel: Any) -> Electrical:
    points = [
        _pt("s1", "socket", "QF1"),
        {"id": "l1", "room": "k", "type": "light", "ceiling": [500, 500], "group": "QF2"},
        {"id": "l2", "room": "b", "type": "light", "ceiling": [500, 500], "group": "QF3"},
        {"id": "l3", "room": "k", "type": "light", "ceiling": [900, 900], "group": "QF4"},
        _pt("t1", "thermostat", "QF5", height=1500),
        _pt("s2", "socket", "QF6", room="b"),
        _pt("tw", "socket", "QF6", room="b", note="рушникосушка"),
    ]
    cables = {"QF1": "3x2.5", "QF2": "3x1.5", "QF3": "3x1.5", "QF4": "3x1.5"}
    cables |= {"QF5": "3x2.5", "QF6": "3x2.5"}
    setup = {"scheme": scheme, "backup": "none", **panel}
    return _elec(points, cables, panel=setup, groups={"QF4": {"rcd": "30 мА"}})


def test_standard_wet_on_rcbos_dry_under_shared_rcds_lighting_without() -> None:
    """Decision 2026-11-16: in standard the bathroom sockets with the towel rail on an RCBO,
    floor heating and the kitchen socket protected; lighting, wet room too, on plain breakers,
    lighting with an rcd in the model on its own RCBO. Floor heating and the kitchen socket are
    each the only group of their shared RCD, so RCBOs (decision 2026-11-29). The towel rail in
    the bathroom sockets is no weak spot."""
    elec = _protection_elec("standard")
    panel = build_panel(_plan(), elec)
    assert panel is not None
    by_id = {d.id: d for d in panel.devices}
    assert all(by_id[g].kind is DeviceKind.DIFF for g in ("QF1", "QF4", "QF5", "QF6"))
    assert by_id["QF4"].label == "C10 30 мА"
    assert not [d for d in panel.devices if d.kind is DeviceKind.RCD]
    assert all(by_id[g].kind is DeviceKind.BREAKER for g in ("QF2", "QF3"))
    assert by_id["QF2"].label == by_id["QF3"].label == "C10"  # no "30 мА"
    classes = line_classes(_plan(), elec)
    assert {g for g, c in classes.items() if c.rcd} == {"QF1", "QF4", "QF5", "QF6"}
    assert not [w for w in panel.warnings if w.group == "QF6"]
    assert TEXT["rcd_public"]["uk"] == "ПЗВ розеток: загальна зона"
    assert TEXT["rcd_private"]["uk"] == "ПЗВ розеток: спальна зона"
    assert TEXT["rcd_heating"]["uk"] == "ПЗВ теплої підлоги"
    assert "rcd_light" not in TEXT


ZONE_ROOMS = [
    *ROOMS,
    {
        "id": "bed",
        "name": "Спальня",
        "origin": [0, 4000],
        "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
    },
    {
        "id": "kid",
        "name": "Детская",
        "origin": [4000, 4000],
        "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
    },
    {
        "id": "hall",
        "name": "Коридор",
        "origin": [0, 8000],
        "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
    },
    {
        "id": "loggia",
        "name": "Лоджия",
        "origin": [4000, 8000],
        "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
    },
]


def _zones_plan() -> Plan:
    return Plan.model_validate(
        {"name": "T", "default_wall_thickness": 100, "source": "text", "rooms": ZONE_ROOMS}
    )


def _zones_elec(**panel: Any) -> Electrical:
    points = [
        _pt("k1", "socket", "QF1"),
        _pt("k2", "socket", "QF2", note="стиральная машина"),
        _pt("b1", "socket", "QF3", room="bed"),
        _pt("b2", "socket", "QF3", room="hall"),  # a bedroom group reaching the hall: private
        _pt("c1", "socket", "QF4", room="kid"),
        _pt("h1", "socket", "QF5", room="hall"),
        _pt("h2", "socket", "QF5", room="bed"),  # the hall first: public
        _pt("lg", "socket", "QF6", room="loggia"),
        _pt("t1", "thermostat", "QF7", room="bed"),
        _pt("t2", "thermostat", "QF8", room="kid"),
        _pt("t3", "thermostat", "QF9", room="hall"),
        _pt("t4", "thermostat", "QF10", room="b"),
        _pt("w1", "socket", "QF11", room="b"),
        {"id": "l1", "room": "bed", "type": "light", "ceiling": [500, 500], "group": "QF12"},
    ]
    cables = {f"QF{k}": "3x2.5" for k in range(1, 12)} | {"QF12": "3x1.5"}
    return _elec(points, cables, panel={"scheme": "standard", "backup": "none", **panel})


def test_standard_zones_floor_heating_and_water_appliances() -> None:
    """Decision 2026-11-16: four floor heating lines under one RCD (the bathroom's too), the
    bedroom and nursery sockets under the private zone RCD, the kitchen, hall and loggia under
    the public one; the washer in the kitchen and the bathroom sockets on RCBOs; lighting on a
    breaker. RCDs stand floor heating first, then the private and the public zone."""
    panel = build_panel(_zones_plan(), _zones_elec())
    assert panel is not None
    by_id = {d.id: d for d in panel.devices}
    rcds = [d for d in panel.devices if d.kind is DeviceKind.RCD]
    assert [(d.id, d.feeds, d.label, d.title) for d in rcds] == [
        ("QD1", ("QF7", "QF8", "QF9", "QF10"), "40 А 30 мА", "УЗО тёплого пола"),
        ("QD2", ("QF3", "QF4"), "40 А 30 мА", "УЗО розеток: спальная зона"),
        ("QD3", ("QF1", "QF5", "QF6"), "40 А 30 мА", "УЗО розеток: общая зона"),
    ]
    assert by_id["QF2"].kind is by_id["QF11"].kind is DeviceKind.DIFF
    assert by_id["QF12"].kind is DeviceKind.BREAKER and by_id["QF12"].label == "C10"
    ids = [d.id for d in panel.devices if d.kind in (DeviceKind.RCD, DeviceKind.BREAKER)]
    assert ids.index("QD1") < ids.index("QF7") < ids.index("QD2") < ids.index("QF3")
    assert ids.index("QD3") < ids.index("QF1")  # breakers follow their RCD
    # the same on a three-phase panel: each RCD with its groups on one phase
    three = build_panel(_zones_plan(), _zones_elec(phases=3))
    assert three is not None
    by_id = {d.id: d for d in three.devices}
    for rcd in (d for d in three.devices if d.kind is DeviceKind.RCD):
        assert rcd.phase in ("L1", "L2", "L3")
        assert {by_id[g].phase for g in rcd.feeds} == {rcd.phase}


def test_standard_reserve_bus_and_master_parts_have_their_own_shared_rcds() -> None:
    """Each bus and each master switch part has its own RCDs: the kitchen sockets go to the
    backup bus by default, the groups the master switch cuts get RCDs behind the contactor; a
    part with a single group takes an RCBO instead (decision 2026-11-29)."""
    panel = build_panel(_zones_plan(), _zones_elec(backup="inverter"))
    assert panel is not None
    rcds = [d for d in panel.devices if d.kind is DeviceKind.RCD]
    assert [(d.id, d.feeds, d.reserve) for d in rcds] == [
        ("QD1", ("QF7", "QF8", "QF9", "QF10"), False),
        ("QD2", ("QF3", "QF4"), False),
        ("QD3", ("QF5", "QF6"), False),
    ]
    by_id = {d.id: d for d in panel.devices}
    # the kitchen socket alone on the backup bus: an RCBO, not a public RCD of its own
    assert (by_id["QF1"].kind, by_id["QF1"].reserve) == (DeviceKind.DIFF, True)
    cut = build_panel(_zones_plan(), _zones_elec(master=True, master_off=["QF3", "QF7"]))
    assert cut is not None
    rcds = [d for d in cut.devices if d.kind is DeviceKind.RCD]
    assert [(d.id, d.feeds, d.master) for d in rcds] == [
        ("QD1", ("QF8", "QF9", "QF10"), False),
        ("QD2", ("QF1", "QF5", "QF6"), False),
    ]
    by_id = {d.id: d for d in cut.devices}
    assert [(by_id[g].kind, by_id[g].master) for g in ("QF4", "QF7", "QF3")] == [
        (DeviceKind.DIFF, False),
        (DeviceKind.DIFF, True),
        (DeviceKind.DIFF, True),
    ]


def test_standard_shared_rcd_above_63_a_takes_a_second_one() -> None:
    """Groups whose design current passes 63 A are split over two RCDs of the zone, in order,
    the second labelled "(2)"; a part left with one group takes an RCBO instead (decision
    2026-11-29), and the "(2)" goes to the next shared RCD; economy keeps one RCD as before."""
    ks = (1, 2, 3, 4)
    points = [_pt(f"o{k}", "outlet", f"QF{k}", note=f"прибор {k}", power=7000) for k in ks]
    cables = {f"QF{k}": "3x6" for k in ks}
    panel = build_panel(_plan(), _elec(points, cables, panel={"scheme": "standard"}))
    assert panel is not None
    rcds = [d for d in panel.devices if d.kind is DeviceKind.RCD]
    assert [(d.feeds, d.label, d.title) for d in rcds] == [
        (("QF1", "QF2"), "63 А 30 мА", "УЗО розеток: общая зона"),
        (("QF3", "QF4"), "63 А 30 мА", "УЗО розеток: общая зона (2)"),
    ]
    cables3 = {g: m for g, m in cables.items() if g != "QF4"}
    three = build_panel(_plan(), _elec(points[:3], cables3, panel={"scheme": "standard"}))
    assert three is not None
    rcds = [d for d in three.devices if d.kind is DeviceKind.RCD]
    assert [(d.feeds, d.title) for d in rcds] == [(("QF1", "QF2"), "УЗО розеток: общая зона")]
    assert {d.id: d.kind for d in three.devices}["QF3"] is DeviceKind.DIFF
    wet = [dict(p, room="b") for p in points]
    economy = build_panel(_plan(), _elec(wet, cables, panel={"scheme": "economy"}))
    assert economy is not None
    rcds = [d for d in economy.devices if d.kind is DeviceKind.RCD]
    assert [(d.feeds, d.label) for d in rcds] == [(("QF1", "QF2", "QF3", "QF4"), "63 А 30 мА")]


def test_floor_heating_is_protected_in_economy_under_the_shared_rcd() -> None:
    panel = build_panel(_plan(), _protection_elec("economy"))
    assert panel is not None
    by_id = {d.id: d for d in panel.devices}
    rcd = next(d for d in panel.devices if d.kind is DeviceKind.RCD)
    assert set(rcd.feeds) == {"QF4", "QF5", "QF6"}  # model rcd, floor heating, wet sockets
    assert rcd.title == "УЗО мокрых зон и тёплого пола"
    assert by_id["QF5"].kind is DeviceKind.BREAKER
    assert by_id["QF1"].kind is by_id["QF2"].kind is DeviceKind.BREAKER  # dry: unchanged
    assert by_id["QF3"].kind is DeviceKind.BREAKER  # bathroom lighting: not protected in economy
    assert "QF3" not in rcd.feeds


def test_standard_shared_rcd_is_split_by_the_master_switch() -> None:
    """Master switch: the sockets it cuts and the floor heating it keeps are protected apart;
    each is the only group of its part, so an RCBO, not an RCD (decision 2026-11-29); the
    lighting it cuts needs none."""
    cut = ["QF1", "QF2"]
    panel = build_panel(_plan(), _protection_elec("standard", master=True, master_off=cut))
    assert panel is not None
    assert not [d for d in panel.devices if d.kind is DeviceKind.RCD]
    by_id = {d.id: d for d in panel.devices}
    assert [(by_id[g].kind, by_id[g].master) for g in ("QF5", "QF1")] == [
        (DeviceKind.DIFF, False),
        (DeviceKind.DIFF, True),
    ]
    assert by_id["QF2"].kind is DeviceKind.BREAKER


def test_shared_rcd_rating_by_current_and_largest_breaker() -> None:
    panel = build_panel(_plan(), _protection_elec("standard"))
    assert panel is not None
    light = [g for g in panel.groups if g.group in ("QF2", "QF3")]
    assert shared_rcd_rating(light) == 40
    big = replace(light[0], breaker=Breaker("C", 50, True))
    assert shared_rcd_rating([big, light[1]]) == 63
    many = [replace(light[0], loads=(replace(light[0].loads[0], power=2400.0),))] * 4
    assert sum(g.current for g in many) > 40 and shared_rcd_rating(many) == 63


def test_standard_three_phase_rcbo_and_shared_rcd_on_one_phase() -> None:
    panel, _ = _three_phase(scheme="standard")
    by_id = {d.id: d for d in panel.devices}
    cook = by_id["QF1"]
    assert cook.kind is DeviceKind.DIFF and cook.label.endswith("30 мА 4P") and cook.poles == 4
    assert by_id["QF3"].kind is DeviceKind.DIFF  # the washer in the bathroom
    rcd = next(d for d in panel.devices if d.kind is DeviceKind.RCD)
    assert set(rcd.feeds) == {"QF2", "QF4"} and rcd.phase in ("L1", "L2", "L3")  # kitchen
    assert by_id["QF2"].phase == by_id["QF4"].phase == rcd.phase
    assert by_id["QF5"].kind is by_id["QF6"].kind is DeviceKind.BREAKER  # lighting, no RCD


def test_demand_factor_from_the_model_and_the_input_remark() -> None:
    """A big flat on a 63 A input: with the code's demand factor the remark is a question to the
    supply terms (minor, with Kс and the installed power); with panel.demand set by the studio
    the design current follows it — gone when it fits, major when it still does not."""
    points = [
        _pt(f"o{i}", "outlet", f"QF{i}", note=f"прибор {i}", power=3500) for i in range(1, 11)
    ]
    assumed = build_panel(_plan(), _elec(points, {}))
    assert assumed is not None and assumed.demand == 0.5 and assumed.demand_assumed
    total = [w for w in assumed.warnings if "panel.demand" in w.text["ru"]]
    assert len(total) == 1 and total[0].severity == "minor"
    assert "Kс 0,50 от 35,00 кВт" in total[0].text["ru"]
    fits = build_panel(_plan(), _elec(points, {}, panel={"demand": 0.4}))
    assert fits is not None and fits.demand == 0.4 and not fits.demand_assumed
    assert not any("panel.demand" in w.text["ru"] for w in fits.warnings)
    over = build_panel(_plan(), _elec(points, {}, panel={"demand": 0.6}))
    assert over is not None
    assert [w.severity for w in over.warnings if "panel.demand" in w.text["ru"]] == ["major"]
