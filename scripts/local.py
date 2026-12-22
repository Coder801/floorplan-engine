"""A local copy of the production data (docs/development.md, "Локально как на сервере").

    uv run python scripts/local.py restore [--from ~/shtroba-backups] [--dump file] [--yes]
    uv run python scripts/local.py update     # after a release: migrations, rebuild of all

Takes the copy made by `scripts/server.py backup`: the latest database dump goes into the local
`docker compose` database (DATABASE_URL from .env, localhost only; the database is wiped whole),
then migrations up to the current code; the storage mirror goes into SHTROBA_OBJECTS: a folder
(data/objects by default) or a development bucket (s3://…-dev); its contents are replaced, no
other bucket is written. The backup mirror itself is untouched: local edits go to their own storage.

`update` brings the local copy up to the new code (`flow.py ship` calls it at the end): starts the
`docker compose` database, applies migrations and rebuilds every project of the database
(`project build --all`). Without it, after a release the viewer fails on a new column or shows a
build made by the old code.

pg_restore comes from the postgres:18 image, like pg_dump in backup: the local client may be older
than the dump. The password goes through the environment, not an argument (ps shows arguments).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy.engine import URL, make_url

from floorplan_engine.cli import load_env
from floorplan_engine.service.db.session import database_url
from floorplan_engine.service.objects import (
    S3_SCHEME,
    LocalObjectStore,
    ObjectStore,
    copy_objects,
    store_at,
)

ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIR = Path.home() / "shtroba-backups"  # как в scripts/server.py
PG_IMAGE = "postgres:18"  # как на Railway
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DOCKER_HOST = "host.docker.internal"  # the host as seen from a container; on Linux via --add-host
RESET = "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"


class LocalError(RuntimeError):
    """Restore is impossible; the text is for a person."""


def local_url(raw: str) -> URL:
    """The local database address; the production or anyone else's database cannot be wiped."""
    url = make_url(raw)
    if url.host not in LOCAL_HOSTS:
        raise LocalError(f"DATABASE_URL — {url.host}: стирать можно только локальную базу")
    if not url.database or url.database.endswith("_test"):
        raise LocalError(f"база {url.database!r} — тестовая или без имени")
    return url


def latest_dump(folder: Path) -> Path:
    """The latest dump of the backup: the name carries the date shtroba-YYYY-MM-DD-HHMM, sorted by
    name."""
    dumps = sorted((folder / "db").glob("shtroba-*.dump"))
    if not dumps:
        raise LocalError(f"в {folder / 'db'} нет дампов — сначала scripts/server.py backup")
    return dumps[-1]


def pg(url: URL, *command: str) -> list[str]:
    """A Postgres client command in a container, aimed at the local database by url."""
    return [
        "docker", "run", "-i", "--rm", f"--add-host={DOCKER_HOST}:host-gateway",
        "-e", "PGPASSWORD", PG_IMAGE, *command,
        "--host", DOCKER_HOST, "--port", str(url.port or 5432),
        "--username", url.username or "postgres", "--dbname", url.database or "",
    ]  # fmt: skip


def restore_database(url: URL, dump: Path) -> None:
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    steps: list[tuple[str, list[str], Path]] = [
        ("psql", ["--quiet", "--set=ON_ERROR_STOP=1", f"--command={RESET}"], Path(os.devnull)),
        ("pg_restore", ["--no-owner", "--no-acl", "--exit-on-error"], dump),
    ]
    for name, options, stdin in steps:
        with stdin.open("rb") as f:
            r = subprocess.run(pg(url, name, *options), stdin=f, capture_output=True, env=env)
        if r.returncode != 0:
            hint = " (docker compose up -d db?)" if b"connect" in r.stderr else ""
            raise LocalError(f"{name}{hint}: {r.stderr.decode(errors='replace').strip()}")
    r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT)
    if r.returncode != 0:
        raise LocalError("миграции не прошли (alembic upgrade head)")


