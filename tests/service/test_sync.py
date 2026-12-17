"""A project folder ↔ the database (service/sync.py and `project`/`studio` commands): push makes a
version only for changed files, pull gives them back byte for byte with the latest build; neither
loses edits — a newer version in the database stops push, unpushed local edits stop pull."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from floorplan_engine.cli import app
from floorplan_engine.service import sync
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import AppUser, Build, Project, Studio
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project
from tests.service import conftest

STUDIO_PRICES = "# студия\ncurrency: грн\nitems:\n  work.chase: 321\n"


def _studio(db: Session) -> Studio:
    owner = acc.oauth_login(db, "google", "o", "owner@example.com", True, "Owner")
    return acc.register_firm(db, owner, "Искра", "electric")


def _folder(tmp_path: Path) -> Path:
    folder = _project(tmp_path)
    (folder / "source").mkdir()
    (folder / "source" / "План.pdf").write_bytes(b"%PDF-1")
    return folder


def test_push_new_project_then_only_changes(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    folder = _folder(tmp_path)
    with pytest.raises(sync.SyncError, match="укажите студию"):
        sync.push(db, store, folder)
    studio = _studio(db)
    first = sync.push(db, store, folder, studio)
    assert (first.version, first.new_version, first.sources) == (1, True, ["План.pdf"])
    assert first.project.slug == "kv" and first.project.name == "Кв"  # name from room.yaml
    assert first.build is not None and first.build.status == "built"
    assert sync.read_marker(folder) == sync.Marker(first.project.id, 1)

    again = sync.push(db, store, folder)
    assert (again.version, again.new_version, again.sources, again.build) == (1, False, [], None)
    (folder / "answers.yaml").write_text("answers: {}\n", "utf-8")
    third = sync.push(db, store, folder)
    assert (third.version, third.new_version) == (2, True)
    # Furniture is a model file too (scripts/server.py send pushes a pulled folder)
    (folder / "furniture.yaml").write_text("items: []\n", "utf-8")
    fourth = sync.push(db, store, folder)
    assert (fourth.version, fourth.new_version) == (3, True)
    latest = repo.latest_model(db, fourth.project.id)
    assert latest is not None and repo.model_files(latest)["furniture.yaml"] == "items: []\n"

    other = tmp_path / "copy" / "kv"
    shutil.copytree(folder, other, ignore=shutil.ignore_patterns(".shtroba.yaml"))
    with pytest.raises(sync.SyncError, match="уже в студии"):
        sync.push(db, store, other, studio)


def test_pull_round_trip_and_conflicts(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    folder = _folder(tmp_path)
    pushed = sync.push(db, store, folder, _studio(db))
    project = pushed.project

    copy = tmp_path / "pulled" / "kv"
    assert sync.pull(db, store, project, copy) == 1
    assert sync.model_files(copy) == sync.model_files(folder)  # byte for byte
    assert (copy / "source" / "План.pdf").read_bytes() == b"%PDF-1"
    assert (copy / "out" / "project.epd").is_file()

    # A route edit on the server: a newer version in the database stops push from the old copy
    files = {**repo.model_files(repo.latest_model(db, project.id)), "wiring.yaml": "wires: {}\n"}  # type: ignore[arg-type]
    repo.add_model_version(db, project.id, files, "user")
    (folder / "answers.yaml").write_text("answers: {}\n", "utf-8")
    with pytest.raises(sync.SyncError, match="сначала project pull"):
        sync.push(db, store, folder)
    # …and pull does not overwrite the unpushed edit without force
    with pytest.raises(sync.SyncError, match="есть правки"):
        sync.pull(db, store, project, folder)
    assert sync.pull(db, store, project, folder, force=True) == 2
    assert (folder / "wiring.yaml").read_text("utf-8") == "wires: {}\n"
    assert not (folder / "answers.yaml").exists()  # not in the latest version
    assert sync.push(db, store, folder).new_version is False


def test_studio_files_only_come_out_of_the_database(db: Session, tmp_path: Path) -> None:
    """The studio price list and profile live only in the database (decision 2026-11-27): pull
    writes working copies, nothing reads them back."""
    from floorplan_engine.service.db.models import StudioProfile

    studio = _studio(db)
    sync.put_price_list(db, {"studio_id": studio.id}, STUDIO_PRICES)
    db.add(StudioProfile(studio_id=studio.id, organization="Искра", stage="Р", signatures=[]))
    db.flush()
    back = tmp_path / "back"
    assert sync.pull_studio(db, studio, back) == ["prices.yaml", "studio.yaml"]
    assert (back / "prices.yaml").read_text("utf-8") == STUDIO_PRICES  # comments kept
    assert "stage: Р" in (back / "studio.yaml").read_text("utf-8")
    assert not hasattr(sync, "push_studio")


def test_push_leaves_the_project_price_list_alone(db: Session, tmp_path: Path) -> None:
    """A project's own price list is not taken from the folder, nor removed when the folder has
    none: it is edited only in the database."""
    from floorplan_engine.service.db.models import PriceList

    store = LocalObjectStore(tmp_path / "store")
    folder = _folder(tmp_path)
    project = sync.push(db, store, folder, _studio(db), build=False).project
    sync.put_price_list(db, {"project_id": project.id}, "items:\n  work.chase: 500\n")
    (folder / "prices.yaml").write_text("items:\n  work.chase: 1\n", "utf-8")
    (folder / "answers.yaml").write_text("answers: {}\n", "utf-8")
    sync.push(db, store, folder, build=False)

    def text() -> str | None:
        return db.scalar(select(PriceList.text).where(PriceList.project_id == project.id))

    assert text() == "items:\n  work.chase: 500\n"
    (folder / "prices.yaml").unlink()
    (folder / "answers.yaml").write_text("answers: {q1: 1}\n", "utf-8")
    sync.push(db, store, folder, build=False)
    assert text() == "items:\n  work.chase: 500\n"


def test_import_and_pull_commands(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    monkeypatch.setenv("SHTROBA_OBJECTS", str(tmp_path / "store"))
    from floorplan_engine.service.db.session import make_sessions

    with make_sessions(pg)() as db:
        _studio(db)
        db.commit()
    root = tmp_path / "projects"
    root.mkdir()
    _project(root)
    (root / "prices.yaml").write_text(STUDIO_PRICES, "utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["project", "import", str(root), "--owner", "owner@example.com"])
    assert result.exit_code == 0, result.output
    assert "Студия «Искра»" in result.output and "kv: версия 1" in result.output
    with make_sessions(pg)() as db:  # the studio price list is never imported from a folder
        studio = acc.own_studio(db, _owner_of(db, "owner@example.com"))
        assert studio is not None and sync.pull_studio(db, studio, tmp_path / "none") == []
    again = runner.invoke(app, ["project", "import", str(root), "--owner", "owner@example.com"])
    assert "kv: без изменений (версия 1)" in again.output
    pulled = runner.invoke(app, ["project", "pull", "kv", "--to", str(tmp_path / "out")])
    assert pulled.exit_code == 0 and (tmp_path / "out" / "kv" / "room.yaml").is_file()
    missing = runner.invoke(app, ["project", "pull", "nope", "--to", str(tmp_path / "out")])
    assert missing.exit_code == 1


def test_same_folder_name_in_two_studios(db: Session, tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "store")
    first = _studio(db)
    other = acc.oauth_login(db, "google", "x", "x@example.com", True, "X")
    second = acc.register_firm(db, other, "Другая", "design")
    for d in "abc":
        (tmp_path / d).mkdir()
    a = sync.push(db, store, _project(tmp_path / "a"), first, build=False)
    b = sync.push(db, store, _project(tmp_path / "b"), second, build=False)
    assert a.project.slug == b.project.slug == "kv" and a.project.id != b.project.id
    with pytest.raises(sync.SyncError, match="уже в студии"):
        sync.push(db, store, _project(tmp_path / "c"), first)


def test_ensure_owner_creates_user_and_firm_once(db: Session) -> None:
    """The server start creates the owner and the firm if missing; the owner logging in later with
    the same confirmed e-mail is the same user."""
    studio = sync.ensure_owner(db, "Boss@Example.com")
    assert studio.kind == "studio" and studio.name == "Shtroba"
    assert sync.ensure_owner(db, "boss@example.com").id == studio.id  # once
    user = acc.oauth_login(db, "google", "g-1", "boss@example.com", True, "Boss")
    assert acc.own_studio(db, user) is not None and acc.own_studio(db, user).id == studio.id  # type: ignore[union-attr]
    by_phone = sync.ensure_owner(db, "+380 50 123 45 67")
    assert by_phone.id != studio.id


def test_push_restores_a_source_file_storage_lost(db: Session, tmp_path: Path) -> None:
    """The row stayed in the database, the file is gone from storage (a deploy without a volume):
    push writes it back under the same key instead of skipping it by hash."""
    store = LocalObjectStore(tmp_path / "store")
    folder = _folder(tmp_path)
    first = sync.push(db, store, folder, _studio(db), build=False)
    key = next(iter(first.project.sources)).object_key
    (tmp_path / "store" / key).unlink()
    again = sync.push(db, store, folder, build=False)
    assert (again.sources, again.restored) == ([], ["План.pdf"])
    assert store.get(key) == b"%PDF-1"
    assert sync.push(db, store, folder, build=False).restored == []


def test_import_only_new_restores_lost_source_files(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Server start skips a project already in the database, but writes back the source files
    storage lost, from the image; a new file in the image is not added."""
    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    (root / "kv" / "source").mkdir()
    (root / "kv" / "source" / "План.pdf").write_bytes(b"%PDF-1")
    runner = CliRunner()
    assert runner.invoke(app, _import_args(root, "--no-build")).exit_code == 0
    lost = list((tmp_path / "store").rglob("План.pdf"))
    assert len(lost) == 1
    lost[0].unlink()
    (root / "kv" / "source" / "new.pdf").write_bytes(b"%PDF-2")
    again = runner.invoke(app, _import_args(root, "--no-build"))
    assert "kv: уже в базе — пропущен, восстановлено файлов исходников: 1" in again.output
    assert lost[0].read_bytes() == b"%PDF-1"
    assert not list((tmp_path / "store").rglob("new.pdf"))


