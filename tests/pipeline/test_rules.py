"""Mounting rules of a project's wiring: the built variant, its neighbours, nothing to check."""

from __future__ import annotations

from pathlib import Path

import yaml

from floorplan_engine.pipeline.rules import _label, check_rules
from tests.electrical.test_variants import _project


def test_the_built_variant_is_checked(tmp_path: Path) -> None:
    (result,) = check_rules(_project(tmp_path))
    assert result.variant == "" and result.skipped is None
    # The build does not keep lines off the lights yet (decision 2026-12-21: the rule "over"
    # first): those are the only violations
    assert result.lines and all(v.rule == "over" for v in result.violations)
    # Jogs held on purpose or mid-route are warnings: listed apart, never violations
    assert all(w.warning and w.rule in ("jog", "over") for w in result.warnings)


def test_neighbours_are_checked_each_by_its_option(tmp_path: Path) -> None:
    built, *others = check_rules(_project(tmp_path), neighbours=True)
    assert built.variant == "" and others
    assert all(r.variant and "=" in r.variant and r.skipped is None for r in others)
    assert "route=floor" in {r.variant for r in others}


def test_nothing_to_check(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "electrical.yaml").unlink()
    (result,) = check_rules(project)
    assert result.skipped is not None and "электрика" in result.skipped
    (project / "room.yaml").write_text(yaml.safe_dump({"name": "x"}), "utf-8")
    (result,) = check_rules(project)
    assert result.skipped is not None and "план" in result.skipped


def test_label_names_the_changed_option() -> None:
    assert (
        _label({"route": "floor", "mode": "standard"}, {"route": "ceiling", "mode": "standard"})
        == "route=floor"
    )
    assert _label({"route": "floor"}, {"route": "floor"}) == "как выбран"
