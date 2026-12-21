"""Question "which key turns on what" (decision 2026-12-21), built by code.

A switch without `controls` gets a guessed link (switch_links): the lights of its group in its
room, or in its zone of an open-plan room. One key on one switch leaves nothing to guess; with
two keys or more in a room the guess decides the light sets, and with them the junction boxes and
the cores between them. So a room whose plain switches have guessed links and two keys or more
between them gets one question: the current guess by point numbers of the lighting sheet, and the
answer the studio turns into `controls`. The question goes away once every switch of the room has
its `controls`; answers go to answers.yaml like any code question, never to intake.yaml.
"""

from __future__ import annotations

from floorplan_engine.electrical.point_numbers import block_name, number_points, ranges
from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.model.intake import QSeverity, Question, Stage
from floorplan_engine.model.schema import Electrical, Plan, PointType
from floorplan_engine.model.texts import tr

SWITCH_PREFIX = "switches_"  # ids of the questions built here; never written in intake.yaml


def switch_questions(plan: Plan, elec: Electrical) -> list[Question]:
    """One question per room whose plain switches have guessed links and two keys or more."""
    lang = plan.language
    by_id = {p.id: p for p in elec.points}
    numbers = number_points(plan, elec)
    guessed = [
        lk
        for lk in switch_links(elec, plan)
        if lk.assumed and lk.targets and by_id[lk.switch].type is PointType.SWITCH
    ]
    out: list[Question] = []
    for room in plan.rooms:
        mine = sorted(
            (lk for lk in guessed if by_id[lk.switch].room == room.id),
            key=lambda lk: numbers[lk.switch],
        )
        keys = sum(by_id[lk.switch].keys * by_id[lk.switch].count for lk in mine)
        if keys < 2:
            continue
        now = "; ".join(
            tr(
                "sw_q_link",
                lang,
                n=numbers[lk.switch],
                name=block_name(by_id[lk.switch], lang),
                lights=ranges(sorted(numbers[t] for t in lk.targets if t in numbers)),
            )
            for lk in mine
        )
        out.append(
            Question(
                id=f"{SWITCH_PREFIX}{room.id}",
                stage=Stage.LIGHTING,
                severity=QSeverity.MINOR,
                object=f"point:{mine[0].switch}",
                text=tr("sw_q", lang, room=room.name, now=now),
            )
        )
    return out
