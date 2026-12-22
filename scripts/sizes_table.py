"""The tables before generation (CLAUDE.md, rule 2) by code, not by the session's hands
(docs/automation-plan.md, step 2): "wall → length → source", openings and the open `intake.yaml`
questions with their weight. Markdown to the console.

    uv run python scripts/sizes_table.py <name> [--all-questions]

The source of a size comes from the comment on its `room.yaml` line (the analyzer and the session
write them: `# лист 08, подпись 3070`, `# допущение`, `# PDF, масштаб`, `# расчёт 7245 − 5462`,
`# со слов заказчика`). No comment — "не указан".
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import yaml

PROJECTS = Path("projects")

# An element line in flow style: `- { id: w1, length: 1220 }   # comment`
ITEM = re.compile(r"^\s*-\s*\{\s*id:\s*([\w.-]+)[^}]*\}\s*(?:#\s*(.*))?$")
# A room line: `  - id: bath` (its elements are indented deeper)
ROOM = re.compile(r"^(\s*)-\s*id:\s*([\w.-]+)\s*(?:#.*)?$")

# Order matters: the first match wins
SOURCES: tuple[tuple[str, str], ...] = (
    (r"допущен", "допущение"),
    (r"масштаб", "PDF по масштабу (допущение)"),
    (r"со слов|заказчик|клиент|текст", "текст / со слов"),
    (r"расч[её]т|\d\s+[−–]\s+\d", "расчёт"),
    (r"лист|подпись|pdf|чертеж|чертёж|фото|обмер", "источник (лист, фото)"),
)


def source_kind(comment: str | None) -> str:
    if not comment:
        return "не указан"
    low = comment.lower()
    for pattern, kind in SOURCES:
        if re.search(pattern, low, re.IGNORECASE):
            return kind
    return "комментарий"


def comments(text: str) -> dict[tuple[str, str], str]:
    """Element comments by (room, id): walls and openings in flow style."""
    found: dict[tuple[str, str], str] = {}
    room: str | None = None
    room_indent = -1
    for line in text.splitlines():
        if (m := ROOM.match(line)) and (room is None or len(m.group(1)) <= room_indent):
            room, room_indent = m.group(2), len(m.group(1))
            continue
        if room is not None and (m := ITEM.match(line)) and m.group(2):
            found[(room, m.group(1))] = m.group(2).strip()
    return found


def _cell(value: Any) -> str:
    return "" if value is None else str(value).replace("|", "\\|")


def table(head: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


def walls_table(data: dict[str, Any], notes: dict[tuple[str, str], str]) -> list[str]:
    default = data.get("default_wall_thickness")
    rows = []
    for room in data.get("rooms") or []:
        for wall in room.get("walls") or []:
            note = notes.get((room["id"], wall["id"]))
            rows.append(
                (
                    f"{room['id']}.{wall['id']}",
                    wall.get("length"),
                    wall.get("thickness", f"{default} (по умолч.)" if default else ""),
                    source_kind(note),
                    note or "",
                )
            )
    return table(("Стена", "Длина, мм", "Толщина", "Источник", "Комментарий"), rows)


def openings_table(data: dict[str, Any], notes: dict[tuple[str, str], str]) -> list[str]:
    rows = []
    for room in data.get("rooms") or []:
        for op in room.get("openings") or []:
            note = notes.get((room["id"], op["id"]))
            rows.append(
                (
                    op["id"],
                    f"{room['id']}.{op.get('wall')}",
                    op.get("type"),
                    op.get("offset"),
                    op.get("width"),
                    op.get("height", ""),
                    source_kind(note),
                )
            )
    return table(("Проём", "Стена", "Тип", "Отступ", "Ширина", "Высота", "Источник"), rows)


def questions_table(project: Path, all_questions: bool) -> list[str]:
    from floorplan_engine.pipeline import assess_project
    from floorplan_engine.validation.assess import OPEN_STATES, WEIGHTS, severity

    report = assess_project(project).report
    rows = []
    for q in report.questions:
        state = report.question_states.get(q.id, "open")
        if not all_questions and state not in OPEN_STATES:
            continue
        level = severity(q)
        rows.append((q.id, q.stage.value, level.value, WEIGHTS[level], state, q.audience, q.text))
    order = {"critical": 0, "major": 1, "minor": 2}
    rows.sort(key=lambda r: (order.get(str(r[2]), 3), r[1], r[0]))
    return table(("Вопрос", "Этап", "Важность", "Вес", "Состояние", "Кому", "Текст"), rows)


def header(text: str) -> list[str]:
    """The comment at the top of the file — the common source for lines without their own."""
    lines = []
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        lines.append("> " + line.lstrip("# ").rstrip())
    return lines


def render(project: Path, all_questions: bool = False) -> str:
    text = (project / "room.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    notes = comments(text)
    top = header(text)
    parts = [f"## {project.name}: стены", *([*top, ""] if top else [])]
    parts += [*walls_table(data, notes), "", "## Проёмы"]
    parts += openings_table(data, notes)
    if (project / "intake.yaml").is_file():
        title = "Вопросы" if all_questions else "Открытые вопросы"
        parts += ["", f"## {title}", *questions_table(project, all_questions)]
    return "\n".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Таблицы стен, проёмов и вопросов проекта")
    parser.add_argument("names", nargs="+", help="Папки в projects/")
    parser.add_argument("--all-questions", action="store_true", help="И закрытые вопросы")
    args = parser.parse_args(argv)
    for name in args.names:
        project = PROJECTS / name
        if not (project / "room.yaml").is_file():
            print(f"нет проекта: {name} (нужен projects/{name}/room.yaml)")
            return 2
        print(render(project, args.all_questions))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
