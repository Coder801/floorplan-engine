"""The analysis cache (docs/automation-plan.md, step 8): a step whose inputs hash the same as at
its last successful run makes no model call.

The key of a step hashes everything the model would get and how it would answer: the system
prompt (the rules of the step, prompt_sections), the step context (llm_analyzer.step_context:
its task, the current model files, the text answers it is shown, the validation errors — the
round prompt without the round number), answers.yaml, the names and bytes of the files in
source/ (not the hidden ones), the backend (name, model, effort), the envelope schema and the
code that makes the PDF digest (service/facts and pdf_facts.py: the backends attach it to every
PDF).

A step that ended without errors stores an entry in CACHE_FILE in the project folder (next to
usage.jsonl): `in` — its key before the call, `out` — the key at the state the analysis left, the
files it changed as they were after it (with answers.yaml: the text answers it resolved) and its
summary. Next time:

- key == in — the same inputs as then: the stored files are written back, no call;
- key == out — nothing changed since that analysis: the model is as it left it, no call;
- otherwise the model is called and a successful run replaces the entry.

A damaged or foreign cache file counts as empty. `LlmAnalyzer(cache=False)` (`analyze
--no-cache`) neither reads nor writes it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

from floorplan_engine.model.intake import ANSWERS_FILE
from floorplan_engine.service.analysis import pdf_facts
from floorplan_engine.service.analysis.llm_backends import (
    ENVELOPE_SCHEMA,
    SOURCE_DIR,
    Backend,
    Prompted,
)

CACHE_FILE = "analysis-cache.json"
VERSION = 1  # the layout of the file and the key; a change empties every cache


@dataclass
class Entry:
    key_in: str
    key_out: str
    # The files the step changed, as after it: its own (floor_heating — in electrical.yaml) and
    # answers.yaml with the text answers it resolved
    files: dict[str, str]
    summary: str = ""


def backend_id(backend: Backend) -> str:
    """Who answers: the backend and, for the real ones, the model and effort."""
    if isinstance(backend, Prompted):
        return f"{backend.name}:{backend.model}:{backend.effort}"
    return backend.name


@cache
def _code_digest() -> str:
    """The code that shapes the model's input besides the prompt: the PDF digest and the
    envelope schema."""
    h = hashlib.sha256(json.dumps(ENVELOPE_SCHEMA, sort_keys=True).encode())
    facts = Path(pdf_facts.__file__).parent.parent / "facts"
    for path in [Path(pdf_facts.__file__), *sorted(facts.glob("*.py"))]:
        h.update(path.name.encode() + b"\0" + path.read_bytes())
    return h.hexdigest()


def step_key(project: Path, backend: str, system: str, context: str) -> str:
    h = hashlib.sha256(f"v{VERSION}\0{_code_digest()}\0{backend}\0".encode())
    for part in (system, context):
        h.update(part.encode() + b"\0")
    answers = project / ANSWERS_FILE
    h.update(answers.read_bytes() if answers.is_file() else b"-")
    folder = project / SOURCE_DIR
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.is_file() and not path.name.startswith("."):  # .DS_Store is no input
            h.update(
                b"\0" + path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
            )
    return h.hexdigest()


def load(project: Path) -> dict[str, Entry]:
    try:
        data = json.loads((project / CACHE_FILE).read_text("utf-8"))
        if data.get("version") != VERSION:
            return {}
        return {step: Entry(**raw) for step, raw in data["steps"].items()}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def save(project: Path, entries: dict[str, Entry]) -> None:
    data: dict[str, Any] = {
        "version": VERSION,
        "steps": {step: asdict(e) for step, e in sorted(entries.items())},
    }
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    (project / CACHE_FILE).write_text(text, encoding="utf-8")
