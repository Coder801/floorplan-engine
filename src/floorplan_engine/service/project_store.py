"""A project from the database (stage B, step B2; docs/database.md, "Переезд проектов из папок в
базу"): the core builds from a folder, so the service lays the latest model version out in a
temporary folder — the model files byte for byte, the project's own price list, and above the
project the price list and profile of its studio and the core studio's price list under them —
runs build_project there and takes out/ into
file storage (build, build_file). The folder is deleted afterwards.

One build of a project at a time: a Postgres advisory lock by the project id, so it holds with
several servers too. Functions take an open Session and do not commit, like repositories.py.
"""

from __future__ import annotations

import json
import tempfile
import uuid
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from floorplan_engine.electrical.price_list import CORE_PRICES_FILE, PRICES_FILE
from floorplan_engine.epd.artifact import MANIFEST
from floorplan_engine.pipeline import (
    ARTIFACT_FILE,
    OUT_DIR,
    VARIANTS_FILE,
    AuditError,
    build_project,
    cached_comparison,
)
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import notes, questions, revisions, work
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import (
    Build,
    BuildFile,
    ModelVersion,
    PriceList,
    Project,
    Revision,
    Source,
    StudioProfile,
)
from floorplan_engine.service.objects import (
    ObjectStore,
    build_key,
    build_prefix,
    project_prefix,
)
from floorplan_engine.validation.issues import STUDIO_FILE
from floorplan_engine.validation.report import REPORT_JSON

SOURCE_DIR = "source"
# File kinds of a build by extension, for build_file.kind
KINDS = {
    ".epd": "epd", ".dxf": "dxf", ".pdf": "pdf", ".png": "png", ".svg": "svg",
    ".xlsx": "xlsx", ".csv": "csv", ".md": "md", ".json": "json",
}  # fmt: skip


class NoModelError(LookupError):
    """The project has no model version yet: nothing to build."""


