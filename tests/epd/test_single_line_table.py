"""The table under the single-line diagram: the purpose read top down, wrapped and cut."""

from __future__ import annotations

from floorplan_engine.epd.single_line_table import PURPOSE_LINES, wrap_purpose


def test_purpose_wrapped_and_cut() -> None:
    assert wrap_purpose("Розетки — Кухня") == ["Розетки — Кухня"]
    lines = wrap_purpose("очень длинное назначение группы " * 10)
    assert len(lines) == PURPOSE_LINES and lines[-1].endswith("…")
