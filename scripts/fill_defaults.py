"""Допущения кодом для YAML, написанного сессией вручную (docs/automation-plan.md, шаг 9): то же,
что анализатор делает после ответа модели (`service/analysis/defaults.py`) — типовые высоты
розеток, выключателей и щита с `# допущение`, высота точки рамки по соседу и вопросы кода
`typical_…` в `intake.yaml` (высоты, материал стен, слаботочный щит, врезка в стояк).

    uv run python scripts/fill_defaults.py projects/<имя> [--write]

Без `--write` только печатает, что добавил бы (файлы не меняются). Значения из источника не
перезаписываются; повторный запуск ничего не меняет. Код выхода 0.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from floorplan_engine.service.analysis.defaults import fill_project


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Типовые значения и вопросы-допущения кодом")
    parser.add_argument("project", type=Path, help="папка проекта, projects/<имя>")
    parser.add_argument(
        "--write", action="store_true", help="записать (без него — только показать)"
    )
    args = parser.parse_args(argv)
    project: Path = args.project
    if not project.is_dir():
        print(f"нет папки {project}", file=sys.stderr)
        return 2
    filled = fill_project(project, write=args.write)
    if not filled.changes:
        print(f"{project}: добавлять нечего")
        return 0
    verb = "добавлено" if args.write else "добавил бы (--write — записать)"
    print(f"{project}: {verb}")
    for line in filled.changes:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