def restore_objects(mirror: Path, dest: Path) -> int:
    """The storage mirror into the local files folder; returns the number of files."""
    if not mirror.is_dir():
        raise LocalError(f"нет зеркала файлов {mirror}")
    if dest.resolve() == mirror.resolve():
        raise LocalError("SHTROBA_OBJECTS указывает на саму копию: правки попали бы в зеркало")
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(mirror, dest)
    return sum(1 for p in dest.rglob("*") if p.is_file())


def dev_bucket(where: str) -> ObjectStore:
    """The bucket for the copy; never the production one — only a name ending in -dev."""
    if not where.rstrip("/").endswith("-dev"):
        raise LocalError(f"{where}: копия пишется только в бакет разработки (имя на -dev)")
    try:
        return store_at(where)
    except RuntimeError as e:
        raise LocalError(str(e)) from e


def restore_bucket(mirror: Path, store: ObjectStore) -> int:
    """The mirror into the bucket: new files are uploaded, extra ones deleted; returns the number of
    files."""
    if not mirror.is_dir():
        raise LocalError(f"нет зеркала файлов {mirror}")
    source = LocalObjectStore(mirror)
    copy_objects(source, store)
    ours = source.sizes()
    for key in store.sizes().keys() - ours.keys():
        store.delete_prefix(key)
    return len(ours)


def update_steps() -> list[tuple[str, list[str]]]:
    """The update steps in order: database, migrations, rebuild; the CLI from this environment."""
    cli = str(Path(sys.executable).with_name("floorplan-engine"))
    return [
        ("база", ["docker", "compose", "up", "-d", "--wait", "db"]),
        ("миграции", [sys.executable, "-m", "alembic", "upgrade", "head"]),
        ("пересборка", [cli, "project", "build", "--all"]),
    ]


def update() -> None:
    """Migrations and a rebuild of every local project with the current code; local only."""
    load_env(ROOT / ".env")
    local_url(database_url())
    for name, command in update_steps():
        shown = " ".join([Path(command[0]).name, *command[1:]])
        print(f"local: {name}: {shown}", flush=True)
        if subprocess.run(command, cwd=ROOT).returncode != 0:
            raise LocalError(f"шаг «{name}» не прошёл")
    if os.environ.get("SHTROBA_STORAGE", "").lower() != "db":
        print("ВНИМАНИЕ: в .env нет SHTROBA_STORAGE=db — просмотр возьмёт проекты из папки")


def restore(folder: Path, dump: Path | None, yes: bool) -> None:
    load_env(ROOT / ".env")
    url = local_url(database_url())
    dump = dump or latest_dump(folder)
    where = os.environ.get("SHTROBA_OBJECTS", "data/objects")
    bucket = dev_bucket(where) if where.startswith(S3_SCHEME) else None
    dest = ROOT / where  # an absolute path stays as is
    print(f"дамп: {dump}\nбаза: {url.database} на {url.host}:{url.port} — будет стёрта")
    mirror = folder / "objects"
    print(f"файлы: {mirror} → {dest if bucket is None else where} — содержимое будет заменено")
    if not yes and input("Продолжить? [y/N] ").strip().lower() not in {"y", "yes", "д", "да"}:
        raise LocalError("отменено")
    restore_database(url, dump)
    print("база восстановлена, миграции применены")
    count = restore_objects(mirror, dest) if bucket is None else restore_bucket(mirror, bucket)
    print(f"файлы: {count} шт.")
    if os.environ.get("SHTROBA_STORAGE", "").lower() != "db":
        print("ВНИМАНИЕ: в .env нет SHTROBA_STORAGE=db — просмотр возьмёт проекты из папки")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Локальная копия боевых данных")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("restore", help="копию server.py backup — в локальную базу и файлы")
    p.add_argument("--from", dest="folder", type=Path, default=BACKUP_DIR, help="папка копии")
    p.add_argument("--dump", type=Path, help="дамп базы (по умолчанию — последний в копии)")
    p.add_argument("--yes", action="store_true", help="не спрашивать")
    sub.add_parser("update", help="миграции и пересборка всех проектов текущим кодом")
    args = parser.parse_args(argv)
    try:
        if args.command == "update":
            update()
        else:
            restore(args.folder.expanduser(), args.dump, yes=args.yes)
    except LocalError as e:
        print(f"local: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
