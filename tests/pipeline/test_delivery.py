"""Delivery files by request (pipeline/delivery.py): build_project(delivery=False) leaves out the
room DXFs, rooms.zip and the sticker PDFs and names them; write_delivery makes them in the built
folder the same as a full build does."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from floorplan_engine.pipeline import (
    LOADS_FILE,
    ROOMS_ARCHIVE,
    ROOMS_DIR,
    STICKERS_FILES,
    build_project,
    is_delivery,
    write_delivery,
)
from tests.pipeline.test_rooms import _flat


def _files(out: Path) -> dict[str, bytes]:
    return {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    ("name", "delivery"),
    [
        ("rooms.zip", True),
        ("rooms/kitchen.dxf", True),
        ("panel-stickers-color-short.pdf", True),
        ("project.dxf", False),
        ("rooms/../project.dxf", False),
        ("rooms/a/b.dxf", False),
        ("rooms/kitchen.svg", False),
    ],
)
def test_is_delivery(name: str, delivery: bool) -> None:
    assert is_delivery(name) is delivery


def test_build_without_delivery_and_by_request(tmp_path: Path) -> None:
    full = _flat(tmp_path / "full")
    lazy = tmp_path / "lazy"
    shutil.copytree(full, lazy)
    build_project(full)
    result = build_project(lazy, delivery=False)
    out = lazy / "out"
    assert result.built and result.deferred == [ROOMS_ARCHIVE, *STICKERS_FILES]
    assert result.rooms == [] and result.rooms_archive is None and result.stickers is None
    assert not (out / ROOMS_DIR).exists() and not (out / ROOMS_ARCHIVE).exists()
    assert not any((out / f).exists() for f in STICKERS_FILES)
    assert (out / LOADS_FILE).is_file()  # the load list stays in the build
    # The rest of out/ is the same files
    expected = _files(full / "out")
    assert set(_files(out)) == set(expected) - {
        ROOMS_ARCHIVE,
        f"{ROOMS_DIR}/kitchen.dxf",
        *STICKERS_FILES,
    }

    assert write_delivery(lazy, "rooms/kitchen.dxf") == out / ROOMS_DIR / "kitchen.dxf"
    assert (out / ROOMS_ARCHIVE).read_bytes() == expected[ROOMS_ARCHIVE]
    assert (out / ROOMS_DIR / "kitchen.dxf").read_bytes() == expected["rooms/kitchen.dxf"]
    assert write_delivery(lazy, STICKERS_FILES[1]) == out / STICKERS_FILES[1]
    for name in STICKERS_FILES:  # all four at once
        assert (out / name).read_bytes() == expected[name]
    assert write_delivery(lazy, "rooms/bath.dxf") is None  # no electrical there: no file
    assert write_delivery(lazy, "report.md") is None  # not a delivery file

    # The next build without delivery removes what was made by request
    assert build_project(lazy, delivery=False).deferred
    assert not (out / ROOMS_ARCHIVE).exists() and not (out / STICKERS_FILES[0]).exists()


def test_nothing_to_deliver(tmp_path: Path) -> None:
    project = _flat(tmp_path / "kv")
    assert write_delivery(project, ROOMS_ARCHIVE) is None  # not built yet
    (project / "electrical.yaml").unlink()
    result = build_project(project, delivery=False)
    assert result.built and result.deferred == []
    assert write_delivery(project, ROOMS_ARCHIVE) is None
    assert write_delivery(project, STICKERS_FILES[0]) is None
