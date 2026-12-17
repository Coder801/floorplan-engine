"""Database access for the service: projects, sources, digest cache, model versions, LLM usage.

Functions take an open Session and do not commit: the caller manages the transaction (one
Workflow operation is one transaction).
"""

from __future__ import annotations

import hashlib
import statistics
import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db import questions, revisions
from floorplan_engine.service.db.models import (
    FactsPage,
    ModelVersion,
    Project,
    QuestionThread,
    Source,
    Studio,
    Usage,
)
from floorplan_engine.service.db.questions_yaml import parsed_copy as parsed_copy
from floorplan_engine.service.facts.analysis import ALGO_VERSION, PageFacts, from_dict, to_dict

MODEL_COLUMNS = {
    "room.yaml": "room_yaml",
    "electrical.yaml": "electrical_yaml",
    "plumbing.yaml": "plumbing_yaml",
    "furniture.yaml": "furniture_yaml",
    "intake.yaml": "intake_yaml",
    "answers.yaml": "answers_yaml",
    "wiring.yaml": "wiring_yaml",
    "variant.yaml": "variant_yaml",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_studio(session: Session, name: str) -> Studio:
    studio = Studio(name=name)
    session.add(studio)
    session.flush()
    return studio


def create_project(session: Session, studio_id: uuid.UUID, name: str) -> Project:
    project = Project(studio_id=studio_id, name=name)
    session.add(project)
    session.flush()
    return project


def add_source(
    session: Session,
    project_id: uuid.UUID,
    file_name: str,
    data: bytes,
    kind: str,
    object_key: str,
    pages: int = 0,
) -> Source:
    """Project source; the same file (by hash) is not added twice, the existing one is returned."""
    digest = sha256(data)
    same = session.scalar(
        select(Source).where(Source.project_id == project_id, Source.sha256 == digest)
    )
    if same is not None:
        return same
    source = Source(
        project_id=project_id,
        file_name=file_name,
        sha256=digest,
        kind=kind,
        pages=pages,
        object_key=object_key,
    )
    session.add(source)
    session.flush()
    return source


def save_facts(session: Session, source_id: uuid.UUID, pages: Sequence[PageFacts]) -> None:
    """Source digest from the current algorithm version: JSON and a summary in columns."""
    for f in pages:
        confidence = statistics.mean(d.confidence for d in f.dimensions) if f.dimensions else 0.0
        session.add(
            FactsPage(
                source_id=source_id,
                page=f.page,
                algo_version=ALGO_VERSION,
                adapter=f.source,
                unit=f.unit,
                scale_mm=f.scale,
                scale_dims=f.scale_dims,
                dims_count=len(f.dimensions),
                confidence=confidence,
                facts=to_dict(f),
            )
        )
    session.flush()


def cached_facts(session: Session, source_id: uuid.UUID) -> list[PageFacts] | None:
    """Digest from the cache if the current algorithm version computed it; None means recompute."""
    rows = session.scalars(
        select(FactsPage)
        .where(FactsPage.source_id == source_id, FactsPage.algo_version == ALGO_VERSION)
        .order_by(FactsPage.page)
    ).all()
    return [from_dict(r.facts) for r in rows] or None


def add_model_version(
    session: Session,
    project_id: uuid.UUID,
    files: dict[str, str],
    author: str,
    user_id: uuid.UUID | None = None,
    label: str = "",
) -> ModelVersion:
    """New model version: YAML texts by file name (room.yaml…); the number is the next one. Its
    questions and answers go into their tables (questions.ingest): who — author (analyzer | user |
    operator), user_id and label (a client code or a name). The first version of a project is its
    revision v1."""
    unknown = sorted(set(files) - set(MODEL_COLUMNS))
    if unknown:
        raise ValueError(f"не файлы модели: {', '.join(unknown)}")
    last = session.scalar(
        select(func.max(ModelVersion.version)).where(ModelVersion.project_id == project_id)
    )
    version = ModelVersion(
        project_id=project_id,
        version=(last or 0) + 1,
        author=author,
        user_id=user_id,
        data={name: parsed_copy(text) for name, text in files.items()},
    )
    for name, text in files.items():
        setattr(version, MODEL_COLUMNS[name], text)
    session.add(version)
    session.flush()
    questions.ingest(session, version, questions.Author(author, user_id, label))
    revisions.fix_first(session, version)  # the first version is v1 (db/revisions.py)
    return version


def latest_model(session: Session, project_id: uuid.UUID) -> ModelVersion | None:
    return session.scalar(
        select(ModelVersion)
        .where(ModelVersion.project_id == project_id)
        .order_by(ModelVersion.version.desc())
        .limit(1)
    )


def model_files(version: ModelVersion) -> dict[str, str]:
    """Model files of a version, to put them into the working folder before a build."""
    out = {}
    for name, column in MODEL_COLUMNS.items():
        text = getattr(version, column)
        if text is not None:
            out[name] = text
    return out


def record_usage(
    session: Session,
    project_id: uuid.UUID,
    round_no: int,
    backend: str,
    cost_usd: float,
    model: str = "",
    input_tokens: int = 0,
    output_tokens: int = 0,
    *,
    kind: str,
    thread: QuestionThread | None = None,
    by_author: bool = False,
) -> Usage:
    """A row per LLM call. kind — analyze | check | assistant; thread — the thread it was for;
    by_author — the call answered the author of the (general) thread: their spend."""
    author = thread if by_author else None
    usage = Usage(
        kind=kind,
        thread_id=thread.id if thread is not None else None,
        user_id=author.author_user_id if author is not None else None,
        access_code_id=author.author_code_id if author is not None else None,
        project_id=project_id,
        round=round_no,
        backend=backend,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
    )
    session.add(usage)
    session.flush()
    return usage


def project_cost(session: Session, project_id: uuid.UUID) -> float:
    total = session.scalar(select(func.sum(Usage.cost_usd)).where(Usage.project_id == project_id))
    return float(total or 0.0)
