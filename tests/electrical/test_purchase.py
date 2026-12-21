"""Material purchase (electrical/purchase.py): every estimate material has a reserve group, and
to_buy adds the reserve and rounds up to 0.1 m, a whole piece and whole packs."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from floorplan_engine.electrical.estimate.items import LINES
from floorplan_engine.electrical.purchase import (
    load_reserves,
    materials,
    parse_reserves,
    to_buy,
    unreserved,
)


def _group(key: str, reserve: float, lines: list[str]) -> dict[str, Any]:
    return {"key": key, "reserve": reserve, "lines": lines}


def test_every_material_has_a_reserve_group() -> None:
    assert unreserved(load_reserves(), materials()) == []


def test_materials_are_the_non_work_keys() -> None:
    keys = materials()
    assert "cable" in keys and "socket_box" in keys
    assert not any(k.startswith("work.") for k in keys)
    assert len(keys) == sum(1 for k in LINES if not k.startswith("work."))


def test_approved_reserves() -> None:
    reserves = load_reserves()
    assert reserves.reserve("cable.3x2.5") == 0.10
    assert reserves.reserve("conduit.20") == 0.10
    assert reserves.reserve("conduit_clip.20") == 0.05
    assert reserves.reserve("socket_box") == 0.05
    assert reserves.reserve("breaker.C16") == 0
    # Floor heating sections are bought by the piece, without reserve (decision 2026-12-21)
    assert reserves.reserve("heating_cable.12") == 0


def test_unknown_key_has_no_reserve() -> None:
    assert load_reserves().reserve("gypsum") == 0
    assert load_reserves().reserve("work.cable") == 0


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"groups": [_group("a", 0.1, ["nope"])]}, "groups[0].lines[0]: нет материала nope"),
        (
            {"groups": [_group("a", 0.1, ["cable"]), _group("b", 0, ["cable"])]},
            "groups[1].lines[0]: материал cable уже в группе a",
        ),
        (
            {"groups": [_group("a", 0.1, ["cable"]), _group("a", 0, ["conduit"])]},
            "groups[1].key: группа a уже есть",
        ),
        ({"groups": [_group("a", 0.6, ["cable"])]}, "less than or equal to 0.5"),
        ({"groups": [_group("a", 0.1, ["work.cable"])]}, "нет материала work.cable"),
    ],
)
def test_catalog_errors(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message.replace("[", r"\[").replace("]", r"\]")):
        parse_reserves(data, materials())


def test_metres_round_up_to_a_tenth_without_float_tail() -> None:
    p = to_buy(380, "м", 0.10)
    assert (p.with_reserve, p.to_buy, p.packs) == (418.0, 418.0, None)
    assert to_buy(304.9, "м", 0.10).to_buy == 335.4  # 335.39 → 335.4


def test_pieces_round_up_to_a_whole_piece() -> None:
    assert to_buy(81, "шт", 0.05).to_buy == 86  # 85.05 → 86
    assert to_buy(7, "шт", 0).to_buy == 7


def test_packs_round_up_to_whole_packs() -> None:
    cable = to_buy(380, "м", 0.10, pack_qty=100)
    assert (cable.with_reserve, cable.packs, cable.to_buy) == (418.0, 5, 500.0)
    clips = to_buy(657, "шт", 0.05, pack_qty=100)
    assert (clips.with_reserve, clips.packs, clips.to_buy) == (690.0, 7, 700.0)
    exact = to_buy(400, "м", 0, pack_qty=100)
    assert (exact.packs, exact.to_buy) == (4, 400.0)


def test_no_need_buys_nothing() -> None:
    p = to_buy(0, "м", 0.10, pack_qty=100)
    assert (p.packs, p.to_buy) == (0, 0.0)


@pytest.mark.parametrize(
    ("need", "reserve", "pack", "message"),
    [
        (-1, 0.1, None, "need"),
        (1, -0.1, None, "reserve"),
        (1, 0.51, None, "reserve"),
        (1, 0.1, 0, "pack_qty"),
        (1, 0.1, True, "pack_qty"),
    ],
)
def test_to_buy_rejects_bad_input(need: float, reserve: float, pack: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        to_buy(need, "м", reserve, pack)
