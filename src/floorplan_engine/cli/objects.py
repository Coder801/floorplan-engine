"""Group `objects`: the file storage (SHTROBA_OBJECTS) — what is in it, copying folder ↔ bucket."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from floorplan_engine.cli.common import fail

objects_app = typer.Typer(help="Хранилище файлов (SHTROBA_OBJECTS): список и копирование в R2.")


@objects_app.command("list")
def objects_list() -> None:
    """Файлы хранилища: размер и ключ, по строке на файл."""
    from floorplan_engine.service.objects import store_from_env

    for key, size in sorted(store_from_env().sizes().items()):
        typer.echo(f"{size} {key}")


@objects_app.command("copy")
def objects_copy(
    source: Annotated[str, typer.Argument(help="Откуда: папка или s3://<бакет>")],
    target: Annotated[str, typer.Argument(help="Куда: папка или s3://<бакет>")],
    keys: Annotated[
        Path | None, typer.Option(help="Файл со списком ключей, по строке; без него — все")
    ] = None,
) -> None:
    """Докопировать файлы: уже лежащие (тот же ключ и размер) пропускаются, ничего не удаляется."""
    from floorplan_engine.service.objects import S3_SCHEME, copy_objects, store_at

    if not source.startswith(S3_SCHEME) and not Path(source).is_dir():
        fail(f"нет папки {source}")
    only = None if keys is None else keys.read_text("utf-8").splitlines()
    try:
        src, dst = store_at(source), store_at(target)
        copied = copy_objects(src, dst, only)
    except (RuntimeError, FileNotFoundError) as exc:
        fail(str(exc))
    sizes = src.sizes()
    total = len(sizes) if only is None else len(only)
    size = sum(sizes[k] for k in copied) / (1024 * 1024)
    typer.echo(f"{source} → {target}: всего {total}, скопировано {len(copied)} ({size:.1f} МБ)")
