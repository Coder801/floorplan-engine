"""Журнал решений docs/decisions.md и ссылки на него.

Запись — `## D-NNN · ГГГГ-ММ-ДД · заголовок`, строки «Решение:» и «Статус:». В документах на
решение ссылаются по номеру («решение D-NNN»), а не по дате: в один день принимают несколько
решений, и по дате их не различить. Ссылка на заменённое решение стоит только рядом с тем, что
его заменило, — иначе читатель примет старое правило за действующее. В коде (Python, TypeScript,
стили, YAML) на решения не ссылаются вовсе: комментарий объясняет код, история — в журнале."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNAL = ROOT / "docs" / "decisions.md"
SCANNED = (
    "CLAUDE.md",
    "README.md",
    "docs",
    "src",
    "scripts",
    "tests",
    "web/src",
    "web/README.md",
    "admin/src",
    "admin/README.md",
    ".claude/agents",
    ".claude/commands",
    ".claude/skills",
)
CODE = {".py", ".ts", ".tsx", ".yaml", ".scss", ".json", ".sh", ".toml"}
SUFFIXES = {".md", *CODE}
HEADING = re.compile(r"^## (D-\d{3}) · (\d{4}-\d{2}-\d{2}) · (\S.*)$", re.M)
STATUS = re.compile(r"^Статус: (действует|отменено|заменено (D-\d{3}))\.?$")
REF = re.compile(r"\bD-\d{3}\b")
BY_DATE = re.compile(
    r"(?:решени[еяюй]|правил[оа]|[Dd]ecisions?(?: of| from| on)?)\s+20\d\d-\d\d-\d\d"
)
IN_CODE = re.compile(r"\bD-\d{3}\b|решени[еяюй]\s+D-|[Dd]ecisions?\s+D-")


@dataclass(frozen=True)
class Entry:
    id: str
    date: str
    body: str

    @property
    def successor(self) -> str | None:
        for line in self.body.splitlines():
            match = STATUS.match(line)
            if match:
                return match.group(2)
        return None


def entries() -> list[Entry]:
    text = JOURNAL.read_text(encoding="utf-8")
    heads = list(HEADING.finditer(text))
    return [
        Entry(h.group(1), h.group(2), text[h.end() : nxt.start() if nxt else len(text)])
        for h, nxt in zip(heads, [*heads[1:], None], strict=True)
    ]


def scanned_files() -> list[Path]:
    found: list[Path] = []
    for name in SCANNED:
        path = ROOT / name
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found += [
                f
                for f in path.rglob("*")
                if f.is_file() and f.suffix in SUFFIXES and "node_modules" not in f.parts
            ]
    return [f for f in sorted(found) if f not in (JOURNAL, Path(__file__).resolve())]


def test_ids_run_in_order_without_gaps() -> None:
    found = entries()
    assert found, f"в {JOURNAL.name} нет записей"
    assert [e.id for e in found] == [f"D-{n:03d}" for n in range(1, len(found) + 1)]
    dates = [e.date for e in found]
    assert dates == sorted(dates), "записи журнала идут по датам: новое решение — в конец"


def test_every_entry_has_decision_and_status() -> None:
    for entry in entries():
        lines = entry.body.splitlines()
        assert any(line.startswith("Решение: ") for line in lines), f"{entry.id}: нет «Решение:»"
        statuses = [line for line in lines if line.startswith("Статус:")]
        assert len(statuses) == 1, f"{entry.id}: нужна одна строка «Статус:»"
        assert STATUS.match(statuses[0]), (
            f"{entry.id}: «{statuses[0]}» — ждём «действует», «отменено» или «заменено D-NNN»"
        )


def test_replacement_is_a_later_entry() -> None:
    ids = {e.id for e in entries()}
    for entry in entries():
        if entry.successor:
            assert entry.successor in ids, f"{entry.id}: заменено несуществующим {entry.successor}"
            assert entry.successor > entry.id, f"{entry.id}: заменить может только более позднее"


def test_references_exist() -> None:
    ids = {e.id for e in entries()}
    missing = [
        f"{f.relative_to(ROOT)}:{n}: {ref}"
        for f in scanned_files()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        for ref in REF.findall(line)
        if ref not in ids
    ]
    assert not missing, "ссылки на решения, которых нет в журнале:\n" + "\n".join(missing)


def test_no_reference_by_date() -> None:
    by_date = [
        f"{f.relative_to(ROOT)}:{n}: {m.group(0)}"
        for f in scanned_files()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        for m in BY_DATE.finditer(line)
    ]
    assert not by_date, (
        "на решение ссылаются по номеру из docs/decisions.md, не по дате:\n" + "\n".join(by_date)
    )


def test_replaced_decision_is_cited_with_its_replacement() -> None:
    successor = {e.id: e.successor for e in entries() if e.successor}
    stale = [
        f"{f.relative_to(ROOT)}:{n}: {ref} заменено {successor[ref]}"
        for f in scanned_files()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        for ref in set(REF.findall(line))
        if ref in successor and successor[ref] not in line
    ]
    assert not stale, "ссылка на заменённое решение без того, что его заменило:\n" + "\n".join(
        sorted(stale)
    )


def test_code_does_not_cite_decisions() -> None:
    cited = [
        f"{f.relative_to(ROOT)}:{n}: {m.group(0)}"
        for f in scanned_files()
        if f.suffix in CODE
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        for m in IN_CODE.finditer(line)
    ]
    assert not cited, (
        "в коде на решения не ссылаются — история выбора в docs/decisions.md:\n" + "\n".join(cited)
    )
