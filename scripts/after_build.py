"""Build a project and run every check after it in one command, with a summary of a few lines
(docs/automation-plan.md, step 1): so a Claude session neither reads long output nor opens sheet
images when the code already knows all is well.

    uv run python scripts/after_build.py <name> [<name>…] [--db] [--png] [--diff]
    uv run python scripts/after_build.py --all [--db] [--jobs 3]   # all projects (step 4)

In order: `floorplan-engine build projects/<name>`, then in parallel the sheet layout check
(`check_layout.py`), the mounting rules (`check_rules.py`) and, with `--db`, a rebuild of the
project in the local database (`project build <name>`: the viewer on 5173 reads the database, not
out/). With `--png` also sheet PNGs (`render-artifact`), if they do have to be opened.

The full output of each step goes to `projects/<name>/out/debug/after-build/<step>.log` (not in
git). With `--all` (or `--diff`) also the list of `out/` files that differ from git: after a code
change it shows which projects got new sheets and estimates. Projects run in parallel (`--jobs`).
Exit code 1 — a build error, an overflowing sheet, a table on the plan or a rule violation.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

PROJECTS = Path("projects")
LOGS = Path("out") / "debug" / "after-build"


@dataclass(frozen=True)
class Step:
    name: str
    code: int
    output: str


def run(name: str, cmd: Sequence[str], logs: Path) -> Step:
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    output = done.stdout + done.stderr
    logs.mkdir(parents=True, exist_ok=True)
    (logs / f"{name}.log").write_text(output, encoding="utf-8")
    return Step(name, done.returncode, output)


def build_summary(step: Step) -> list[str]:
    """Build summary: the "OK/errors" line, stages and errors; warnings only as a count."""
    lines = step.output.splitlines()
    verdict = [ln for ln in lines if re.match(r"^(OK: |Ошибок: )", ln)]
    errors = [ln for ln in lines if ln.startswith("[ошибка]")]
    stages: list[str] = []
    if "Этапы:" in lines:
        for ln in lines[lines.index("Этапы:") + 1 :]:
            if not ln.startswith("  ") or ln.strip().startswith(("projects/", "/")):
                break
            stages.append(ln)
    out = verdict or (
        [f"сборка: код {step.code}"] if step.code else ["сборка: без итоговой строки"]
    )
    return out + errors + (["Этапы:", *stages] if stages else [])


def layout_summary(step: Step) -> list[str]:
    """Sheet layout: only sheets that are not "ok", otherwise one line."""
    lines = [ln for ln in step.output.splitlines() if ln.strip()]
    sheets = [ln for ln in lines if " — " in ln]
    bad = [ln for ln in sheets if not ln.endswith("— ok")]
    if step.code and not bad:
        return [f"листы: код {step.code}", *lines[-5:]]
    if bad:
        return ["листы:", *(f"  {ln}" for ln in bad)]
    return [f"листы: {len(sheets)}, все ok"]


def rules_summary(step: Step) -> list[str]:
    """Mounting rules: check_rules output as is; it is already short (one violation per line)."""
    lines = [ln for ln in step.output.splitlines() if ln.strip()]
    if step.code and not any("нарушен" in ln or ln.startswith("  [") for ln in lines):
        return [f"правила: код {step.code}", *lines[-5:]]
    return [
        "правила: " + lines[0].split(": ", 1)[-1] if lines else "правила: нет вывода",
        *lines[1:],
    ]


def tail_summary(label: str, step: Step) -> list[str]:
    if step.code == 0:
        return [f"{label}: ok"]
    return [f"{label}: код {step.code}", *step.output.strip().splitlines()[-5:]]


def out_changes(name: str) -> list[str]:
    """The project's out/ files that differ from git: what the build changed or is uncommitted."""
    done = subprocess.run(
        ["git", "status", "--porcelain", "--", str(PROJECTS / name / "out")],
        capture_output=True,
        text=True,
        check=False,
    )
    prefix = f"{PROJECTS / name / 'out'}/"
    return [ln[3:].removeprefix(prefix) for ln in done.stdout.splitlines() if ln.strip()]


def changes_summary(files: Sequence[str]) -> list[str]:
    if not files:
        return ["out/: как в git"]
    shown = ", ".join(files[:8]) + (f" и ещё {len(files) - 8}" if len(files) > 8 else "")
    return [f"out/ отличается от git ({len(files)}): {shown}"]


def check(name: str, db: bool, png: bool, diff: bool = False) -> tuple[bool, list[str]]:
    """Build and check one project; the summary as lines (main prints them: projects run in
    parallel, so their output does not interleave)."""
    project = PROJECTS / name
    logs = project / LOGS
    cli = ["uv", "run", "floorplan-engine"]
    py = ["uv", "run", "python"]
    out = [f"== {name}"]
    build = run("build", [*cli, "build", str(project)], logs)
    out += build_summary(build)
    if build.code:
        out.append(f"сборка упала — полный вывод: {logs / 'build.log'}")
        return False, out

    jobs = {
        "layout": [*py, "scripts/check_layout.py", name],
        "rules": [*py, "scripts/check_rules.py", name],
    }
    if db:
        jobs["db"] = [*cli, "project", "build", name]
    if png:
        jobs["png"] = [*cli, "render-artifact", str(project)]
    with ThreadPoolExecutor(len(jobs)) as pool:
        done = dict(
            zip(jobs, pool.map(lambda kv: run(kv[0], kv[1], logs), jobs.items()), strict=True)
        )

    out += layout_summary(done["layout"])
    out += rules_summary(done["rules"])
    if "db" in done:
        out += tail_summary("база", done["db"])
    if "png" in done:
        out += tail_summary(f"PNG ({project / 'out' / 'artifact'})", done["png"])
    if diff:
        out += changes_summary(out_changes(name))
    out.append(f"логи: {logs}")
    return all(s.code == 0 for s in done.values()), out


def all_projects() -> list[str]:
    return sorted(p.name for p in PROJECTS.iterdir() if (p / "room.yaml").is_file())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сборка и проверки проекта, короткий итог")
    parser.add_argument("names", nargs="*", help="Папки в projects/")
    parser.add_argument("--all", action="store_true", help="Все проекты папки projects/")
    parser.add_argument("--db", action="store_true", help="Пересобрать проект в локальной базе")
    parser.add_argument("--png", action="store_true", help="Ещё PNG листов (render-artifact)")
    parser.add_argument(
        "--diff", action="store_true", help="Какие файлы out/ отличаются от git (с --all — всегда)"
    )
    parser.add_argument("--jobs", type=int, default=3, help="Проектов одновременно (по умолч. 3)")
    args = parser.parse_args(argv)
    if not PROJECTS.is_dir():
        print("нет папки projects/ — запускайте из корня репозитория")
        return 2
    names = all_projects() if args.all else args.names
    if not names:
        parser.error("нужно имя проекта или --all")
    missing = [n for n in names if not (PROJECTS / n / "room.yaml").is_file()]
    if missing:
        print(f"нет проекта: {', '.join(missing)} (нужен projects/<имя>/room.yaml)")
        return 2
    diff = args.diff or args.all
    with ThreadPoolExecutor(max(1, min(args.jobs, len(names)))) as pool:
        results = list(pool.map(lambda n: check(n, args.db, args.png, diff), names))
    for _, lines in results:
        print("\n".join(lines))
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
