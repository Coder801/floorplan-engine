"""The production server from the terminal (railway ssh): the core is untouched, the commands are
the same `floorplan-engine project …`, but run inside the container: build files live on its
volume, and a `push` from the laptop would leave them on the laptop.

    uv run python scripts/server.py check                       # what the container has, no secrets
    uv run python scripts/server.py rebuild [names…] [--wait]   # rebuild with the current code
    uv run python scripts/server.py send <project> room.yaml …  # model files as a new version
    uv run python scripts/server.py studio-prices [--yes]       # studio prices: server → folder
    uv run python scripts/server.py backup [--to folder]        # copy of the database and files

The model on the server is the truth (docs/database.md), so send first shows the diff against what
is in the database: it may hold edits the folder does not have. Any model file is sent except
wiring.yaml; answers.yaml and variant.yaml are also written by the viewer, so before their diff send
warns that answers and choices stored on the server and missing from the folder will be lost.

studio-prices: the owner's ($SHTROBA_OWNER) studio price list from the server goes to
projects/prices.yaml, and the core studio's list under it to projects/prices.core.yaml (if the
owner is not the core studio; decision 2026-12-05), after a diff with them: a working copy for
folder builds (not in git). The price list is never sent back: the database is the truth, prices
are edited on the price list page (decision 2026-11-27); the project's price list too.

backup: the database — pg_dump here, in Docker, over the public address of the Postgres service
(the service container has no pg_dump); storage files (volume or R2 bucket) — over ssh in tar
batches. A file's key never changes after it is written (a source — by sha256, a build — by its
id), so files are fetched incrementally: the backup folder holds a mirror of the storage, and the
database dump and the file list of that moment are dated.
"""

from __future__ import annotations

import argparse
import base64
import difflib
import io
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The script goes as one base64 argument: the CLI joins arguments and hands them to sh -c, and its
# stdin drops the connection (railway 4.x, WebSocket); quotes survive this way
SSH = ("railway", "ssh", "--")
DONE = "__shtroba_done__"  # the CLI exit code is unreliable: the marker shows the script ended
FILE_START, FILE_END = "__shtroba_file__", "__shtroba_end__"
# Model files a folder sends: everything the database stores (repositories.MODEL_COLUMNS) except
# wiring.yaml — old-style route edits nobody writes any more (CLAUDE.md, "wiring.yaml")
MODEL_FILES = (
    "room.yaml",
    "electrical.yaml",
    "plumbing.yaml",
    "furniture.yaml",
    "intake.yaml",
    "answers.yaml",
    "variant.yaml",
)
# The viewer writes these too: the server may hold answers and choices the folder lacks
VIEWER_FILES = ("answers.yaml", "variant.yaml")
# Prices live only in the database (decision 2026-11-27): send never sends them, studio-prices
# only fetches
PRICES_FILE = "prices.yaml"
CORE_PRICES_FILE = "prices.core.yaml"  # core studio prices — the bottom layer (2026-12-05)
STUDIO_PRICES = (PRICES_FILE, CORE_PRICES_FILE)
FILE_NEXT = "__shtroba_next__"  # between files in one reply
SEND_FILES = MODEL_FILES
# The studio and projects on the server belong to the owner from the container's variable
OWNER = '--owner "${SHTROBA_OWNER:?не задан владелец}"'
DB_SERVICE = "Postgres"  # the database service of the Railway project
PG_IMAGE = "postgres:18"  # pg_dump must not be older than the server; 18 dumps 17 too
BACKUP_DIR = Path.home() / "shtroba-backups"  # clients' data: outside the repository
BATCH_BYTES = 8 * 1024 * 1024  # files per ssh call: the reply is base64 in memory
# Storage is a folder on the volume or an R2 bucket (s3://…). The folder is read without the CLI:
# backup also runs before a deploy, while the server still has a version without `objects`
LIST_OBJECTS = (
    f"echo {FILE_START}\n"
    'case "$SHTROBA_OBJECTS" in\n'
    "s3://*) floorplan-engine objects list ;;\n"
    "*) (cd \"$SHTROBA_OBJECTS\" && find . -type f -printf '%s %P\\n') ;;\n"
    f"esac\necho {FILE_END}\n"
)
WAIT_S = 900.0  # a deploy takes no longer than this
POLL_S = 20.0
# As in deploy/start.sh and the Dockerfile: an ssh session need not inherit these, and without
# the storage on the volume build files would miss it
PRELUDE = (
    "set -eu\n"
    'export SHTROBA_OBJECTS="${SHTROBA_OBJECTS:-/data/objects}"\n'
    'export PATH="/app/.venv/bin:$PATH"\n'
    "cd /app\n"
)
VERSION_CODE = "from importlib.metadata import version; print(version('floorplan-engine'))"
CHECK = """
case "$SHTROBA_OBJECTS" in
s3://*) echo "хранилище: $SHTROBA_OBJECTS, файлов: $(floorplan-engine objects list | wc -l)" ;;
*)
  echo "хранилище: $SHTROBA_OBJECTS, файлов: $(find "$SHTROBA_OBJECTS" -type f 2>/dev/null | wc -l)"
  echo "диск (должен быть отдельный том, а не overlay): $(df -P "$SHTROBA_OBJECTS" | tail -1)"
  ;;
esac
for v in DATABASE_URL SHTROBA_OWNER SHTROBA_AUTH; do
  eval "set_=\\${$v+задана}"
  echo "$v: ${set_:-НЕ ЗАДАНА}"
done
echo "команда: $(command -v floorplan-engine || echo НЕТ)"
"""


