"""Notes on sheets (service/db/notes.py, docs/notes-mode.md): the anchor is read and checked against
the elements of a build's .epd, a note gets the next number and the side of its author, the AI
edit makes it applied or asks the author, a build that came out resolves the applied notes of its
version, a failed redraw leaves them with a system message; the database keeps a note a note."""

from __future__ import annotations

import json
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.db import notes, threads
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import ModelVersion, Project, QuestionThread
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project

PLAN_AT = {"plan": [1200.0, 300.0]}


def _anchor(key: str = "point:s1", sheet: str = "electrical", at: Any = None) -> notes.Anchor:
    return notes.parse_anchor(key, sheet, PLAN_AT if at is None else at)


def _epd(pages: list[dict[str, Any]]) -> bytes:
    """A .epd with these pages (stage and content), as epd/artifact writes it."""
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        entries = []
        for i, page in enumerate(pages, 1):
            name = f"pages/{i:02}.json"
            zf.writestr(name, json.dumps(page))
            entries.append({"index": i, "file": name, "stage": page["stage"]})
        zf.writestr(notes.MANIFEST, json.dumps({"version": 1, "pages": entries}))
    return out.getvalue()


def test_anchor_kinds_and_the_click() -> None:
    assert _anchor().key == "point:s1"
    # The elevation names the wall by its view; a ceiling view is not a wall
    wall = _anchor("elevation:r.w2", "elevations", {"wall": "r.w2", "x": 1200, "y": 900})
    assert (wall.key, wall.at) == ("wall:r.w2", {"wall": "r.w2", "x": 1200.0, "y": 900.0})
    refused = {
        "board:board": "anchor_key: «board:board» — заметки на щите пока выключены",
        "elevation:r.ceiling": "только на точку или стену",
        "wire:wire_1": "только на точку или стену, не на wire",
        "wall:r": "wall:<комната>.<стена>",
        "point:": "нет id",
        "": "anchor_key: нужен ключ",
    }
    for key, message in refused.items():
        with pytest.raises(notes.AnchorError, match=message):
            _anchor(key)
    assert notes.ANCHOR_KINDS["board"] is False  # planned, off
    with pytest.raises(notes.AnchorError, match="anchor_sheet"):
        notes.parse_anchor("point:s1", "", PLAN_AT)
    for at, message in (
        (None, "anchor_at: нужен объект"),
        ({"plan": [1, 2], "x": 1}, "plan — без wall"),
        ({"plan": [1]}, r"anchor_at.plan: нужно \[x, y\]"),
        ({"plan": [1, "2"]}, r"anchor_at.plan\[1\]: нужно число"),
        ({"plan": [1, float("inf")]}, "вне листа"),
        ({"wall": "w2", "x": 1, "y": 2}, "anchor_at.wall"),
        ({"wall": "r.w2", "x": 1}, "anchor_at.y"),
        ({"z": 1}, "anchor_at.z: такого поля нет"),
    ):
        with pytest.raises(notes.AnchorError, match=message):
            notes.parse_anchor("point:s1", "plan", at if at is not None else [])


def test_epd_anchors_are_the_elements_of_the_sheets() -> None:
    data = _epd(
        [
            {"stage": "plan", "objects": {"wall:r.w1": {}, "room:r": {}}},
            {"stage": "electrical", "objects": {"point:s1": {}, "board:board": {}}},
            {
                "stage": "elevations",
                "objects": {"elevation:r.w3": {}},
                "elevations": [{"key": "elevation:r.w3", "points": [{"key": "point:k1"}]}],
            },
        ]
    )
    drawn = notes.epd_anchors(data)
    assert drawn.sheets == {"plan", "electrical", "elevations"}
    assert {"wall:r.w1", "point:s1", "point:k1", "wall:r.w3"} <= drawn.elements
    notes.check_anchor(_anchor(), drawn)
    notes.check_anchor(_anchor("elevation:r.w3", "elevations"), drawn)
    with pytest.raises(notes.AnchorError, match="элемента «point:s9» нет"):
        notes.check_anchor(_anchor("point:s9"), drawn)
    with pytest.raises(notes.AnchorError, match="листа «wiring» нет"):
        notes.check_anchor(_anchor(sheet="wiring"), drawn)


def _project_row(db: Session, tmp_path: Path) -> tuple[Project, ModelVersion]:
    folder = _project(tmp_path)
    files = {p.name: p.read_text("utf-8") for p in folder.glob("*.yaml")}
    project = repo.create_project(db, repo.create_studio(db, "Искра").id, "Кв")
    project.slug = "kv"
    return project, repo.add_model_version(db, project.id, files, "analyzer")


def _writer(role: str) -> threads.Writer:
    return threads.Writer("user", None, "код: Иван" if role == "client_code" else "Анна", role)


