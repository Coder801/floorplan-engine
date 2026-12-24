"""Delivery files of a build: the room DXFs for the installer (out/rooms/<room>.dxf and
out/rooms.zip) and the four PDFs of the panel stickers. Nobody looks at them while the model is
being edited, and they cost a third of a build, so a build can leave them out
(build_project(delivery=False)) and name them in BuildResult.deferred; write_delivery then makes
one of them by request in the built folder, from the same model and at the scale of
out/project.dxf: the same files as a full build gives (the room DXFs by their entities, the
archive and the PDFs byte for byte)."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from ezdxf.filemanagement import readfile

from floorplan_engine.electrical.colors import group_colors
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.panel_parts import BoardPanel
from floorplan_engine.electrical.route_search import search_memo
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour
from floorplan_engine.model.scale import drawing_scale
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.pipeline.assessment import assess_project, price_service
from floorplan_engine.pipeline.files import (
    OUT_DIR,
    PROJECT_FILE,
    ROOMS_ARCHIVE,
    ROOMS_DIR,
    STICKERS_COLOR_FILE,
    STICKERS_COLOR_SHORT_FILE,
    STICKERS_FILE,
    STICKERS_FILES,
    STICKERS_SHORT_FILE,
)
from floorplan_engine.pipeline.prices import sheet_inputs
from floorplan_engine.pipeline.rooms import write_rooms
from floorplan_engine.sheets.document import document_scale
from floorplan_engine.sheets.room_files import room_files
from floorplan_engine.sheets.stickers import write_stickers


def is_delivery(name: str) -> bool:
    """A delivery file's path inside out/: rooms.zip, rooms/<room>.dxf or a sticker PDF."""
    if name == ROOMS_ARCHIVE or name in STICKERS_FILES:
        return True
    room = name.removeprefix(f"{ROOMS_DIR}/")
    return room != name and room.endswith(".dxf") and "/" not in room and not room.startswith(".")


def write_sticker_files(out: Path, plan: Plan, elec: Electrical, panel: BoardPanel) -> Path:
    """The four sticker PDFs: black, in group colours, and both with the short line number;
    returns the black one."""
    board = elec.board.name if elec.board is not None else "ЩР"
    lang, colors = plan.language, group_colors(elec)
    plain = write_stickers(panel, board, lang, out / STICKERS_FILE)
    write_stickers(panel, board, lang, out / STICKERS_COLOR_FILE, colors)
    write_stickers(panel, board, lang, out / STICKERS_SHORT_FILE, short=True)
    write_stickers(panel, board, lang, out / STICKERS_COLOR_SHORT_FILE, colors, short=True)
    return plain


def remove_rooms(out: Path) -> None:
    """The room files an earlier build left."""
    shutil.rmtree(out / ROOMS_DIR, ignore_errors=True)
    (out / ROOMS_ARCHIVE).unlink(missing_ok=True)


def remove_stickers(out: Path) -> None:
    for name in STICKERS_FILES:
        (out / name).unlink(missing_ok=True)


def has_rooms(
    plan: Plan,
    contours: dict[str, Contour],
    elec: Electrical | None,
    wiring: Wiring | None,
    scale: float,
) -> bool:
    """write_rooms would write at least one room file: a room of the plan has a point, otherwise
    (rare: only boxes or wall items) as room_files decides."""
    if elec is None:
        return False
    rooms = {r.id for r in plan.rooms}
    if any(p.room in rooms for p in elec.points):
        return True
    with drawing_scale(scale):
        return bool(room_files(plan, contours, elec, wiring))


def write_delivery(project: Path, name: str, today: date | None = None) -> Path | None:
    """Make the delivery file `name` (a path inside out/, is_delivery) in an already built project
    folder: out/project.dxf must be there — the room files take its scale. rooms.zip or a room DXF
    writes all room files and the archive (write_rooms: the wiring through boxes at the set's
    scale, as the build draws it), a sticker PDF writes all four. today — the date of the build
    (the title block of the room sheets carries its month); None — today. Returns the file, None
    if the project does not have it (no build, no electrical, no panel, no such room)."""
    out = project / OUT_DIR
    dxf = out / PROJECT_FILE
    if not is_delivery(name) or not dxf.is_file():
        return None
    with search_memo():
        assessment = assess_project(project)
        if not assessment.plan_builds:
            return None
        report = assessment.report
        assert report.plan is not None
        plan = report.plan
        elec, _, _ = sheet_inputs(project, assessment, price_service(None))
        if elec is None:
            return None
        if name in STICKERS_FILES:
            panel = build_panel(plan, elec)
            if panel is None:
                return None
            write_sticker_files(out, plan, elec, panel)
        else:
            scale = document_scale(readfile(dxf))
            with drawing_scale(scale):
                wiring = box_wiring(plan, report.contours, elec, report.wiring_edits)
            write_rooms(out, plan, report.contours, elec, wiring, scale, today)
    path = out / name
    return path if path.is_file() else None