class ServerError(Exception):
    """An error for a person, without a traceback."""


def remote(script: str, capture: bool = False) -> str:
    """Run a script in the container; capture — return the output, otherwise print it."""
    packed = base64.b64encode(f"{PRELUDE}{script}echo {DONE}\n".encode()).decode("ascii")
    command = [*SSH, f"echo {packed}|base64 -d|sh"]
    r = subprocess.run(command, stdin=subprocess.DEVNULL, text=True, capture_output=True)
    out = r.stdout.replace("\r\n", "\n")
    if r.returncode != 0 or DONE not in out:
        raise ServerError(f"railway ssh: код {r.returncode}\n{out}{r.stderr}".strip())
    out = out.replace(f"{DONE}\n", "")
    if not capture:
        print(out, end="")
    return out


def local_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        version: str = tomllib.load(f)["project"]["version"]
    return version


def server_version() -> str:
    return remote(f"python -c {shlex.quote(VERSION_CODE)}\n", capture=True).split()[-1]


def wait_for_version(version: str, timeout: float = WAIT_S, poll: float = POLL_S) -> None:
    """While a deploy runs the container is old or down: wait for the released version."""
    deadline = time.monotonic() + timeout
    last = "нет ответа"
    while True:
        try:
            last = server_version()
            if last == version:
                return
        except ServerError as e:
            last = str(e)
        if time.monotonic() >= deadline:
            raise ServerError(
                f"на сервере не появилась версия {version} (последнее: {last}): "
                "проверьте, какую ветку слушает Railway и прошла ли сборка"
            )
        print(f"ждём {version}, на сервере: {last}", flush=True)
        time.sleep(poll)


def rebuild(names: list[str], wait: bool = False) -> None:
    """A new build with the current code; the model is unchanged. No names — all owner projects."""
    version = local_version()
    if wait:
        wait_for_version(version)
    elif (found := server_version()) != version:
        raise ServerError(f"на сервере {found}, здесь {version}: дождитесь выкладки (--wait)")
    target = shlex.join(names) if names else OWNER
    remote(f"floorplan-engine project build {target}\n")


def _pulled(project: str, body: str) -> str:
    """Script: the project from the database into a temp folder $w, then body; the folder is always
    removed."""
    name = shlex.quote(project)
    return (
        "w=$(mktemp -d)\ntrap 'rm -rf \"$w\"' EXIT\n"
        f'floorplan-engine project pull {name} --to "$w" >&2\n{body}'
    )


