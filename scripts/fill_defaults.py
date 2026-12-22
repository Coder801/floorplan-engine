"""Assumptions by code for YAML a session wrote by hand (docs/automation-plan.md, step 9): the same
the analyzer does after the model's reply (`service/analysis/defaults.py`) — typical heights of
sockets, switches and the panel marked `# допущение`, the height of a frame point from its
neighbour and the code questions `typical_…` in `intake.yaml` (heights, wall material,
low-voltage panel, riser tie-in).

    uv run python scripts/fill_defaults.py projects/<name> [--write]

Without `--write` it only prints what it would add (files are unchanged). Values from a source are
never overwritten; a second run changes nothing. Exit code 0.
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
