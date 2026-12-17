"""Junction boxes of a wet room (`wet: true`: a bathroom, a shower room; decision 2026-12-11)
stand outside it, by its door, in the dry room the door leads to (on its ceiling, decision
2026-12-14; on the wall with the door for a floor route): IEC 60364-7-701 (ДСТУ HD
60364-7-701) bans junction boxes in zones 0–2, the walls of a bathroom go under tiles and the
ceiling under a stretch ceiling (no access to a box), and there is condensation.

- wet_exits: the doors (and passages without a door) of a wet room into dry rooms, as the dry
  room's wall and the door span on it; the door may be recorded in either room (the other one
  then has an `opening` there or nothing). The box spot by the door is chosen by
  box_spots.outside_spot;
- a box inside a wet room is the fallback (no door into a dry room, or no free spot by it): on
  its ceiling (on a wall for a floor route), it is IP44 and gets a warning for the report
  (wet_note): access to it (a hatch), and, below ZONE_TOP_MM from the floor, a check that it is
  out of zones 0–2 of the bath and the shower (the wiring knows nothing of the bath: it is in
  plumbing.yaml, a layer above).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from floorplan_engine.model.geometry import RoomGeometry, point_in_polygon
from floorplan_engine.model.schema import OpeningType
from floorplan_engine.model.texts import Language
from floorplan_engine.model.wall_names import BEHIND_PROBE_MM, facing_segments

# Zones 1 and 2 of a bath or shower end this high above the floor (IEC 60364-7-701): a box under
# the ceiling above it is out of them whatever the bath
ZONE_TOP_MM = 2250.0

WET_TEXT: dict[str, dict[Language, str]] = {
    "inside": {
        "ru": "коробка {label} ({group}) стоит в мокром помещении «{room}»: {why}; коробка IP44, "
        "обеспечить доступ к ней (люк в натяжном потолке или ревизионный лючок под плиткой)",
        "uk": "коробка {label} ({group}) стоїть у вологому приміщенні «{room}»: {why}; коробка "
        "IP44, забезпечити доступ до неї (люк у натяжній стелі або ревізійний лючок під плиткою)",
    },
    "no_door": {
        "ru": "двери в сухое помещение у него нет",
        "uk": "дверей у сухе приміщення в нього немає",
    },
    "no_space": {
        "ru": "снаружи у двери нет свободного места",
        "uk": "ззовні біля дверей немає вільного місця",
    },
    "low": {
        "ru": "; она ниже {top} мм от пола — проверить, что она вне зон 0–2 ванны и душа",
        "uk": "; вона нижче {top} мм від підлоги — перевірити, що вона поза зонами 0–2 ванни "
        "та душу",
    },
}


@dataclass(frozen=True)
class Exit:
    """A door (or a passage) of a wet room into a dry room: the dry room, its wall with the door
    and the door span on that wall, mm from the wall start."""

    room: str
    wall: str
    span: tuple[float, float]


def wet_exits(geoms: Mapping[str, RoomGeometry], room: str) -> list[Exit]:
    """Doors and passages (not windows) of the wet room into dry rooms, from both sides: an
    opening of the wet room with a dry room beyond it (its wall on the far face), and an opening
    of a dry room with the wet room beyond it. The same door seen from both sides is one exit;
    sorted by room, wall and span."""
    g = geoms[room]
    dry = [o for o in geoms.values() if o.room.id != room and not o.room.wet]
    found: list[Exit] = []
    for op in g.room.openings:
        if op.type is OpeningType.WINDOW:
            continue
        seg = g.contour.segment(op.wall)
        a, b = seg.point_at(op.offset), seg.point_at(op.offset + op.width)
        probe = (a + b) * 0.5 + seg.outward * (seg.thickness + BEHIND_PROBE_MM)
        far = seg.outward * seg.thickness
        for o in dry:
            if not point_in_polygon(probe, o.contour.vertices):
                continue
            for f in facing_segments(seg, o):
                lo, hi = sorted((p + far - f.start).dot(f.direction) for p in (a, b))
                if hi > 0.0 and lo < f.length:
                    found.append(Exit(o.room.id, f.id, (max(lo, 0.0), min(hi, f.length))))
    for o in dry:
        for op in o.room.openings:
            if op.type is OpeningType.WINDOW:
                continue
            seg = o.contour.segment(op.wall)
            mid = seg.point_at(op.offset + op.width / 2)
            probe = mid + seg.outward * (seg.thickness + BEHIND_PROBE_MM)
            if point_in_polygon(probe, g.contour.vertices):
                found.append(Exit(o.room.id, seg.id, (op.offset, op.offset + op.width)))
    return _merged(found)


def _merged(found: Sequence[Exit]) -> list[Exit]:
    """Exits on one wall whose spans overlap are one door: the span of both."""
    out: list[Exit] = []
    for e in sorted(found, key=lambda e: (e.room, e.wall, e.span)):
        last = out[-1] if out else None
        if last is None or (last.room, last.wall) != (e.room, e.wall) or e.span[0] > last.span[1]:
            out.append(e)
            continue
        out[-1] = Exit(e.room, e.wall, (last.span[0], max(last.span[1], e.span[1])))
    return out


def wet_note(
    label: str,
    group: str,
    room: str,
    has_exit: bool,
    height: float,
    language: Language = "ru",
) -> str:
    """Warning for a box left inside a wet room: why (no door into a dry room, no spot by it),
    IP44 and access to it; below ZONE_TOP_MM a check of zones 0–2."""
    why = WET_TEXT["no_space" if has_exit else "no_door"][language]
    text = WET_TEXT["inside"][language].format(label=label, group=group, room=room, why=why)
    if height < ZONE_TOP_MM:
        text += WET_TEXT["low"][language].format(top=f"{ZONE_TOP_MM:.0f}")
    return text