def read_file(project: str, name: str) -> str:
    """A model file on the server; no such file — an empty string."""
    path = f'"$w"/{shlex.quote(project)}/{shlex.quote(name)}'
    body = f"echo {FILE_START}\nif [ -f {path} ]; then base64 < {path}; fi\necho {FILE_END}\n"
    return base64.b64decode(between(remote(_pulled(project, body), capture=True))).decode("utf-8")


def between(out: str) -> str:
    """Script output between the markers: before them is what the commands print themselves."""
    if FILE_START not in out or FILE_END not in out:
        raise ServerError(f"в ответе нет данных:\n{out[-2000:]}")
    return out.split(FILE_START, 1)[1].split(FILE_END, 1)[0]


def write_files(project: str, files: dict[str, str]) -> None:
    """Files into the project folder on the server and push from there: a new model version and
    its build."""
    folder = f'"$w"/{shlex.quote(project)}'
    body = ""
    for name, text in files.items():
        path = f"{folder}/{shlex.quote(name)}"
        packed = base64.b64encode(text.encode("utf-8")).decode("ascii")
        body += f"echo {packed} | base64 -d > {path}\n"
    body += f"floorplan-engine project push {folder}\n"
    remote(_pulled(project, body))


def send(project: str, names: list[str], yes: bool = False) -> None:
    """Model files from projects/<project> to the server as a new version; diff before writing."""
    if bad := sorted(set(names) - set(SEND_FILES)):
        raise ServerError(f"{', '.join(bad)}: можно только {', '.join(SEND_FILES)}")
    folder = ROOT / "projects" / project
    changed: dict[str, str] = {}
    for name in names:
        path = folder / name
        if not path.is_file():
            raise ServerError(f"нет файла {path}")
        ours = path.read_text(encoding="utf-8")
        theirs = read_file(project, name)
        if ours == theirs:
            print(f"{name}: совпадает с сервером")
            continue
        changed[name] = ours
        if name in VIEWER_FILES:
            print(
                f"ВНИМАНИЕ: {name} пишет и просмотр (ответы, вариант проводки) — что записано "
                "на сервере и чего нет в папке, пропадёт; смотрите строки «-» ниже"
            )
        print(
            "".join(
                difflib.unified_diff(
                    theirs.splitlines(keepends=True),
                    ours.splitlines(keepends=True),
                    f"сервер/{name}",
                    f"папка/{name}",
                )
            )
        )
    if not changed:
        return
    if not yes and input(f"Заменить на сервере {', '.join(changed)}? [y/N] ").lower() != "y":
        raise ServerError("отменено, сервер не менялся")
    write_files(project, changed)


def _diff(old: str, new: str, old_name: str, new_name: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True), old_name, new_name
        )
    )


def read_studio_prices() -> dict[str, str]:
    """The owner studio's price lists on the server in one ssh call: its own and the core studio's
    (STUDIO_PRICES); no file — an empty string."""
    files = "".join(
        f'if [ -f "$w"/{name} ]; then base64 < "$w"/{name}; fi\necho {FILE_NEXT}\n'
        for name in STUDIO_PRICES
    )
    body = (
        "w=$(mktemp -d)\ntrap 'rm -rf \"$w\"' EXIT\n"
        f'floorplan-engine studio pull "$w" {OWNER} >&2\n'
        f"echo {FILE_START}\n{files}echo {FILE_END}\n"
    )
    parts = between(remote(body, capture=True)).split(FILE_NEXT)
    return {
        name: base64.b64decode(parts[i] if i < len(parts) else "").decode("utf-8")
        for i, name in enumerate(STUDIO_PRICES)
    }


