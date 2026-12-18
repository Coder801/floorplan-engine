"""Breaker ratings and cable cross-sections (electrical/ratings.py)."""

from __future__ import annotations

from floorplan_engine.electrical.ratings import cable_section, parse_breaker, rating_for


def test_parsers() -> None:
    assert cable_section("ВВГнг 3х2,5") == 2.5
    assert cable_section("3x1.5") == 1.5 and cable_section("кабель") is None
    assert parse_breaker("C16") == ("C", 16) and parse_breaker("b10") == ("B", 10)
    assert parse_breaker("16 А") == ("C", 16) and parse_breaker("—") is None
    assert rating_for(17.0) == 20 and rating_for(3.0, 10) == 10
