"""The panel part of electrical.yaml: groups (Group) and the panel front view setup
(PanelSetup): supply, scheme, backup, master switch."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from floorplan_engine.model.panel_catalog import BRANDS, ENCLOSURE_BY_ARTICLE
from floorplan_engine.model.schema.base import StrictModel

# Phase of a group on a three-phase panel: one of the three, or all three (3P: a cooktop, an
# electric boiler)
Phase = Literal["L1", "L2", "L3", "3P"]


class Group(StrictModel):
    """Panel group: purpose and device only from the source (never invented)."""

    name: str | None = Field(default=None, description="Назначение: «Розетки кухні»")
    breaker: str | None = Field(default=None, description="Автомат: «C16», «B10»")
    rcd: str | None = Field(default=None, description="УЗО / диф: «30 мА»")
    phase: Phase | None = Field(
        default=None,
        description="Фаза группы на трёхфазном вводе: L1 | L2 | L3, 3P — на три фазы; не задана "
        "— раскладывает код (electrical/phases.py)",
    )


# Panel scheme (decisions 2026-10-27, 2026-11-16): economy has the fewest devices, wet zones
# and floor heating under one RCD; standard puts wet groups and water appliances on RCBOs, the
# other power groups under shared RCDs (floor heating, private zone, public zone), lighting on
# breakers; premium adds a surge protector, all groups on RCBOs, curve B (electrical/loads.rcd_of,
# shared_rcd_key)
PanelScheme = Literal["economy", "standard", "premium"]
Earthing = Literal["TN-C-S", "TN-S", "TT"]


class PanelSetup(StrictModel):
    """Panel front view ("Panel" sheet): supply, scheme and backup. Supply ratings and power only
    from the source (grid connection terms, contract); otherwise an assumption and a question on
    the sheet."""

    phases: Literal[1, 3] | None = Field(
        default=None,
        description="Фаз на вводе: 1 — 230 В, 3 — 400 В; только из техусловий, не задано — "
        "1 (допущение) и вопрос",
    )
    earthing: Earthing = Field(
        default="TN-C-S", description="Система заземления: TN-C-S | TN-S; TT — позже"
    )
    scheme: PanelScheme | None = Field(
        default=None,
        description="economy — мокрые зоны и тёплый пол под общим УЗО; standard — силовые "
        "группы (розетки, выводы, приборы, тёплый пол) дифавтоматами, свет — под общим УЗО; "
        "premium — всё дифавтоматами, УЗИП; не задана — по mode (proper → premium)",
    )
    input: int | None = Field(default=None, gt=0, description="Вводной автомат, А")
    power: float | None = Field(default=None, gt=0, description="Выделенная мощность, кВт")
    voltage_relay: bool | None = Field(
        default=None, description="Реле напряжения; по умолчанию — во всех схемах"
    )
    spd: bool | None = Field(default=None, description="УЗИП; по умолчанию — только premium")
    backup: Literal["none", "inverter", "plug", "station"] | None = Field(
        default=None,
        description="Резерв: none — нет, inverter — гибридный инвертор с АКБ, plug — генератор "
        "через силовую вилку, station — зарядная станция через силовую вилку; не задан — вопрос, "
        "допущение inverter",
    )
    ats: bool | None = Field(
        default=None,
        description="АВР вместо ручного переключателя; по умолчанию — только у инвертора без "
        "своего переключения (inverter: basic)",
    )
    inverter: Literal["hybrid", "basic"] | None = Field(
        default=None,
        description="Инвертор: hybrid — сам переключает сеть и АКБ (резерв — обходным "
        "переключателем), basic — без своего переключения (резерв — через АВР); не задан — "
        "hybrid (допущение)",
    )
    npe_relay: bool | None = Field(
        default=None,
        description="Связь N–PE в резервном режиме есть (реле инвертора или контактор); "
        "не задано — вопрос: без неё УЗО на резерве не сработают",
    )
    brand: str = Field(
        default="generic", description="Бренд аппаратов щита — модели из каталога (panel_catalog)"
    )
    enclosure: str | None = Field(
        default=None,
        description="Корпус щита — артикул из каталога (panel_catalog, «VS218PD»); не задан — "
        "самый маленький, куда помещаются аппараты",
    )
    backup_power: float | None = Field(
        default=None, gt=0, description="Мощность инвертора или генератора, кВт"
    )
    demand: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description="Коэффициент спроса Kс квартиры — только от студии или из техусловий; "
        "не задан — по установленной мощности (0,8 до 10 кВт … 0,5 выше 25 кВт, допущение)",
    )
    battery_voltage: Literal[12, 24, 48] | None = Field(
        default=None, description="Напряжение АКБ инвертора, В; не задано — 48 (допущение)"
    )
    battery_capacity: float | None = Field(
        default=None, gt=0, description="Ёмкость АКБ, кВт·ч — только из источника"
    )
    pv_strings: int | None = Field(
        default=None,
        ge=0,
        le=2,
        description="Строк солнечных панелей на инвертор (0–2); не задано — панелей нет (вопрос)",
    )
    reserve: list[str] = Field(
        default_factory=list,
        description="Группы на резервной шине; пусто — свет, холодильник, роутер, котёл, "
        "насос, ворота, розетки кухни (допущение)",
    )
    master: bool | None = Field(
        default=None,
        description="Мастер-выключатель у входа: одной клавишей снять напряжение с групп "
        "master_off (контактор в щите); не задан — вопрос, допущение — да, если в точках есть "
        "выключатель с пометкой «мастер», иначе нет",
    )
    master_off: list[str] = Field(
        default_factory=list,
        description="Группы, которые снимает мастер-выключатель; пусто — все, кроме постоянных: "
        "холодильник, котёл, роутер, насос, ворота, сигнализация (допущение)",
    )

    @model_validator(mode="after")
    def _setup(self) -> PanelSetup:
        if self.earthing == "TT":
            raise ValueError("система TT пока не поддерживается: earthing: TN-C-S или TN-S")
        if self.reserve and self.backup == "none":
            raise ValueError("reserve — только с резервом (backup: inverter | plug)")
        if self.master_off and self.master is False:
            raise ValueError("master_off — только с мастер-выключателем (master: false)")
        dc: tuple[object, ...] = (self.battery_voltage, self.battery_capacity, self.pv_strings)
        dc += (self.inverter, self.npe_relay)
        if self.backup in ("none", "plug", "station") and any(v is not None for v in dc):
            raise ValueError(
                "battery_voltage, battery_capacity, pv_strings, inverter, npe_relay — только "
                "с инвертором "
                "(backup: inverter)"
            )
        if self.brand not in BRANDS:
            raise ValueError(f"бренда «{self.brand}» нет в каталоге: {', '.join(sorted(BRANDS))}")
        if self.enclosure is not None and self.enclosure not in ENCLOSURE_BY_ARTICLE:
            names = ", ".join(ENCLOSURE_BY_ARTICLE)
            raise ValueError(f"щита «{self.enclosure}» нет в каталоге: {names}")
        return self
