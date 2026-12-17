"""LLM backends of the analyzer and the answer check: one interface, two ways to reach Claude.

- `ClaudeCodeBackend`: `claude -p` on a Claude subscription (development, tests). The model
  reads the sources itself with the Read tool from the project folder.
- `ApiBackend`: the Anthropic API with a key (`ANTHROPIC_API_KEY`), for the product. Sources
  are sent in the request as documents (PDF) and images.

Both backends attach the `pdf_facts` digest to every PDF: scale, dimensions, chains and labels
with coordinates. Code computes it, the model is left with the meaning. A backend answers with
the envelope of its `schema` (structured output) and the call's `Usage`.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

if TYPE_CHECKING:
    from anthropic.types.beta import BetaOutputConfigParam

from floorplan_engine.service.analysis.analyzer import MODEL_FILES
from floorplan_engine.service.analysis.pdf_facts import describe
from floorplan_engine.service.facts.source import CAD_PENDING, is_cad

# The floor_heating section of electrical.yaml as a file of its own in a targeted answer
FLOOR_HEATING_PART = "floor_heating.yaml"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"  # measured 2026-10-20: almost as good as high, faster and cheaper
SOURCE_DIR = "source"
PROMPT = (Path(__file__).parent / "analyzer_prompt.md").read_text(encoding="utf-8")

# $ per 1M tokens: input, output, cache read, cache write (5 min, ×1.25 of input)
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.5),
}

ENVELOPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": [*MODEL_FILES, FLOOR_HEATING_PART]},
                    "content": {"type": "string"},
                },
                "required": ["name", "content"],
                "additionalProperties": False,
            },
        },
        "resolved": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["files", "resolved", "summary"],
    "additionalProperties": False,
}

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
IMAGE_TYPES |= {".webp": "image/webp", ".gif": "image/gif"}
MAX_REQUEST_BYTES = 30 * 1024 * 1024  # API request limit is 32 MB, base64 inflates by 4/3


class AnalyzerError(RuntimeError):
    pass


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None  # None means the model's price is not in PRICES
    seconds: float = 0.0

    def priced(self) -> Usage:
        if self.cost_usd is None and self.model in PRICES:
            p_in, p_out, p_read, p_write = PRICES[self.model]
            self.cost_usd = (
                self.input_tokens * p_in
                + self.output_tokens * p_out
                + self.cache_read_tokens * p_read
                + self.cache_write_tokens * p_write
            ) / 1_000_000
        return self


@dataclass
class Reply:
    envelope: dict[str, Any]
    usage: Usage


class Backend(Protocol):
    name: str

    def start(self, project: Path, prompt: str) -> Reply:
        """First message of a round: sources + context."""
        ...

    def follow_up(self, project: Path, prompt: str) -> Reply:
        """Continuation of the same conversation: validation errors."""
        ...


def _is_pdf(path: Path) -> bool:
    return path.suffix.lower() == ".pdf"


def facts_text(path: Path, name: str) -> str:
    return f"Выжимка из {name} (посчитана кодом по векторам PDF):\n\n{describe(path, name)}"


# --- Backend: claude -p (subscription) ---------------------------------------


@dataclass
class ClaudeCodeBackend:
    """`claude -p` in the project folder. The API key is removed from the environment so the
    subscription is used.
    """

    model: str = DEFAULT_MODEL
    effort: str = DEFAULT_EFFORT
    max_budget_usd: float = 10.0
    timeout_s: float = 30 * 60
    name: str = "claude-code"
    # The JSON the model answers with; the answer check (check_answer.py) has its own
    schema: dict[str, Any] = field(default_factory=lambda: ENVELOPE_SCHEMA)
    sources: bool = True  # the first message lists source/ and its PDF digests
    # The system prompt: the analyzer's rules by default; the chat assistant has its own
    system: str = PROMPT
    _session: str | None = field(default=None, repr=False)
    _spent: float = field(default=0.0, repr=False)  # session total_cost_usd at the previous call

    def _run(self, project: Path, prompt: str, resume: str | None) -> Reply:
        exe = shutil.which("claude")
        if exe is None:
            raise AnalyzerError("не найден claude (Claude Code CLI) — установите и войдите")
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as fh:
            fh.write(self.system)
        prompt_file = Path(fh.name)
        cmd = [
            exe,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(self.schema),
            "--model",
            self.model,
            *(["--effort", self.effort] if self.effort else []),
            "--append-system-prompt-file",
            str(prompt_file),
            # The model only reads the sources; writing files and running commands is not allowed
            "--allowedTools",
            "Read",
            "--permission-mode",
            "dontAsk",
            "--max-budget-usd",
            str(self.max_budget_usd),
        ]
        if resume:
            cmd += ["--resume", resume]
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        started = time.monotonic()
        try:
            done = subprocess.run(
                cmd,
                cwd=project,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                check=False,
            )
        finally:
            prompt_file.unlink(missing_ok=True)
        seconds = time.monotonic() - started
        try:
            data: dict[str, Any] = json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            raise AnalyzerError(
                f"claude -p вернул не JSON (код {done.returncode}): {done.stderr[-500:]}"
            ) from exc
        if data.get("is_error") or "structured_output" not in data:
            raise AnalyzerError(f"claude -p: {data.get('result') or data.get('subtype')}")
        self._session = data.get("session_id")
        # With --resume, total_cost_usd is the running session total, not the price of this call
        total = data.get("total_cost_usd")
        cost = None if total is None else total - self._spent
        self._spent = total if total is not None else self._spent
        u = data.get("usage") or {}
        usage = Usage(
            model=self.model,
            input_tokens=int(u.get("input_tokens", 0)),
            output_tokens=int(u.get("output_tokens", 0)),
            cache_read_tokens=int(u.get("cache_read_input_tokens", 0)),
            cache_write_tokens=int(u.get("cache_creation_input_tokens", 0)),
            cost_usd=cost,
            seconds=seconds,
        )
        return Reply(data["structured_output"], usage)

    def start(self, project: Path, prompt: str) -> Reply:
        if not self.sources:
            return self._run(project, prompt, None)
        sources = (
            sorted((project / SOURCE_DIR).glob("*")) if (project / SOURCE_DIR).exists() else []
        )
        names = [p.relative_to(project).as_posix() for p in sources]
        listing = "\n".join(f"- {n}" for n in names)
        facts = [facts_text(p, n) for p, n in zip(sources, names, strict=True) if _is_pdf(p)]
        full = (
            f"Источники проекта (прочитай каждый инструментом Read):\n{listing or '- нет'}\n\n"
            + "".join(f"{f}\n" for f in facts)
            + prompt
        )
        return self._run(project, full, None)

    def follow_up(self, project: Path, prompt: str) -> Reply:
        return self._run(project, prompt, self._session)


# --- Backend: Anthropic API (key) ---------------------------------------------


@dataclass
class ApiBackend:
    """Anthropic API: sources go in the request as documents and images."""

    model: str = DEFAULT_MODEL
    effort: str = DEFAULT_EFFORT
    max_tokens: int = 64000
    name: str = "api"
    schema: dict[str, Any] = field(default_factory=lambda: ENVELOPE_SCHEMA)
    sources: bool = True  # the first message holds source/ as documents and images
    system: str = PROMPT  # as in ClaudeCodeBackend
    _messages: list[dict[str, Any]] = field(default_factory=list, repr=False)

    @staticmethod
    def source_blocks(project: Path) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        total = 0
        folder = project / SOURCE_DIR
        for path in sorted(folder.glob("*")) if folder.exists() else []:
            suffix = path.suffix.lower()
            name = path.relative_to(project).as_posix()
            if suffix == ".pdf":
                kind, media = "document", "application/pdf"
            elif suffix in IMAGE_TYPES:
                kind, media = "image", IMAGE_TYPES[suffix]
            else:
                why = f"{CAD_PENDING} (правило 7)" if is_cad(path) else f"формат {suffix}"
                blocks.append({"type": "text", "text": f"Файл {name} не читается: {why}."})
                continue
            data = path.read_bytes()
            total += len(data)
            if total > MAX_REQUEST_BYTES:
                raise AnalyzerError(
                    f"источники больше {MAX_REQUEST_BYTES // 2**20} МБ — разбейте или сожмите"
                )
            blocks.append({"type": "text", "text": f"Файл {name}:"})
            source = {
                "type": "base64",
                "media_type": media,
                "data": base64.b64encode(data).decode(),
            }
            blocks.append({"type": kind, "source": source})
            if kind == "document":
                blocks.append({"type": "text", "text": facts_text(path, name)})
        return blocks

    def _call(self) -> Reply:
        import anthropic  # a service group dependency, needed only by this backend

        client = anthropic.Anthropic()
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": self.schema}}
        if self.effort:  # not every model takes effort: an empty one is not sent
            output_config["effort"] = self.effort
        started = time.monotonic()
        with client.beta.messages.stream(
            model=self.model,
            max_tokens=self.max_tokens,
            # A classifier refusal is retried on the recommended model, not treated as an empty
            # answer
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            output_config=cast("BetaOutputConfigParam", output_config),
            messages=self._messages,  # type: ignore[arg-type]
        ) as stream:
            message = stream.get_final_message()
        if message.stop_reason == "refusal":
            raise AnalyzerError("модель отказалась обрабатывать источники")
        if message.stop_reason == "max_tokens":
            raise AnalyzerError(f"ответ не уместился в max_tokens={self.max_tokens}")
        text = next(b.text for b in message.content if b.type == "text")
        self._messages.append({"role": "assistant", "content": message.content})
        u = message.usage
        usage = Usage(
            model=message.model,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            seconds=time.monotonic() - started,
        ).priced()
        envelope: dict[str, Any] = json.loads(text)
        return Reply(envelope, usage)

    def start(self, project: Path, prompt: str) -> Reply:
        blocks = self.source_blocks(project) if self.sources else []
        content = [*blocks, {"type": "text", "text": prompt}]
        self._messages = [{"role": "user", "content": content}]
        return self._call()

    def follow_up(self, project: Path, prompt: str) -> Reply:
        self._messages.append({"role": "user", "content": prompt})
        return self._call()
