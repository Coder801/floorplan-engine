from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from floorplan_engine import cli
from floorplan_engine.electrical.estimate import quantities as estimate_quantities
from floorplan_engine.electrical.estimate.items import LINES, LISTED_SECTIONS
from floorplan_engine.electrical.price_list import PriceList
from floorplan_engine.electrical.pricing import Prices
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model import plumbing as plumbing_model
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan
from floorplan_engine.pipeline import prices as price_layers
from floorplan_engine.sheets import stages


def studio_prices(price: float = 10.0, **items: float) -> Prices:
    """A synthetic studio price list: every priced item (LINES and the plumbing items, all but
    the finish materials, which have no price) at one flat price, items set apart by key
    (`work__chase=200` for work.chase: "__" stands for "."). For tests that need a priced
    estimate since the mock price service is gone (decision 2026-11-27)."""
    from floorplan_engine.plumbing.estimate import LINES as PLUMBING_LINES

    keys = [k for k, line in LINES.items() if line[0] not in LISTED_SECTIONS] + list(PLUMBING_LINES)
    prices: dict[str, float] = dict.fromkeys(keys, price)
    prices |= {k.replace("__", "."): v for k, v in items.items()}
    return Prices(PriceList(items=dict(prices)))


@pytest.fixture(autouse=True)
def prices_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prices are off in the product for now (pipeline.prices.PRICES_SHOWN), but the priced path
    stays in the code and is tested; the tests of quantities only turn them off themselves."""
    monkeypatch.setattr(price_layers, "PRICES_SHOWN", True)


@pytest.fixture(autouse=True)
def no_local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service commands load .env of the working folder on every run, which would bring back
    a variable the test has just removed (SMTP_HOST) and hand it the developer's mail server and
    bot token. Tests never read that file; load_env with any other path works as usual."""
    real = cli.load_env
    monkeypatch.setattr(cli, "load_env", lambda path: None if path == Path(".env") else real(path))


@pytest.fixture
def plumbing_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Plumbing switched on (model/plumbing.PLUMBING_ENABLED, off since 2026-12-23): the tests of
    the stage itself keep running; the rest see it off, as the product does."""
    monkeypatch.setattr(plumbing_model, "PLUMBING_ENABLED", True)


@pytest.fixture
def heating_released(monkeypatch: pytest.MonkeyPatch) -> None:
    """Floor heating switched on as after its release (floor_heating.RELEASED): the sheet and
    the estimate rows; the tests of the held-back feature itself keep running."""
    monkeypatch.setattr(estimate_quantities, "HEATING_RELEASED", True)
    monkeypatch.setattr(stages, "HEATING_RELEASED", True)


def make_plan(walls: list[dict[str, Any]], openings: list[dict[str, Any]] | None = None) -> Plan:
    """One room "r"; walls without an id get w1, w2…, openings o1, o2…"""
    walls = [{"id": f"w{k + 1}", **w} for k, w in enumerate(walls)]
    openings = [{"id": f"o{k + 1}", **o} for k, o in enumerate(openings or [])]
    return Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 120,
            "source": "text",
            "rooms": [{"id": "r", "name": "Комната", "walls": walls, "openings": openings}],
        }
    )


def make_flat() -> Plan:
    """Bathroom 2000×2500 (bath, wet) and a kitchen 3000×2500 (kitchen) to its right behind a
    100 mm partition; the door from the bathroom into the kitchen is on the bathroom's w3
    (offset 1500, width 700)."""
    return Plan.model_validate(
        {
            "name": "тест",
            "default_wall_thickness": 200,
            "source": "text",
            "rooms": [
                {
                    "id": "bath",
                    "name": "Санузел",
                    "wet": True,
                    "origin": [0, 0],
                    "walls": [
                        {"id": "w1", "length": 2500},
                        {"id": "w2", "length": 2000},
                        {"id": "w3", "length": 2500, "thickness": 100},
                        {"id": "w4", "length": 2000},
                    ],
                    "openings": [
                        {
                            "id": "bath_door",
                            "wall": "w3",
                            "type": "door",
                            "offset": 1500,
                            "width": 700,
                        }
                    ],
                },
                {
                    "id": "kitchen",
                    "name": "Кухня",
                    "origin": [2100, 0],
                    "walls": [
                        {"id": "w1", "length": 2500, "thickness": 100},
                        {"id": "w2", "length": 3000},
                        {"id": "w3", "length": 2500},
                        {"id": "w4", "length": 3000},
                    ],
                    "openings": [
                        {
                            "id": "kitchen_open",
                            "wall": "w1",
                            "type": "opening",
                            "offset": 300,
                            "width": 700,
                        }
                    ],
                },
            ],
        }
    )


def model_point(type_: str, note: str | None = None, count: int = 1) -> ElectricalPoint:
    """A point on wall w1 of room "r", id "p", for its load."""
    return ElectricalPoint.model_validate(
        {
            "id": "p",
            "room": "r",
            "type": type_,
            "wall": "w1",
            "offset": 100,
            "height": 300,
            "note": note,
            "count": count,
        }
    )


def wall_point(
    pid: str, kind: str, offset: float, height: float, group: str, **extra: Any
) -> dict[str, Any]:
    """A point on wall w3 of room "r" (make_plan)."""
    return {"id": pid, "room": "r", "type": kind, "wall": "w3", "offset": offset,
            "height": height, "group": group, **extra}  # fmt: skip


def room_wiring(points: list[dict[str, Any]], **extra: Any) -> tuple[Wiring, Electrical]:
    """Wiring of points in one room 3000×4000 with a door on w2 and the panel on w1 (offset 500,
    height 1700); extra — Electrical options (distribution, light_wiring…)."""
    from floorplan_engine.validation.plan import validate_plan

    walls = [{"length": 3000}, {"length": 4000}, {"length": 3000}, {"length": 4000}]
    plan = make_plan(walls, [{"wall": "w2", "type": "door", "offset": 1000, "width": 900}])
    _, contours = validate_plan(plan)
    board = {"room": "r", "wall": "w1", "offset": 500, "height": 1700}
    elec = Electrical.model_validate({"points": points, "board": board, **extra})
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    return wiring, elec
