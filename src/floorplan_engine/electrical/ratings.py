"""Breaker ratings and cable cross-sections: the rating series, the breaker a cable carries
(CABLE_LIMITS), current from power at 230 V, the cross-section and the breaker read from their
text, the flat demand factor. The panel groups built on them are loads.py."""

from __future__ import annotations

import re

VOLTAGE = 230.0
COS_PHI = 1.0  # power factor: a flat is mostly resistive load (assumption)
RATINGS = (6, 10, 16, 20, 25, 32, 40, 50, 63)  # breaker rating series, A
LIGHT_A = 10
SOCKETS_A = 16
# Cross-section, mm² → (recommended, maximum) breaker, A: copper, concealed wiring
CABLE_LIMITS: dict[float, tuple[int, int]] = {
    1.5: (10, 16),
    2.5: (16, 25),
    4.0: (25, 32),
    6.0: (32, 40),
    10.0: (40, 50),
    16.0: (63, 63),
}


def demand_factor(installed_kw: float) -> float:
    """Flat demand factor by installed power (assumption)."""
    if installed_kw <= 10:
        return 0.8
    if installed_kw <= 15:
        return 0.7
    if installed_kw <= 25:
        return 0.6
    return 0.5


def current(watts: float) -> float:
    return watts / VOLTAGE / COS_PHI


def rating_for(amps: float, floor: int = SOCKETS_A) -> int:
    """Nearest rating in the series not below the current and not below floor."""
    return next((r for r in RATINGS if r >= max(amps, floor)), RATINGS[-1])


def cable_for(amps_: float, cores: int = 3) -> str | None:
    """Smallest cross-section whose recommended breaker carries the current: "3x6"; three phases
    are five cores, "5x2.5"."""
    s = next((s for s, (rec, _) in sorted(CABLE_LIMITS.items()) if rec >= amps_), None)
    return f"{cores}x{s:g}" if s is not None else None


_SECTION = re.compile(r"(\d+)\s*[xх×*]\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)


def cable_section(mark: str) -> float | None:
    """Conductor cross-section from a type like "3x2.5", "ВВГнг 3х2,5"; None if unreadable."""
    m = _SECTION.search(mark)
    return float(m.group(2).replace(",", ".")) if m else None


_BREAKER = re.compile(r"^\s*([BCD])?\s*(\d+)", re.IGNORECASE)


def parse_breaker(text: str) -> tuple[str, int] | None:
    """Parse a rating: "C16" → ("C", 16); "16 А" → ("C", 16); None if unreadable."""
    m = _BREAKER.match(text)
    if m is None:
        return None
    return (m.group(1) or "C").upper(), int(m.group(2))
