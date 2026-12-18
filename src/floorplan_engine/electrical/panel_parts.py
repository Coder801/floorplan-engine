"""Panel data (panel.py): a device on a DIN rail, a weak spot, the class of a line, the whole
panel, the battery box and the LED supplies box. Built by panel.build_panel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from floorplan_engine.electrical.led_supply import LedLoad
from floorplan_engine.electrical.loads import Breaker, PanelGroup
from floorplan_engine.electrical.panel_text import text
from floorplan_engine.electrical.phases import phase_loads
from floorplan_engine.electrical.point_loads import backup_peak
from floorplan_engine.electrical.ratings import current
from floorplan_engine.model.panel_catalog import (
    CatalogModel,
    DeviceKind,
    Enclosure,
    led_psu_model,
    model_for,
)
from floorplan_engine.model.schema import PanelScheme


@dataclass(frozen=True)
class Device:
    """Device on a DIN rail."""

    id: str  # QS1, KV1, FV1, QD1, SA1, KM1, QF4
    kind: DeviceKind
    label: str  # what is printed on the device: "C16", "40 А 30 мА"
    title: str  # what it is
    group: str | None = None  # panel group of a breaker or RCBO
    feeds: tuple[str, ...] = ()  # groups behind the RCD
    assumed: bool = False
    reserve: bool = False  # on the backup bus
    brand: str = "generic"  # panel brand: the model comes from the catalogue (panel_catalog)
    poles: int = 0  # three-phase variant: 4 — 3P+N, 3 — 3P; 0 — the usual one of the kind
    phase: str | None = None  # L1, L2, L3 or 3P on a three-phase panel
    master: bool = False  # a group cut by the master switch (behind its contactor)
    watts: int = 0  # LED supply rating, W
    point: str | None = None  # LED supply: the output it feeds

    @property
    def model(self) -> CatalogModel:
        if self.kind is DeviceKind.LED_PSU:
            return led_psu_model(self.watts)
        return model_for(self.kind, self.brand, self.poles)

    @property
    def modules(self) -> int:
        return self.model.modules

    @property
    def key(self) -> str:
        """Drawing object: a group is "device:QF4", everything else "device:QS1"."""
        return f"device:{self.group or self.id}"


@dataclass(frozen=True)
class Warning:
    severity: str  # major | minor
    text: dict[str, str]  # by language: ru for the report, the project language for the sheet
    group: str | None = None


LinePurpose = Literal["light", "socket", "device", "low"]


@dataclass(frozen=True)
class LineClass:
    """What a line is on the wiring sheet: purpose and whether it is under an RCBO or an RCD."""

    purpose: LinePurpose
    rcd: bool


OTHER_LINE = LineClass("socket", False)  # a group the panel does not know


@dataclass(frozen=True)
class BoardPanel:
    """The whole panel: groups, devices in order, totals and weak spots."""

    scheme: PanelScheme
    backup: str | None  # inverter | plug | station; None means no backup
    backup_assumed: bool  # backup not set: an inverter is assumed
    groups: tuple[PanelGroup, ...]
    devices: tuple[Device, ...]
    input: Breaker
    installed: float  # W
    demand: float  # demand factor
    warnings: tuple[Warning, ...]
    power_limit: float | None  # allocated power, kW
    backup_power: float | None
    enclosure: Enclosure | None = None  # panel enclosure; None until chosen
    rows: tuple[tuple[Device, ...], ...] = ()  # devices by enclosure rail, top to bottom
    dc: DcBox | None = None  # battery box for the inverter; None without an inverter
    led: LedBox | None = None  # LED supplies box under the panel; None with supplies at the strip
    phases: int = 1  # 1 — 230 V, 3 — 400 V
    phases_assumed: bool = True  # not set in the model
    demand_assumed: bool = True  # demand factor by installed power, not from the model

    @property
    def calculated(self) -> float:
        return self.installed * self.demand

    @property
    def phase_loads(self) -> dict[str, float]:
        """Installed power by phase, W; empty on a single-phase panel."""
        return phase_loads(self.groups) if self.phases == 3 else {}

    @property
    def design_current(self) -> float:
        """Design current against the main breaker: of the flat, on three phases of the most
        loaded phase."""
        loads = self.phase_loads
        top = max(loads.values()) if loads else self.installed
        return current(top * self.demand)

    @property
    def modules(self) -> int:
        return sum(d.modules for d in self.devices)

    @property
    def reserve_power(self) -> float:
        """Installed power of the backup bus, W."""
        return sum(g.power for g in self.groups if g.reserved)

    @property
    def reserve_peak(self) -> float:
        """Design peak of the backup bus, W (point_loads.backup_peak): checked against the
        source."""
        return backup_peak([ld for g in self.groups if g.reserved for ld in g.loads])

    @property
    def master(self) -> bool:
        """The panel has a master switch: a group behind its contactor."""
        return any(g.master for g in self.groups)

    @property
    def all_devices(self) -> tuple[Device, ...]:
        """Devices of the panel, the battery box and the LED box, for the device table and the
        estimate."""
        dc = self.dc.devices if self.dc is not None else ()
        return self.devices + dc + (self.led.devices if self.led is not None else ())


@dataclass(frozen=True)
class DcBox:
    """Battery box for a hybrid inverter: battery, battery breaker, solar strings."""

    devices: tuple[Device, ...]
    enclosure: Enclosure
    rows: tuple[tuple[Device, ...], ...]
    voltage: int  # V
    voltage_assumed: bool
    capacity: float | None  # kWh
    power: float  # inverter power, kW
    power_assumed: bool
    current: float  # battery discharge current at full power, A
    rating: int  # battery breaker, A
    cable: float  # battery cable cross-section, mm²
    pv_strings: int


@dataclass(frozen=True)
class LedBox:
    """LED supplies in a box of their own under the panel (led_supply "board", decision
    2026-11-13): a supply per LED output, fed by the breaker of the output's group."""

    devices: tuple[Device, ...]
    enclosure: Enclosure
    rows: tuple[tuple[Device, ...], ...]
    loads: tuple[LedLoad, ...]  # in device order


def both(key: str, **kw_: object) -> dict[str, str]:
    """A weak spot text by language: ru for the report, uk for the sheet."""
    return {lang: text(key, lang, **kw_) for lang in ("ru", "uk")}
