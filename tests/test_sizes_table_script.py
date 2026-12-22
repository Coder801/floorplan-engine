"""The tables before generation (scripts/sizes_table.py): a size's source from its line comment."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sizes_table", ROOT / "scripts" / "sizes_table.py")
assert spec is not None and spec.loader is not None
sizes = importlib.util.module_from_spec(spec)
sys.modules["sizes_table"] = sizes
spec.loader.exec_module(sizes)

ROOM = """# Источник: source/plan.pdf
units: mm
default_wall_thickness: 200
rooms:
  - id: kitchen
    name: "Кухня"
    walls:
      - { id: w1, length: 3070 }                 # лист 08, подпись 3070
      - { id: w2, length: 2400, thickness: 100 } # допущение
      - { id: w3, length: 3070 }
      - { id: w4, length: 1783 }                 # расчёт 7245 − 5462
    openings:
      - { id: kitchen_door_1, wall: w3, type: door, offset: 100, width: 800 }  # со слов 2026-11-24
  - id: bath
    walls:
      - { id: w1, length: 1500 }                 # PDF, масштаб
"""


def test_source_kind() -> None:
    assert sizes.source_kind(None) == "не указан"
    assert sizes.source_kind("лист 08, подпись 3070") == "источник (лист, фото)"
    assert sizes.source_kind("допущение") == "допущение"
    assert sizes.source_kind("PDF, масштаб") == "PDF по масштабу (допущение)"
    assert sizes.source_kind("расчёт 7245 − 5462") == "расчёт"
    # a date is not a calculation
    assert sizes.source_kind("со слов заказчика 2026-11-24") == "текст / со слов"
    assert sizes.source_kind("левая наружная") == "комментарий"


def test_comments_are_keyed_by_room_and_id() -> None:
    notes = sizes.comments(ROOM)
    assert notes[("kitchen", "w1")] == "лист 08, подпись 3070"
    assert ("kitchen", "w3") not in notes
    assert notes[("kitchen", "kitchen_door_1")] == "со слов 2026-11-24"
    assert notes[("bath", "w1")] == "PDF, масштаб"


def test_walls_table_rows() -> None:
    rows = sizes.walls_table(yaml.safe_load(ROOM), sizes.comments(ROOM))
    assert (
        rows[2]
        == "| kitchen.w1 | 3070 | 200 (по умолч.) | источник (лист, фото) | лист 08, подпись 3070 |"
    )
    assert rows[4] == "| kitchen.w3 | 3070 | 200 (по умолч.) | не указан |  |"
    assert rows[-1].startswith("| bath.w1 | 1500 |")


def test_header_and_openings(tmp_path: Path) -> None:
    assert sizes.header(ROOM) == ["> Источник: source/plan.pdf"]
    rows = sizes.openings_table(yaml.safe_load(ROOM), sizes.comments(ROOM))
    assert rows[2] == "| kitchen_door_1 | kitchen.w3 | door | 100 | 800 |  | текст / со слов |"