def test_import_only_new_keeps_the_database(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Server start: projects already in the database are not overwritten by the image (the
    database is the truth), new ones are added; the image's price list is never imported."""
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    monkeypatch.setenv("SHTROBA_OBJECTS", str(tmp_path / "store"))
    root = tmp_path / "seed"
    root.mkdir()
    _project(root)
    (root / "prices.yaml").write_text(STUDIO_PRICES, "utf-8")
    args = ["project", "import", str(root), "--owner", "boss@example.com", "--create-owner",
            "--only-new", "--no-build"]  # fmt: skip
    runner = CliRunner()
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert "kv: версия 1" in first.output
    (root / "kv" / "answers.yaml").write_text("answers: {}\n", "utf-8")  # git changed
    (root / "prices.yaml").write_text("currency: грн\nitems: {}\n", "utf-8")
    again = runner.invoke(app, args)
    assert "kv: уже в базе — пропущен" in again.output
    from floorplan_engine.service.db.session import make_sessions

    with make_sessions(pg)() as db:
        project = acc.project_by_slug(db, "kv")
        assert project is not None
        latest = repo.latest_model(db, project.id)
        assert latest is not None and latest.version == 1  # git did not overwrite the database
        studio = acc.own_studio(db, _owner(db))
        assert studio is not None
        assert sync.pull_studio(db, studio, tmp_path / "back") == []  # nothing from the image


def _owner(db: Session) -> AppUser:
    return _owner_of(db, "boss@example.com")


def _owner_of(db: Session, email: str) -> AppUser:
    user = db.scalar(select(AppUser).where(AppUser.email == email))
    assert user is not None
    return user


def _import_args(root: Path, *more: str) -> list[str]:
    return ["project", "import", str(root), "--owner", "boss@example.com", "--create-owner",
            "--only-new", *more]  # fmt: skip


def _seed(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    monkeypatch.setenv("SHTROBA_OBJECTS", str(tmp_path / "store"))
    root.mkdir()
    _project(root)


def test_import_only_new_fills_a_blank_row_of_the_studio(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row with only a name (a folder adopted on login, before projects moved to the database)
    is not "already in the database": the image fills it, the project keeps its id."""
    from floorplan_engine.service.db.session import make_sessions

    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    with make_sessions(pg)() as db:
        project = Project(
            studio_id=sync.ensure_owner(db, "boss@example.com").id, name="kv", slug="kv"
        )
        db.add(project)
        db.commit()
        pid = project.id
    result = CliRunner().invoke(app, _import_args(root))
    assert result.exit_code == 0, result.output
    assert "kv: версия 1" in result.output and "сборка: built" in result.output
    with make_sessions(pg)() as db:
        rows = db.scalars(select(Project).where(Project.slug == "kv")).all()
        assert [p.id for p in rows] == [pid]
        assert repo.latest_model(db, pid) is not None


def test_import_only_new_moves_a_blank_unowned_row_to_the_owner(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row "no owner" made for an access code goes to the owner's studio; the code still works."""
    from floorplan_engine.service.db.session import make_sessions

    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    with make_sessions(pg)() as db:
        blank = acc.create_project_unowned(db, "kv", "kv")
        code = access_codes.issue_code(db, blank)
        db.commit()
        pid = blank.id
    result = CliRunner().invoke(app, _import_args(root))
    assert result.exit_code == 0, result.output
    with make_sessions(pg)() as db:
        project = db.get(Project, pid)
        assert project is not None and project.studio_id == acc.own_studio(db, _owner(db)).id  # type: ignore[union-attr]
        assert repo.latest_model(db, pid) is not None
        assert access_codes.use_code(db, code).project_id == pid


def test_import_only_new_merges_a_blank_duplicate_into_the_real_project(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier import made the project next to the blank "no owner" row: the blank row goes
    away and its code now opens the real project."""
    from floorplan_engine.service.db.session import make_sessions

    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    runner = CliRunner()
    assert runner.invoke(app, _import_args(root, "--no-build")).exit_code == 0
    with make_sessions(pg)() as db:
        real = acc.project_by_slug(db, "kv")
        assert real is not None
        pid = real.id
        blank = acc.create_project_unowned(db, "kv", "kv")
        code = access_codes.issue_code(db, blank)
        db.commit()
    result = runner.invoke(app, _import_args(root, "--no-build"))
    assert result.exit_code == 0, result.output
    assert "kv: уже в базе — пропущен" in result.output
    with make_sessions(pg)() as db:
        rows = db.scalars(select(Project).where(Project.slug == "kv")).all()
        assert [p.id for p in rows] == [pid]
        assert access_codes.use_code(db, code).project_id == pid
        latest = repo.latest_model(db, pid)
        assert latest is not None and latest.version == 1


def test_project_build_rebuilds_the_studio_projects(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`project build`: the latest model version of each project of the studio, or of the named
    one; the model stays as it is, projects without a model are reported."""
    from floorplan_engine.service.db.session import make_sessions

    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    runner = CliRunner()
    assert runner.invoke(app, _import_args(root)).exit_code == 0
    with make_sessions(pg)() as db:
        studio = sync.ensure_owner(db, "boss@example.com")
        db.add(Project(studio_id=studio.id, name="empty", slug="empty"))
        db.commit()
    args = ["project", "build", "--owner", "boss@example.com"]
    every = runner.invoke(app, args)
    assert every.exit_code == 0, every.output
    assert "kv: версия 1, сборка: built" in every.output and "empty: модели нет" in every.output
    one = runner.invoke(app, [*args, "kv"])
    assert "kv: версия 1" in one.output and "empty" not in one.output
    with make_sessions(pg)() as db:
        project = acc.project_by_slug(db, "kv")
        assert project is not None
        latest = repo.latest_model(db, project.id)
        assert latest is not None and latest.version == 1
        builds = db.scalars(select(Build).where(Build.model_version_id == latest.id)).all()
        assert len(builds) == 3
    missing = runner.invoke(app, [*args, "nope"])
    assert missing.exit_code == 1 and "Проекта nope" in missing.output


def test_project_build_all_rebuilds_every_project_of_the_database(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`project build --all` (local copy after a release, scripts/local.py update): every
    project of every studio, no owner needed; names and --all together are refused."""
    from floorplan_engine.service.db.session import make_sessions

    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    runner = CliRunner()
    assert runner.invoke(app, _import_args(root)).exit_code == 0
    with make_sessions(pg)() as db:
        other = sync.ensure_owner(db, "other@example.com")
        db.add(Project(studio_id=other.id, name="empty", slug="empty"))
        db.commit()
    every = runner.invoke(app, ["project", "build", "--all"])
    assert every.exit_code == 0, every.output
    assert "kv: версия 1, сборка: built" in every.output and "empty: модели нет" in every.output
    both = runner.invoke(app, ["project", "build", "--all", "kv"])
    assert both.exit_code == 1 and "--all" in both.output
    none = runner.invoke(app, ["project", "build"])
    assert none.exit_code == 1 and "--all" in none.output


def test_project_revision_fixes_the_latest_version(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`project revision`: the latest model version as the next revision with a label, once;
    `project revisions` lists them, v1 — the imported first version."""
    root = tmp_path / "seed"
    _seed(root, tmp_path, monkeypatch)
    runner = CliRunner()
    assert runner.invoke(app, _import_args(root)).exit_code == 0
    listed = runner.invoke(app, ["project", "revisions", "kv"])
    assert listed.exit_code == 0 and "v1 «После генерации»: версия 1" in listed.output
    same = runner.invoke(app, ["project", "revision", "kv"])
    assert same.exit_code == 1 and "уже зафиксирована как v1" in same.output
    (root / "kv" / "answers.yaml").write_text("answers: {}\n", "utf-8")
    assert runner.invoke(app, ["project", "push", str(root / "kv")]).exit_code == 0
    fixed = runner.invoke(app, ["project", "revision", "kv", "--label", "Правки"])
    assert fixed.exit_code == 0, fixed.output
    assert "kv: v2 — версия 2, сборка: есть" in fixed.output
    listed = runner.invoke(app, ["project", "revisions", "kv"])
    assert "v2 «Правки»: версия 2" in listed.output
    missing = runner.invoke(app, ["project", "revision", "nope"])
    assert missing.exit_code == 1 and "Проекта nope" in missing.output


def test_intake_pull_push_publish_commands(
    pg: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A «Мой ремонт» upload (db/intake_queue.py): pull brings only its sources and starts the
    parse (in_progress), push adds the model without showing it, publish shows it (ready) — or
    asks for data (needs_input)."""
    import io

    from floorplan_engine.service.db import intake_queue as iq
    from floorplan_engine.service.db.session import make_sessions

    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    monkeypatch.setenv("SHTROBA_OBJECTS", str(tmp_path / "store"))
    for name in ("SMTP_HOST", "TELEGRAM_BOT_TOKEN", "OPERATOR_TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    store = LocalObjectStore(tmp_path / "store")
    with make_sessions(pg)() as db:
        user = acc.oauth_login(db, "google", "ann", "ann@example.com", True, "Ann")
        acc.set_account_type(db, user, "client")
        project = iq.create_upload(db, user, "Кв", "", "ru")
        pdf = iq.check_file("plan.pdf", io.BytesIO(b"%PDF-1.7 x"))
        iq.store_files(db, store, project, [pdf])
        slug = project.slug
        assert slug is not None
        db.commit()
    runner = CliRunner()
    to = tmp_path / "projects"
    early = runner.invoke(app, ["project", "publish", slug])
    assert early.exit_code == 1 and "нет модели" in early.output
    pulled = runner.invoke(app, ["project", "pull", slug, "--to", str(to)])
    assert pulled.exit_code == 0, pulled.output
    assert "только исходники" in pulled.output and "queued → in_progress" in pulled.output
    folder = to / slug
    assert (folder / "source" / "plan.pdf").is_file() and sync.read_marker(folder) is not None
    again = runner.invoke(app, ["project", "pull", slug, "--to", str(to)])
    assert again.exit_code == 0, again.output  # no local edits yet: pulling again is fine
    for f in _project(tmp_path).iterdir():
        shutil.copy(f, folder / f.name)
    pushed = runner.invoke(app, ["project", "push", str(folder)])
    assert pushed.exit_code == 0 and "версия 1" in pushed.output, pushed.output
    with make_sessions(pg)() as db:
        row = acc.project_by_slug(db, slug)
        assert row is not None and row.intake_status == "in_progress"  # push shows nothing
    blank = runner.invoke(app, ["project", "publish", slug, "--needs-input", " "])
    assert blank.exit_code == 1
    asked = runner.invoke(app, ["project", "publish", slug, "--needs-input", "Нужен PDF"])
    assert asked.exit_code == 0 and f"{slug}: needs_input" in asked.output, asked.output
    published = runner.invoke(app, ["project", "publish", slug])
    assert published.exit_code == 0 and f"{slug}: ready" in published.output
    assert "Заказчику: некуда отправить" in published.output  # no SMTP, no bot here
    with make_sessions(pg)() as db:
        row = acc.project_by_slug(db, slug)
        assert row is not None and row.intake_status == "ready"


CORE_PRICES = (
    "# главная\ncurrency: грн\nsplice: crimp\nitems:\n  work.chase: 150\n  socket_box: 20\n"
)


def test_core_prices_under_every_other_studio(db: Session, tmp_path: Path) -> None:
    """Decision 2026-12-05: the core studio's list is the bottom price layer of every other studio
    and the only one of "Мой ремонт": a database build and a pulled folder price the same; the
    core studio itself gets no base file; a key removed from a studio list falls back to it."""
    from floorplan_engine.pipeline import load_price_layers
    from floorplan_engine.service import project_store as ps

    store = LocalObjectStore(tmp_path / "store")
    core = sync.ensure_owner(db, "core@example.com")
    assert core.core and acc.core_studio(db) is core
    sync.put_price_list(db, {"studio_id": core.id}, CORE_PRICES)
    firm = _studio(db)
    assert sync.ensure_owner(db, "owner@example.com") is firm and not firm.core  # one core only
    sync.put_price_list(db, {"studio_id": firm.id}, STUDIO_PRICES)
    client = acc.oauth_login(db, "google", "f", "flat@example.com", True, "Flat")
    personal = acc.set_account_type(db, client, "client")
    assert personal.kind == "personal"
    project = sync.push(db, store, _folder(tmp_path), personal, build=False).project

    with ps.workdir(db, store, project) as folder:
        assert not (folder.parent / "prices.yaml").exists()
        merged, issues = load_price_layers(folder)
        assert issues == [] and merged is not None
        assert merged.items == {"work.chase": 150, "socket_box": 20} and merged.splice == "crimp"
    assert sync.pull_studio(db, firm, tmp_path / "firm") == ["prices.core.yaml", "prices.yaml"]
    (tmp_path / "firm" / "kv").mkdir()
    merged, _ = load_price_layers(tmp_path / "firm" / "kv")
    assert merged is not None and merged.items == {"work.chase": 321, "socket_box": 20}
    sync.put_price_list(db, {"studio_id": firm.id}, "items: {}\n")  # back to the core prices
    sync.pull_studio(db, firm, tmp_path / "firm")
    merged, _ = load_price_layers(tmp_path / "firm" / "kv")
    assert merged is not None and merged.items["work.chase"] == 150
    assert sync.pull_studio(db, core, tmp_path / "firm") == ["prices.yaml"]
    assert not (tmp_path / "firm" / "prices.core.yaml").exists()  # a stale base is removed


def test_access_core_command(pg: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """`access core` shows the core studio; with --owner it makes that owner's firm the core one;
    "Мой ремонт" is refused."""
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    from floorplan_engine.service.db.session import make_sessions

    with make_sessions(pg)() as db:
        _studio(db)
        flat = acc.oauth_login(db, "google", "f", "flat@example.com", True, "Flat")
        acc.set_account_type(db, flat, "client")
        db.commit()
    runner = CliRunner()
    shown = runner.invoke(app, ["access", "core"])
    assert shown.exit_code == 0 and "Главной студии нет" in shown.output
    made = runner.invoke(app, ["access", "core", "--owner", "owner@example.com"])
    assert made.exit_code == 0 and "Главная студия — «Искра»" in made.output
    refused = runner.invoke(app, ["access", "core", "--owner", "flat@example.com"])
    assert refused.exit_code == 1 and "только студия" in refused.output
    assert "«Искра»" in runner.invoke(app, ["access", "core"]).output
