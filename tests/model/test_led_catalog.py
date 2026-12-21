"""LED strip classes and supply series (model/led_catalog.py)."""

from __future__ import annotations

from typing import get_args

from floorplan_engine.model.led_catalog import (
    CEILING_ABOVE,
    PSU_SERIES,
    STRIP_CLASSES,
    StripKind,
    default_kind,
)
from floorplan_engine.model.panel_catalog import LED_PSU_MODULES


def test_classes_match_the_kinds_and_the_doc_table() -> None:
    assert set(STRIP_CLASSES) == set(get_args(StripKind))
    table = {k: (c.voltage, c.w_per_m, c.feed_m) for k, c in STRIP_CLASSES.items()}
    assert table == {
        "cob_24_10": (24, 10.0, 5.0),
        "cob_24_15": (24, 15.0, 5.0),
        "smd_24_5": (24, 4.8, 10.0),
        "cob_12_10": (12, 10.0, 2.5),
    }


def test_default_kind_by_height_and_voltage() -> None:
    assert default_kind(None) == default_kind(1500) == default_kind(CEILING_ABOVE) == "cob_24_10"
    assert default_kind(CEILING_ABOVE + 1) == "cob_24_15"
    assert default_kind(2700, 12) == "cob_12_10"
    assert default_kind(2700, 24) == "cob_24_15"


def test_supply_series_by_place() -> None:
    assert PSU_SERIES["board"] == tuple(sorted(LED_PSU_MODULES))
    assert PSU_SERIES["room"] == (20, 35, 60, 100, 150)