def studio_prices(yes: bool = False) -> None:
    """Studio price lists from the server into projects/ (a working copy): prices.yaml and the core
    studio's prices.core.yaml; diff and confirmation before writing. A file missing on the server
    but present in the folder is deleted: otherwise a folder build would use a stale layer."""
    folder = ROOT / "projects"
    theirs = read_studio_prices()
    if not any(theirs.values()):
        raise ServerError("у студии на сервере нет прайса: папка не менялась")
    changed: dict[str, str] = {}
    for name in STUDIO_PRICES:
        path = folder / name
        ours = path.read_text(encoding="utf-8") if path.is_file() else ""
        if ours == theirs[name]:
            if ours:
                print(f"{name}: совпадает с сервером")
            continue
        changed[name] = theirs[name]
        print(_diff(ours, theirs[name], f"папка/{name}", f"сервер/{name}"))
    if not changed:
        return
    if not yes and input(f"Заменить в {folder} прайсами с сервера? [y/N] ").lower() != "y":
        raise ServerError("отменено, ничего не менялось")
    for name, text in changed.items():
        path = folder / name
        if text:
            path.write_text(text, encoding="utf-8")
            print(f"{path}: с сервера")
        else:
            path.unlink(missing_ok=True)
            print(f"{path}: удалён — на сервере его нет")


