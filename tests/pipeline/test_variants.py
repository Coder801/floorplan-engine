"""The full wiring variants comparison by request (pipeline/variants.py): variant_comparison gives
the chosen set first and its neighbours, cached_comparison keeps it in out/variants.json for the
.epd it was counted for, a build removes the old one."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.electrical.price_list import PriceSource
from floorplan_engine.pipeline import (
    ARTIFACT_FILE,
    OUT_DIR,
    VARIANTS_FILE,
    build_project,
    cached_comparison,
    save_variant,
    variant_comparison,
)
from floorplan_engine.pipeline import variants as pipeline_variants
from tests.electrical.test_variants import _project


def test_comparison_has_the_chosen_set_first_and_its_neighbours(tmp_path: Path) -> None:
    project = _project(tmp_path)
    assert not save_variant(project, {"mode": "proper"})
    full = variant_comparison(project)
    assert full is not None
    assert full["active"] == "proper-ceiling-boxes" and full["default"] == "standard-ceiling-boxes"
    assert full["complete"] is True and full["led"] is False and full["conduit"] is None
    assert full["routes"] == ["ceiling", "floor"]  # electrical.yaml without routes: all
    keys = [i["key"] for i in full["items"]]
    assert keys[0] == "proper-ceiling-boxes"  # the chosen set first
    assert len(keys) == 12  # and its neighbours, one option changed each
    assert {i["mode"] for i in full["items"]} == {"economy", "standard", "proper"}
    assert variant_comparison(project) == full  # deterministic


def test_comparison_starts_with_the_summary_of_the_manifest(tmp_path: Path) -> None:
    """The chosen set is counted as the build counts it: the same summary in both."""
    project = _project(tmp_path)
    assert not save_variant(project, {"mode": "standard", "path": "shortest", "conduit": "ceiling"})
    result = build_project(project)
    assert result.artifact is not None
    with zipfile.ZipFile(result.artifact) as zf:
        block = json.loads(zf.read("manifest.json"))["variants"]
    full = variant_comparison(project)
    assert full is not None
    assert full["items"][0] == block["items"][0]
    assert {k: v for k, v in full.items() if k not in ("items", "complete")} == {
        k: v for k, v in block.items() if k not in ("items", "complete")
    }


def test_no_comparison_without_electrical(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "electrical.yaml").unlink()
    assert variant_comparison(project) is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert variant_comparison(empty) is None


def _counting(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Count the comparisons cached_comparison really makes."""
    calls: list[Path] = []
    real = pipeline_variants.variant_comparison

    def counted(project: Path, prices_from: PriceSource | None = None) -> dict[str, Any] | None:
        calls.append(project)
        return real(project, prices_from)

    monkeypatch.setattr(pipeline_variants, "variant_comparison", counted)
    return calls


def test_cached_comparison_is_kept_for_the_same_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    assert cached_comparison(project) is None  # not built: nothing to compare with
    build_project(project)
    calls = _counting(monkeypatch)
    first = cached_comparison(project)
    assert first is not None and first["complete"] is True and len(calls) == 1
    saved = json.loads((project / OUT_DIR / VARIANTS_FILE).read_text("utf-8"))
    assert saved["variants"] == first and len(saved["epd"]) == 64  # sha256 of project.epd
    assert cached_comparison(project) == first and len(calls) == 1  # read, not counted
    # Another .epd (a new build, another variant): counted again
    assert not save_variant(project, {"mode": "economy"})
    epd = project / OUT_DIR / ARTIFACT_FILE
    epd.write_bytes(epd.read_bytes() + b"\0")
    second = cached_comparison(project)
    assert second is not None and second["active"] == "economy-ceiling-boxes" and len(calls) == 2
    # A broken file is counted again too, not an error
    (project / OUT_DIR / VARIANTS_FILE).write_text("{", "utf-8")
    assert cached_comparison(project) == second and len(calls) == 3


def test_build_removes_the_old_comparison(tmp_path: Path) -> None:
    project = _project(tmp_path)
    build_project(project)
    assert cached_comparison(project) is not None
    assert (project / OUT_DIR / VARIANTS_FILE).is_file()
    build_project(project)
    assert not (project / OUT_DIR / VARIANTS_FILE).exists()
