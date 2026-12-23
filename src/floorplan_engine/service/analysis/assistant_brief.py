"""The project as the chat assistant sees it (docs/ai-agents.md, agent 1): rooms with their
points and the panel groups — a brief instead of the YAML, so a cheap model reads less and names
only ids that exist. Tolerant of a model with errors: what cannot be read is left out."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass(frozen=True)
class PointBrief:
    id: str
    type: str
    note: str = ""
    group: str = ""


@dataclass(frozen=True)
class RoomBrief:
    id: str
    name: str
    zones: tuple[str, ...] = ()
    points: tuple[PointBrief, ...] = ()


@dataclass(frozen=True)
class ProjectBrief:
    """Rooms with their points and the panel groups: what the client can mean by words."""

    rooms: tuple[RoomBrief, ...]
    groups: dict[str, str] = field(default_factory=dict)  # QF3 -> «Розетки кухні»

    @classmethod
    def from_files(cls, files: dict[str, str]) -> ProjectBrief:
        """From room.yaml and electrical.yaml as text. Tolerant: a model with errors still has
        rooms and points to talk about; what cannot be read is left out."""
        plan = yaml_mapping(files.get("room.yaml"))
        electrical = yaml_mapping(files.get("electrical.yaml"))
        points: dict[str, list[PointBrief]] = {}
        for p in _list(electrical.get("points")):
            if isinstance(p.get("id"), str) and isinstance(p.get("room"), str):
                points.setdefault(p["room"], []).append(
                    PointBrief(
                        id=p["id"],
                        type=str(p.get("type", "")),
                        note=str(p.get("note") or ""),
                        group=str(p.get("group") or ""),
                    )
                )
        rooms = tuple(
            RoomBrief(
                id=r["id"],
                name=str(r.get("name") or r["id"]),
                zones=tuple(str(z["name"]) for z in _list(r.get("zones")) if z.get("name")),
                points=tuple(points.get(r["id"], [])),
            )
            for r in _list(plan.get("rooms"))
            if isinstance(r.get("id"), str)
        )
        raw_groups = electrical.get("groups")
        groups = {
            str(k): str((v or {}).get("name") or "") if isinstance(v, dict | None) else ""
            for k, v in (raw_groups.items() if isinstance(raw_groups, dict) else [])
        }
        return cls(rooms=rooms, groups=groups)

    @property
    def room_ids(self) -> set[str]:
        return {r.id for r in self.rooms}

    @property
    def ids(self) -> set[str]:
        """Every id of rooms, points and groups: none of them belongs in a reply."""
        return self.room_ids | {p.id for r in self.rooms for p in r.points} | set(self.groups)

    def point_room(self, point_id: str) -> str | None:
        for room in self.rooms:
            if any(p.id == point_id for p in room.points):
                return room.id
        return None

    def names(self, room: str | None, target: str | None) -> dict[str, str]:
        """What a person reads instead of the ids of a change: the room's name, the note of the
        point or the name of the group (empty — none)."""
        point = next((p for r in self.rooms for p in r.points if p.id == target), None)
        return {
            "room_name": next((r.name for r in self.rooms if r.id == room), ""),
            "target_note": point.note if point else self.groups.get(target or "", ""),
        }

    def text(self) -> str:
        lines: list[str] = []
        for room in self.rooms:
            zones = f" (зоны: {', '.join(room.zones)})" if room.zones else ""
            lines.append(f"- {room.id} — {room.name}{zones}")
            for p in room.points:
                extra = ", ".join(x for x in (p.note, p.group) if x)
                lines.append(f"    - {p.id}: {p.type}{f' ({extra})' if extra else ''}")
            if not room.points:
                lines.append("    - точек нет")
        if self.groups:
            lines.append("Группы щита:")
            lines += [f"- {k}{f' — {v}' if v else ''}" for k, v in self.groups.items()]
        return "\n".join(lines) or "- помещений нет"


def yaml_mapping(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _list(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []
