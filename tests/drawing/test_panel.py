"""Panel sheet: the device table (short device names with a legend, assumed cable with "*",
the groups of a shared RCD) and the front view (a shared RCD block with its own busbar)."""

from __future__ import annotations

from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.entities.text import Text
from ezdxf.filemanagement import new

from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.panel import draw_panel_front, fit_panel
from floorplan_engine.drawing.panel_table import device_rows, panel_notes
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.panel_text import DEVICE_LEGEND
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.schema import Electrical, Plan

PLAN = {
    "name": "T",
    "default_wall_thickness": 100,
    "source": "text",
    "rooms": [
        {
            "id": "k",
            "name": "Кухня",
            "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
        }
    ],
}


def _elec(cable: str | None) -> Electrical:
    """One dry socket group; economy, so the group has a bare breaker (АВ): in standard it is on
    an RCBO (decision 2026-11-15)."""
    point = {"id": "s1", "room": "k", "type": "socket", "wall": "w1", "offset": 500, "height": 300}
    cables = [{"id": "c1", "from": "board", "to": ["s1"], "group": "QF1", "cable": cable}]
    return Electrical.model_validate(
        {
            "points": [{**point, "group": "QF1"}],
            "board": {"room": "k", "wall": "w1", "offset": 2000, "height": 1700},
            "cables": cables if cable else [],
            "panel": {"scheme": "economy"},
        }
    )


def test_device_row_short_name_and_assumed_cable() -> None:
    plan = Plan.model_validate(PLAN)
    panel = build_panel(plan, _elec(None))
    assert panel is not None
    rows = {d.id: r for d, r in device_rows(panel, "ru")}
    assert rows["QF1"][2].startswith("АВ 1P C16")
    assert rows["QF1"][3] == "3x2.5*"
    assert DEVICE_LEGEND["ru"] in panel_notes(panel, "ru")
    given = build_panel(plan, _elec("ВВГнг 3x2.5"))
    assert given is not None
    assert {d.id: r for d, r in device_rows(given, "ru")}["QF1"][3] == "ВВГнг 3x2.5"


def _many_groups(n: int) -> Electrical:
    """n socket groups on bare breakers (economy): enough devices for several 12-module rails of
    a catalogue enclosure."""
    points = [
        {
            "id": f"s{k}",
            "room": "k",
            "type": "socket",
            "wall": "w1",
            "offset": 100 + 10 * k,
            "height": 300,
            "group": f"QF{k}",
        }
        for k in range(1, n + 1)
    ]
    board = {"room": "k", "wall": "w1", "offset": 2000, "height": 1700}
    return Electrical.model_validate(
        {"points": points, "board": board, "panel": {"scheme": "economy"}}
    )


def test_sheet_draws_the_rails_of_the_chosen_enclosure() -> None:
    # A wide sheet would give a larger module on 24-module rails; the sheet still shows the
    # enclosure as it is (Hager Golf, 12 per rail), as the viewer and the estimate do
    panel = build_panel(Plan.model_validate(PLAN), _many_groups(20))
    assert panel is not None and panel.enclosure is not None
    fit = fit_panel(panel, 600.0, 300.0)
    assert fit is not None
    assert fit.per_row == panel.enclosure.per_row == 12
    assert fit.rows == panel.rows
    assert all(sum(d.modules for d in row) <= 12 for row in fit.rows)


WET_PLAN = {
    **PLAN,
    "rooms": [
        {
            "id": "k",
            "name": "Кухня",
            "walls": [{"id": f"w{n}", "length": 3000} for n in range(1, 5)],
        },
        {
            "id": "b",
            "name": "Санузел",
            "origin": [4000, 0],
            "wet": True,
            "walls": [{"id": f"w{n}", "length": 2000} for n in range(1, 5)],
        },
    ],
}


def _wet_elec() -> Electrical:
    """Economy: two dry socket groups on breakers, two bathroom groups under one shared RCD."""
    points = [
        {"id": f"s{k}", "room": room, "type": "socket", "wall": "w1", "offset": 300 * k}
        | {"height": 300, "group": f"QF{k}"}
        for k, room in ((1, "k"), (2, "k"), (3, "b"), (4, "b"))
    ]
    board = {"room": "k", "wall": "w1", "offset": 2000, "height": 1700}
    return Electrical.model_validate(
        {"points": points, "board": board, "panel": {"scheme": "economy", "backup": "none"}}
    )


def test_device_table_names_the_groups_of_a_shared_rcd() -> None:
    panel = build_panel(Plan.model_validate(WET_PLAN), _wet_elec())
    assert panel is not None
    rcd = next(d for d in panel.devices if d.kind is DeviceKind.RCD)
    rows = {d.id: r for d, r in device_rows(panel, "ru")}
    assert rows[rcd.id][1] == f"{rcd.title} — защищает {', '.join(rcd.feeds)}"
    assert rows[rcd.id][2].startswith(rcd.label)  # the device cell keeps the rating
    assert rows["QF1"][1] != "" and "защищает" not in rows["QF1"][1]


def test_front_view_gives_a_shared_rcd_block_its_own_busbar() -> None:
    """The breakers under the RCD hang on a piece of busbar of their own, fed by a jumper from
    the RCD; the bus of the rail does not run over them; a caption "QD1 · title" over the
    block. Checked on the entities, not on pixels."""
    panel = build_panel(Plan.model_validate(WET_PLAN), _wet_elec())
    assert panel is not None
    rcd = next(d for d in panel.devices if d.kind is DeviceKind.RCD)
    fit = fit_panel(panel, 300.0, 300.0)
    assert fit is not None
    msp = new().modelspace()
    draw_panel_front(msp, panel, fit, Vec(0.0, 300.0), {}, "ЩР", "ru")
    mine = [e for e in msp if object_id(e) == ("device", rcd.id)]
    captions = [e.dxf.text for e in mine if isinstance(e, Text)]
    caption = next(c for c in captions if c.startswith(f"{rcd.id} · "))
    assert rcd.title.startswith(caption.removeprefix(f"{rcd.id} · ").rstrip("…"))
    lines = [e for e in mine if isinstance(e, LWPolyline)]
    assert len(lines) >= 3  # jumper, the piece of busbar, the bracket
    # Breakers under the RCD: their x span on the sheet (the rail starts PAD modules in)
    row = next(r for r in fit.rows if rcd in r)
    x, spans = 1.2 * fit.m, {}
    for d in row:
        spans[d.id] = (x, x + d.modules * fit.m)
        x += d.modules * fit.m
    lo = min(spans[g][0] for g in rcd.feeds)
    hi = max(spans[g][1] for g in rcd.feeds)
    # The piece of the RCD (a horizontal line of two points) and the bus of the rail at its
    # height: the bus (untagged) stops before those breakers, the piece runs over them
    piece = next(
        e for e in lines if len(e) == 2 and e.get_points("xy")[0][1] == e.get_points("xy")[1][1]
    )
    y = piece.get_points("xy")[0][1]
    assert piece.get_points("xy")[-1][0] > lo
    buses = [
        sorted(p[0] for p in e.get_points("xy"))
        for e in msp
        if isinstance(e, LWPolyline)
        and object_id(e) is None
        and len(e) == 2
        and all(abs(p[1] - y) < 1e-6 for p in e.get_points("xy"))
    ]
    assert buses and all(b <= lo or a >= hi for a, b in buses), (buses, lo, hi)
