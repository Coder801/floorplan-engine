"""The rough-in sheets "Разметка: <помещение>" right after the wiring sheet (decisions
2026-12-20): one sheet per room with fixings or boxes, the room as large as the sheet allows
(drawing/fixings.fitting_plate: 1:5 … 1:50), every fixing row with its binding, the wall drops,
the boxes; under it the legend and the order of work. The title block names the room and its
scale; the tab "05 Разметка — Кухня".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from floorplan_engine.drawing.fixings import (
    SCALES,
    OpeningShape,
    fitting_plate,
    fitting_scale,
    fixings_legend,
    opening_shapes,
    room_split,
    rough_band,
)
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
from floorplan_engine.electrical.fixing_parts import RoomPart
from floorplan_engine.electrical.mounting import text as mounting_text
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Contour
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language
from floorplan_engine.sheets.layout import Panel, SheetSpec
from floorplan_engine.sheets.stage_panels import ELEV_NOTES_W, notes_panel, variant_panels


def fixings_specs(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> list[SheetSpec]:
    """A rough-in sheet per room, in plan room order (electrical/fixing_layout.py)."""
    rough = fixing_layout(plan, contours, elec, wiring)
    openings = opening_shapes(plan, contours)
    lang = plan.language
    notes = (
        notes_panel(
            [
                mounting_text("rough_order", lang),
                mounting_text("rough_rulers", lang),
                mounting_text("rough_csv", lang),
            ],
            width=ELEV_NOTES_W,
        ),
    )
    legends = variant_panels(fixings_legend(lang))
    out = []
    for room in rough.rooms:
        spec = SheetSpec(
            "tab_fixings",
            "fixings_image",
            (),
            notes=notes,
            legends=legends,
            body=_body(rough, room, openings, lang),
            wide=True,
            image=_image(rough, room, lang),
            tab_note=rough.views[room].room_name,
        )
        out.append(replace(spec, split=_split(spec, rough, room, openings, lang)))
    return out


def _split(
    spec: SheetSpec, rough: RoughIn, room: str, openings: list[OpeningShape], lang: Language
) -> Callable[[float, float], list[SheetSpec]]:
    """The room's sheets on the space of a sheet: itself if it fits at 1:10, else one sheet per
    fragment (drawing/fixings.room_split), each knowing its neighbours' sheet numbers."""
    view = rough.views[room]
    band = rough_band(rough, room, lang)

    def pages(width: float, height: float) -> list[SheetSpec]:
        parts = room_split(view, lang, width, height, band)
        if len(parts) == 1:
            return [replace(spec, split=None)]
        sheets: dict[int, int] = {}
        out = []
        for part in parts:

            def body(w: float, h: float, part: RoomPart = part) -> Panel | None:
                plate = fitting_plate(rough, room, openings, lang, w, h, part, sheets)
                return None if plate is None else Panel(plate.width, plate.height, plate.draw)

            def image(w: float, h: float, part: RoomPart = part) -> str:
                scale = fitting_scale(view, lang, w, h, part, band) or SCALES[-1]
                return mounting_text(
                    "rough_part_image",
                    lang,
                    room=view.room_name,
                    i=part.index,
                    n=part.count,
                    scale=f"{scale:g}",
                )

            def number(no: int, part: RoomPart = part) -> None:
                sheets[part.index] = no

            tab = mounting_text(
                "rough_part_tab", lang, room=view.room_name, i=part.index, n=part.count
            )
            out.append(
                replace(spec, body=body, image=image, tab_note=tab, split=None, on_number=number)
            )
        return out

    return pages


def _body(
    rough: RoughIn, room: str, openings: list[OpeningShape], lang: Language
) -> Callable[[float, float], Panel | None]:
    """The room on the space of its sheet: the largest scale that fits."""

    def body(width: float, height: float) -> Panel | None:
        plate = fitting_plate(rough, room, openings, lang, width, height)
        return None if plate is None else Panel(plate.width, plate.height, plate.draw)

    return body


def _image(rough: RoughIn, room: str, lang: Language) -> Callable[[float, float], str]:
    """The title block name: the room and the scale it is drawn at on that space."""
    view = rough.views[room]
    band = rough_band(rough, room, lang)

    def image(width: float, height: float) -> str:
        scale = fitting_scale(view, lang, width, height, band=band) or SCALES[-1]
        return mounting_text("rough_image", lang, room=view.room_name, scale=f"{scale:g}")

    return image
