"""What a wiring line is fixed on, in its card (electrical_cards.fixing_text)."""

from __future__ import annotations

from floorplan_engine.electrical.wiring_model import Run
from floorplan_engine.epd.electrical_cards import fixing_text
from floorplan_engine.model.geometry import Vec


def _run(**kw: object) -> Run:
    base: dict[str, object] = {
        "id": "wire_1",
        "group": "QF4",
        "mark": "ВВГнг-LS 3x2.5",
        "mark_assumed": False,
        "source": "board",
        "target": "s1",
        "path": (Vec(0, 0), Vec(2000, 0)),
        "plan_mm": 2000.0,
        "rise_start_mm": 1500.0,
        "rise_end_mm": 2300.0,
        "ends_mm": 300.0,
    }
    return Run(**{**base, **kw})  # type: ignore[arg-type]


def test_bare_cable_pads_on_the_ceiling_clamps_on_the_walls() -> None:
    s = fixing_text(_run(), "none", "ru")
    assert s.startswith("потолок: без гофры — площадка с дюбель-гвоздём и стяжкой, шаг 500 мм")
    assert "спуски по стенам: без гофры — дюбель-хомут, шаг 500 мм" in s
    assert s.endswith("первое крепление — 50 мм от поворота, коробки и щита")


def test_conduit_in_the_walls_clips_everywhere_with_their_steps() -> None:
    s = fixing_text(_run(), "walls", "uk")
    assert "стеля: у гофрі — кліпса за діаметром гофри, крок 500 мм" in s
    assert "спуски по стінах: у гофрі — кліпса за діаметром гофри, крок 550 мм" in s


def test_floor_route_in_conduit_no_drops_when_there_are_none() -> None:
    s = fixing_text(_run(route="floor", rise_start_mm=0.0, rise_end_mm=0.0), "none", "ru")
    assert s.startswith("пол: в гофре — клипса по диаметру гофры")
    assert "спуски" not in s
