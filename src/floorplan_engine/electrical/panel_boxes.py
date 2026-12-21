"""Boxes beside the panel (panel.py): the battery box of a hybrid inverter (DcBox: battery
breaker by discharge current, solar strings) and the LED supplies box under the panel (LedBox,
decision 2026-11-13) with its weak spots.
"""

from __future__ import annotations

from dataclasses import replace

from floorplan_engine.electrical.led_supply import STRIP_DEFAULT_M, led_loads
from floorplan_engine.electrical.panel_parts import DcBox, Device, LedBox, Warning, both
from floorplan_engine.electrical.panel_rails import choose_enclosure
from floorplan_engine.electrical.panel_text import text
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan
from floorplan_engine.model.texts import Language

INVERTER_KW = 5.0  # inverter power without data (assumption)
BATTERY_V = 48  # battery voltage without data (assumption)
DC_RATINGS = (63, 80, 100, 125, 160, 200, 250)  # battery DC breaker series, A
# Copper single-core battery cable by breaker (short, up to 3 m), mm²
BATTERY_CABLE = {63: 16, 80: 25, 100: 25, 125: 35, 160: 50, 200: 70, 250: 95}
PV_A = 16  # solar string breaker, A DC


def build_dc(elec: Electrical, lang: Language) -> DcBox:
    """Battery box: discharge current is inverter power over battery voltage; the breaker is the
    nearest in the series with a 10 % margin, the cable follows the breaker; each solar string
    gets a breaker and a surge protector."""
    setup = elec.panel
    voltage = setup.battery_voltage or BATTERY_V
    power = setup.backup_power or INVERTER_KW
    amps_ = power * 1000 / voltage
    rating = next((r for r in DC_RATINGS if r >= amps_ * 1.1), DC_RATINGS[-1])
    devices = [Device("QB1", DeviceKind.DC_BATTERY, f"{rating} А DC 2P", text("dc_battery", lang))]
    strings = setup.pv_strings or 0
    for k in range(1, strings + 1):
        devices.append(
            Device(f"QP{k}", DeviceKind.DC_BREAKER, f"{PV_A} А DC 2P", text("dc_pv", lang, n=k))
        )
        devices.append(Device(f"FP{k}", DeviceKind.DC_SPD, "PV 1000 В", text("dc_spd", lang, n=k)))
    devices = [replace(d, brand=setup.brand) for d in devices]
    enclosure, rows, _ = choose_enclosure(devices)
    return DcBox(
        tuple(devices),
        enclosure,
        tuple(tuple(r) for r in rows),
        voltage,
        setup.battery_voltage is None,
        setup.battery_capacity,
        power,
        setup.backup_power is None,
        amps_,
        rating,
        BATTERY_CABLE[rating],
        strings,
    )


def build_led_box(plan: Plan, elec: Electrical) -> LedBox | None:
    """LED box: supplies G1, G2… in model order of the outputs, titled by what they light
    (led_title); None without outputs fed from the panel."""
    loads = led_loads(elec, plan)
    if not loads:
        return None
    lang = plan.language
    rooms = {r.id: r.name for r in plan.rooms}
    points = {p.id: p for p in elec.points}
    devices = [
        Device(
            f"G{k}",
            DeviceKind.LED_PSU,
            f"{ld.supply} Вт {ld.voltage} В",
            led_title(points[ld.point], rooms.get(ld.room, ld.room), lang),
            assumed=ld.power_assumed,
            brand=elec.panel.brand,
            watts=ld.supply,
            point=ld.point,
        )
        for k, ld in enumerate(loads, 1)
    ]
    enclosure, rows, _ = choose_enclosure(devices)
    return LedBox(tuple(devices), enclosure, tuple(tuple(r) for r in rows), tuple(loads))


def led_title(point: ElectricalPoint, room: str, lang: Language) -> str:
    """LED supply line, like a group purpose: what it lights — room ("Подсветка шкафа —
    Спальня"); what comes from the output note, without one "Подсветка LED"."""
    note = (point.note or "").strip()
    what = note[:1].upper() + note[1:] if note else text("led_what", lang)
    return text("led_psu", lang, what=what, room=room)


def led_spots(led: LedBox) -> list[Warning]:
    """LED box weak spots: strips the model does not describe (STRIP_DEFAULT_M assumed) and a
    strip above the largest supply."""
    out: list[Warning] = []
    guessed = [ld.point for ld in led.loads if ld.metres_assumed and ld.power_assumed]
    if guessed:
        m = f"{STRIP_DEFAULT_M:g}"
        out.append(Warning("minor", both("w_led_strip", p=", ".join(guessed), m=m)))
    for ld in led.loads:
        if ld.oversize:
            warn = both("w_led_big", p=ld.point, w=f"{ld.power:g}", s=ld.supply)
            out.append(Warning("major", warn, ld.group))
    return out
