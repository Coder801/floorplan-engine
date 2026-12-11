"""Mounting rules of the finished wiring of projects, checked by code without images
(electrical/wiring_checks.py): routes through walls only through openings and recorded holes,
boxes off foreign lines, no box inside a wet room with a door into a dry room (decision
2026-12-11), internet and TV apart from power, drops from the ceiling (floor) to the
point clear of openings.

    uv run python scripts/check_rules.py                       # every project in projects/
    uv run python scripts/check_rules.py nahirna-16 vavilovykh-11
    uv run python scripts/check_rules.py --neighbours            # and the neighbour variants

Exit code 1 means a violation.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from floorplan_engine.pipeline.rules import check_rules

PROJECTS = Path("projects")


def check(project: Path, neighbours: bool) -> bool:
    ok = True
    for result in check_rules(project, neighbours):
        if result.skipped is not None:
            print(f"{project.name}: пропущен — {result.skipped}")
            continue
        counts = Counter(v.rule for v in result.violations)
        summary = ", ".join(f"{rule} {n}" for rule, n in sorted(counts.items())) or "нарушений нет"
        where = f"{project.name} [{result.variant}]" if result.variant else project.name
        print(f"{where}: линий {result.lines}, коробок {result.boxes} — {summary}")
        for v in result.violations:
            print(f"  [{v.rule}] {v.id}: {v.message}")
        ok = ok and not result.violations
    return ok


if __name__ == "__main__":
    args = sys.argv[1:]
    neighbours = "--neighbours" in args
    names = [a for a in args if a != "--neighbours"] or sorted(
        p.name for p in PROJECTS.iterdir() if (p / "room.yaml").is_file()
    )
    results = [check(PROJECTS / name, neighbours) for name in names]
    sys.exit(0 if all(results) else 1)
