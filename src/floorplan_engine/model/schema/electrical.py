"""electrical.yaml (Electrical): points, the panel and the low-voltage cabinet, cables,
LED strips, cable channels and floor heating zones."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from floorplan_engine.model.heating_catalog import DEFAULT_SERIES, SERIES
from floorplan_engine.model.led_catalog import STRIP_CLASSES, StripKind, StripVoltage
from floorplan_engine.model.schema.base import ID_PATTERN, StrictModel
from floorplan_engine.model.schema.panel import Group, PanelSetup
from floorplan_engine.model.schema.variant import (
    Conduit,
    Distribution,
    ElectricalMode,
    LedSupply,
    LightWiring,
    LoopConduit,
    Plaster,
    WirePath,
    mode_conduit,
    mode_path,
    old_conduit,
)


class PointType(StrEnum):
    SOCKET = "socket"
    SWITCH = "switch"  # keys: 1 or 2 keys
    PASS_SWITCH = "pass_switch"  # two-way switch
    # Intermediate (cross) switch between the two pass switches of one light: light from three
    # places and more (decision 2026-12-18)
    CROSS_SWITCH = "cross_switch"
    LIGHT = "light"  # ceiling light (general)
    DOWNLIGHT = "downlight"  # spot light
    PENDANT = "pendant"  # pendant
    SCONCE = "sconce"  # wall lamp
    DATA = "data"  # internet
    TV = "tv"  # TV socket
    LED_OUTPUT = "led_output"  # lighting output (LED only)
    OUTLET = "outlet"  # power cable output without a plug: the hob (other appliances are sockets)
    # Cable output to a ventilation fan or a hood (decision 2026-11-28): usually on the light line
    # of its room, a switch may name it in controls
    FAN = "fan"
    # Floor heating controller on a wall: a line of its own, not a switch and not an output
    THERMOSTAT = "thermostat"


# Lights: what switches turn on ("Lighting" sheet)
LIGHT_TYPES = frozenset(
    {
        PointType.LIGHT,
        PointType.DOWNLIGHT,
        PointType.PENDANT,
        PointType.SCONCE,
        PointType.LED_OUTPUT,
    }
)
SWITCH_TYPES = frozenset({PointType.SWITCH, PointType.PASS_SWITCH, PointType.CROSS_SWITCH})
# Switches of a light from several places: pass switches at the ends, cross ones between them
TRAVELLER_TYPES = frozenset({PointType.PASS_SWITCH, PointType.CROSS_SWITCH})
# What a switch may turn on (controls): lights, LED outputs and a fan output
SWITCHED_TYPES = LIGHT_TYPES | {PointType.FAN}

# What may hang on the ceiling and what may only hang there
CEILING_TYPES = frozenset({PointType.LIGHT, PointType.DOWNLIGHT, PointType.PENDANT})
CEILING_ONLY_TYPES = frozenset({PointType.DOWNLIGHT, PointType.PENDANT})


class ElectricalPoint(StrictModel):
    id: str = Field(pattern=ID_PATTERN)
    room: str
    type: PointType
    wall: str | None = Field(default=None, description="id стены комнаты")
    offset: float | None = Field(default=None, ge=0)
    ceiling: tuple[float, float] | None = Field(
        default=None, description="Координаты на потолке относительно origin комнаты"
    )
    height: float | None = Field(default=None, description="Высота от чистого пола, мм")
    count: int = Field(default=1, ge=1, le=6, description="Постов в блоке")
    keys: int = Field(default=1, ge=1, le=2, description="Клавиш у выключателя")
    group: str | None = None
    note: str | None = None
    controls: list[str] = Field(
        default_factory=list,
        description="У выключателя: id светильников, выводов LED, выводов под вентиляцию и лент, "
        "которые он включает — "
        "только из источника; нет — связь по группе и помещению (допущение, лист «Освещение»)",
    )
    power: float | None = Field(
        default=None,
        gt=0,
        description="Мощность потребителя, Вт — только из источника; нет — типовая по виду "
        "и пометке (допущение, лист щита)",
    )

    @model_validator(mode="after")
    def _placement(self) -> ElectricalPoint:
        on_wall = self.wall is not None or self.offset is not None
        if on_wall and self.ceiling is not None:
            raise ValueError("укажите либо wall + offset, либо ceiling — не всё сразу")
        if self.ceiling is None:
            if self.wall is None or self.offset is None:
                raise ValueError("для точки на стене нужны и wall, и offset (или ceiling)")
            if self.height is None:
                raise ValueError("для точки на стене нужна высота height, мм")
        elif self.type not in CEILING_TYPES:
            allowed = ", ".join(sorted(t.value for t in CEILING_TYPES))
            raise ValueError(f"на потолке может быть только {allowed}, а не {self.type.value}")
        if self.ceiling is None and self.type in CEILING_ONLY_TYPES:
            raise ValueError(f"{self.type.value} ставится только на потолок: укажите ceiling")
        if self.keys > 1 and self.type is not PointType.SWITCH:
            raise ValueError("keys (число клавиш) бывает только у switch")
        if self.controls and self.type not in SWITCH_TYPES:
            raise ValueError("controls (что включает) бывает только у выключателя")
        return self


class Board(StrictModel):
    room: str
    wall: str = Field(description="id стены комнаты")
    offset: float = Field(ge=0, description="От начала стены до середины щита, мм")
    height: float
    name: str = "ЩР"
    width: float = Field(default=300, gt=0)


class MediaBox(Board):
    """Low-voltage cabinet (decision 2026-11-11): internet and TV points without a group get a
    line of their own from it. Without it they come from the electrical panel (assumption)."""

    name: str = "ЩСС"


class Cable(StrictModel):
    """Cable of a group; without a group, low-voltage topology (decision 2026-11-17): `to` are
    internet and TV points without a group, each fed by a line of its own from `from` (board,
    media or a low point), see low_links.low_feeds."""

    id: str = Field(pattern=ID_PATTERN)
    from_: str = Field(alias="from", description="board, media или id точки")
    to: list[str] = Field(min_length=1)
    group: str | None = Field(
        default=None,
        description="Группа щита. Без группы — слаботочка: to — интернет и TV без группы, "
        "каждая точка своей линией от from (board, media или слаботочная точка)",
    )
    cable: str = Field(min_length=1, description="Марка/сечение, напр. 3x2.5")
    route: Literal["wall", "ceiling", "floor"] = Field(
        default="wall", description="floor — по полу в стяжке; wall и ceiling — по потолку"
    )
    direct: bool | None = Field(
        default=None,
        description="Каждая точка — своей линией от щита, без коробок. По умолчанию — да "
        "для сечения от 4 мм², выводов к технике и связи (интернет, TV)",
    )


class LedStrip(StrictModel):
    """LED strip along a wall: the part from start to end (mm from the wall start). kind, voltage
    and w_per_m only from the source (decision 2026-12-21, docs/led.md): without them the class
    is taken by the rule of model/led_catalog.py and marked as an assumption."""

    id: str = Field(pattern=ID_PATTERN)
    room: str
    wall: str = Field(description="id стены комнаты")
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    kind: StripKind | None = Field(
        default=None,
        description="Класс ленты (model/led_catalog.py): cob_24_10, cob_24_15, smd_24_5, "
        "cob_12_10. Нет — по правилу, допущение",
    )
    voltage: StripVoltage | None = Field(
        default=None, description="Напряжение ленты из источника, В: 12 или 24"
    )
    w_per_m: float | None = Field(
        default=None, gt=0, le=50, description="Мощность ленты из источника, Вт/м"
    )
    note: str | None = None

    @model_validator(mode="after")
    def _order(self) -> LedStrip:
        if self.end <= self.start:
            raise ValueError(f"end {self.end:g} должен быть больше start {self.start:g}")
        if self.kind is not None and self.voltage is not None:
            cls = STRIP_CLASSES[self.kind]
            if cls.voltage != self.voltage:
                raise ValueError(
                    f"voltage {self.voltage} не совпадает с классом {self.kind} "
                    f"({cls.voltage} В): уберите одно из полей или возьмите другой класс"
                )
        return self


class CableChannel(StrictModel):
    """Cable channel in a wall (decision 2026-11-06): a vertical wide chase from the entry point to
    the exit point, for cables laid later (HDMI behind the TV). Not a load, no group, no line."""

    id: str = Field(pattern=ID_PATTERN)
    room: str
    wall: str = Field(description="id стены комнаты")
    offset: float = Field(ge=0, description="От начала стены до середины канала, мм")
    entry: float = Field(gt=0, description="Высота входа от пола, мм")
    exit: float = Field(gt=0, description="Высота выхода от пола, мм")
    note: str | None = None

    @model_validator(mode="after")
    def _span(self) -> CableChannel:
        if self.entry == self.exit:
            raise ValueError(f"entry и exit совпадают ({self.entry:g} мм): канал нулевой длины")
        return self


class HeatingExclude(StrictModel):
    """Part of a heated floor without cable (decision 2026-11-14): a rectangle along the room
    axes — furniture without legs, a kitchen unit, a bath that plumbing.yaml does not have."""

    at: tuple[float, float] = Field(description="Левый нижний угол, мм от origin помещения")
    size: tuple[float, float] = Field(description="Размер по X и по Y, мм")
    note: str | None = None

    @model_validator(mode="after")
    def _positive(self) -> HeatingExclude:
        if self.size[0] <= 0 or self.size[1] <= 0:
            raise ValueError(f"size {list(self.size)}: обе стороны больше нуля")
        return self


class FloorHeating(StrictModel):
    """Electric floor heating zone (decision 2026-11-14): the floor of a room or of its zone, less
    WALL_GAP from the walls, exclusions and plumbing fixtures; a two-core heating cable from the
    series laid as a serpentine (electrical/floor_heating.py), power behind the controller."""

    id: str = Field(pattern=ID_PATTERN)
    room: str
    thermostat: str = Field(description="id точки type: thermostat — регулятор зоны")
    zone: str | None = Field(
        default=None, description="Имя зоны помещения (rooms[].zones[].name); нет — весь пол"
    )
    exclude: list[HeatingExclude] = Field(
        default_factory=list, description="Где кабеля нет: мебель без ножек, ванна, тумба"
    )
    density: float | None = Field(
        default=None,
        gt=0,
        le=250,
        description="Плотность, Вт/м² — только из источника; нет — 150 допущением",
    )
    length: float | None = Field(
        default=None,
        gt=0,
        le=300,
        description="Длина греющей секции, м — только из источника; нет — подбор из ряда серии",
    )
    series: str = Field(
        default=DEFAULT_SERIES, description="Серия кабеля из каталога (model/heating_catalog.py)"
    )
    area: float | None = Field(
        default=None,
        gt=0,
        le=500,
        description="Площадь обогрева по источнику, м² (S= на листе тёплого пола): код сверяет "
        "с раскладкой; нет — не сверяется",
    )
    fixtures: list[HeatingExclude] = Field(
        default_factory=list,
        description="Пятна сантехприборов из plumbing.yaml — ставит код при проверке, в YAML "
        "не пишется",
    )
    furniture: list[HeatingExclude] = Field(
        default_factory=list,
        description="Глухая мебель из furniture.yaml — ставит код при проверке, в YAML не пишется",
    )
    auto: bool = Field(
        default=False,
        description="Зона построена кодом по регулятору без записи floor_heating (допущение) — "
        "ставит код, в YAML не пишется",
    )

    @field_validator("series")
    @classmethod
    def _series(cls, value: str) -> str:
        if value not in SERIES:
            raise ValueError(f"серии «{value}» нет в каталоге: {', '.join(sorted(SERIES))}")
        return value


class Electrical(StrictModel):
    units: Literal["mm"] = "mm"
    mode: ElectricalMode = Field(
        default="standard",
        description="Раскладка: economy — меньше автоматов; standard — помещения отдельными "
        "группами; proper — по правильному",
    )
    route: Literal["ceiling", "floor"] | None = Field(
        default=None,
        description="Трасса групп без своего кабеля в cables: floor — по полу в стяжке; "
        "нет — по потолку. Ставит вариант проводки (variant.yaml) или источник",
    )
    routes: list[Literal["ceiling", "floor"]] | None = Field(
        default=None,
        min_length=1,
        description="Трассы, допустимые в проекте (варианты проводки): [ceiling] — по полу "
        "проводки не будет. Нет — обе; только со слов заказчика или из источника",
    )
    distribution: Distribution = Field(
        default="boxes",
        description="Разводка: boxes — через распаечные коробки; loop — розетки шлейфом через "
        "подрозетники. Ставит вариант проводки (variant.yaml)",
    )
    path: WirePath | None = Field(
        default=None,
        description="Трассы по потолку и полу: right — под прямыми углами; shortest — кратчайшим "
        "путём; axes — под прямыми углами, по потолку по осям помещения: коробки на одной линии, "
        "от неё по оси к каждому спуску. Нет — по mode (economy → shortest). Ставит вариант "
        "проводки",
    )
    conduit: Conduit | None = Field(
        default=None,
        description="Гофра (по полу она обязательна всегда): none — нет; ceiling — на потолке; "
        "walls — на потолке и в стенах. Нет — по mode (proper → ceiling). Ставит вариант проводки",
    )
    plaster: Plaster = Field(
        default="after",
        description="Монтаж кабеля: after — после штукатурки, в штробах; before — до неё, штроб "
        "нет, кроме линий в гофре. Ставит вариант проводки",
    )
    rough_light: bool = Field(
        default=False,
        description="Черновой свет на время ремонта: в смете патрон, лампа и черновой выключатель "
        "на помещение. Ставит вариант проводки",
    )
    panel_labels: bool = Field(
        default=True,
        description="Маркировка щита: наклейка с номером и назначением на каждый аппарат, в "
        "смете — одна позиция по фиксированной цене. Нет — щит без наклеек. Ставит вариант "
        "проводки",
    )
    insulation_test: bool = Field(
        default=True,
        description="Замер сопротивления изоляции мегаомметром с протоколом, в смете — по "
        "числу силовых групп. Нет — без замера. Ставит вариант проводки",
    )
    protection_test: bool = Field(
        default=False,
        description="Проверка защиты прибором с протоколом: срабатывание УЗО и дифавтоматов "
        "(ток и время отключения) и ток короткого замыкания (петля «фаза — ноль») на каждой "
        "силовой группе, в смете — по числу силовых групп. Нет — без проверки. Ставит вариант "
        "проводки",
    )
    loop_conduit: LoopConduit = Field(
        default="separate",
        description="Шлейф в гофре на спуске к точке: separate — приход и уход в двух гофрах; "
        "shared — в одной гофре большего диаметра. Только где спуски в гофре. Ставит вариант "
        "проводки",
    )
    light_wiring: LightWiring = Field(
        default="boxes",
        description="Свет: boxes — через распаечные коробки; chain — без коробок: щит → "
        "выключатель → его светильники по очереди, петля 0,6 м на каждом потолочном. Ставит "
        "вариант проводки",
    )
    led_supply: LedSupply = Field(
        default="room",
        description="Блоки питания LED: room — у ленты, к выводу 230 В от коробки света; board — "
        "в щите на DIN-рейке, к каждому выводу своя линия 12 В от щита. Ставит вариант проводки",
    )
    groups: dict[str, Group] = Field(
        default_factory=dict, description="Группы щита по имени (QF4): назначение, автомат"
    )
    points: list[ElectricalPoint] = Field(default_factory=list)
    board: Board | None = None
    media: MediaBox | None = Field(
        default=None,
        description="Слаботочный щит: от него — линии к интернету и TV без группы, каждой точке "
        "своя. Только из источника; нет — от электрощита (допущение)",
    )
    cables: list[Cable] = Field(default_factory=list)
    led_strips: list[LedStrip] = Field(default_factory=list)
    cable_channels: list[CableChannel] = Field(default_factory=list)
    floor_heating: list[FloorHeating] = Field(
        default_factory=list,
        description="Зоны электрического тёплого пола: кабель змейкой, лист «Тёплый пол»",
    )
    heating_rooms: dict[str, str] = Field(
        default_factory=dict,
        description="Регулятор без записи floor_heating → где его автозона: id помещения, "
        "«помещение:зона» или none — без тёплого пола. Ответ на вопрос heating_<id> (строит код)",
    )
    panel: PanelSetup = Field(default_factory=PanelSetup, description="Щит в лицо: схема, ввод")

    @property
    def shortest_path(self) -> bool:
        """Ceiling and floor routes at any angle, along the shortest path."""
        return (self.path or mode_path(self.mode)) == "shortest"

    @property
    def axes_path(self) -> bool:
        """Ceiling routes along the room axes (decision 2026-12-18, electrical/axes.py)."""
        return (self.path or mode_path(self.mode)) == "axes"

    @property
    def conduit_level(self) -> Conduit:
        return mode_conduit(self.mode) if self.conduit is None else self.conduit

    _conduit = field_validator("conduit", mode="before")(old_conduit)

    @model_validator(mode="after")
    def _routes(self) -> Electrical:
        if self.routes is None:
            return self
        if len(set(self.routes)) != len(self.routes):
            raise ValueError("routes: трассы не повторяются")
        if self.route is not None and self.route not in self.routes:
            raise ValueError(f"route: {self.route} — такой трассы нет в routes {list(self.routes)}")
        if "floor" not in self.routes and any(c.route == "floor" for c in self.cables):
            raise ValueError(f"cables: трасса floor не входит в routes {list(self.routes)}")
        return self
