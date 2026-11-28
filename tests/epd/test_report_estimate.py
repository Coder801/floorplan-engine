"""The estimate parts of the estimate report: sections of the estimate table by heading."""

from __future__ import annotations

from floorplan_engine.epd.report_estimate import estimate_blocks
from tests.epd.test_report import ESTIMATE, _row


def test_blocks_by_heading() -> None:
    blocks = estimate_blocks(ESTIMATE, "ru")
    assert [b.section for b in blocks] == ["material_rough", "material_finish", "rough", "finish"]
    assert blocks[0].title == "Черновые материалы"
    assert [r["cells"][1] for r in blocks[0].rows] == ["Кабель ВВГнг 3×1,5"]
    assert blocks[0].subtotal is not None and not blocks[0].listed
    assert blocks[1].listed and blocks[1].subtotal is None


def test_unknown_heading_skipped() -> None:
    est = {**ESTIMATE, "rows": [_row("", "Прочее", "", "", "", "", section=True), _row("1", "x")]}
    assert estimate_blocks(est, "ru") == []
