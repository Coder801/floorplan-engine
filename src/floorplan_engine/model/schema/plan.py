"""room.yaml (Plan): rooms with their walls, openings and zones, the title block
(SheetInfo) and the studio profile (Studio)."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from floorplan_engine.model.schema.base import ID_PATTERN, StrictModel
from floorplan_engine.model.texts import Language


class WallMaterial(StrEnum):
    """What a wall is built of: the chase price depends on it (estimate/quantities.py)."""

    CONCRETE = "concrete"  # monolith, reinforced concrete panel
    CLAYDITE = "claydite"  # expanded clay concrete block
    BRICK = "brick"
    AERATED = "aerated"  # aerated or foam concrete block


class Wall(StrictModel):
    id: str = Field(pattern=ID_PATTERN, description="Уникален в комнате: w1, w2…")
    name: str | None = Field(
        default=None,
        min_length=1,
        description="Описание стены для людей («стена с телевизором»): заменяет описание, "
        "которое код строит сам (что за стеной, окна и двери); код стены «2.C» остаётся",
    )
    length: float = Field(gt=0, description="Длина по внутреннему контуру, мм")
    turn: float = Field(
        default=90, gt=0, lt=360, description="Внутренний угол к следующей стене, градусы"
    )
    thickness: float | None = Field(
        default=None, gt=0, description="Толщина, мм; по умолчанию default_wall_thickness"
    )
    bearing: bool = Field(default=False, description="Несущая стена (штрихуется)")
    partition: bool = Field(
        default=False,
        description="Ненесущая перегородка любой толщины (из источника или со слов заказчика): "
        "трубы сквозь неё можно",
    )
    material: WallMaterial | None = Field(
        default=None,
        description="Материал стены: concrete | claydite | brick | aerated; "
        "по умолчанию default_wall_material",
    )

    @model_validator(mode="after")
    def _bearing_or_partition(self) -> Wall:
        if self.bearing and self.partition:
            raise ValueError("стена не может быть и несущей (bearing), и перегородкой (partition)")
        return self


class OpeningType(StrEnum):
    DOOR = "door"
    WINDOW = "window"
    OPENING = "opening"  # opening without a door or window


class Opening(StrictModel):
    id: str = Field(pattern=ID_PATTERN)
    wall: str = Field(description="id стены в этой комнате")
    type: OpeningType
    offset: float = Field(ge=0, description="От начала стены до края проёма, мм")
    width: float = Field(gt=0)
    sill: float | None = Field(default=None, ge=0, le=3000, description="Высота подоконника")
    height: float | None = Field(default=None, gt=0, le=3000, description="Высота проёма")
    hinge: Literal["start", "end"] = Field(
        default="start", description="Петли двери со стороны начала или конца стены"
    )
    swing: Literal["in", "out"] = Field(default="in", description="Открывание внутрь/наружу")

    @model_validator(mode="after")
    def _sill_only_for_windows(self) -> Opening:
        if self.sill is not None and self.type is not OpeningType.WINDOW:
            raise ValueError("подоконник (sill) бывает только у окна (type: window)")
        return self


class Zone(StrictModel):
    """Part of an open-plan room by its walls: "Кухня-вітальня", "Передпокій" (model/zones.py)."""

    name: str = Field(min_length=1)
    walls: list[str] = Field(
        min_length=1,
        description="id стен зоны: точки на них и потолочные точки, ближайшие к ним, — в зоне",
    )


class Room(StrictModel):
    id: str = Field(pattern=ID_PATTERN, description="Латиница, цифры, _ и -")
    name: str = Field(min_length=1)
    origin: tuple[float, float] = (0.0, 0.0)
    start_angle: float = Field(
        default=90, description="Направление первой стены, градусы (90 — вверх)"
    )
    walls: list[Wall] = Field(min_length=3)
    openings: list[Opening] = Field(default_factory=list)
    wet: bool = Field(
        default=False,
        description="Влажное помещение (санузел, ванная, прачечная): распаечные коробки — "
        "снаружи у двери; внутри (IP44) — только если там нет места",
    )
    zones: list[Zone] = Field(
        default_factory=list,
        description="Зоны помещения без стен между ними (кухня-гостиная и прихожая): имя зоны "
        "идёт в назначение групп и подписи точек вместо имени помещения",
    )

    @model_validator(mode="after")
    def _zone_walls(self) -> Room:
        ids = {w.id for w in self.walls}
        seen: set[str] = set()
        for z in self.zones:
            for w in z.walls:
                if w not in ids:
                    raise ValueError(f"зона «{z.name}»: в помещении нет стены {w}")
                if w in seen:
                    raise ValueError(f"зона «{z.name}»: стена {w} уже в другой зоне")
                seen.add(w)
        return self

    def wall_index(self, wall_id: str) -> int | None:
        """Wall index in the walk by its id; None if there is no such wall."""
        return next((k for k, w in enumerate(self.walls) if w.id == wall_id), None)


SheetFormat = Literal["auto", "A4", "A3", "A2", "A1", "A0"]


class Signature(StrictModel):
    role: str = Field(min_length=1, max_length=12, description="Разраб., Пров., Н.контр. …")
    name: str = Field(default="", max_length=20)
    date: str | None = Field(default=None, description="ММ.ГГ; по умолчанию — дата сборки")


class SheetInfo(StrictModel):
    """Title block per form 3 of DSTU B A.2.4-4:2009: box numbers are in the field descriptions."""

    code: str = Field(default="", description="Графа 1: обозначение документа")
    object: str | None = Field(default=None, description="Графа 2: объект; по умолчанию name")
    building: str = Field(default="", description="Графа 3: здание, помещение")
    stage: str = Field(default="", max_length=3, description="Графа 6: стадия (П, Р)")
    organization: str = Field(default="", description="Графа 9: организация")
    format: SheetFormat = Field(default="auto", description="Формат листа (ГОСТ 2.301 по ДСТУ)")
    signatures: list[Signature] = Field(default_factory=list, max_length=8)


class Studio(StrictModel):
    """Studio profile (studio.yaml next to the project folders): shared title block boxes.

    Applied to the `sheet` of every project where that box is empty. Boxes specific to a
    project (designation, object, building) are not set here.
    """

    organization: str = Field(default="", description="Графа 9: организация")
    stage: str = Field(default="", max_length=3, description="Графа 6: стадия (П, Р)")
    signatures: list[Signature] = Field(default_factory=list, max_length=8)


CEILING_MIN = 2000  # ceiling height, mm: editable in the viewer from 2 to 4 m
CEILING_MAX = 4000


class Plan(StrictModel):
    units: Literal["mm"] = "mm"
    name: str = Field(min_length=1)
    default_wall_thickness: float = Field(gt=0)
    default_wall_material: WallMaterial | None = Field(
        default=None,
        description="Материал стен без своего material; не задан — материал не известен, "
        "штроба в смете — без материала",
    )
    ceiling_height: float = Field(
        default=2700, gt=0, description="Высота потолка, мм; не задана — 2700 (допущение)"
    )
    rooms: list[Room] = Field(min_length=1)
    source: Literal["photo", "text", "measured"]
    language: Language = Field(default="ru", description="Язык надписей на чертеже: ru | uk")
    sheet: SheetInfo = Field(default_factory=SheetInfo)
