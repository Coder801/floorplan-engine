"""Room files for the installer in out/ (decision 2026-12-22): out/rooms/<room id>.dxf, one per
room with electrical, and all of them in out/rooms.zip (the viewer's download menu). The drawing
is sheets/room_files.py; DWG is not made (ezdxf writes DXF only).

Deterministic: the same model gives byte-identical files and archive. The DXF header carries no
save time or random GUIDs (ezdxf's fixed meta data), the archive has fixed entry dates and the
rooms in plan order. The title block's default signature date is the month of the build, as in
project.dxf.
"""

from __future__ import annotations

import shutil
import threading
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from ezdxf._options import options
from ezdxf.document import CONST_MARKER_STRING, CREATED_BY_EZDXF, Drawing

from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour
from floorplan_engine.model.scale import drawing_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.pipeline.files import ROOMS_ARCHIVE, ROOMS_DIR
from floorplan_engine.sheets.room_files import room_documents

ZIP_DATE = (1980, 1, 1, 0, 0, 0)  # the earliest a zip entry can carry: no build time inside
_FIXED_META = threading.Lock()  # the ezdxf option is global: one room save at a time


def write_rooms(
    out: Path,
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical | None,
    wiring: Wiring | None,
    scale: float,
    today: date | None = None,
) -> tuple[list[Path], Path | None]:
    """The room files at the set's scale (scale: 25 means 1:25) and their archive; returns the
    files and the archive. What an earlier build left is removed first: no electrical, or no
    room with it — no folder and no archive."""
    folder, archive = out / ROOMS_DIR, out / ROOMS_ARCHIVE
    shutil.rmtree(folder, ignore_errors=True)
    archive.unlink(missing_ok=True)
    if elec is None:
        return [], None
    written: list[Path] = []
    with drawing_scale(scale):
        for room, doc in room_documents(plan, contours, elec, wiring, today):
            path = folder / f"{room}.dxf"
            path.parent.mkdir(parents=True, exist_ok=True)
            _save(doc, path)
            written.append(path)
    if not written:
        return [], None
    write_archive(written, archive)
    return written, archive


def write_archive(files: Sequence[Path], archive: Path) -> Path:
    """files in one zip by their names, in the given order, with a fixed date and mode."""
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(path.name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    return archive


def _save(doc: Drawing, path: Path) -> None:
    """Save with fixed meta data: no creation stamp (set when the document was made) and none of
    the save time (_fixed_meta)."""
    doc.ezdxf_metadata()[CREATED_BY_EZDXF] = CONST_MARKER_STRING
    with _fixed_meta():
        doc.saveas(path, encoding="utf-8")


@contextmanager
def _fixed_meta() -> Iterator[None]:
    """Save without the time and random GUIDs ezdxf puts in the header ($TDUPDATE,
    $VERSIONGUID…): the same room gives the same file."""
    with _FIXED_META:
        before = options.write_fixed_meta_data_for_testing
        options.write_fixed_meta_data_for_testing = True
        try:
            yield
        finally:
            options.write_fixed_meta_data_for_testing = before
