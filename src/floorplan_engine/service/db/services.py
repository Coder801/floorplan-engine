"""Services of a project (decision 2026-11-23, docs/database.md, «Сервисы проекта»): which
sections of the work the flat gets — the admin ticks them in the admin page, the viewer hides
the sections of the services that are off.

The catalog is ordered and its keys are machine ones: electrical (floor heating is part of it),
plumbing, demolition (mounting and demolition — not built yet: the tick exists, the build and
the viewer ignore it), and work — installation by tasks with the material purchase (decision
2026-12-21, docs/purchasing.md): a function of the project, not a section of the drawing; off —
no "Tasks" tab and the /work routes answer 404. Project.services is None for all services:
projects made before the column lose nothing.

A service switched off in code (off()) is never enabled: it is dropped from every list and the admin
cannot tick it. Plumbing is off for now (model/plumbing.PLUMBING_ENABLED).
"""

from __future__ import annotations

from collections.abc import Iterable

from floorplan_engine.model.plumbing import plumbing_enabled

WORK = "work"  # installation by tasks and the purchase: a function, not a drawing domain
SERVICES: tuple[str, ...] = ("electrical", "plumbing", "demolition", WORK)


def off() -> list[str]:
    """Services switched off in code: they stay in the catalog (the admin greys them out)."""
    return [] if plumbing_enabled() else ["plumbing"]


def normalize(services: Iterable[str] | None) -> list[str]:
    """The enabled services in catalog order: None — all but the switched off; unknown and
    switched off keys are dropped."""
    chosen = set(SERVICES if services is None else services) - set(off())
    return [s for s in SERVICES if s in chosen]


def unknown(services: Iterable[str]) -> list[str]:
    """Keys that are not in the catalog, in the order given, without repeats."""
    return list(dict.fromkeys(s for s in services if s not in SERVICES))


def switched_off(services: Iterable[str]) -> list[str]:
    """Keys of the given that are switched off in code (off()), in the order given."""
    return list(dict.fromkeys(s for s in services if s in off()))


def enabled(services: Iterable[str] | None, key: str) -> bool:
    """Whether a service is switched on: None — all are."""
    return key in normalize(services)
