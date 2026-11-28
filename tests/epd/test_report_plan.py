"""The plan part of the estimate report: black and white, lying horizontally, dashed lighting."""

from __future__ import annotations

from typing import Any

import pytest

from floorplan_engine.epd.report_plan import MIN_STROKE_MM, PLAN_BOX_MM, joined, mono, plan_svg
from tests.epd.test_report import _page


@pytest.mark.parametrize(
    ("colour", "out"),
    [
        ("#000000", "#000000"),
        ("#f28e2b", "#000000"),  # a group colour
        ("#ff7fdf", "#000000"),  # LED
        ("#ffffff", "#ffffff"),  # label backing
        ("#eef0f2", "#ffffff"),  # light wall fill
        ("#ffffff80", "#ffffff"),
    ],
)
def test_mono(colour: str, out: str) -> None:
    assert mono(colour) == out


def test_plan_cut_to_view_and_black_and_white() -> None:
    items: list[dict[str, Any]] = [
        {"k": "s", "c": "#e15759", "w": 0.5, "d": "M10 10L20 10"},
        {"k": "f", "c": "#ffffff", "d": "M0 0L1 0L1 1Z"},
    ]
    svg = plan_svg(_page([100, 50, 300, 150], items))  # wider than tall: as it is
    assert 'viewBox="0 0 200 100"' in svg
    assert "translate(-100 -50)" in svg and "rotate" not in svg
    assert 'stroke="#000000"' in svg and 'fill="#ffffff"' in svg
    assert "#e15759" not in svg


def test_tall_plan_lies_down_and_thin_lines_thickened() -> None:
    items = [{"k": "s", "c": "#000000", "w": 0.01, "d": "M0 0L0 400"}]
    svg = plan_svg(_page([0, 0, 297, 420], items))  # taller than wide: turned
    assert 'viewBox="0 0 420 297"' in svg
    assert "translate(0 297) rotate(-90)" in svg
    box = PLAN_BOX_MM["portrait"]
    scale = min(box[0] / 420, box[1] / 297)
    assert f'stroke-width="{MIN_STROKE_MM / scale:.2f}"' in svg


def test_wide_plan_never_turned() -> None:
    for box in PLAN_BOX_MM.values():
        assert "rotate" not in plan_svg(_page(), box)  # 420 × 297 sheet
    tall = plan_svg(_page([0, 0, 100, 300]), PLAN_BOX_MM["landscape"])
    assert "rotate(-90)" in tall


def test_joined_pieces_become_one_line() -> None:
    assert joined("M0 0L5 0M5 0L5 5M9 9L10 10") == "M0 0L5 0L5 5M9 9L10 10"
    assert joined("M0 0L1 0L1 1ZM0 0L2 2") == "M0 0L1 0L1 1ZL2 2"


def test_lighting_lines_dashed_labels_solid() -> None:
    items = [
        {"k": "s", "c": "#f28e2b", "w": 0.25, "l": "W-CABLE-LIGHT", "o": "wire:w1",
         "d": "M0 0L10 0M10 0L10 10"},
        {"k": "s", "c": "#f28e2b", "w": 0.25, "l": "W-CABLE-LIGHT", "o": "wire_len:w1",
         "d": "M1 1L2 1"},
        {"k": "s", "c": "#4e79a7", "w": 0.25, "l": "W-CABLE-SOCKET", "o": "wire:w2",
         "d": "M0 5L10 5"},
    ]  # fmt: skip
    svg = plan_svg(_page(None, items))
    paths = svg.split("<path")[1:]
    assert 'd="M0 0L10 0L10 10"' in paths[0] and "stroke-dasharray" in paths[0]
    assert "stroke-dasharray" not in paths[1] and "stroke-dasharray" not in paths[2]