def test_numbers_sides_and_states(db: Session, tmp_path: Path) -> None:
    project, v1 = _project_row(db, tmp_path)
    first = notes.create(db, project, _writer("client_code"), _anchor(), "розетку выше", v1.id)
    second = notes.create(db, project, _writer("installer"), _anchor("wall:r.w2"), "тут", v1.id)
    third = notes.create(db, project, _writer("owner"), _anchor(), "ок", v1.id)
    assert [(n.number, n.audience) for n in (first, second, third)] == [
        (1, "client"),
        (2, "installer"),
        (3, "studio"),
    ]
    assert (first.kind, first.state, first.model_version_id) == ("note", "open", v1.id)
    assert [m.text for m in threads.messages(db, first)] == ["розетку выше"]
    # The studio accepts; the AI asks the author — open again; then the edit — applied
    threads.accept(db, first, threads.messages(db, first)[0])
    notes.ask(db, first, "На какой высоте, мм?", {"verdict": "unsatisfied"})
    assert (first.state, first.accepted_message_id) == ("open", None)
    assert threads.messages(db, first)[-1].author == "analyzer"
    with pytest.raises(threads.ThreadError, match="нужно checking"):
        notes.apply(db, first, v1.id)
    answer = threads.add_message(db, first, _writer("client_code"), "1100")
    threads.accept(db, first, answer)
    v2 = repo.add_model_version(db, project.id, repo.model_files(v1), "analyzer")
    notes.apply(db, first, v2.id)
    assert (first.state, first.result_version_id) == ("applied", v2.id)
    with pytest.raises(threads.ThreadError, match="это не заметка"):
        notes.apply(db, QuestionThread(kind="question", state="checking"), v2.id)
    # A build of the version before the edit does not put it on the drawing; of v2 — does
    assert notes.resolve_applied(db, project.id, v1) == []
    assert notes.applied(db, project.id) == [first]
    assert notes.redraw_failed(db, project.id, "трасса не найдена") == 1
    assert threads.messages(db, first)[-1].text == "Чертёж не перерисован: трасса не найдена"
    assert notes.resolve_applied(db, project.id, v2) == [first]
    assert first.state == "resolved" and first.closed_at is not None
    assert notes.next_number(db, project.id) == 4
    assert not notes.checks_pending(db, project.id)


def test_the_database_keeps_a_note_a_note(db: Session, tmp_path: Path) -> None:
    project, _ = _project_row(db, tmp_path)
    db.flush()
    with db.begin_nested():
        db.add(QuestionThread(project_id=project.id, kind="note", state="open"))
        with pytest.raises(IntegrityError, match="question_thread_note_anchor"):
            db.flush()
    note = notes.create(db, project, _writer("owner"), _anchor(), "x", None)
    with db.begin_nested():
        db.add(
            QuestionThread(
                project_id=project.id,
                kind="note",
                number=note.number,
                audience="studio",
                anchor_key="point:s1",
                anchor_sheet="plan",
                anchor_at=PLAN_AT,
                state="open",
            )
        )
        with pytest.raises(IntegrityError, match="uq_question_thread_note_number"):
            db.flush()


def test_a_build_that_came_out_resolves_the_applied_notes(db: Session, tmp_path: Path) -> None:
    """project_store.build: any build that came out, not only the redraw."""
    store = LocalObjectStore(tmp_path / "store")
    project, v1 = _project_row(db, tmp_path)
    note = notes.create(db, project, _writer("owner"), _anchor(), "добавить розетку", v1.id)
    threads.accept(db, note, threads.messages(db, note)[0])
    v2 = repo.add_model_version(db, project.id, repo.model_files(v1), "analyzer")
    notes.apply(db, note, v2.id)
    assert ps.build(db, store, project, v1).status == "built"
    assert note.state == "applied"  # the edit is not in v1
    assert ps.build(db, store, project).status == "built"
    assert note.state == "resolved"


def test_a_click_on_an_elevation_gets_its_place_on_the_plan() -> None:
    """The plan point lies on the wall's face by the share of the elevation's length."""
    view = {"key": "elevation:r.w3", "length": 4000, "face": [[0, 3000], [4000, 3000]]}
    ceiling = {"key": "elevation:r.ceiling", "face": [[0, 0], [1, 1]]}
    broken = {"key": "elevation:r.w4", "face": [[0, 0], [0, 0]]}
    drawn = notes.epd_anchors(
        _epd([{"stage": "elevations", "elevations": [view, ceiling, broken]}])
    )
    assert set(drawn.faces) == {"r.w3"}  # not a ceiling, not a face of no length
    pin = _anchor("elevation:r.w3", "elevations", {"wall": "r.w3", "x": 1000, "y": 300})
    placed = notes.with_plan(pin, drawn)
    assert placed.at == {"wall": "r.w3", "x": 1000.0, "y": 300.0, "plan": [1000.0, 3000.0]}
    beyond = notes.plan_point({"wall": "r.w3", "x": 5000, "y": 0}, drawn)
    assert beyond == [4000.0, 3000.0]  # kept within the wall
    # A face shorter than the elevation: the share, not the mm
    short = notes.Drawn(frozenset(), frozenset(), {"r.w3": notes.Face((0, 0), (0, 1800), 3600)})
    assert notes.plan_point({"wall": "r.w3", "x": 900, "y": 0}, short) == [0.0, 450.0]
    # On the plan, or a wall the build has no face of — as it was
    assert notes.with_plan(_anchor(), drawn).at == PLAN_AT
    other = _anchor("wall:r.w1", "elevations", {"wall": "r.w1", "x": 1, "y": 1})
    assert notes.with_plan(other, drawn) == other


def test_a_code_message_keeps_its_code(db: Session, tmp_path: Path) -> None:
    project, v1 = _project_row(db, tmp_path)
    code = uuid.uuid4()
    writer = threads.Writer("user", None, "код: Иван", "client_code", code)
    note = notes.create(db, project, writer, _anchor(), "x", v1.id)
    assert threads.messages(db, note)[0].meta == {threads.CODE_META: str(code)}
