"""Services of a project (service/db/services.py): the catalog order, None is all of them but
the switched off in code (plumbing since 2026-12-23)."""

from __future__ import annotations

import pytest

from floorplan_engine.service.db.services import (
    SERVICES,
    WORK,
    enabled,
    normalize,
    off,
    switched_off,
    unknown,
)


def test_none_is_all_services_but_the_switched_off() -> None:
    assert off() == ["plumbing"]
    assert normalize(None) == ["electrical", "demolition", "work"]
    assert "plumbing" in SERVICES  # stays in the catalog: the admin shows it greyed out


@pytest.mark.usefixtures("plumbing_on")
def test_plumbing_switched_on_again_is_an_ordinary_service() -> None:
    assert off() == []
    assert normalize(None) == ["electrical", "plumbing", "demolition", "work"] == list(SERVICES)
    assert normalize(["plumbing"]) == ["plumbing"]
    assert switched_off(["plumbing"]) == []


def test_normalize_keeps_catalog_order_and_drops_the_rest() -> None:
    assert normalize(["demolition", "electrical", "electrical", "roof"]) == [
        "electrical",
        "demolition",
    ]
    assert normalize([]) == []
    # A stored tick of a switched-off service is dropped: the viewer hides the section
    assert normalize(["plumbing", "electrical"]) == ["electrical"]
    assert not enabled(["plumbing"], "plumbing")


def test_switched_off_keys_in_given_order() -> None:
    assert switched_off(["electrical", "plumbing", "plumbing"]) == ["plumbing"]
    assert switched_off(["electrical", "roof"]) == []


def test_unknown_keys_in_given_order() -> None:
    assert unknown(["roof", "electrical", "walls", "roof"]) == ["roof", "walls"]
    assert unknown(SERVICES) == []


def test_enabled_work_function() -> None:
    assert enabled(None, WORK)
    assert enabled(["electrical", "work"], WORK)
    assert not enabled(["electrical", "plumbing"], WORK)
    assert not enabled([], WORK)
