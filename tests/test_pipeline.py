"""Pipeline writes from the viewer: an answer goes through the same check as a build."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from openpyxl import load_workbook

from floorplan_engine.model.intake import AnswerNote, Question
from floorplan_engine.pipeline import (
    AnswerSaved,
    assess_project,
    build_project,
    estimate_project,
    for_client,
    for_installer,
    reset_setup,
    review_answer,
    save_answer,
    save_answers,
    save_variant,
    save_wizard,
)
from floorplan_engine.pipeline import answers as answers_module
from floorplan_engine.pipeline import prices as price_layers
from floorplan_engine.validation.issues import Issue, QuestionState
from floorplan_engine.validation.validate import Report, validate_project
from tests.conftest import make_flat
from tests.electrical.test_estimate import RECT
from tests.electrical.test_variants import _project

NOTE = AnswerNote(at="2026-11-04T10:00:00+00:00", by="Иван")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = _project(tmp_path)
    length = RECT[0]["length"]
    intake = {
        "questions": [
            {
                "id": "q1",
                "stage": "plan",
                "target": "rooms.r.walls.w1.length",
                "also": ["rooms.r.walls.w3.length"],
                "text": "Высота комнаты на плане?",
                "answer": "value",
                "assumption": length,
            },
            {
                "id": "q2",
                "stage": "plan",
                "target": "rooms.r.walls.w1.length",
                "text": "Только левая стена?",
                "answer": "value",
                "assumption": length,
            },
            {
                "id": "q3",
                "stage": "plan",
                "text": "Есть ли обмер?",
                "answer": "text",
                "severity": "major",
            },
            {
                "id": "q4",
                "stage": "plan",
                "audience": "client",
                "text": "Сколько розеток у стола?",
                "answer": "value",
                "severity": "minor",
            },
        ]
    }
    (folder / "intake.yaml").write_text(yaml.safe_dump(intake, allow_unicode=True), "utf-8")
    return folder


def _states(project: Path) -> dict[str, QuestionState]:
    return assess_project(project).report.question_states


def test_value_is_saved_and_needs_a_rebuild(project: Path) -> None:
    saved = save_answer(project, "q1", 4000, NOTE)
    assert saved.issues == [] and saved.rebuild
    assert _states(project)["q1"] == "answered"
    data = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))
    assert data["answers"] == {"q1": 4000}
    assert data["log"]["q1"] == {"at": NOTE.at, "by": "Иван"}


def test_text_needs_no_rebuild_and_changes_no_digest(project: Path) -> None:
    built = build_project(project).assessment.report.answers_digest
    saved = save_answer(project, "q3", {"text": "  обмера нет "}, NOTE)
    assert saved.issues == [] and not saved.rebuild
    report = assess_project(project).report
    assert report.question_states["q3"] == "text"
    assert report.answers_digest == built
    assert not save_answer(project, "q3", None, None).rebuild  # removing it too
    assert not (project / "answers.yaml").read_text("utf-8").count("обмера")


def test_accept_and_remove_rebuild(project: Path) -> None:
    assert save_answer(project, "q1", {"accept": True}, NOTE).rebuild
    assert _states(project)["q1"] == "accepted"
    assert save_answer(project, "q1", None, None).rebuild
    assert _states(project)["q1"] == "open"


def test_answer_breaking_the_model_is_refused_and_file_kept(project: Path) -> None:
    (project / "answers.yaml").write_text("answers:\n  q3: { accept: true } # было\n", "utf-8")
    before = (project / "answers.yaml").read_text("utf-8")
    saved = save_answer(project, "q2", 9000, NOTE)  # one wall of a rectangle: the contour breaks
    assert saved.issues and not saved.rebuild
    assert (project / "answers.yaml").read_text("utf-8") == before


def test_refused_first_answer_leaves_no_file(project: Path) -> None:
    assert save_answer(project, "q2", 9000, NOTE).issues
    assert not (project / "answers.yaml").exists()


@pytest.mark.parametrize(
    ("qid", "raw", "message"),
    [
        ("nope", 1, "нет"),
        ("q1", True, "ожидается"),
        ("q1", [1], "ожидается"),
        ("q1", "много", "ожидается число"),
        ("q1", "  ", "пустой"),
        ("q3", 5, "нужен ответ"),
        ("q3", {"text": "  "}, "пустой"),
        ("q3", {"text": "т", "resolved": True}, "ожидается"),  # resolved — only the analyzer
        ("q3", {"text": "т" * 2001}, "длиннее"),
    ],
)
def test_bad_answers(project: Path, qid: str, raw: object, message: str) -> None:
    saved = save_answer(project, qid, raw, NOTE)
    assert message in saved.issues[0].message
    assert saved.issues[0].path == f"answers.{qid}"
    assert not (project / "answers.yaml").exists()


def test_resolved_answer_can_be_changed_not_removed(project: Path) -> None:
    (project / "answers.yaml").write_text(
        'answers:\n  q3: { text: "нет", resolved: true }\n', "utf-8"
    )
    assert "изменить" in save_answer(project, "q3", None, None).issues[0].message
    assert save_answer(project, "q3", {"text": "есть"}, NOTE).rebuild
    assert _states(project)["q3"] == "text"


def test_client_answers_only_their_questions_and_panel_settings(project: Path) -> None:
    saved = save_answer(project, "q1", 4000, NOTE, client=True)
    assert saved.issues[0].message == "на этот вопрос отвечает студия"
    assert not (project / "answers.yaml").exists()
    assert "только уточняет" in save_answer(project, "q4", 2, NOTE, client=True).issues[0].message
    saved = save_answer(project, "q4", {"text": "2"}, NOTE, client=True)
    assert not saved.issues and not saved.rebuild
    assert not save_answer(project, "panel_battery", 48, NOTE, client=True).issues
    assert _states(project)["q4"] == "text"


def test_installer_answers_only_their_questions(project: Path) -> None:
    """Decision 2026-11-28: the installer answers only the questions asked of them."""
    intake = yaml.safe_load((project / "intake.yaml").read_text("utf-8"))
    intake["questions"].append(
        {
            "id": "q5",
            "stage": "plan",
            "audience": "installer",
            "text": "Где стояк?",
            "answer": "text",
            "severity": "minor",
        }
    )
    (project / "intake.yaml").write_text(yaml.safe_dump(intake, allow_unicode=True), "utf-8")
    for qid, raw in (("q3", {"text": "есть"}), ("q4", 2), ("panel_battery", 48)):
        saved = save_answer(project, qid, raw, NOTE, installer=True)
        assert saved.issues[0].message == "этот вопрос задан не монтажнику"
    assert not (project / "answers.yaml").exists()
    assert not save_answer(project, "q5", {"text": "в нише"}, NOTE, installer=True).issues
    assert _states(project)["q5"] == "text"


def test_review_sends_back_then_takes_into_account(project: Path) -> None:
    reviewer = AnswerNote(at="2026-11-11T10:00:00+00:00", by="Студия")
    assert review_answer(project, "q4", "resolve", None, reviewer).issues  # nothing to review
    save_answer(project, "q4", {"text": "2"}, NOTE, client=True)
    assert "комментарием" in review_answer(project, "q4", "return", " ", reviewer).issues[0].message
    back = review_answer(project, "q4", "return", "У какого стола?", reviewer)
    assert not back.issues and not back.rebuild
    assert _states(project)["q4"] == "returned"
    assert "разобран" in review_answer(project, "q4", "resolve", None, reviewer).issues[0].message
    # The client answers again: the comment goes, the answer waits for the studio
    assert not save_answer(project, "q4", {"text": "3"}, NOTE, client=True).issues
    assert _states(project)["q4"] == "text"
    done = review_answer(project, "q4", "resolve", None, reviewer)
    assert not done.issues and done.rebuild
    assert _states(project)["q4"] == "answered"
    data = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))
    assert data["answers"]["q4"] == {"text": "3", "resolved": True}
    assert data["log"]["q4"] == {
        "at": NOTE.at,
        "by": "Иван",
        "reviewed_at": reviewer.at,
        "reviewed_by": "Студия",
    }


def test_panel_question_and_answer_in_the_way(project: Path) -> None:
    assert not save_answer(project, "panel_battery", 48, NOTE).issues
    saved = save_answer(project, "panel_backup", "none", NOTE)
    assert saved.issues
    assert [q.id for q in saved.blocked_by] == ["panel_battery"]
    assert not save_answer(project, "panel_battery", None, None).issues
    assert not save_answer(project, "panel_backup", "none", NOTE).issues


def test_answers_at_once_open_the_questions_they_bring(project: Path) -> None:
    assert not save_answer(project, "panel_backup", "none", NOTE).issues
    assert save_answer(project, "panel_battery", 48, NOTE).issues  # no inverter, no such question
    saved = save_answers(
        project,
        {
            "panel_backup": "inverter",
            "panel_inverter": "basic",
            "panel_battery": 24,
            "panel_pv": 2,
            "panel_npe": "no",
        },
        NOTE,
    )
    assert not saved.issues and saved.rebuild
    elec = assess_project(project).report.electrical
    assert elec is not None
    panel = elec.panel
    assert (panel.backup, panel.inverter, panel.battery_voltage) == ("inverter", "basic", 24)
    assert (panel.pv_strings, panel.npe_relay) == (2, False)


def test_answers_at_once_replace_the_ones_in_the_way(project: Path) -> None:
    assert not save_answer(project, "panel_battery", 48, NOTE).issues
    saved = save_answers(project, {"panel_backup": "none", "panel_battery": None}, NOTE)
    assert not saved.issues and saved.rebuild
    answers = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))["answers"]
    assert answers == {"panel_backup": "none"}


def test_a_refused_answer_keeps_all_of_them_out(project: Path) -> None:
    saved = save_answers(project, {"panel_backup": "none", "panel_battery": 48}, NOTE)
    assert saved.issues and not saved.rebuild
    assert not (project / "answers.yaml").exists()
    saved = save_answers(project, {"panel_input": 40, "nope": 1}, NOTE)
    assert [i.path for i in saved.issues] == ["answers.nope"]
    assert not (project / "answers.yaml").exists()


def test_wizard_writes_the_variant_and_answers_or_nothing(project: Path) -> None:
    variant = {"mode": "economy", "route": "floor", "distribution": "boxes"}
    assert save_wizard(project, {"mode": "cheap"}, {}, NOTE).issues
    assert not (project / "variant.yaml").exists()

    saved = save_wizard(project, variant, {"panel_input": -1}, NOTE)
    assert saved.issues and not saved.rebuild
    assert not (project / "variant.yaml").exists()
    assert not (project / "answers.yaml").exists()

    saved = save_wizard(project, variant, {}, NOTE)
    assert not saved.issues and saved.rebuild
    text = (project / "variant.yaml").read_text("utf-8")
    saved = save_wizard(project, {**variant, "mode": "proper"}, {"panel_input": -1}, NOTE)
    assert saved.issues
    assert (project / "variant.yaml").read_text("utf-8") == text

    saved = save_wizard(project, None, {"panel_input": 40}, NOTE)
    assert not saved.issues and saved.rebuild
    assert not save_wizard(project, None, {}, NOTE).rebuild


def test_reset_returns_the_setup_to_the_project_as_drawn(project: Path) -> None:
    """The variant, panel answers and manual routes go; answers about the flat stay."""
    assert reset_setup(project) == AnswerSaved()  # nothing set: nothing to rebuild
    length = RECT[0]["length"]
    variant = {"mode": "economy", "route": "floor", "distribution": "boxes", "ceiling_height": 2600}
    answers = {"q1": length, "panel_input": 40, "panel_phases": 3}
    assert not save_wizard(project, variant, answers, NOTE).issues
    (project / "wiring.yaml").write_text("wires: {}\n", "utf-8")
    saved = reset_setup(project)
    assert not saved.issues and saved.rebuild
    assert not (project / "variant.yaml").exists()
    assert not (project / "wiring.yaml").exists()
    left = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))
    assert left["answers"] == {"q1": length} and set(left["log"]) == {"q1"}
    assert not reset_setup(project).rebuild


def test_reset_drops_the_backup_written_in_the_model(project: Path) -> None:
    """panel.backup in electrical.yaml goes too, so the wizard asks the backup again."""
    path = project / "electrical.yaml"
    path.write_text(path.read_text("utf-8") + "panel:\n  backup: none\n", "utf-8")
    saved = reset_setup(project)
    assert not saved.issues and saved.rebuild
    assert "panel" not in (yaml.safe_load(path.read_text("utf-8")) or {})
    assert not reset_setup(project).rebuild


def test_reset_puts_everything_back_if_the_model_breaks(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    variant = {"mode": "economy", "route": "floor", "distribution": "boxes"}
    assert not save_wizard(project, variant, {"panel_input": 40}, NOTE).issues
    names = ("variant.yaml", "answers.yaml")
    before = [(project / n).read_text("utf-8") for n in names]

    def broken(folder: Path) -> Report:
        report = validate_project(folder)
        if not (folder / "variant.yaml").exists():
            report.issues.append(Issue("electrical.yaml", "panel.input", "не хватает ввода"))
        return report

    monkeypatch.setattr(answers_module, "validate_project", broken)
    saved = reset_setup(project)
    assert [i.path for i in saved.issues] == ["panel.input"] and not saved.rebuild
    assert [(project / n).read_text("utf-8") for n in names] == before


def _reserve_block(project: Path) -> dict[str, Any]:
    with zipfile.ZipFile(project / "out" / "project.epd") as zf:
        manifest = json.loads(zf.read("manifest.json"))
    block: dict[str, Any] = manifest["overview"]["panel"]["reserve"]
    return block


def test_backup_bus_is_answered_by_model_groups(project: Path) -> None:
    (project / "intake.yaml").unlink()
    build_project(project)
    block = _reserve_block(project)
    names = [g["id"] for g in block["items"]]
    assert len(names) >= 2 and block["limit_kw"] > 0 and block["limit_assumed"] is True
    assert {g["kind"] for g in block["items"]} <= {"light", "sockets", "heavy"}
    assert any(g["kind"] == "light" for g in block["items"])  # the "lighting only" quick pick
    keep = [names[-1]]

    assert (
        "ожидается список групп"
        in save_answer(project, "panel_reserve", ["QF99"], NOTE).issues[0].message
    )
    assert "ожидается" in save_answer(project, "panel_reserve", [], NOTE).issues[0].message
    assert save_answer(project, "panel_reserve", keep, NOTE).rebuild
    assert _states(project)["panel_reserve"] == "answered"
    build_project(project)
    assert [g["id"] for g in _reserve_block(project)["items"] if g["on"]] == keep
    assert yaml.safe_load((project / "answers.yaml").read_text("utf-8"))["answers"] == {
        "panel_reserve": keep
    }

    # Lines of a premium layout have other names: the answer holds the group, not its lines
    assert not save_variant(project, {"mode": "proper", "route": "ceiling"})
    build_project(project)
    block = _reserve_block(project)
    assert [g["id"] for g in block["items"]] == names
    assert [g["id"] for g in block["items"] if g["on"]] == keep

    # No backup: the bus and its answer go together, as in the wizard
    assert save_answer(project, "panel_backup", "none", NOTE).issues
    saved = save_answers(project, {"panel_backup": "none", "panel_reserve": None}, NOTE)
    assert not saved.issues
    build_project(project)
    assert (
        "reserve"
        not in json.loads(zipfile.ZipFile(project / "out" / "project.epd").read("manifest.json"))[
            "overview"
        ]["panel"]
    )


def test_removed_group_does_not_block_the_build_but_a_new_unknown_one_is_refused(
    project: Path,
) -> None:
    """A group removed from the model after the answer only gives a warning: the build goes on and
    the wizard may send the stored list back. A group the model never had is refused."""
    (project / "intake.yaml").unlink()
    build_project(project)
    names = [g["id"] for g in _reserve_block(project)["items"]]
    stale = [names[0], "QF99"]
    (project / "answers.yaml").write_text(
        yaml.safe_dump({"answers": {"panel_reserve": stale}}), "utf-8"
    )
    (project / "out" / "project.epd").unlink()
    build_project(project)
    assert (project / "out" / "project.epd").exists()
    assert [g["id"] for g in _reserve_block(project)["items"] if g["on"]] == [names[0]]

    assert not save_answer(project, "panel_reserve", stale, NOTE).issues
    refused = save_answer(project, "panel_reserve", [names[0], "QF98"], NOTE).issues
    assert refused and refused[0].message.startswith("групп QF98 нет в модели")
    stored = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))["answers"]
    assert stored["panel_reserve"] == stale


def test_dont_know_closes_panel_questions_with_the_assumption(project: Path) -> None:
    ids = ("panel_input", "panel_backup", "panel_inverter", "panel_battery", "panel_reserve")
    saved = save_answers(project, {qid: {"accept": True} for qid in ids}, NOTE)
    assert not saved.issues
    states = _states(project)
    assert all(states[qid] == "accepted" for qid in ids)
    elec = assess_project(project).report.electrical
    assert elec is not None and elec.panel.battery_voltage is None  # the model keeps its default


def test_terms_go_after_the_estimate_and_into_the_work_scope(project: Path) -> None:
    prices = {
        "items": {"work.cable": 30},
        "terms": {
            "delivery": {"who": "studio", "pay": "fixed", "price": 1500},
            "debris": {"who": "client"},
        },
    }
    (project / "prices.yaml").write_text(yaml.safe_dump(prices, allow_unicode=True), "utf-8")
    result = estimate_project(project)
    assert result.issues == []
    md = (project / "out" / "estimate.md").read_text("utf-8")
    assert "## Обговаривается отдельно" in md
    assert "| 4 | Вывоз строительного мусора | Заказчик | силами заказчика | — |" in md
    assert "**Всего со сопутствующими:" in md
    assert "- Не обговорено с заказчиком: подъём и занос материалов," in md
    assert "- Расходники на инструмент (диски, буры, коронки, свёрла) учтены в работах" in md
    assert "Вне сметы" not in md  # the note and the section are gone (decision 2026-11-22)
    scope = (project / "out" / "work-scope.md").read_text("utf-8")
    assert "Договорённость: студия, фиксированная сумма — 1 500,00 грн" in scope
    assert "вне сметы" not in scope


def test_terms_errors_name_the_field(project: Path) -> None:
    prices = {"terms": {"delivery": {"who": "studio", "pay": "percent", "percent": 5}}}
    (project / "prices.yaml").write_text(yaml.safe_dump(prices), "utf-8")
    issues = estimate_project(project).issues
    assert [(i.path, i.message) for i in issues] == [
        ("terms.delivery", "этот пункт не оплачивается процентом")
    ]


FLAT_PLUMBING = {
    "risers": [{"id": "r1", "room": "bath", "at": [150, 150]}],
    "fixtures": [{"id": "wc", "room": "bath", "type": "wc", "wall": "w4", "offset": 600}],
}


def _plumbing_flat(project: Path) -> None:
    (project / "room.yaml").write_text(
        yaml.safe_dump(make_flat().model_dump(mode="json"), allow_unicode=True), "utf-8"
    )
    (project / "plumbing.yaml").write_text(yaml.safe_dump(FLAT_PLUMBING), "utf-8")


@pytest.mark.usefixtures("plumbing_on")
def test_plumbing_estimate_has_no_outside_note(tmp_path: Path) -> None:
    """The plumbing estimate keeps its notes but has no "Вне сметы: …" line (2026-11-22)."""
    _plumbing_flat(tmp_path)
    assert build_project(tmp_path).built
    md = (tmp_path / "out" / "plumbing-estimate.md").read_text("utf-8")
    assert "Узел ввода" in md and "Расходники на инструмент" in md
    assert "Вне сметы" not in md


def test_plumbing_switched_off_is_skipped_by_the_build(tmp_path: Path) -> None:
    """Plumbing is off (model/plumbing.PLUMBING_ENABLED): plumbing.yaml is
    left as it is, the build makes no plumbing estimate, sheet or .epd page, the report has one
    warning and neither the stage nor its questions."""
    _plumbing_flat(tmp_path)
    question = {"id": "q1", "stage": "plumbing", "text": "Где стояк?", "severity": "minor"}
    intake = {"stages": {"plumbing": {"status": "found"}}, "questions": [question]}
    (tmp_path / "intake.yaml").write_text(yaml.safe_dump(intake, allow_unicode=True), "utf-8")
    old = tmp_path / "out" / "plumbing-estimate.md"
    old.parent.mkdir()
    old.write_text("старая смета", "utf-8")
    source = (tmp_path / "plumbing.yaml").read_text("utf-8")
    result = build_project(tmp_path)
    assert result.built and result.plumbing_estimate == []
    assert not old.exists() and not (tmp_path / "out" / "sewer-routes.json").exists()
    assert (tmp_path / "plumbing.yaml").read_text("utf-8") == source
    with zipfile.ZipFile(tmp_path / "out" / "project.epd") as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert all(p["stage"] not in ("plumbing", "plumbing_elevations") for p in manifest["pages"])
    assert "plumbing" not in manifest.get("overview", {})
    report = json.loads((tmp_path / "out" / "report.json").read_text("utf-8"))
    assert [s["stage"] for s in report["stages"]] == ["plan", "electrical"]
    assert report["questions"] == []
    assert [(i["file"], i["severity"]) for i in report["issues"]] == [("plumbing.yaml", "warning")]
    assert "сантехника пока выключена" in report["issues"][0]["message"]


@pytest.mark.parametrize(
    ("fields", "client", "installer"),
    [
        ({"stage": "plan", "audience": "client"}, True, False),
        ({"stage": "plan", "audience": "installer"}, False, True),
        ({"stage": "plan"}, False, False),
        ({"stage": "panel"}, True, False),  # the setup wizard
    ],
)
def test_whom_a_question_is_for(fields: dict[str, Any], client: bool, installer: bool) -> None:
    q = Question.model_validate({"id": "q", "text": "?", "severity": "minor", **fields})
    assert (for_client(q), for_installer(q)) == (client, installer)


@pytest.mark.parametrize("shown", [True, False])
def test_prices_off_leaves_quantities_only(
    project: Path, monkeypatch: pytest.MonkeyPatch, shown: bool
) -> None:
    """PRICES_SHOWN (decision 2026-12-17): the files, the sheets' data and the work tasks have
    quantities without prices, sums or words about them; the quantities are the same."""
    monkeypatch.setattr(price_layers, "PRICES_SHOWN", shown)
    (project / "intake.yaml").unlink()
    (project / "prices.yaml").write_text("items: { socket_box: 1234.5, cable: 77 }\n", "utf-8")
    result = estimate_project(project)
    build_project(project)
    out = project / "out"
    with zipfile.ZipFile(out / "project.epd") as zf:
        pages = [zf.read(n).decode("utf-8") for n in zf.namelist() if n.endswith(".json")]
        manifest = json.loads(zf.read("manifest.json"))
        wiring = next(p for p in manifest["pages"] if p["stage"] == "wiring")
        table = json.loads(zf.read(wiring["file"]))["estimate"]
    md = (out / "estimate.md").read_text("utf-8")
    header = (out / "estimate.csv").read_text("utf-8-sig").splitlines()[0]
    sheet = load_workbook(out / "estimate.xlsx").worksheets[0]
    cells = [c for row in sheet.iter_rows(values_only=True) for c in row]
    assert result.estimate is not None and result.estimate.lines
    assert {ln.key for ln in result.estimate.lines} >= {"socket_box"}
    assert result.estimate.has_prices is shown
    assert ("1 234,50" in md) is shown and ("price" in header) is shown
    assert (1234.5 in cells) is shown
    assert (len(table["columns"]) == 6) is shown and bool(table.get("total")) is shown
    assert any("1 234,50" in p for p in pages) is shown
    if not shown:
        assert "Ведомость объёмов" in md
        texts = md + (out / "work-scope.md").read_text("utf-8")
        assert not re.search(r"\b[Цц]ен[аыу]?\b|грн|[Ии]того", texts)
        assert not any(isinstance(c, str) and c.startswith("=") for c in cells)


def test_build_writes_the_fixings_csv_and_the_rows_on_the_ceiling_views(project: Path) -> None:
    """The fixings go to out/fixings.csv and to the ceiling
    views of the elevations with their cards and rows table; no rough-in sheets."""
    result = build_project(project)
    assert result.fixings is not None and result.fixings.name == "fixings.csv"
    lines = result.fixings.read_text("utf-8").splitlines()
    assert lines[0].startswith("room,surface,row,spot,wall") and len(lines) > 1
    with zipfile.ZipFile(project / "out" / "project.epd") as zf:
        names = [p["file"] for p in json.loads(zf.read("manifest.json"))["pages"]]
        pages = [json.loads(zf.read(n)) for n in names]
    stages = [p.get("stage") for p in pages]
    assert "fixings" not in stages
    elev = [p for p in pages if p.get("stage") == "elevations"]
    assert any(k.startswith("fix:") for p in elev for k in p["objects"])
    for page in elev:
        drawn = {it["o"] for it in page["items"] if "o" in it}
        keys = {k for t in page["tables"] for r in t["rows"] for k in r.get("keys", [])}
        assert {k for k in keys if k.startswith("frow:")} <= drawn
