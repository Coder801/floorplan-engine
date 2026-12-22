"""Room files in out/ (pipeline/rooms.py): build writes rooms/<room id>.dxf and rooms.zip from the
same model, byte for byte the same each time; no electrical, no folder and no archive."""

from __future__ import annotations

import zipfile
from pathlib import Path

import yaml
from ezdxf.filemanagement import readfile

from floorplan_engine.drawing.layers import PLUMBING_LAYERS
from floorplan_engine.pipeline import ROOMS_ARCHIVE, ROOMS_DIR, build_project
from floorplan_engine.pipeline.rooms import ZIP_DATE, write_archive
from tests.conftest import make_flat
from tests.sheets.test_room_files import flat_elec


def _flat(folder: Path) -> Path:
    """make_flat with electrical in the kitchen and a toilet in the bathroom."""
    folder.mkdir()
    plan = make_flat().model_dump(mode="json")
    (folder / "room.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), "utf-8")
    elec = flat_elec().model_dump(mode="json", exclude_defaults=True)
    (folder / "electrical.yaml").write_text(yaml.safe_dump(elec, allow_unicode=True), "utf-8")
    plumbing = {
        "risers": [{"id": "r1", "room": "bath", "at": [150, 150]}],
        "fixtures": [{"id": "wc", "room": "bath", "type": "wc", "wall": "w4", "offset": 600}],
    }
    (folder / "plumbing.yaml").write_text(yaml.safe_dump(plumbing), "utf-8")
    return folder


def test_build_writes_a_file_per_room_and_the_archive(tmp_path: Path) -> None:
    project = _flat(tmp_path / "kv")
    result = build_project(project)
    out = project / "out"
    assert result.built and result.rooms == [out / ROOMS_DIR / "kitchen.dxf"]
    assert result.rooms_archive == out / ROOMS_ARCHIVE
    with zipfile.ZipFile(out / ROOMS_ARCHIVE) as zf:
        assert zf.namelist() == ["kitchen.dxf"]
        assert zf.getinfo("kitchen.dxf").date_time == ZIP_DATE
        assert zf.read("kitchen.dxf") == (out / ROOMS_DIR / "kitchen.dxf").read_bytes()
    doc = readfile(out / ROOMS_DIR / "kitchen.dxf")
    assert not doc.audit().has_errors
    tabs = [layout.name for layout in doc.layouts if layout.name != "Model"]
    assert tabs[:2] == ["План", "Потолок"] and "Layout1" not in tabs
    # The project has plumbing, the room file does not: not frozen, absent
    used = {e.dxf.layer for e in doc.modelspace()}
    assert not used & {s.name for s in PLUMBING_LAYERS if s.name.startswith("P-")}
    first = (out / ROOMS_ARCHIVE).read_bytes()
    build_project(project)
    assert (out / ROOMS_ARCHIVE).read_bytes() == first  # deterministic

    (project / "electrical.yaml").unlink()  # no electrical: what the last build left goes
    result = build_project(project)
    assert result.built and result.rooms == [] and result.rooms_archive is None
    assert not (out / ROOMS_DIR).exists() and not (out / ROOMS_ARCHIVE).exists()


def test_archive_is_the_same_for_the_same_files(tmp_path: Path) -> None:
    files = []
    for name, body in (("b.dxf", b"2"), ("a.dxf", b"1")):
        path = tmp_path / name
        path.write_bytes(body)
        files.append(path)
    one = write_archive(files, tmp_path / "one.zip").read_bytes()
    two = write_archive(files, tmp_path / "two.zip").read_bytes()
    assert one == two
    with zipfile.ZipFile(tmp_path / "one.zip") as zf:
        assert zf.namelist() == ["b.dxf", "a.dxf"]  # in the given (plan) order