def lock(session: Session, project: Project) -> None:
    """Wait for other builds of this project (until the end of the transaction)."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(project.id)))))


def studio_files(session: Session, studio_id: uuid.UUID) -> dict[str, str]:
    """Files of a studio next to its project folders: prices.yaml (as written, with comments),
    prices.core.yaml (the core studio's list, the bottom price layer; not
    for the core studio itself) and studio.yaml (the profile: organization, stage, signatures)."""
    files: dict[str, str] = {}
    prices = session.scalar(select(PriceList).where(PriceList.studio_id == studio_id))
    if prices is not None and prices.text:
        files[PRICES_FILE] = prices.text
    core = acc.core_studio(session)
    if core is not None and core.id != studio_id:
        base = session.scalar(select(PriceList).where(PriceList.studio_id == core.id))
        if base is not None and base.text:
            files[CORE_PRICES_FILE] = base.text
    profile = session.get(StudioProfile, studio_id)
    if profile is not None:
        data: dict[str, Any] = {
            k: v
            for k, v in (
                ("organization", profile.organization),
                ("stage", profile.stage),
                ("signatures", profile.signatures),
            )
            if v
        }
        if data:
            files[STUDIO_FILE] = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    return files


def project_files(
    session: Session, project: Project, version: ModelVersion | None = None
) -> dict[str, str]:
    """The project folder's own text files: the model files of a version (the latest by default)
    and the project's own price list. The latest version's intake.yaml and answers.yaml are made
    from the question tables (questions.texts); an older version gives its snapshot."""
    latest = repo.latest_model(session, project.id)
    version = version or latest
    if version is None:
        raise NoModelError(f"у проекта {project.slug or project.id} нет модели")
    files = repo.model_files(version)
    if latest is not None and version.id == latest.id:
        for name, text in questions.texts(session, project.id, version).items():
            if text is None:
                files.pop(name, None)
            else:
                files[name] = text
    own = session.scalar(select(PriceList).where(PriceList.project_id == project.id))
    if own is not None and own.text:
        files[PRICES_FILE] = own.text
    return files


KEEP_BUILDS = 3  # builds of a project in storage


@contextmanager
def workdir(
    session: Session,
    store: ObjectStore,
    project: Project,
    version: ModelVersion | None = None,
    sources: bool = False,
) -> Iterator[Path]:
    """A temporary folder <tmp>/<studio>/<slug>/ with the project as the core expects it; with
    sources=True also source/ from file storage (the analyzer needs it, a build does not). The
    folder is removed on exit."""
    with tempfile.TemporaryDirectory(prefix="shtroba-") as tmp:
        studio_dir = Path(tmp) / "studio"
        folder = studio_dir / (project.slug or str(project.id))
        folder.mkdir(parents=True)
        for name, text in studio_files(session, project.studio_id).items():
            (studio_dir / name).write_text(text, "utf-8")
        for name, text in project_files(session, project, version).items():
            (folder / name).write_text(text, "utf-8")
        if sources:
            src = folder / SOURCE_DIR
            src.mkdir()
            for s in session.scalars(select(Source).where(Source.project_id == project.id)):
                (src / Path(s.object_key).name).write_bytes(store.get(s.object_key))
        yield folder


def build(
    session: Session, store: ObjectStore, project: Project, version: ModelVersion | None = None
) -> Build:
    """Build a model version (the latest by default): out/ goes into file storage under
    projects/<project>/builds/<build>/, the report into build.report. Status: built — sheets are
    there; insufficient — too little data, only the report; failed — the sheet check failed
    (the error is in the report). Waits for another build of the same project. A build that came
    out puts the applied notes of its version and older on the drawing (notes.resolve_applied):
    any build, not only the redraw (docs/notes-mode.md, «Состояния»), and remakes a draft work
    plan nobody has edited from its work_plan (work.refresh_draft). An older
    version (a revision rebuilt with today's code, db/revisions.py) only gets its files: the code
    questions, the notes and the work plan follow the latest version."""
    lock(session, project)
    latest = repo.latest_model(session, project.id)
    version = version or latest
    if version is None or latest is None:
        raise NoModelError(f"у проекта {project.slug or project.id} нет модели")
    current = version.id == latest.id
    row = Build(model_version_id=version.id, status="failed", report={})
    session.add(row)
    session.flush()
    with workdir(session, store, project, version) as folder:
        try:
            result = build_project(folder)
            row.status = "built" if result.built else "insufficient"
        except AuditError as exc:
            row.report = {"error": str(exc)}
        out = folder / OUT_DIR
        report = out / REPORT_JSON
        if report.is_file():
            row.report = {**json.loads(report.read_text("utf-8")), **row.report}
            if current:
                questions.record_code(session, project.id, version.id, row.report)
        for path in sorted(p for p in out.rglob("*") if p.is_file()):
            rel = path.relative_to(out).as_posix()
            key = build_key(project.id, row.id, rel)
            store.put(key, path.read_bytes())
            session.add(
                BuildFile(
                    build_id=row.id,
                    kind=KINDS.get(path.suffix.lower(), "file"),
                    name=rel,
                    object_key=key,
                )
            )
    session.flush()
    if row.status == "built" and current:
        notes.resolve_applied(session, project.id, version)
        work.refresh_draft(session, project, row, work_draft(session, store, row))
    prune_builds(session, store, project, row)
    return row


def work_draft(session: Session, store: ObjectStore, build: Build | None) -> dict[str, Any] | None:
    """The work_plan draft of a build's .epd; None — no .epd or no draft in it (an older build or
    an estimate without lines)."""
    f = build_file(session, build, ARTIFACT_FILE) if build is not None else None
    if f is None:
        return None
    local = store.local_path(f.object_key)
    try:
        source = local if local is not None else BytesIO(store.get(f.object_key))
        with zipfile.ZipFile(source) as zf:
            manifest = json.loads(zf.read(MANIFEST))
    except (FileNotFoundError, KeyError, zipfile.BadZipFile):
        return None
    draft = manifest.get("work_plan") if isinstance(manifest, dict) else None
    return draft if isinstance(draft, dict) and draft.get("tasks") else None


def fix_revision(
    session: Session,
    store: ObjectStore,
    project: Project,
    author: str,
    user_id: uuid.UUID | None = None,
    label: object = "",
) -> Revision:
    """Fix the latest model version as the next revision (db/revisions.py: the viewer and
    `project revision`); a version without a build with sheets is built first, so the revision
    opens. No model — NoModelError; a revision already — revisions.AlreadyFixedError."""
    lock(session, project)
    latest = repo.latest_model(session, project.id)
    if latest is None:
        raise NoModelError(f"у проекта {project.slug or project.id} нет модели")
    revision = revisions.fix(session, latest, author, user_id, label=label)
    if revisions.build_of(session, revision) is None:
        build(session, store, project, latest)
    return revision


def prune_builds(session: Session, store: ObjectStore, project: Project, newest: Build) -> None:
    """Keep the newest build and the ones before it, KEEP_BUILDS in all: every edit in the viewer
    is a build, and the volume is not endless. Model versions stay, an old one can be rebuilt. The
    builds of revisions (revisions.kept_builds) and the latest one (latest_build) are kept and not
    counted."""
    current = latest_build(session, project)
    kept = revisions.kept_builds(session, project.id) | {newest.id}
    if current is not None:
        kept.add(current.id)
    ids = session.scalars(
        select(Build.id)
        .join(ModelVersion, ModelVersion.id == Build.model_version_id)
        .where(ModelVersion.project_id == project.id, Build.id.not_in(kept))
        .order_by(Build.created_at.desc())
    ).all()
    old = ids[KEEP_BUILDS - 1 :]
    if not old:
        return
    session.execute(delete(Build).where(Build.id.in_(old)))  # build_file: cascade in the database
    for build_id in old:
        store.delete_prefix(build_prefix(project.id, build_id))


def latest_build(session: Session, project: Project) -> Build | None:
    """The newest build of the newest model version that has one (any status): a revision rebuilt
    later (an older version) does not take the place of the current build."""
    return session.scalar(
        select(Build)
        .join(ModelVersion, ModelVersion.id == Build.model_version_id)
        .where(ModelVersion.project_id == project.id)
        .order_by(ModelVersion.version.desc(), Build.created_at.desc())
        .limit(1)
    )


def build_file(session: Session, build: Build, name: str) -> BuildFile | None:
    """A file of a build by its path inside out/ (project.epd, estimate.xlsx…)."""
    return session.scalar(
        select(BuildFile).where(BuildFile.build_id == build.id, BuildFile.name == name)
    )


def build_variants(
    session: Session, store: ObjectStore, project: Project, build: Build
) -> dict[str, Any] | None:
    """The full wiring variants comparison of a build (GET …/variants, pipeline.cached_comparison):
    the build's variants.json if it has one; otherwise counted in a folder of the build's model
    version with its .epd and kept as a file of that build (variants.json, the same key as the
    other files: pruned with the build). None — the build has no .epd or the project no variants.
    One count per project at a time: an advisory lock of its own (not the build's — a rebuild does
    not wait for a comparison), held to the end of the transaction; the second request waits and
    reads the first one's file. Raises FileNotFoundError if the build's .epd is lost."""
    found = build_file(session, build, VARIANTS_FILE)
    if found is None:
        key = f"variants:{project.id}"
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
        found = build_file(session, build, VARIANTS_FILE)  # counted while we waited
    if found is not None:
        try:
            saved = json.loads(store.get(found.object_key))
        except (FileNotFoundError, ValueError):
            saved = None
        block = saved.get("variants") if isinstance(saved, dict) else None
        if isinstance(block, dict):
            return block
    epd = build_file(session, build, ARTIFACT_FILE)
    if epd is None:
        return None
    version = session.get(ModelVersion, build.model_version_id)
    with workdir(session, store, project, version) as folder:
        out = folder / OUT_DIR
        out.mkdir()
        (out / ARTIFACT_FILE).write_bytes(store.get(epd.object_key))
        block = cached_comparison(folder)
        if block is None:
            return None
        data = (out / VARIANTS_FILE).read_bytes()
    key = build_key(project.id, build.id, VARIANTS_FILE)
    store.put(key, data)
    if found is None:
        try:
            with session.begin_nested():
                session.add(
                    BuildFile(build_id=build.id, kind="json", name=VARIANTS_FILE, object_key=key)
                )
        except IntegrityError:  # the build was pruned meanwhile: its file goes too
            store.delete_prefix(key)
    return block


def delete_project(session: Session, store: ObjectStore, project: Project) -> None:
    """A project row with everything under it in the database (cascade: versions, builds, the
    work plan with its tasks) and every file of it in storage: sources, builds, task photos
    (projects/<id>/)."""
    prefix = project_prefix(project.id)
    session.execute(delete(Project).where(Project.id == project.id))  # cascade in the database
    session.expire_all()  # rows the cascade took are reloaded, that is, gone
    store.delete_prefix(prefix)
