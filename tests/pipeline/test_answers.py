"""drop_panel_backup: the backup written in electrical.yaml goes on a setup reset, the rest of
the file stays byte for byte."""

from __future__ import annotations

import pytest

from floorplan_engine.pipeline.answers import drop_panel_backup

HEAD = "points:\n  - { id: p1, room: r, wall: w1, offset: 100, type: socket }\n"
TAIL = "# Свет\nlights: []\n"


def test_an_empty_block_goes_with_its_comment() -> None:
    text = f"{HEAD}# Щит: без резерва — инвертора нет\npanel:\n  backup: none\n{TAIL}"
    assert drop_panel_backup(text) == HEAD + TAIL


def test_other_panel_keys_and_comments_stay() -> None:
    text = f"{HEAD}# Щит\npanel:\n  backup: none  # заказчик\n  # спрос\n  demand: 0.4\n\n{TAIL}"
    assert drop_panel_backup(text) == f"{HEAD}# Щит\npanel:\n  # спрос\n  demand: 0.4\n\n{TAIL}"


def test_the_last_block_keeps_the_next_keys_comment() -> None:
    text = f"panel:\n  backup: inverter\n\n{TAIL}"
    assert drop_panel_backup(text) == f"\n{TAIL}"


@pytest.mark.parametrize(
    ("line", "left"),
    [
        ("panel: { backup: none, demand: 0.4 }\n", "panel: { demand: 0.4 }\n"),
        ("panel: { demand: 0.4, backup: plug }\n", "panel: { demand: 0.4 }\n"),
        ("panel: { backup: none }\n", ""),
    ],
)
def test_flow_style(line: str, left: str) -> None:
    assert drop_panel_backup(HEAD + line) == HEAD + left


@pytest.mark.parametrize(
    "text",
    [
        HEAD,  # no panel
        f"{HEAD}panel:\n  demand: 0.4\n",  # no backup
        f"{HEAD}panel:\n  inverter:\n    backup: x\n",  # a nested key is not the backup
        "panel: [\n",  # broken YAML: the check reports it
        "",
    ],
)
def test_nothing_to_drop(text: str) -> None:
    assert drop_panel_backup(text) is None
