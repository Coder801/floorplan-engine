"""Point power: typical power by kind and note, and the design peak of the backup bus (decision
2026-11-11)."""

from __future__ import annotations

import pytest

from floorplan_engine.electrical.point_loads import (
    POST_SHARE,
    SOCKET_POST_W,
    WATER,
    Load,
    backup_peak,
    backup_share,
    point_load,
)
from tests.conftest import model_point


def _load(title: str, power: float, *, post: bool = False) -> Load:
    return Load("p", "Кухня", title, 1, power, True, post=post)


def test_typical_socket_post_is_marked_and_an_appliance_is_not() -> None:
    post = point_load(model_point("socket", count=2), "Спальня", "ru")
    fridge = point_load(model_point("socket", "Холодильник"), "Кухня", "ru")
    tv = point_load(model_point("socket", "ТВ"), "Кабинет", "ru")  # a note, but no known power
    assert post is not None and post.post and post.power == 2 * SOCKET_POST_W
    assert fridge is not None and not fridge.post and fridge.power == 300
    assert tv is not None and tv.post


def test_fan_output_is_a_fan_not_an_unknown_appliance() -> None:
    fan = point_load(model_point("outlet", "Ел. вентилятор"), "Санвузол", "uk")
    assert fan is not None and fan.power == 50


def test_backup_peak_counts_posts_partly_and_one_occasional_appliance() -> None:
    loads = [
        _load("Светильник", 100),
        _load("Холодильник", 300),
        _load("Розетка", 1000, post=True),
        _load("Микроволновка", 1200),
        _load("Чайник", 2200),
    ]
    steady, peak = backup_share(loads)
    assert steady == pytest.approx(100 + 300 + 1000 * POST_SHARE)
    assert peak == 2200  # the kettle; the microwave does not run at the same time
    assert backup_peak(loads) == pytest.approx(steady + peak)


def test_backup_peak_of_nothing_is_zero() -> None:
    assert backup_share([]) == (0.0, 0.0)


def test_water_appliances_share_one_pattern() -> None:
    for note in ("пральна машина", "стиральная", "сушильна", "посудомойка", "бойлер", "водонагрев"):
        assert WATER.search(note), note
    assert not WATER.search("холодильник") and not WATER.search("духовка")


def test_switch_that_controls_a_point_is_not_a_load() -> None:
    """A hood switch noted "витяжка" names what it switches: the hood is counted once, at the
    output; a noted switch without `controls` is still an old-style load."""
    hood_switch = model_point("switch", "витяжка").model_copy(update={"controls": ["f1"]})
    assert point_load(hood_switch, "Пральня", "uk") is None
    assert point_load(model_point("switch", "витяжка"), "Пральня", "uk") is not None
