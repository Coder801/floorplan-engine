"""Card of an LED strip (`led_strip:<id>`, decision 2026-12-21, docs/led.md «Карточка ленты»):
the strip class, length, power and current, what feeds it (output, group, switch), the supply
(rating, voltage, where, load), the cable from the supply to the strip, the feed and the voltage
drop over the chain, the profile. Numbers come from electrical/led_supply.py; an assumed class
is marked as such.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from floorplan_engine.electrical.led_supply import (
    DROP_MAX,
    LedLine,
    LedLoad,
    StripFeed,
    led_lines,
    output_loads,
    strip_feed,
    strip_metres,
)
from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.epd.object_info import ObjectInfo, metres, text
from floorplan_engine.model.led_catalog import STRIP_CLASSES
from floorplan_engine.model.schema import Electrical, Plan
from floorplan_engine.model.texts import Language

AT_STRIP_MM = 50  # a shorter line: the supply is right at the strip


def _dec(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def _num(x: float) -> str:
    """A number without trailing zeros and with a comma: 4.8 → "4,8", 10.0 → "10"."""
    return f"{x:g}".replace(".", ",")


def strip_cards(
    plan: Plan,
    elec: Electrical,
    wiring: Wiring | None,
    numbers: Mapping[str, int],
    wall: Callable[[str, str], str],
) -> dict[str, ObjectInfo]:
    """Cards of the LED strips; numbers are the point numbers of the electrical sheet, wall gives
    the wall code by (room, wall)."""
    lang = plan.language
    rooms = {r.id: r for r in plan.rooms}
    loads = output_loads(elec, plan)
    lines = led_lines(wiring, loads)
    by_strip: dict[str, tuple[LedLoad, StripFeed]] = {
        f.strip: (ld, f) for ld in loads for f in ld.feeds if f.strip is not None
    }
    switches: dict[str, list[str]] = {}
    for lk in switch_links(elec, plan):
        for t in lk.targets:
            switches.setdefault(t, []).append(lk.switch)
    out: dict[str, ObjectInfo] = {}
    for strip in elec.led_strips:
        room = rooms.get(strip.room)
        found = by_strip.get(strip.id)
        ld = found[0] if found else None
        f = found[1] if found else strip_feed(strip, None, room)
        rows = [
            (text("room", lang), room.name if room else strip.room),
            (text("wall", lang), wall(strip.room, strip.wall)),
            (text("strip", lang), _class_row(f, lang)),
            (
                text("strip_load", lang),
                text(
                    "strip_load_value",
                    lang,
                    m=_dec(strip_metres(strip), 2),
                    w=_dec(f.power),
                    a=_dec(f.current, 2),
                ),
            ),
        ]
        if ld is None:
            rows.append((text("feed", lang), text("strip_no_output", lang)))
        else:
            sw = switches.get(strip.id) or switches.get(ld.point) or []
            rows += [
                (text("feed", lang), _feed_row(ld, sw, numbers, lang)),
                (text("psu", lang), _psu_row(ld, lang)),
            ]
            line = lines.get(ld.point)
            if line is not None:
                rows += _line_rows(line, f, lang)
        rows.append((text("strip_feed", lang), _how_row(f, lang)))
        rows.append(
            (text("profile", lang), text("profile_value", lang, m=_dec(strip_metres(strip), 2)))
        )
        if strip.note:
            rows.append((text("note", lang), strip.note))
        out[f"led_strip:{strip.id}"] = ObjectInfo(f"{text('led', lang)} · {strip.id}", tuple(rows))
    return out


def _class_row(f: StripFeed, lang: Language) -> str:
    cls = STRIP_CLASSES[f.kind]
    key = "strip_class_assumed" if f.kind_assumed or f.w_assumed else "strip_class"
    return text(key, lang, tech=cls.tech, v=f.voltage, w=_num(f.w_per_m))


def _feed_row(ld: LedLoad, switches: list[str], numbers: Mapping[str, int], lang: Language) -> str:
    parts = [text("strip_output", lang, n=numbers.get(ld.point, ld.point))]
    parts.append(text("strip_group", lang, g=ld.group) if ld.group else text("no_group", lang))
    ordered = sorted(switches, key=lambda s: numbers.get(s, 0))
    parts += [text("strip_switch", lang, n=numbers.get(s, s)) for s in ordered]
    return " · ".join(parts)


def _psu_row(ld: LedLoad, lang: Language) -> str:
    if ld.oversize:
        return text("psu_over", lang, w=ld.supply, v=ld.voltage)
    return text(
        "psu_value",
        lang,
        w=ld.supply,
        v=ld.voltage,
        where=text(f"psu_{ld.place}", lang),
        pct=round(ld.usage * 100),
    )


def _line_rows(line: LedLine, f: StripFeed, lang: Language) -> list[tuple[str, str]]:
    own = next((s for s in line.strips if s.strip == f.strip), None)
    if own is None:
        return []
    key = "strip_cable_value" if own.length_mm >= AT_STRIP_MM else "strip_cable_at"
    cable = text(key, lang, s=_num(line.section), l=metres(own.length_mm))
    key = "strip_drop_value" if own.drop <= DROP_MAX + 1e-9 else "strip_drop_over"
    drop = text(
        key,
        lang,
        t=_dec(own.drop * 100),
        max=_num(DROP_MAX * 100),
        c=_dec(own.cable_drop * 100),
        s=_dec(own.strip_drop * 100),
    )
    return [(text("strip_cable", lang), cable), (text("strip_drop", lang), drop)]


def _how_row(f: StripFeed, lang: Language) -> str:
    if f.feed == "one":
        return text("feed_one", lang, end=text(f"end_{f.near}", lang))
    if f.feed == "both":
        return text("feed_both", lang)
    return text("feed_split", lang, n=f.pieces)
