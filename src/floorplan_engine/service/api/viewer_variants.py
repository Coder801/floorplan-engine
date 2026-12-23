"""The full wiring variants comparison by request: GET /api/projects/{key}/variants.

The build puts only the chosen set into the .epd manifest (complete: false); the neighbours (one
option changed each) are summed up here, when the viewer opens the comparison or the wizard
cards, and kept next to the build: over a folder — out/variants.json with the sha256 of
out/project.epd (pipeline.cached_comparison), from the database — a file of the build
(project_store.build_variants). The same build — the kept block, without counting.

Rights are those of reading the sheets: `view` (auth.check). 404 — no build or no variants.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy.orm import Session

from floorplan_engine.pipeline import ARTIFACT_FILE, OUT_DIR, cached_comparison
from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.viewer_revisions import shown_build
from floorplan_engine.service.db.models import Project
from floorplan_engine.service.objects import ObjectStore

NO_BUILD = f"нет {OUT_DIR}/{ARTIFACT_FILE} — сначала сборка"
NO_VARIANTS = "у проекта нет вариантов проводки: электрика не собирается или нет прайса"

_guard = threading.Lock()
_locks: dict[Path, threading.Lock] = {}


def _folder_lock(project: Path) -> threading.Lock:
    """One count per project folder at a time: the second request waits and reads the file."""
    with _guard:
        return _locks.setdefault(project.resolve(), threading.Lock())


def install_folder_variant_routes(
    app: FastAPI, project_dir: Callable[[Request, str], Path]
) -> None:
    """GET …/variants of the folder viewer (`view`): counted from the project folder."""

    @app.get("/api/projects/{name}/variants")
    def variants(request: Request, name: str) -> dict[str, Any]:
        path = project_dir(request, name)
        if not (path / OUT_DIR / ARTIFACT_FILE).is_file():
            raise HTTPException(404, NO_BUILD)
        with _folder_lock(path):
            block = cached_comparison(path)
        if block is None:
            raise HTTPException(404, NO_VARIANTS)
        return block


def install_db_variant_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
) -> None:
    """GET …/variants from the database: of the latest build or of revision N (?revision=N)."""

    @app.get("/api/projects/{key}/variants")
    def variants(request: Request, key: str, revision: int | None = None) -> dict[str, Any]:
        with auth.db() as db:
            p = project_of(db, request, key)
            build = shown_build(db, p, revision)
            if build is None or ps.build_file(db, build, ARTIFACT_FILE) is None:
                raise HTTPException(404, NO_BUILD)
            try:
                block = ps.build_variants(db, store, p, build)
            except FileNotFoundError as exc:
                raise HTTPException(404, f"файл сборки потерян, нужна пересборка: {exc}") from exc
            if block is None:
                raise HTTPException(404, NO_VARIANTS)
            return block
