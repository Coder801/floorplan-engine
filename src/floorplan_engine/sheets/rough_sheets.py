"""The rough-in sheets "Разметка: <помещение>" right after the wiring sheet (decisions
2026-12-20): one sheet per room with fixings or boxes, the room as large as the sheet allows
(drawing/fixings.fitting_plate: 1:5 … 1:50), every fixing row with its binding, the wall drops,
the boxes; under it the legend and the order of work. The title block names the room and its
scale; the tab "05 Разметка — Кухня".
"""

from __future__ import annotations

from collections.abc import Callable

from floorplan_engine.drawing.fixings import (
    SCALES,
    OpeningShape,
    fitting_plate,
    fitting_scale,
    fixings_legend,
    opening_shapes,
)
from floorplan_engine.electrical.fixing_layout import RoughIn, fixing_layout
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
            [mounting_text("rough_order", lang), mounting_text("rough_csv", lang)],
            width=ELEV_NOTES_W,
        ),
    )
    legends = variant_panels(fixings_legend(lang))
    return [
        SheetSpec(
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
        for room in rough.rooms
    ]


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

    def image(width: float, height: float) -> str:
        scale = fitting_scale(view, lang, width, height) or SCALES[-1]
        return mounting_text("rough_image", lang, room=view.room_name, scale=f"{scale:g}")

    return image
