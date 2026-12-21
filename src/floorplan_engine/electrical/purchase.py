"""Material purchase: how much to buy of an estimate material (docs/purchasing.md, "К покупке:
запас и упаковка").

The reserve is data (purchase.yaml next to this module): every estimate material, by its base
key (estimate.items.split_key: `cable.3x2.5` goes as `cable`), belongs to exactly one group with
its reserve share; a test checks that every material of LINES has a group (unreserved), like
unstaged of the work stages. A studio or a project reserve (later, in the service) overrides it.

To buy = need × (1 + reserve), rounded up to 0.1 for metres and to a whole piece otherwise, then
up to whole packs when the product has a pack size. Decimal arithmetic: 380 m × 1.1 is 418 m,
not 418.1 from a float tail. Pure and deterministic: the service sums the need from the work
tasks and calls to_buy.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from functools import cache
from pathlib import Path

import yaml
from pydantic import Field, ValidationInfo, model_validator

from floorplan_engine.electrical.estimate.items import LINES, WORK_PREFIX, split_key
from floorplan_engine.model.schema import StrictModel

PURCHASE_FILE = Path(__file__).with_name("purchase.yaml")
MAX_RESERVE = 0.5
METRE = "м"  # a unit bought by length: rounded to 0.1, the rest — to a whole piece
LENGTH_STEP = Decimal("0.1")


class ReserveGroup(StrictModel):
    key: str = Field(pattern=r"^[a-z_]+$")
    reserve: float = Field(ge=0, le=MAX_RESERVE)
    lines: tuple[str, ...] = Field(min_length=1, description="Базовые ключи материалов сметы")


class ReserveCatalog(StrictModel):
    """purchase.yaml: reserve groups, validated against the material keys passed as the
    validation context {"lines": keys}."""

    groups: tuple[ReserveGroup, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self, info: ValidationInfo) -> ReserveCatalog:
        known: Collection[str] = (info.context or {}).get("lines", ())
        seen: dict[str, str] = {}  # material key → group
        keys: set[str] = set()
        for k, group in enumerate(self.groups):
            where = f"groups[{k}]"
            if group.key in keys:
                raise ValueError(f"{where}.key: группа {group.key} уже есть")
            keys.add(group.key)
            for j, line in enumerate(group.lines):
                if line not in known:
                    raise ValueError(f"{where}.lines[{j}]: нет материала {line} в смете")
                if line in seen:
                    raise ValueError(
                        f"{where}.lines[{j}]: материал {line} уже в группе {seen[line]}"
                    )
                seen[line] = group.key
        return self

    def reserve(self, key: str) -> float:
        """Reserve share of an estimate key (with its parameter or not); a key of no group — a
        manual line, a work — 0."""
        base = split_key(key)[0]
        return next((g.reserve for g in self.groups if base in g.lines), 0.0)


def materials(known: Collection[str] = tuple(LINES)) -> list[str]:
    """Material keys of the estimate: the keys of LINES that are not works."""
    return [k for k in known if not k.startswith(WORK_PREFIX)]


def parse_reserves(data: object, known: Collection[str]) -> ReserveCatalog:
    return ReserveCatalog.model_validate(data or {}, context={"lines": known})


@cache
def load_reserves() -> ReserveCatalog:
    """The electrical reserves shipped with the code (purchase.yaml)."""
    return parse_reserves(yaml.safe_load(PURCHASE_FILE.read_text("utf-8")), materials())


def unreserved(catalog: ReserveCatalog, known: Collection[str]) -> list[str]:
    """Material keys in no group: their reserve would silently be 0."""
    grouped = {line for g in catalog.groups for line in g.lines}
    return [k for k in known if k not in grouped]


@dataclass(frozen=True)
class Purchase:
    need: float  # needed by the tasks, without reserve
    reserve: float  # share: 0.1 — 10 %
    with_reserve: float  # need with reserve, rounded up to 0.1 m or a whole piece
    pack_qty: int | None  # pieces or metres in a pack; None — sold by the unit
    packs: int | None  # whole packs to buy; None without a pack size
    to_buy: float  # what to buy: packs × pack_qty, or with_reserve


def _up(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(ROUND_CEILING) * step


def to_buy(need: float, unit: str, reserve: float, pack_qty: int | None = None) -> Purchase:
    """How much to buy: need × (1 + reserve), up to 0.1 m (unit "м") or a whole piece, then up
    to whole packs. Need 0 — nothing to buy, not one pack."""
    if need < 0:
        raise ValueError(f"need: {need} — количество не меньше 0")
    if not 0 <= reserve <= MAX_RESERVE:
        raise ValueError(f"reserve: {reserve} — запас от 0 до {MAX_RESERVE}")
    if pack_qty is not None and (isinstance(pack_qty, bool) or pack_qty < 1):
        raise ValueError(f"pack_qty: {pack_qty} — в упаковке целое число больше 0")
    step = LENGTH_STEP if unit == METRE else Decimal(1)
    total = _up(Decimal(str(need)) * (1 + Decimal(str(reserve))), step)
    if pack_qty is None:
        return Purchase(need, reserve, float(total), None, None, float(total))
    packs = int(_up(total / pack_qty, Decimal(1)))
    return Purchase(need, reserve, float(total), pack_qty, packs, float(packs * pack_qty))
