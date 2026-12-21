"""Work stages of electrical (electrical/stages.py): the template covers every estimate item exactly
once, and the draft takes only the stages this estimate has, with criteria from the work scope,
in the work order of the variant (plaster: the cable before or after the plaster)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from floorplan_engine.electrical.estimate import Estimate, Line
from floorplan_engine.electrical.estimate.items import LINES, split_key
from floorplan_engine.electrical.stages import (
    DraftLine,
    draft_tasks,
    electrical_draft,
    expand,
    load_stages,
    parse_stages,
    stage_by_key,
    unstaged,
    work_order,
)
from floorplan_engine.electrical.work_scope import load_scope
from floorplan_engine.model.schema.variant import Plaster

PHRASE = {"ru": "этап", "uk": "етап"}


def _stage(key: str, lines: list[str], **more: Any) -> dict[str, Any]:
    return {"key": key, "title": PHRASE, "lines": lines, "photo": "optional", **more}


def _estimate(*rows: tuple[str, float, float | None]) -> Estimate:
    lines = []
    for key, qty, price in rows:
        section, unit, ru, _ = LINES[split_key(key)[0]]
        lines.append(Line(section, key, ru or key, unit, qty, price))
    return Estimate(tuple(lines), "грн")


def test_template_covers_every_estimate_item_once() -> None:
    catalog = load_stages()
    assert unstaged(catalog, LINES) == []
    assert set(stage_by_key(catalog, LINES)) == set(LINES)
    assert "work.marking" not in LINES  # retired: folded into work.cable


def test_unstaged_lists_items_without_a_stage() -> None:
    catalog = parse_stages({"stages": [_stage("a", ["work.cable"])]}, LINES)
    missing = unstaged(catalog, LINES)
    assert "work.cable" not in missing and "cable" in missing


@pytest.mark.parametrize(
    ("stages", "message"),
    [
        ([_stage("a", ["work.cabel"])], r"stages\[0\].lines\[0\]: нет позиции work.cabel"),
        ([_stage("a", ["nope.*"])], r"stages\[0\].lines\[0\]: нет позиции nope.\*"),
        (
            [_stage("a", ["cable"]), _stage("b", ["work.cable", "cable"])],
            r"stages\[1\].lines\[1\]: позиция cable уже в этапе a",
        ),
        ([_stage("a", ["cable"]), _stage("a", ["work.cable"])], r"stages\[1\].key: этап a уже"),
        (
            [_stage("a", ["cable"], after=["c"]), _stage("b", ["work.cable"])],
            r"stages\[0\].after\[0\]: нет другого этапа c",
        ),
        (
            [_stage("a", ["cable"], after=["a"])],
            r"stages\[0\].after\[0\]: нет другого этапа a",
        ),
        (
            [_stage("a", ["cable"], after={"before": [], "after": ["x"]})],
            r"stages\[0\].after.after\[0\]: нет другого этапа x",
        ),
        (
            [
                _stage("a", ["cable"], after={"before": [], "after": ["b"]}),
                _stage("b", ["work.cable"], after=["a"]),
            ],
            r"зависимость по кругу \(plaster: after\): a, b",
        ),
        (
            [_stage("look", [], result={"before": [{"ru": "да", "uk": "так"}]})],
            r"stages\[0\].result.after: у этапа без позиций нужен критерий",
        ),
    ],
)
def test_bad_template_names_the_field(stages: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        parse_stages({"stages": stages}, LINES)


def test_prefix_entry_expands_to_every_key() -> None:
    assert expand("dc_*", LINES) == []  # only "prefix.*"
    assert expand("work.*", ["work.a", "work.b", "cable"]) == ["work.a", "work.b"]
    assert expand("cable", LINES) == ["cable"]


ROUGH = (
    ("work.chase.brick", 10.0, 120.0),
    ("socket_box", 4.0, 15.0),
    ("cable.3x1.5", 100.0, 30.0),
    ("work.cable", 90.0, 34.0),
    ("breaker.C16", 3.0, None),
    ("work.board_module", 6.0, 150.0),
    ("work.insulation_test", 3.0, 300.0),
    ("work.protection_test", 3.0, 150.0),
)


def test_draft_groups_lines_by_stage_with_parameters() -> None:
    """Cable after the plaster (the default): the plaster is done first, then chases, cable and
    socket boxes in the plastered wall (decision 2026-12-21)."""
    tasks = electrical_draft(_estimate(*ROUGH), "ru")
    keys = [t.key for t in tasks]
    assert keys == [
        "electrical.survey",
        "electrical.plaster",
        "electrical.chases",
        "electrical.cable",
        "electrical.socket_boxes",
        "electrical.insulation",
        "electrical.assembly",
        "electrical.protection",
    ]
    survey, plaster, chases, cable, boxes, insulation, assembly, protection = tasks
    # The free survey: no estimate items, its own criteria, everything else after it
    assert survey.lines == () and survey.work_total == 0.0 and survey.order == 1
    assert survey.after == () and len(survey.result) > 1
    # The plaster is free too: another crew's milestone with its "after" criterion
    assert plaster.lines == () and plaster.after == ("electrical.survey",)
    assert plaster.title == "Штукатурка (выполняет другая бригада)"
    assert "стены оштукатурены и высохли" in plaster.result
    assert not any("до штукатурки" in r for r in plaster.result)
    assert chases.after == ("electrical.plaster",)
    assert [ln.key for ln in chases.lines] == ["work.chase.brick"]
    assert (chases.work_total, chases.material_total) == (1200.0, 0.0)
    assert [t.order for t in tasks] == [1, 2, 3, 4, 6, 9, 11, 13]
    assert cable.after == ("electrical.chases",) and cable.photo == "required"
    # Socket boxes always after the cable, apart from the chases
    assert boxes.after == ("electrical.cable",)
    assert [ln.key for ln in boxes.lines] == ["socket_box"] and boxes.material_total == 60.0
    # No splices stage in this estimate: the insulation after the cable and the socket boxes
    assert insulation.after == ("electrical.cable", "electrical.socket_boxes")
    # No panel enclosure stage: assembly after the insulation only
    assert assembly.after == ("electrical.insulation",)
    # No devices stage: the protection test after its predecessors, handed over with a report
    assert protection.after == (
        "electrical.assembly",
        "electrical.plaster",
        "electrical.socket_boxes",
    )
    assert protection.photo == "required"
    assert assembly.unpriced == 1 and assembly.material_total == 0.0
    assert assembly.lines[0].sum is None and assembly.as_dict()["lines"][0]["price"] is None
    scope = load_scope()
    assert cable.result == (scope.items["work.cable"].result.ru,)
    assert insulation.result == (scope.items["work.insulation_test"].result.ru,)
    assert "work.chase" in [split_key(ln.key)[0] for ln in chases.lines]


def test_cable_before_the_plaster_goes_in_template_order() -> None:
    """Cable before the plaster: chases, cable, the plaster milestone, then socket boxes and the
    splices in them; the template lists the stages in this order."""
    est = _estimate(*ROUGH, ("work.splice", 5.0, 20.0), ("work.floor_heating", 4.0, 200.0))
    tasks = electrical_draft(est, "uk", "before")
    by = {t.key.removeprefix("electrical."): t for t in tasks}
    assert list(by) == [
        "survey",
        "chases",
        "cable",
        "floor_heating",
        "plaster",
        "socket_boxes",
        "splices",
        "insulation",
        "assembly",
        "protection",
    ]
    assert [t.order for t in tasks] == [1, 2, 3, 4, 5, 6, 7, 9, 11, 13]
    assert by["chases"].after == ("electrical.survey",)
    assert by["plaster"].after == ("electrical.cable", "electrical.floor_heating")
    assert by["plaster"].title == "Штукатурка (виконує інша бригада)"
    assert any("до штукатурки" in r for r in by["plaster"].result)
    assert by["socket_boxes"].after == ("electrical.plaster",)
    assert by["splices"].after == ("electrical.socket_boxes",)
    assert by["insulation"].after == ("electrical.cable", "electrical.splices")
    # No floor heating: the plaster after the cable alone
    plain = electrical_draft(_estimate(*ROUGH), "ru", "before")
    assert next(t for t in plain if t.key == "electrical.plaster").after == ("electrical.cable",)


def test_junction_boxes_go_with_the_cable_and_splices_after_socket_boxes() -> None:
    est = _estimate(
        ("work.cable", 10.0, 34.0),
        ("junction_box", 2.0, 30.0),
        ("work.junction_box", 2.0, 80.0),
        ("crimp", 4.0, 5.0),
        ("work.splice_crimp", 4.0, 25.0),
        ("socket_box", 3.0, 15.0),
    )
    for plaster in ("before", "after"):
        tasks = {t.key: t for t in electrical_draft(est, "ru", plaster)}
        cable = [ln.key for ln in tasks["electrical.cable"].lines]
        assert cable == ["work.cable", "junction_box", "work.junction_box"]
        splices = tasks["electrical.splices"]
        assert [ln.key for ln in splices.lines] == ["crimp", "work.splice_crimp"]
        assert splices.after == ("electrical.socket_boxes",)
        assert splices.title == "Соединения в коробках"
        assert tasks["electrical.socket_boxes"].title == "Сверление и установка подрозетников"
        order = list(tasks)
        assert order.index("electrical.cable") < order.index("electrical.socket_boxes")


def test_work_order_is_the_template_order_before_the_plaster() -> None:
    catalog = load_stages()
    assert [s.key for s in work_order(catalog, "before")] == [s.key for s in catalog.stages]
    after = [s.key for s in work_order(catalog, "after")]
    assert after[:6] == ["survey", "plaster", "chases", "cable", "floor_heating", "socket_boxes"]


def test_draft_text_in_the_project_language() -> None:
    survey, plaster, task = electrical_draft(_estimate(("work.cable", 1.0, 34.0)), "uk")
    assert survey.title == "Огляд об'єкта і звірка з кресленням"
    assert task.title == "Прокладання кабелю, коробки і кабельні проходи"
    assert task.result == (load_scope().items["work.cable"].result.uk,)
    data = task.as_dict()
    # No chases in this estimate: the cable comes right after the plaster milestone
    assert plaster.title == "Штукатурка (виконує інша бригада)"
    assert data["key"] == "electrical.cable" and data["after"] == ["electrical.plaster"]
    assert data["lines"] == [
        {
            "key": "work.cable",
            "kind": "work",
            "title": "Прокладка кабеля",
            "unit": "м",
            "qty": 1.0,
            "price": 34.0,
            "sum": 34.0,
        }
    ]
    assert (data["work_total"], data["material_total"], data["unpriced"]) == (34.0, 0.0, 0)


def test_own_result_wins_over_the_scope() -> None:
    catalog = parse_stages(
        {"stages": [_stage("a", ["work.cable"], result=[{"ru": "готово", "uk": "готово"}])]},
        LINES,
    )
    [task] = draft_tasks(_estimate(("work.cable", 1.0, 1.0)), catalog, LINES, "x", "ru")
    assert task.result == ("готово",) and task.key == "x.a"


def test_empty_estimate_has_no_tasks() -> None:
    assert electrical_draft(Estimate((), "грн"), "ru") == []


def test_stage_without_items_is_always_in_the_draft() -> None:
    done = [{"ru": "осмотрено", "uk": "оглянуто"}]
    catalog = parse_stages(
        {"stages": [_stage("look", [], result=done), _stage("a", ["work.cable"], after=["look"])]},
        LINES,
    )
    look, a = draft_tasks(_estimate(("work.cable", 1.0, 1.0)), catalog, LINES, "x", "ru")
    assert (look.key, look.lines, look.result) == ("x.look", (), ("осмотрено",))
    assert a.after == ("x.look",)


def test_stage_without_items_needs_a_result() -> None:
    with pytest.raises(ValidationError, match=r"stages\[0\].result: у этапа без позиций"):
        parse_stages({"stages": [_stage("look", [])]}, LINES)


def test_stage_sums_are_to_the_cent() -> None:
    """A line sum is qty × price to the cent (3 × 0.1 = 0.3, not 0.30000000000000004)."""
    assert DraftLine("a", "work", "A", "шт", 3, 0.1).sum == 0.3
    assert DraftLine("b", "material", "B", "м", 1.5, 0.15).sum == 0.23
    assert DraftLine("c", "work", "C", "шт", 1, None).sum is None


@pytest.mark.parametrize("plaster", ["before", "after"])
def test_devices_wait_for_the_plaster_and_the_socket_boxes(plaster: Plaster) -> None:
    """Sockets and switches go on a finished wall into fitted boxes (decision 2026-12-21): an
    explicit dependency that holds without the stages in between (no rough light, no insulation
    test, no panel assembly)."""
    est = _estimate(
        ("work.cable", 10.0, 34.0),
        ("socket_box", 3.0, 15.0),
        ("work.mechanism", 3.0, 60.0),
    )
    tasks = {t.key: t for t in electrical_draft(est, "ru", plaster)}
    devices = tasks["electrical.devices"]
    # No panel assembly: its own predecessors stand in for it, the plaster and boxes stay
    assert {"electrical.plaster", "electrical.socket_boxes"} <= set(devices.after)
    order = list(tasks)
    assert order.index("electrical.devices") > order.index("electrical.plaster")
    assert order.index("electrical.devices") > order.index("electrical.socket_boxes")
    # With the panel assembly in the draft it is waited for too
    full = electrical_draft(_estimate(*ROUGH, ("work.mechanism", 3.0, 60.0)), "ru", plaster)
    found = next(t for t in full if t.key == "electrical.devices")
    assert found.after == (
        "electrical.plaster",
        "electrical.socket_boxes",
        "electrical.assembly",
    )
