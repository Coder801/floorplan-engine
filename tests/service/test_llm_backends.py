"""LLM backends (service/analysis/llm_backends.py): the API request blocks and the `claude -p`
command, without calling a model."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from floorplan_engine.service.analysis import llm_backends
from floorplan_engine.service.analysis.llm_backends import (
    AnalyzerError,
    ApiBackend,
    ClaudeCodeBackend,
    Usage,
)

ENVELOPE: dict[str, Any] = {"files": [], "resolved": [], "summary": "готово"}


def _project(tmp_path: Path) -> Path:
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "plan.pdf").write_bytes(b"%PDF-1.4")
    return tmp_path


def test_api_source_blocks(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "source" / "photo.JPG").write_bytes(b"\xff\xd8jpeg")
    (project / "source" / "plan.dwg").write_bytes(b"AC1032")
    blocks = ApiBackend.source_blocks(project)
    kinds = [b["type"] for b in blocks]
    # By name: photo.JPG, plan.dwg (explained in text), plan.pdf and its digest
    assert kinds == ["text", "image", "text", "text", "document", "text"]
    assert blocks[1]["source"]["media_type"] == "image/jpeg"
    assert "plan.dwg не читается: чтение DWG и DXF в разработке" in blocks[2]["text"]
    assert "Выжимка из source/plan.pdf" in blocks[5]["text"]
    assert "PDF не разобран" in blocks[5]["text"]  # not a real PDF in the test


def test_api_rejects_oversized_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path)
    monkeypatch.setattr(llm_backends, "MAX_REQUEST_BYTES", 4)
    with pytest.raises(AnalyzerError, match="источники больше"):
        ApiBackend.source_blocks(project)


def test_claude_code_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path)
    calls: list[dict[str, Any]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"cmd": cmd, **kwargs})
        out = {
            "structured_output": ENVELOPE,
            "session_id": "s-1",
            # Claude Code returns the running session total: 0.42, then 0.60
            "total_cost_usd": 0.42 if len(calls) == 1 else 0.60,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr("shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("subprocess.run", fake_run)
    backend = ClaudeCodeBackend()
    reply = backend.start(project, "контекст")
    assert reply.usage.cost_usd == 0.42 and reply.envelope["summary"] == "готово"
    again = backend.follow_up(project, "исправь")
    assert again.usage.cost_usd == pytest.approx(0.18)  # the call price, not the session total
    first, second = calls
    cmd = first["cmd"]
    assert cmd[:2] == ["/bin/claude", "-p"] and "source/plan.pdf" in cmd[2]
    assert "Выжимка из source/plan.pdf" in cmd[2]
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["required"] == [
        "files",
        "resolved",
        "summary",
    ]
    assert cmd[cmd.index("--allowedTools") + 1] == "Read"
    assert "ANTHROPIC_API_KEY" not in first["env"]  # the subscription is used, not the key
    assert first["cwd"] == project
    assert second["cmd"][-2:] == ["--resume", "s-1"]


def test_claude_code_error_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        out = {"is_error": True, "result": "Not logged in"}
        return subprocess.CompletedProcess(cmd, 1, json.dumps(out), "")

    monkeypatch.setattr("shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("subprocess.run", fake_run)
    with pytest.raises(AnalyzerError, match="Not logged in"):
        ClaudeCodeBackend().start(_project(tmp_path), "x")


@pytest.mark.parametrize(
    ("usage", "cost"),
    [
        (Usage("claude-haiku-5-5", input_tokens=3000, output_tokens=400), 0.0005),
        (Usage("claude-haiku-5-5-20261001", input_tokens=3000, output_tokens=400), 0.0005),
        # Over 100K tokens of prompt, cached ones included, the whole call costs more
        (Usage("claude-haiku-5-5", input_tokens=1000, cache_read_tokens=100_000), 0.0055),
        (Usage("claude-sonnet-5-5", cache_read_tokens=1_000_000), 0.10),
    ],
)
def test_prices(usage: Usage, cost: float) -> None:
    assert usage.priced().cost_usd == pytest.approx(cost)
    assert usage.ceiling() == pytest.approx(cost)


def test_a_model_without_a_price_is_not_free() -> None:
    usage = Usage("someone", input_tokens=1_000_000)
    assert usage.priced().cost_usd is None
    assert usage.ceiling() == pytest.approx(4.0)  # as the dearest known one
    assert usage.model == "someone" and Usage("x", cost_usd=0.3).ceiling() == 0.3


class _Messages:
    """client.beta.messages: gives one answer and remembers the request."""

    def __init__(self, stop: str, text: str | None) -> None:
        self.stop, self.text = stop, text
        self.request: dict[str, Any] = {}

    def stream(self, **request: Any) -> _Messages:
        self.request = request
        return self

    def __enter__(self) -> _Messages:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def get_final_message(self) -> SimpleNamespace:
        content = [] if self.text is None else [SimpleNamespace(type="text", text=self.text)]
        usage = SimpleNamespace(
            input_tokens=1000,
            output_tokens=100,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=None,
        )
        return SimpleNamespace(
            stop_reason=self.stop, content=content, usage=usage, model="claude-haiku-5-5"
        )


def _api(
    monkeypatch: pytest.MonkeyPatch, messages: _Messages, model: str = "claude-haiku-5-5"
) -> ApiBackend:
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    monkeypatch.setattr("anthropic.Anthropic", lambda *a, **k: client)
    return ApiBackend(model=model, sources=False)


@pytest.mark.parametrize(
    ("stop", "text", "message"),
    [
        ("refusal", None, "отказалась"),
        ("max_tokens", "{", "не уместился"),
        ("end_turn", None, "нет текста"),
        ("end_turn", "{", "не JSON"),
    ],
)
def test_a_useless_answer_is_still_paid(
    stop: str, text: str | None, message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(AnalyzerError, match=message) as error:
        _api(monkeypatch, _Messages(stop, text)).start(tmp_path, "?")
    assert error.value.usage is not None
    assert error.value.usage.cost_usd == pytest.approx(0.00015)


def test_fallbacks_only_where_the_model_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    haiku, opus = _Messages("end_turn", "{}"), _Messages("end_turn", "{}")
    _api(monkeypatch, haiku).start(tmp_path, "?")
    _api(monkeypatch, opus, "claude-opus-5-5").start(tmp_path, "?")
    assert "fallbacks" not in haiku.request and "betas" not in haiku.request
    assert opus.request["fallbacks"] == "default"
