"""Point power: `power` from the model, or a typical value by kind and note, marked "*" as an
assumption (Load, point_load). The group load, its breaker and protection built on it are
loads.py.

Backup bus (decision 2026-11-11): the source is checked against the design peak, not the sum of
installed power: lighting and steady appliances (fridge, router, boiler, towel rail…) in full, a
socket post of typical power at POST_SHARE (a laptop and chargers, not ten loaded sockets), and of
the occasional appliances (microwave, kettle, oven, washing machine…) only the largest one: on a
backup source they run one at a time (backup_share). The headroom of 20 % lives in the viewer
(near the limit)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from floorplan_engine.electrical.panel_text import text
from floorplan_engine.model.schema import SWITCH_TYPES, ElectricalPoint, PointType
from floorplan_engine.model.texts import Language, tr

HEAVY_W = 2000.0  # from this power a load is heavy and gets its own line
SOCKET_POST_W = 100.0  # design power of a socket post without a note (assumption)
OUTLET_W = 1000.0  # appliance output without a note (assumption)
FAN_W = 200.0  # fan or hood output without a note: as a hood by note in NOTE_W (assumption)
FLOOR_HEATING_W = 1500.0  # floor heating zone behind its controller (assumption)
FLOOR_HEATING_NOTE = r"\bтп\b|тепл\w* підлог|тепл\w* пол"  # floor heating by the point note
FLOOR_HEATING = re.compile(FLOOR_HEATING_NOTE, re.IGNORECASE)
# Typical point power by kind, W (assumption)
TYPE_W: dict[PointType, float] = {
    PointType.LIGHT: 100.0,
    PointType.PENDANT: 100.0,
    PointType.SCONCE: 40.0,
    PointType.DOWNLIGHT: 10.0,
    PointType.LED_OUTPUT: 50.0,
    PointType.FAN: FAN_W,
}
# Appliances with water, by the point note: in standard such a group gets its own RCBO wherever
# the appliance stands (WATER); the same patterns name their typical power in NOTE_W
WASHER = r"пральн|стирал"
DRYER = r"сушил|сушиль"
DISHWASHER = r"посудом"
BOILER = r"бойлер|водонагр"
WATER = re.compile("|".join((WASHER, DRYER, DISHWASHER, BOILER)), re.IGNORECASE)
# Typical power by point note, W (assumption); first match wins
NOTE_W: tuple[tuple[re.Pattern[str], float], ...] = tuple(
    (re.compile(p, re.IGNORECASE), w)
    for p, w in (
        (r"варильн|варочн|індукц|индукц|плит", 7200.0),
        (r"духов", 3500.0),
        (BOILER, 2000.0),
        (r"електрокот|электрокот", 9000.0),  # before "котел": a gas boiler needs only 200 W
        (WASHER, 2200.0),
        (DRYER, 2500.0),
        (DISHWASHER, 2200.0),
        (r"чайник", 2200.0),
        (r"кондиц|кондиціон", 1500.0),
        (FLOOR_HEATING_NOTE, FLOOR_HEATING_W),
        (r"мікрохвил|микроволн|\bсвч\b", 1200.0),
        (r"рушникосуш|полотенцесуш", 300.0),
        (r"холодил", 300.0),
        (r"витяж|вытяж", FAN_W),
        (r"\btv\b|телевіз|телевиз", 300.0),
        (r"котел|котёл|котл", 200.0),
        (r"насос", 500.0),
        (r"домофон|роутер|відеоспост|видеонаб", 20.0),
        (r"вентил", 50.0),  # a ceiling or exhaust fan, not an unknown 1 kW output
    )
)
# Backup bus peak (decision 2026-11-11): share of a typical socket post, and the appliances that
# run now and then, one at a time on a backup source (only the largest counts)
POST_SHARE = 0.3
OCCASIONAL = re.compile(
    r"варильн|варочн|індукц|индукц|плит|духов|пральн|стирал|сушил|посудом|чайник|"
    r"мікрохвил|микроволн|\bсвч\b",
    re.IGNORECASE,
)
# What the master switch never cuts by default (by note): food, heating, water, gates, security
# and the network; a group with any of them stays on as a whole (panel.master_off)
KEEP_ON = re.compile(
    r"холодил|морозил|котел|котёл|котл|роутер|насос|ворот|домофон|сигнализ|охран|"
    r"видеонаб|відеоспост|сервер|акваріум|аквариум|рекуперат",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Load:
    """Load: a model point with its power."""

    point: str  # point id
    room: str  # room name
    title: str
    count: int
    power: float  # W, for the whole point
    assumed: bool  # typical power, not from the source
    post: bool = False  # a socket post of typical power (SOCKET_POST_W): no appliance known

    @property
    def occasional(self) -> bool:
        """Runs now and then, one at a time on a backup source: microwave, oven, washer…"""
        return bool(OCCASIONAL.search(self.title))

    @property
    def heavy(self) -> bool:
        return self.power >= HEAVY_W

    @property
    def keep_on(self) -> bool:
        """The master switch leaves it on: fridge, boiler, router… (KEEP_ON, by the note)."""
        return bool(KEEP_ON.search(self.title))


def point_load(p: ElectricalPoint, room: str, language: Language) -> Load | None:
    """Load for a point at a place (zone or room name); None for a switch without a note and
    for low-voltage. A switch with `controls` only switches what it names (a hood switch noted
    "витяжка" is not a second hood); a noted switch without it is an old-style load
    ("регулятор ТП")."""
    if p.type in SWITCH_TYPES and p.controls:
        return None
    note_w = next((w for rx, w in NOTE_W if p.note and rx.search(p.note)), None)
    title = p.note[0].upper() + p.note[1:] if p.note else tr(f"symbol_{p.type.value}", language)
    if p.power is not None:
        return Load(p.id, room, title, p.count, p.power, False)
    if note_w is not None:
        return Load(p.id, room, title, p.count, note_w, True)
    if p.type in TYPE_W:
        return Load(p.id, room, title, p.count, TYPE_W[p.type] * p.count, True)
    if p.type is PointType.SOCKET:
        title = text("socket_generic", language) if not p.note else title
        return Load(p.id, room, title, p.count, SOCKET_POST_W * p.count, True, post=True)
    if p.type is PointType.OUTLET:
        title = text("outlet_generic", language) if not p.note else title
        return Load(p.id, room, title, p.count, OUTLET_W, True)
    if p.type is PointType.THERMOSTAT:  # whatever the note says: the type names the load
        return Load(p.id, room, title, p.count, FLOOR_HEATING_W * p.count, True)
    return None


def point_loads(points: Sequence[ElectricalPoint]) -> list[Load]:
    """Loads of the points at their rooms, with Russian titles: for the power, not for a
    table."""
    return [ld for p in points if (ld := point_load(p, p.room, "ru")) is not None]


def backup_share(loads: Sequence[Load]) -> tuple[float, float]:
    """Loads on the backup bus: (steady part, the largest occasional appliance), W. A typical
    socket post counts at POST_SHARE, an occasional appliance goes to the second number only."""
    steady = sum(ld.power * (POST_SHARE if ld.post else 1.0) for ld in loads if not ld.occasional)
    peak = max((ld.power for ld in loads if ld.occasional), default=0.0)
    return steady, peak


def backup_peak(loads: Sequence[Load]) -> float:
    """Design peak of the backup bus, W: the steady part and one occasional appliance."""
    steady, peak = backup_share(loads)
    return steady + peak
