"""LLM analyzer: project sources → intake.yaml and stage YAML through Claude.

The model is reached by a backend (llm_backends.py): `claude -p` on a subscription or the
Anthropic API by key; both attach the `pdf_facts` digest to every PDF.

Analysis runs in one step or two: the plan, then electrical with another (cheaper) model; the
second step gets the finished room.yaml and writes only electrical.yaml and its stage questions.
A targeted analysis (`stages`, decision 2026-11-15) runs one step over the finished model and
returns only furniture.yaml and the `floor_heating` section: the section comes as the pseudo-file
FLOOR_HEATING_PART and is put into electrical.yaml in place (sections.replace_section), the
rest of that file and its comments stay; the other files are not written. That step sees no
text answers and marks none resolved (an answer about another file would be lost), and gets
only the errors of its own files and of the floor_heating section (step_errors).

The model answers with an envelope (structured output): full texts of the model files, ids of
handled text answers and a short summary. Before the check, the code adds what a fixed rule
sets when the source is silent (defaults: typical heights, the `typical_…` questions); not in a
targeted step. The core validates the YAML; validation errors go
back to the model in the same conversation, at most FIX_ATTEMPTS times. Every call is logged
in the project's usage.jsonl: tokens, cost, duration.

Each step gets only its sections of the rules (Step.system, prompt_sections). A step whose
inputs are those of its last successful run makes no call (analysis_cache): the stored files are
written back, or nothing is done when nothing changed since; `cache=False` always calls.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.intake import ANSWERS_FILE, INTAKE_FILE, Answers, TextAnswer
from floorplan_engine.model.plumbing import PLUMBING_ENABLED, PLUMBING_FILE
from floorplan_engine.service.analysis import analysis_cache, defaults, prompt_sections
from floorplan_engine.service.analysis.analyzer import (
    MODEL_FILES,
    AnalysisResult,
    Analyzer,
    ManualAnalyzer,
)
from floorplan_engine.service.analysis.llm_backends import (
    DEFAULT_EFFORT,
    DEFAULT_MODEL,
    FLOOR_HEATING_PART,
    AnalyzerError,
    ApiBackend,
    Backend,
    ClaudeCodeBackend,
    Prompted,
    Usage,
)
from floorplan_engine.service.analysis.sections import replace_section
from floorplan_engine.validation.answers_file import dump_answers
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE, Issue
from floorplan_engine.validation.validate import validate_project

FLOOR_HEATING_KEY = "floor_heating"
FIX_ATTEMPTS = 2
USAGE_FILE = "usage.jsonl"
# The summaries of the steps the cache answered (analysis_cache)
UNCHANGED = "Модель не вызывалась: источники, ответы и модель те же, что после прошлого разбора."
FROM_CACHE = "Из кеша (те же источники, ответы и модель, что в прошлый раз):"


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def step_context(project: Path, task: str = "", targeted: tuple[str, ...] = ()) -> str:
    """The round prompt after «Раунд N.»: the step task, the current model, text answers and
    validation errors. The cache key (analysis_cache) hashes it: no round number here.

    targeted: the files of a targeted step (`stages`). It gets no text answers (it writes only
    its own files, an answer it took would be lost) and only the errors of its own files and
    sections (step_errors): the rest it cannot fix."""
    parts = []
    if task:
        parts.append(task)
    current = {name: _read(project / name) for name in WRITTEN_FILES}
    if any(current.values()):
        parts.append("Текущая модель:")
        parts += [f"--- {name}\n{text}" for name, text in current.items() if text is not None]
    else:
        parts.append("Модели ещё нет — прочитай источники и напиши её.")
    text_answers = {} if targeted else _pending_text(project)
    if text_answers:
        parts.append("Текстовые ответы проектировщика — разбери и верни их id в resolved:")
        parts += [f"- {qid}: {text}" for qid, text in text_answers.items()]
    issues = list(validate_project(project).errors) if any(current.values()) else []
    if targeted:
        issues = step_errors(issues, targeted)
    if issues:
        parts.append("Ошибки проверки текущей модели — исправь:")
        parts += [f"- {i}" for i in issues]
    return "\n\n".join(parts)


def _answers(project: Path) -> Answers:
    text = _read(project / ANSWERS_FILE)
    return Answers.model_validate(yaml.safe_load(text) or {}) if text else Answers()


def _pending_text(project: Path) -> dict[str, str]:
    return {
        qid: a.text
        for qid, a in _answers(project).answers.items()
        if isinstance(a, TextAnswer) and not a.resolved
    }


def _mark_resolved(project: Path, ids: list[str]) -> None:
    answers = _answers(project)
    changed = False
    for qid in ids:
        answer = answers.answers.get(qid)
        if isinstance(answer, TextAnswer) and not answer.resolved:
            answers.answers[qid] = TextAnswer(text=answer.text, resolved=True)
            changed = True
    if changed:
        (project / ANSWERS_FILE).write_text(dump_answers(answers), encoding="utf-8")


def _apply(
    project: Path, envelope: dict[str, Any], files: tuple[str, ...], targeted: bool = False
) -> list[str]:
    """Write the step's files from the answer; FLOOR_HEATING_PART goes into electrical.yaml in
    place. Returns what was written and why a part was not (messages for the model). A targeted
    step does not mark text answers resolved: it was not shown them."""
    written = []
    for f in envelope.get("files", []):
        if f["name"] == FLOOR_HEATING_PART and FLOOR_HEATING_PART in files:
            path = project / ELECTRICAL_FILE
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            merged = replace_section(text, FLOOR_HEATING_KEY, f["content"])
            if merged is None:
                written.append(f"!{FLOOR_HEATING_PART}")
                continue
            path.write_text(merged, encoding="utf-8")
            written.append(FLOOR_HEATING_PART)
        elif f["name"] in files:
            (project / f["name"]).write_text(f["content"], encoding="utf-8")
            written.append(f["name"])
    if not targeted:
        _mark_resolved(project, list(envelope.get("resolved", [])))
    return written


def _in_section(path: str) -> bool:
    return path == FLOOR_HEATING_KEY or path.startswith(f"{FLOOR_HEATING_KEY}[")


def step_errors(errors: list[Issue], files: tuple[str, ...]) -> list[Issue]:
    """Errors the step can fix: in its files; with FLOOR_HEATING_PART — only in the floor_heating
    section of electrical.yaml (heating_rooms and the points are not the step's: it does not
    write them)."""
    return [
        e
        for e in errors
        if e.file in files
        or (FLOOR_HEATING_PART in files and e.file == ELECTRICAL_FILE and _in_section(e.path))
    ]


def _model_errors(project: Path, files: tuple[str, ...]) -> list[Issue]:
    return step_errors(validate_project(project).errors, files)


def _log(project: Path, round_no: int, backend: str, attempt: int, usage: Usage) -> None:
    record = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "round": round_no,
        "attempt": attempt,
        "backend": backend,
        "model": usage.model,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_write_tokens": usage.cache_write_tokens,
        "cost_usd": usage.cost_usd,
        "seconds": round(usage.seconds, 1),
    }
    with (project / USAGE_FILE).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


@dataclass(frozen=True)
class Step:
    files: tuple[str, ...]  # files the step writes; the rest of the answer is dropped
    task: str  # step task in the round prompt; empty means the whole model
    make_backend: Callable[[], Backend]
    # A targeted step (`stages`): no intake.yaml, no text answers, only its own errors
    targeted: bool = False

    @property
    def needs_intake(self) -> bool:
        """The answer must hold intake.yaml (not in a targeted step)."""
        return not self.targeted

    @property
    def key(self) -> str:
        """The step in the analysis cache: by the files it writes."""
        return ",".join(self.files)

    def system(self, project: Path) -> str:
        """The rules this step needs (prompt_sections): the sections of the files it writes."""
        task = prompt_sections.TARGETED if self.targeted else prompt_sections.ANALYSIS
        need = prompt_sections.Need(task, frozenset(self.files), prompt_sections.has_pdf(project))
        return prompt_sections.system_prompt(need)


# Plumbing switched off (model/plumbing.PLUMBING_ENABLED): the analyzer neither writes nor reads
# plumbing.yaml, and its rules are not sent (prompt_sections: by the files of the step)
_PLUMBING = (PLUMBING_FILE,) if PLUMBING_ENABLED else ()
WRITTEN_FILES = tuple(f for f in MODEL_FILES if f != PLUMBING_FILE or PLUMBING_ENABLED)
PLAN_FILES = (INTAKE_FILE, ROOM_FILE)
ELECTRICAL_FILES = (INTAKE_FILE, ELECTRICAL_FILE, *_PLUMBING, FURNITURE_FILE)
# Targeted analysis (`stages`): what each stage writes
STAGE_PARTS = {"furniture": FURNITURE_FILE, "floor_heating": FLOOR_HEATING_PART}
PLAN_TASK = (
    "Этот шаг — только план: пиши intake.yaml и room.yaml. Электрику и сантехнику напишет "
    "следующий шаг, поэтому electrical.yaml и plumbing.yaml не пиши, вопросов и записей этапов "
    "electrical и plumbing в intake.yaml не добавляй, текстовые ответы про них не разбирай."
)
ELECTRICAL_TASK = (
    (
        "Этот шаг — электрика и сантехника. План уже готов (room.yaml ниже) — не меняй его, "
        "ссылайся на его комнаты и стены. Пиши electrical.yaml, plumbing.yaml (если в "
        "источниках есть приборы или стояки), furniture.yaml (если в источниках есть план "
        "мебели) и intake.yaml: сохрани все источники, этапы и вопросы из текущего intake.yaml и "
        "добавь этапы electrical, plumbing и furniture и их вопросы; id вопросов продолжай после "
        "последнего."
    )
    if PLUMBING_ENABLED
    else (
        "Этот шаг — электрика. План уже готов (room.yaml ниже) — не меняй его, ссылайся на его "
        "комнаты и стены. Пиши electrical.yaml, furniture.yaml (если в источниках есть план "
        "мебели) и intake.yaml: сохрани все источники, этапы и вопросы из текущего intake.yaml "
        "и добавь этапы electrical и furniture и их вопросы; id вопросов продолжай после "
        "последнего. Сантехника пока выключена: plumbing.yaml не пиши, этап plumbing и вопросы "
        "по нему не добавляй."
    )
)


def stages_task(stages: tuple[str, ...]) -> str:
    """The task of a targeted step: only the given stages, the model stays as it is."""
    parts = []
    if "furniture" in stages:
        parts.append(
            f"{FURNITURE_FILE} целиком — мебель с плана мебели дизайна (раздел «Мебель» правил)"
        )
    if "floor_heating" in stages:
        parts.append(
            f"{FLOOR_HEATING_PART} — только раздел floor_heating для electrical.yaml: файл из "
            "одного ключа `floor_heating:` со списком зон (раздел «Тёплый пол» правил); нет "
            "тёплого пола в дизайне — `floor_heating: []`, зоны по регуляторам построит код"
        )
    return (
        "Точечный разбор: модель уже готова (ниже) — не меняй room.yaml, electrical.yaml (кроме "
        "раздела floor_heating), plumbing.yaml и intake.yaml, их в files не возвращай. Верни "
        "только: " + "; ".join(parts) + ". Ссылайся на комнаты, зоны и точки текущей модели. "
        "Текстовые ответы в этом шаге не разбираются: resolved — пустой список."
    )


@dataclass
class LlmAnalyzer:
    reads_sources = True
    # A new backend per analysis step: it holds the conversation state, and projects run in parallel
    make_backend: Callable[[], Backend]
    # A separate electrical model makes the analysis two steps: plan and electrical
    make_electrical: Callable[[], Backend] | None = None
    # Targeted analysis: only these stages (STAGE_PARTS) over the finished model
    stages: tuple[str, ...] = ()
    # Reuse the last result of a step with the same inputs (analysis_cache); False — always call
    cache: bool = True

    def steps(self) -> list[Step]:
        if self.stages:
            files = tuple(STAGE_PARTS[s] for s in self.stages)
            make = self.make_electrical or self.make_backend
            return [Step(files, stages_task(self.stages), make, targeted=True)]
        if self.make_electrical is None:
            return [Step(WRITTEN_FILES, "", self.make_backend)]
        return [
            Step(PLAN_FILES, PLAN_TASK, self.make_backend),
            Step(ELECTRICAL_FILES, ELECTRICAL_TASK, self.make_electrical),
        ]

    def analyze(self, project: Path, round_no: int) -> AnalysisResult:
        if self.stages and not (project / ROOM_FILE).exists():
            raise AnalyzerError(f"точечный разбор — по готовой модели, а {ROOM_FILE} нет")
        if "floor_heating" in self.stages and not (project / ELECTRICAL_FILE).exists():
            raise AnalyzerError(
                f"точечный разбор тёплого пола — по готовой электрике, а {ELECTRICAL_FILE} нет: "
                "сначала полный разбор"
            )
        entries = analysis_cache.load(project) if self.cache else {}
        cost, calls, summaries = 0.0, 0, []
        finished: list[tuple[Step, str, str]] = []  # done or from the cache: step, backend, rules
        for step in self.steps():
            if step.files == ELECTRICAL_FILES and not (project / ROOM_FILE).exists():
                break  # no plan: nothing to attach electrical to
            backend = step.make_backend()
            system = step.system(project)
            if isinstance(backend, Prompted):
                backend.system = system
            who = analysis_cache.backend_id(backend)
            context = step_context(project, step.task, step.files if step.targeted else ())
            key = analysis_cache.step_key(project, who, system, context) if self.cache else ""
            entry = entries.get(step.key)
            if entry is not None and key == entry.key_out:
                summaries += [] if UNCHANGED in summaries else [UNCHANGED]
                finished.append((step, who, system))
                continue
            if entry is not None and key == entry.key_in:
                for name, text in entry.files.items():
                    (project / name).write_text(text, encoding="utf-8")
                summaries.append(f"{FROM_CACHE} {entry.summary}".strip())
                finished.append((step, who, system))
                continue
            step_cost, step_calls, summary, ok = self._step(
                project, round_no, step, backend, f"Раунд {round_no}.\n\n{context}"
            )
            cost, calls = cost + step_cost, calls + step_calls
            summaries.append(summary)
            if self.cache:
                if ok:
                    after = _after(project, step)
                    entries[step.key] = analysis_cache.Entry(key, "", after, summary)
                    finished.append((step, who, system))
                else:  # errors left: nothing to reuse
                    entries.pop(step.key, None)
                analysis_cache.save(project, entries)  # at once: a later step may fail
        if finished:
            # The state this analysis left: the next run with nothing changed makes no call
            for step, who, system in finished:
                context = step_context(project, step.task, step.files if step.targeted else ())
                out = analysis_cache.step_key(project, who, system, context)
                entries[step.key].key_out = out
            analysis_cache.save(project, entries)
        return AnalysisResult(True, " ".join(summaries), cost_usd=cost, calls=calls)

    @staticmethod
    def _step(
        project: Path, round_no: int, step: Step, backend: Backend, prompt: str
    ) -> tuple[float, int, str, bool]:
        """The model's calls of one step: the answer, then fixes of the validation errors.
        Returns the cost, the calls, the summary and whether the step ended without errors."""
        reply = backend.start(project, prompt)
        cost, calls, ok = 0.0, 0, False
        for attempt in range(FIX_ATTEMPTS + 1):
            _log(project, round_no, backend.name, attempt, reply.usage)
            cost += reply.usage.cost_usd or 0.0
            calls += 1
            written = _apply(project, reply.envelope, step.files, step.targeted)
            if not step.targeted:
                # Typical heights and the standard assumption questions — by code (defaults)
                defaults.fill_project(project, step.files)
            refused = [w[1:] for w in written if w.startswith("!")]
            if step.needs_intake and not (project / INTAKE_FILE).exists():
                errors_text = f"нет {INTAKE_FILE} — верни его в files"
            elif refused:
                errors_text = (
                    f"{', '.join(refused)}: нужен YAML из одного ключа {FLOOR_HEATING_KEY}: "
                    "со списком зон — раздел не вписан в electrical.yaml"
                )
            else:
                errors = _model_errors(project, step.files)
                if not errors:
                    ok = True
                    break
                errors_text = "\n".join(f"- {e}" for e in errors)
            if attempt == FIX_ATTEMPTS:
                break  # errors stay in the report, the project goes to needs_model
            reply = backend.follow_up(
                project,
                "Проверка нашла ошибки. Исправь их и верни исправленные файлы целиком:\n"
                + errors_text,
            )
        return cost, calls, str(reply.envelope.get("summary", "")), ok


def _after(project: Path, step: Step) -> dict[str, str]:
    """The files a step changed, as they are after it: its own (the floor_heating section — in
    electrical.yaml) and answers.yaml with the text answers it resolved."""
    names = [ELECTRICAL_FILE if f == FLOOR_HEATING_PART else f for f in step.files]
    if not step.targeted:
        names.append(ANSWERS_FILE)
    return {
        n: (project / n).read_text("utf-8") for n in dict.fromkeys(names) if (project / n).is_file()
    }


def make_analyzer(
    kind: str,
    model: str = DEFAULT_MODEL,
    effort: str = DEFAULT_EFFORT,
    electrical_model: str | None = None,
    stages: tuple[str, ...] = (),
    cache: bool = True,
) -> Analyzer:
    """manual: an operator uploads the model; claude-code: subscription; api: key.

    electrical_model: this model writes electrical in a separate step (for example, Sonnet);
    stages: a targeted analysis of only these stages (STAGE_PARTS) over the finished model;
    cache: False — call the model even with the inputs of the last run (analysis_cache)."""
    unknown = [s for s in stages if s not in STAGE_PARTS]
    if unknown:
        raise ValueError(
            f"точечный разбор — этапы {', '.join(STAGE_PARTS)}, а не {', '.join(unknown)}"
        )
    if kind == "manual":
        if stages:
            raise ValueError("точечный разбор — только LLM-анализатор (claude-code или api)")
        return ManualAnalyzer()
    backends: dict[str, Callable[[str], Backend]] = {
        "claude-code": lambda m: ClaudeCodeBackend(model=m, effort=effort),
        "api": lambda m: ApiBackend(model=m, effort=effort),
    }
    if kind not in backends:
        raise ValueError(f"анализатор: manual | claude-code | api, а не {kind}")
    make = backends[kind]
    split = electrical_model is not None and electrical_model != model
    return LlmAnalyzer(
        lambda: make(model),
        (lambda: make(electrical_model or model)) if split else None,
        tuple(dict.fromkeys(stages)),
        cache,
    )
