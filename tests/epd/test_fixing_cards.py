"""Cards and side tables of the fixing rows on the ceiling views (decisions 2026-12-20 and
2026-12-22, epd/fixing_cards.py)."""

from __future__ import annotations

from floorplan_engine.electrical.fixing_layout import fixing_layout
from floorplan_engine.epd.fixing_cards import fixing_cards, fixing_tables
from tests.electrical.test_fixing_layout import _room


def test_every_row_spot_and_drop_has_a_card_with_its_binding() -> None:
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    cards = fixing_cards(rough, wiring, "ru")
    row = rough.rows[0]
    spot = row.spots[0]
    card = cards[row.spot_key(spot)]
    assert card.title.startswith(f"Крепление {spot.label} — ")
    rows = dict(card.rows)
    assert rows["Где"].startswith(f"X {spot.x:.0f} от ")
    assert rows["Привязка ряда"] == row.binding("ru")
    assert "Площадка 1" in rows  # bare cable: the lines on each pad
    data = card.fixing
    assert data is not None
    assert data["x"] == spot.x and data["y"] == spot.y and data["row"] == row.label
    assert data["stacks"] and data["x_from"] == row.left
    assert cards[row.key].fixing is not None
    drop = rough.drops[0]
    dcard = cards[drop.key]
    assert dcard.title.startswith(f"Спуск по стене {drop.code}")
    assert "Дюбель-хомут" in dict(dcard.rows)["Крепления"]
    assert dcard.fixing is not None and dcard.fixing["elevation"].startswith("elevation:")
    assert "fixing" in dcard.as_dict()
    assert set(cards) == {
        *(r.key for r in rough.rows),
        *(r.spot_key(s) for r in rough.rows for s in r.spots),
        *(d.key for d in rough.drops),
    }


def test_conduit_clip_spots_list_lines_and_drops_name_the_clip() -> None:
    plan, contours, elec, wiring = _room("walls")
    rough = fixing_layout(plan, contours, elec, wiring)
    cards = fixing_cards(rough, wiring, "uk")
    spot = rough.rows[0].spots[0]
    assert "Лінії" in dict(cards[rough.rows[0].spot_key(spot)].rows)
    drop = cards[rough.drops[0].key]
    # The clip by its conduit Ø (2026-12-20), as the estimate counts it
    assert "Кліпса, гофра 20 мм" in dict(drop.rows)["Кріплення"]
    assert drop.fixing is not None and drop.fixing["item"] == "conduit_clip.20"


def test_side_tables_a_rows_table_per_view() -> None:
    """The elevations side panel (2026-12-22): a rows table per plane view, a line per row
    (FixingRow.cells; not on the sheet since 2026-12-23); a line lights its row and spots. No
    wall drops table: the drops are on the wall elevations."""
    plan, contours, elec, wiring = _room()
    rough = fixing_layout(plan, contours, elec, wiring)
    (rows,) = fixing_tables(rough, "ru")
    assert rows.title == "Ряды креплений — Комната, потолок"
    assert rows.columns == ("Ряд", "Ось ряда", "Первое", "Шаг", "Мест", "Что")
    assert len(rows.rows) == len(rough.rows)
    first = rows.rows[0]
    assert first.cells == rough.rows[0].cells("ru")
    assert first.keys == (
        rough.rows[0].key,
        *(rough.rows[0].spot_key(s) for s in rough.rows[0].spots),
    )
