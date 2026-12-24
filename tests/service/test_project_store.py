"""A project from the database (service/project_store.py): the latest model version is laid out in
a temporary folder with its studio's price list and profile, built by the core, and out/ goes into
file storage with build and build_file rows."""

from __future__ import annotations

import uuid
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.pipeline import (
    LOADS_FILE,
    ROOMS_ARCHIVE,
    ROOMS_DIR,
    STICKERS_FILES,
    write_delivery,
)
from floorplan_engine.service import project_store as ps
from floorplan_engine.service.db import questions
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import revisions as rv
from floorplan_engine.service.db.models import (
    Build,
    BuildFile,
    PriceList,
    Source,
    StudioProfile,
    WorkPlan,
    WorkTask,
)
from floorplan_engine.service.objects import (
    LocalObjectStore,
    build_key,
    build_prefix,
    project_prefix,
    source_key,
    work_photo_key,
)
from tests.electrical.test_variants import _project

PRICES = "# прайс студии\ncurrency: грн\nitems:\n  work.chase: 321  # штроба\n"


def _files(folder: Path) -> dict[str, str]:
    return {p.name: p.read_text("utf-8") for p in folder.glob("*.yaml")}


def test_workdir_lays_out_model_studio_and_sources(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    project.slug = "kv"
    files = _files(_project(tmp_path))
    repo.add_model_version(db, project.id, files, "operator")
    db.add(PriceList(studio_id=studio.id, text=PRICES))
    db.add(StudioProfile(studio_id=studio.id, organization="Искра", stage="Р"))
    key = source_key(project.id, "ab", "План.pdf")
    store.put(key, b"%PDF")
    db.add(
        Source(
            project_id=project.id, file_name="План.pdf", sha256="ab", kind="vector", object_key=key
        )
    )
    db.flush()
    with ps.workdir(db, store, project, sources=True) as folder:
        assert folder.name == "kv"
        assert _files(folder) == files  # byte for byte
        assert (folder.parent / "prices.yaml").read_text("utf-8") == PRICES  # with comments
        assert "organization: Искра" in (folder.parent / "studio.yaml").read_text("utf-8")
        assert (folder / "source" / "План.pdf").read_bytes() == b"%PDF"
        kept = folder
    assert not kept.exists()  # removed after use


def test_only_the_last_builds_stay(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Old builds go with their rows and files; the model version stays. Two builds are kept
    instead of three: the same check with one build less (a build takes seconds)."""
    monkeypatch.setattr(ps, "KEEP_BUILDS", 2)
    store = LocalObjectStore(tmp_path / "objects")
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    repo.add_model_version(db, project.id, _files(_project(tmp_path)), "operator")
    db.add(PriceList(studio_id=studio.id, text=PRICES))
    db.flush()
    builds = [ps.build(db, store, project) for _ in range(ps.KEEP_BUILDS + 2)]
    left = list(db.scalars(select(Build.id)))
    assert len(left) == ps.KEEP_BUILDS and builds[-1].id in left
    kept = [b for b in builds if b.id in left]
    for build in kept:
        assert store.exists(build_key(project.id, build.id, "project.epd"))
    gone = [b.id for b in builds if b.id not in left]
    for build_id in gone:
        assert not (store.root / build_prefix(project.id, build_id)).exists()
    assert not db.scalar(select(BuildFile.id).where(BuildFile.build_id.in_(gone)))
    assert repo.latest_model(db, project.id) is not None


def test_build_puts_out_into_storage(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    with pytest.raises(ps.NoModelError):
        ps.build(db, store, project)
    repo.add_model_version(db, project.id, _files(_project(tmp_path)), "operator")
    db.add(PriceList(studio_id=studio.id, text=PRICES))
    db.flush()

    build = ps.build(db, store, project)
    assert build.status == "built" and build.report["stages"]
    names = {f.name for f in build.files}
    assert {"project.epd", "project.dxf", "report.json", "estimate.csv"} <= names
    epd = ps.build_file(db, build, "project.epd")
    assert epd is not None and epd.kind == "epd"
    with zipfile.ZipFile(BytesIO(store.get(epd.object_key))) as zf:
        assert "manifest.json" in zf.namelist()
    estimate = ps.build_file(db, build, "estimate.csv")
    assert estimate is not None and "321" in store.get(estimate.object_key).decode()  # studio price
    assert ps.latest_build(db, project) is build


def test_too_little_data_is_insufficient(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    project = repo.create_project(db, repo.create_studio(db, "С").id, "Пусто")
    repo.add_model_version(db, project.id, {"intake.yaml": "sources: []\nquestions: []\n"}, "user")
    build = ps.build(db, store, project)
    assert build.status == "insufficient"
    assert ps.build_file(db, build, "project.epd") is None
    assert ps.build_file(db, build, "report.md") is not None


def test_delete_project_takes_its_files_and_work(db: Session, tmp_path: Path) -> None:
    """Deleting a project removes its rows (the work plan too) and every file under
    projects/<id>/: sources, builds, task photos; another project's files stay."""
    store = LocalObjectStore(tmp_path / "store")
    studio = repo.create_studio(db, "Искра")
    project, other = (repo.create_project(db, studio.id, n) for n in ("Кв", "Другой"))
    version = repo.add_model_version(db, project.id, {"room.yaml": "name: Кв\n"}, "operator")
    plan = WorkPlan(project_id=project.id, model_version_id=version.id, state="draft")
    plan.tasks.append(WorkTask(domain="other", position=0, title="Задача"))
    db.add(plan)
    db.flush()
    task_id = plan.tasks[0].id
    photo = work_photo_key(project.id, task_id, uuid.uuid4(), "jpg")
    keep = source_key(other.id, "cd", "plan.pdf")
    for key in (photo, source_key(project.id, "ab", "plan.pdf"), keep):
        store.put(key, b"x")
    ps.delete_project(db, store, project)
    assert db.get(WorkTask, task_id) is None and db.scalars(select(WorkPlan)).all() == []
    assert not store.exists(photo) and store.exists(keep)
    assert not (tmp_path / "store" / project_prefix(project.id)).exists()


def test_revision_builds_stay_and_an_old_one_does_not_become_current(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Revisions (db/revisions.py): the build v1 opens by outlives KEEP_BUILDS; a rebuild of v1
    after newer versions is not the project's current build and records no code questions."""
    monkeypatch.setattr(ps, "KEEP_BUILDS", 1)
    store = LocalObjectStore(tmp_path / "objects")
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    files = _files(_project(tmp_path))
    first = repo.add_model_version(db, project.id, files, "operator")
    db.add(PriceList(studio_id=studio.id, text=PRICES))
    db.flush()
    v1_build = ps.build(db, store, project)
    second = repo.add_model_version(
        db, project.id, {**files, "answers.yaml": "answers: {}\n"}, "user"
    )
    current = [ps.build(db, store, project) for _ in range(2)][-1]
    left = set(db.scalars(select(Build.id)))
    assert left == {v1_build.id, current.id}  # v1's build is kept, KEEP_BUILDS counts the rest
    monkeypatch.setattr(
        questions, "record_code", lambda *a: pytest.fail("код-вопросы — от старой версии")
    )
    rebuilt = ps.build(db, store, project, first)
    assert rebuilt.model_version_id == first.id and rebuilt.status == "built"
    latest = ps.latest_build(db, project)
    assert latest is not None and latest.id == current.id
    assert latest.model_version_id == second.id
    assert current.id in set(db.scalars(select(Build.id)))  # the current build is never pruned


def test_fix_revision_builds_a_version_without_sheets(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "objects")
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    with pytest.raises(ps.NoModelError):
        ps.fix_revision(db, store, project, "operator")
    files = _files(_project(tmp_path))
    repo.add_model_version(db, project.id, files, "operator")
    db.add(PriceList(studio_id=studio.id, text=PRICES))
    second = repo.add_model_version(
        db, project.id, {**files, "answers.yaml": "answers: {}\n"}, "user"
    )
    revision = ps.fix_revision(db, store, project, "operator", label="Правки")
    assert (revision.number, revision.label, revision.model_version_id) == (2, "Правки", second.id)
    build = rv.build_of(db, revision)
    assert build is not None and build.model_version_id == second.id
    with pytest.raises(rv.AlreadyFixedError):
        ps.fix_revision(db, store, project, "operator")
    assert len(db.scalars(select(Build.id)).all()) == 1  # no second build


def test_delivery_files_are_made_by_request(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build leaves out the room files and the sticker PDFs and names them; the first request
    makes them in a folder of the build and keeps them as its files, the next one reads them."""
    store = LocalObjectStore(tmp_path / "store")
    project = repo.create_project(db, repo.create_studio(db, "Искра").id, "Кв")
    repo.add_model_version(db, project.id, _files(_project(tmp_path)), "operator")
    build = ps.build(db, store, project)
    names = {f.name for f in build.files}
    assert ps.deferred(build) == [ROOMS_ARCHIVE, *STICKERS_FILES]
    assert not names & {ROOMS_ARCHIVE, *STICKERS_FILES}
    assert not any(n.startswith(f"{ROOMS_DIR}/") for n in names) and LOADS_FILE in names
    made: list[str] = []

    def counted(folder: Path, name: str, today: date | None = None) -> Path | None:
        made.append(name)
        return write_delivery(folder, name, today)

    monkeypatch.setattr(ps, "write_delivery", counted)
    assert ps.delivery_file(db, store, project, build, "report.md") is None  # a build file
    assert ps.delivery_file(db, store, project, build, "rooms/../x.dxf") is None
    pdf = ps.delivery_file(db, store, project, build, STICKERS_FILES[2])
    assert pdf is not None and pdf.kind == "pdf" and made == [STICKERS_FILES[2]]
    assert store.get(pdf.object_key).startswith(b"%PDF")
    assert pdf.object_key == build_key(project.id, build.id, STICKERS_FILES[2])
    plain = ps.delivery_file(db, store, project, build, STICKERS_FILES[0])  # made with it
    assert plain is not None and made == [STICKERS_FILES[2]]
    archive = ps.delivery_file(db, store, project, build, ROOMS_ARCHIVE)
    assert archive is not None and archive.kind == "file" and len(made) == 2
    with zipfile.ZipFile(BytesIO(store.get(archive.object_key))) as zf:
        [room] = zf.namelist()
    one = ps.delivery_file(db, store, project, build, f"{ROOMS_DIR}/{room}")
    assert one is not None and one.kind == "dxf" and len(made) == 2  # kept with the archive
    assert ps.delivery_file(db, store, project, build, f"{ROOMS_DIR}/nope.dxf") is None
    assert made[-1] == f"{ROOMS_DIR}/nope.dxf"  # not there: counted, nothing kept
    # Pruned with the build: the files live under its prefix
    assert all(
        f.object_key.startswith(build_prefix(project.id, build.id))
        for f in db.scalars(select(BuildFile).where(BuildFile.build_id == build.id))
    )
