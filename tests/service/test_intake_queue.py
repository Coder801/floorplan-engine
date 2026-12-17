"""The rules of the «Мой ремонт» queue (service/db/intake_queue.py): files are checked in one pass
(type by extension and first bytes, size), the upload project, status changes with the journal,
the pull that starts the parse, publishing and the admin's queue."""

from __future__ import annotations

import io
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import AppUser, AuditEvent, Project
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project

PDF = b"%PDF-1.7\n" + b"0" * 32


def _client(db: Session, sub: str = "ann") -> AppUser:
    user = acc.oauth_login(db, "google", sub, f"{sub}@example.com", True, sub)
    acc.set_account_type(db, user, "client")
    return user


def _upload(db: Session, store: LocalObjectStore, user: AppUser) -> Project:
    project = iq.create_upload(db, user, "  Квартира   на  Липовой ", "", "uk-UA,uk;q=0.9")
    iq.store_files(db, store, project, [iq.check_file("plan.pdf", io.BytesIO(PDF))])
    return project


def test_check_file(monkeypatch: pytest.MonkeyPatch) -> None:
    f = iq.check_file("../План 1.PDF", io.BytesIO(PDF))
    assert (f.name, f.kind, f.size) == ("План 1.PDF", "pdf", len(PDF))
    assert f.stream.read() == PDF  # rewound for storing
    with pytest.raises(iq.IntakeError, match="только PDF, JPG и PNG") as bad:
        iq.check_file("plan.dxf", io.BytesIO(b"0"))
    assert bad.value.status == 415
    with pytest.raises(iq.IntakeError, match="это не PNG"):
        iq.check_file("photo.png", io.BytesIO(PDF))
    with pytest.raises(iq.IntakeError, match="пустой"):
        iq.check_file("plan.pdf", io.BytesIO(b""))
    monkeypatch.setattr(iq, "MAX_FILE_BYTES", 10)
    with pytest.raises(iq.IntakeError, match=r"plan\.pdf: больше") as big:
        iq.check_file("plan.pdf", io.BytesIO(PDF))
    assert big.value.status == 413
    with pytest.raises(iq.IntakeError) as many:
        iq.check_count(iq.MAX_FILES + 1)
    assert many.value.status == 413
    assert iq.lang_of("en-GB") == "en" and iq.lang_of("de") == "ru" and iq.lang_of(None) == "ru"


def test_upload_project_and_consent(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "s")
    user = _client(db)
    project = _upload(db, store, user)
    assert project.name == "Квартира на Липовой" and project.intake_status == "queued"
    assert project.slug is not None and project.slug.startswith(iq.SLUG_PREFIX)
    assert user.lang == "uk" and iq.owner_of(db, project) is user
    consent = db.scalar(select(AuditEvent).where(AuditEvent.action == "upload_consent"))
    assert consent is not None and consent.payload["version"] == iq.CONSENT_VERSION
    # Same name, other bytes: a free name; same bytes: not added twice
    other = iq.check_file("plan.pdf", io.BytesIO(PDF + b"x"))
    again = iq.check_file("plan.pdf", io.BytesIO(PDF))
    added = iq.store_files(db, store, project, [other, again])
    assert [s.file_name for s in added] == ["plan (2).pdf"]
    with pytest.raises(iq.IntakeError, match="уже есть проект") as second:
        iq.create_upload(db, user, "Дача", "", "ru")
    assert second.value.status == 409
    firm = acc.oauth_login(db, "google", "f", "f@example.com", True, "F")
    acc.register_firm(db, firm, "Фирма", "electric")
    with pytest.raises(iq.IntakeError) as refused:
        iq.create_upload(db, firm, "Кв", "", "ru")
    assert refused.value.status == 403


def test_statuses_pull_and_publish(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "s")
    project = _upload(db, store, _client(db))
    assert iq.pending(project)
    assert iq.mark_pulled(db, project) and project.intake_status == "in_progress"
    assert not iq.mark_pulled(db, project)  # only a queued project
    with pytest.raises(iq.IntakeError, match="нет модели"):
        iq.publish(db, project)
    files = {f.name: f.read_text("utf-8") for f in _project(tmp_path).iterdir()}
    ps.build(db, store, project, repo.add_model_version(db, project.id, files, "operator"))
    assert iq.publish(db, project, "Нужен PDF") == "needs_input"
    assert iq.card(project)["intake_reason"] == "Нужен PDF"
    assert iq.publish(db, project) == "ready" and project.intake_reason is None
    assert not iq.pending(project)
    moves = [
        (e.payload["from"], e.payload["to"])
        for e in db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action.in_(["intake_pull", "intake_publish"]))
            .order_by(AuditEvent.created_at)
        )
    ]
    assert moves == [
        ("queued", "in_progress"), ("in_progress", "needs_input"), ("needs_input", "ready")
    ]  # fmt: skip
    studio_project = repo.create_project(db, project.studio_id, "Другой")
    with pytest.raises(iq.IntakeError, match="не в очереди"):
        iq.set_status(db, studio_project, "ready")


def test_queue_is_oldest_first_and_marks_the_late(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "s")
    young = _upload(db, store, _client(db, "young"))
    old = _upload(db, store, _client(db, "old"))
    assert old.intake_since is not None
    old.intake_since = old.intake_since - timedelta(days=2)
    done = _upload(db, store, _client(db, "done"))
    done.intake_status = "ready"
    db.flush()
    queue = iq.queue(db)
    assert [q["id"] for q in queue] == [str(old.id), str(young.id)]
    assert queue[0]["late"] and not queue[1]["late"]
    assert queue[0]["owner"]["email"] == "old@example.com" and queue[0]["file_count"] == 1
    assert iq.who_label(None) == "без владельца"