def database_url(service: str = DB_SERVICE) -> str:
    """The public database address from the service variables; never printed."""
    r = subprocess.run(
        ["railway", "variables", "--service", service, "--kv"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise ServerError(f"railway variables --service {service}: {r.stderr.strip()}")
    for line in r.stdout.splitlines():
        name, _, value = line.partition("=")
        if name == "DATABASE_PUBLIC_URL" and value:
            return value
    raise ServerError(
        f"у сервиса {service} нет DATABASE_PUBLIC_URL: включите публичный доступ (TCP Proxy)"
    )


def dump_database(url: str, dest: Path) -> int:
    """pg_dump in custom format; the address goes through the environment, not an argument (ps
    shows arguments). Returns the number of tables with data: pg_restore --list reads it whole."""
    env = {**os.environ, "DATABASE_URL": url}
    dump = ("sh", "-c", 'exec pg_dump --format=custom --dbname="$DATABASE_URL"')
    part = dest.with_name(dest.name + ".part")
    if shutil.which("docker") is None:
        raise ServerError(f"нужен Docker: pg_dump запускается из образа {PG_IMAGE}")
    with part.open("wb") as f:
        r = subprocess.run(
            ["docker", "run", "--rm", "-e", "DATABASE_URL", PG_IMAGE, *dump],
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.PIPE,
            text=False,
            env=env,
        )
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        hint = " (Docker запущен?)" if b"docker" in r.stderr.lower() else ""
        raise ServerError(f"pg_dump{hint}: {r.stderr.decode(errors='replace').strip()}")
    with part.open("rb") as f:
        check = subprocess.run(
            ["docker", "run", "-i", "--rm", PG_IMAGE, "pg_restore", "--list"],
            stdin=f,
            capture_output=True,
            text=True,
        )
    if check.returncode != 0:
        raise ServerError(f"дамп не читается ({part}): {check.stderr.strip()}")
    part.rename(dest)
    return sum(" TABLE DATA " in line for line in check.stdout.splitlines())


def server_objects() -> dict[str, int]:
    """Server storage files (volume or bucket): key → size."""
    found: dict[str, int] = {}
    for line in between(remote(LIST_OBJECTS, capture=True)).splitlines():
        size, _, key = line.strip().partition(" ")
        if key:
            found[key] = int(size)
    return found


def missing(objects: dict[str, int], mirror: Path) -> list[str]:
    """Keys missing from the mirror or with another size (an interrupted earlier copy)."""
    return [
        key
        for key, size in sorted(objects.items())
        if not (path := mirror / key).is_file() or path.stat().st_size != size
    ]


def batches(keys: list[str], sizes: dict[str, int], limit: int = BATCH_BYTES) -> list[list[str]]:
    """Keys in batches of at most limit bytes; a larger file is a batch of its own."""
    out: list[list[str]] = []
    total = 0
    for key in keys:
        if out and total + sizes[key] <= limit:
            out[-1].append(key)
            total += sizes[key]
        else:
            out.append([key])
            total = sizes[key]
    return out


def fetch(keys: list[str], mirror: Path) -> None:
    """A batch of storage files into the mirror as tar over ssh; from a bucket the server first
    fetches them into a temp folder, so the laptop needs no R2 keys. Key names have no newlines
    (objects.check_key), so the list is one key per line."""
    listing = base64.b64encode("".join(f"{k}\n" for k in keys).encode()).decode("ascii")
    script = (
        'l=$(mktemp)\nd=$(mktemp -d)\ntrap \'rm -rf "$l" "$d"\' EXIT\n'
        f'echo {listing} | base64 -d > "$l"\n'
        'from="$SHTROBA_OBJECTS"\n'
        'case "$from" in s3://*)\n'
        'floorplan-engine objects copy "$from" "$d" --keys "$l" >&2\nfrom="$d" ;;\nesac\n'
        f'echo {FILE_START}\ntar -C "$from" -cf - -T "$l" | base64\necho {FILE_END}\n'
    )
    data = base64.b64decode(between(remote(script, capture=True)))
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        tar.extractall(mirror, filter="data")


def backup(to: Path, service: str = DB_SERVICE) -> None:
    """A dated database dump and file list, then an incremental fetch of the storage mirror."""
    stamp = time.strftime("%Y-%m-%d-%H%M")
    db_dir, mirror = to / "db", to / "objects"
    db_dir.mkdir(parents=True, exist_ok=True)
    mirror.mkdir(parents=True, exist_ok=True)
    dump = db_dir / f"shtroba-{stamp}.dump"
    tables = dump_database(database_url(service), dump)
    print(f"база: {dump} ({dump.stat().st_size // 1024} КБ, таблиц с данными: {tables})")
    objects = server_objects()
    listing = "".join(f"{size} {key}\n" for key, size in sorted(objects.items()))
    (db_dir / f"shtroba-{stamp}-objects.txt").write_text(listing, encoding="utf-8")
    todo = missing(objects, mirror)
    for i, keys in enumerate(batches(todo, objects), 1):
        print(f"файлы: пачка {i}, {len(keys)} шт.", flush=True)
        fetch(keys, mirror)
    if still := missing(objects, mirror):
        raise ServerError(f"не скачались {len(still)} файлов, первый: {still[0]}")
    size = sum(objects.values()) // (1024 * 1024)
    print(f"файлы: {mirror} — {len(objects)} шт., {size} МБ, новых {len(todo)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Боевой сервер через railway ssh")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="что в контейнере: версия, volume, переменные (без значений)")
    p = sub.add_parser("rebuild", help="пересобрать проекты текущим кодом")
    p.add_argument("names", nargs="*", help="имена; без них — все проекты владельца")
    p.add_argument("--wait", action="store_true", help="дождаться выкладки этой версии")
    p = sub.add_parser("send", help="файлы модели проекта — на сервер")
    p.add_argument("project")
    p.add_argument("files", nargs="+", help=", ".join(SEND_FILES))
    p.add_argument("--yes", action="store_true", help="не спрашивать")
    p = sub.add_parser(
        "studio-prices", help="прайс студии и главной студии с сервера — в projects/"
    )
    p.add_argument("--yes", action="store_true", help="не спрашивать")
    p = sub.add_parser("backup", help="копия базы и файлов хранилища на этот компьютер")
    p.add_argument("--to", type=Path, default=BACKUP_DIR, help=f"папка (по умолчанию {BACKUP_DIR})")
    p.add_argument("--db-service", default=DB_SERVICE, help="сервис базы в Railway")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            print(f"версия: сервер {server_version()}, здесь {local_version()}")
            remote(CHECK)
        elif args.command == "rebuild":
            rebuild(args.names, wait=args.wait)
        elif args.command == "backup":
            backup(args.to.expanduser(), service=args.db_service)
        elif args.command == "studio-prices":
            studio_prices(yes=args.yes)
        else:
            send(args.project, args.files, yes=args.yes)
    except ServerError as e:
        print(f"server: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
