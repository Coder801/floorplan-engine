"""Only the needed sections of analyzer_prompt.md go to the model (automation-plan.md, step 10).

The file stays one file: Claude Code sessions read it whole (CLAUDE.md), and the full selection
gives it back byte for byte. A model task gets the text before the first heading (the role) and
the top-level `# ` sections its task needs, in file order: the same task gets the same text, so
the system prompt stays a stable prefix for prompt caching (ApiBackend marks it with
cache_control; `claude -p` caches the appended system prompt itself).

SECTIONS is the one table of what each section is for; a heading missing from it is an error
(tests/service/test_prompt_sections.py checks the file against the table), so a new section
cannot be dropped silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.intake import INTAKE_FILE
from floorplan_engine.model.plumbing import PLUMBING_FILE
from floorplan_engine.service.analysis import llm_backends
from floorplan_engine.service.analysis.llm_backends import FLOOR_HEATING_PART, SOURCE_DIR
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE

# What the model is asked to do
ANALYSIS = "analysis"  # a full analysis step: the whole model, the plan or electrical
TARGETED = "targeted"  # a targeted step (`stages`): furniture.yaml, the floor_heating section
CHECK = "check"  # the answer check (check_answer.check_prompt)
NOTE = "note"  # the edit by a note (check_answer.note_prompt)
TASKS = frozenset({ANALYSIS, TARGETED, CHECK, NOTE})


@dataclass(frozen=True)
class Need:
    """What a model task needs from the rules: the task, the files it writes, a PDF source."""

    task: str
    files: frozenset[str]
    pdf: bool = False


@dataclass(frozen=True)
class Use:
    """When a section is sent: for these tasks; if files — only when the task writes one of
    them; if pdf — only with a PDF among the sources (its digest is attached)."""

    tasks: frozenset[str]
    files: frozenset[str] = frozenset()
    pdf: bool = False

    def wanted(self, need: Need) -> bool:
        return (
            need.task in self.tasks
            and (not self.files or bool(self.files & need.files))
            and (need.pdf or not self.pdf)
        )


_STEPS = frozenset({ANALYSIS, TARGETED})
_ELECTRICAL = frozenset({ELECTRICAL_FILE, FLOOR_HEATING_PART})
# Heading → when it is sent (any of the uses). room.yaml goes everywhere: every file and every
# edit refers to its rooms, walls, origin and offsets, and it holds the id rules.
SECTIONS: dict[str, tuple[Use, ...]] = {
    "Что ты возвращаешь": (Use(_STEPS),),  # the check and the note describe their own JSON
    "Главные правила": (Use(TASKS),),
    "Выжимка из PDF": (Use(_STEPS, pdf=True),),
    "Черновой план по масштабу": (Use(frozenset({ANALYSIS}), frozenset({ROOM_FILE}), pdf=True),),
    "room.yaml — план": (Use(TASKS),),
    "electrical.yaml — электрика": (Use(TASKS, _ELECTRICAL),),
    "furniture.yaml — мебель": (Use(TASKS, frozenset({FURNITURE_FILE})),),
    "plumbing.yaml — вода и канализация": (Use(TASKS, frozenset({PLUMBING_FILE})),),
    # The check asks a follow-up question: addressees, weights and stages are here
    "intake.yaml — источники, этапы, вопросы": (
        Use(frozenset({ANALYSIS}), frozenset({INTAKE_FILE})),
        Use(frozenset({CHECK})),
    ),
    "Точечный разбор": (Use(frozenset({TARGETED})),),
    "Проверка ответа": (Use(frozenset({CHECK})),),
    "Правка по заметке": (Use(frozenset({NOTE})),),
    "Раунды": (Use(frozenset({ANALYSIS})),),
}


def split(text: str) -> tuple[str, list[tuple[str, str]]]:
    """The text before the first `# ` heading and the sections (heading, text with the heading
    line) in file order; `#` lines inside ``` blocks are not headings."""
    head: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    fenced = False
    for line in text.splitlines(keepends=True):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("# "):
            sections.append((line[2:].strip(), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            head.append(line)
    return "".join(head), [(title, "".join(lines)) for title, lines in sections]


def system_prompt(need: Need, text: str | None = None) -> str:
    """The rules for this task: the role and the sections it needs, in file order. text — the
    rules (analyzer_prompt.md by default). A heading not in SECTIONS raises ValueError."""
    head, sections = split(llm_backends.PROMPT if text is None else text)
    unknown = [title for title, _ in sections if title not in SECTIONS]
    if unknown:
        raise ValueError(f"analyzer_prompt.md: разделов {', '.join(unknown)} нет в SECTIONS")
    chosen = [body for title, body in sections if any(u.wanted(need) for u in SECTIONS[title])]
    return head + "".join(chosen)


def has_pdf(project: Path) -> bool:
    """A PDF among the sources: the backends attach its digest (llm_backends.facts_text)."""
    folder = project / SOURCE_DIR
    return folder.is_dir() and any(p.suffix.lower() == ".pdf" for p in folder.iterdir())
