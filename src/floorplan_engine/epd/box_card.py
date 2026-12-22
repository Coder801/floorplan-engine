"""Junction box card in the viewer: where its cables come from and go to (decision 2026-11-17),
which core joins which (decision 2026-11-28), and the joints in a flush box of a chain
(decision 2026-11-25).

The wiring sheet shows a box as its square and "К1" only; the card (objects.describe_objects,
key "box" of the box:<id> card in the .epd, docs/epd-format.md) carries the cable in and the
cables out with their groups, cable types and lengths, and the viewer draws them; "wires" — the
cores of each cable by colour and the joints between them (box_joints.box_joints, the same
calculation as the crimp sleeves of the estimate). A point whose
flush box joins wires (splices.back_box_joints, the same calculation as the estimate) gets the
key "splice" on its point:<id> card: the method, the cables and the joints by conductor.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from floorplan_engine.electrical.box_cores import BoxJoint, BoxWarning, BoxWires, Core, End
from floorplan_engine.electrical.boxes import BOX_MM, BOX_TITLES, box_wall
from floorplan_engine.electrical.ceilings import ceiling_views
from floorplan_engine.electrical.splices import DEEP_BOX_MM, FlushBoxJoints, Splice
from floorplan_engine.electrical.wiring_model import JunctionBox, Run, Wiring
from floorplan_engine.model.geometry import Contour, room_geometries
from floorplan_engine.model.schema import Electrical, ElectricalPoint, Plan
from floorplan_engine.model.wall_names import wall_names


def box_card(
    b: JunctionBox,
    wiring: Wiring,
    numbers: Mapping[str, int],
    points: Mapping[str, ElectricalPoint],
    short: Callable[[str], str],
    wires: BoxWires | None = None,
    place: dict[str, object] | None = None,
) -> dict[str, object]:
    """Where the cables of a box come from and go to, for the box card in the viewer (decision
    2026-11-17: instead of a block of lines beside the box on the wiring sheet). "in" is the
    cable feeding the box, "out" the cables leaving it: boxes by their number, then points by
    their number on the sheets (point_numbers.number_points), then the rest. Names are as in the
    other cards (short); lengths in m to 0.1, as in the cable log. "wires" — the cores and the
    joints (wires_card); None without a calculation. "place" — where the box stands (box_places),
    only when known."""
    labels = {x.id: x.label for x in wiring.boxes}
    feed = next((r for r in wiring.runs if r.target == b.id), None)
    cable_in = _cable_in(feed, labels, points, short) if feed is not None else None

    def order(r: Run) -> tuple[int, int, str]:
        if r.target in labels:
            return 0, _box_no(labels[r.target]), r.id
        if r.target in numbers:
            return 1, numbers[r.target], r.id
        return 2, 0, r.target + " " + r.id

    cables_out = [
        _cable_out(r, labels, numbers, points, short)
        for r in sorted((r for r in wiring.runs if r.source == b.id), key=order)
    ]
    card: dict[str, object] = {
        "label": b.label,
        "size": BOX_TITLES.get(b.size, b.size),
        "mm": list(BOX_MM.get(b.size, BOX_MM["100x100"])),
        "in": cable_in,
        "out": cables_out,
        "wires": wires_card(wires, numbers, short) if wires is not None else None,
    }
    if place is not None:
        card["place"] = place
    return card


def box_places(
    plan: Plan, contours: dict[str, Contour], elec: Electrical, wiring: Wiring
) -> dict[str, dict[str, object]]:
    """Where each box stands, by box id, for the box card in the viewer (key "place" of "box",
    decision 2026-12-22): the room, the surface ("ceiling", "floor" — a floor route, "wall" —
    a box on a wall, with its wall code), the centre from the walls as on the rough-in sheet
    (ceilings.ceiling_views: x from the leftmost wall x_from, y from the lowest y_from, None —
    from the room's edge), the inner outline of the room from the same origin and the box side,
    mm of the model, rounded. A box with no view of its room is left out."""
    geoms = {g.room.id: g for g in room_geometries(plan, contours)}
    names = wall_names(plan, contours)
    boxes = {b.id: b for b in wiring.boxes}
    out: dict[str, dict[str, object]] = {}
    for view in ceiling_views(plan, contours, elec, wiring):
        o = view.origin
        outline = [[round(v.x - o.x), round(v.y - o.y)] for v in view.outline]
        for vb in view.boxes:
            b = boxes[vb.id]
            seg = box_wall(geoms[b.room], b.anchor)
            surface = "wall" if seg is not None else view.plane
            out[vb.id] = {
                "room": view.room_name,
                "surface": surface,
                "wall": names[(b.room, seg.id)].code if seg is not None else None,
                "x": round(vb.at.x - o.x),
                "y": round(vb.at.y - o.y),
                "x_from": view.left,
                "y_from": view.bottom,
                "outline": outline,
                "side": round(vb.size),
            }
    return out


def wires_card(
    w: BoxWires, numbers: Mapping[str, int], short: Callable[[str], str]
) -> dict[str, object]:
    """The joints of a box by core (decision 2026-11-28, docs/epd-format.md): "cores" — the
    cores of each cable by its key, in colour order; "joints" — L, N, PE, SW by switch, T1, T2,
    T1', T2' (a set with cross switches), each of two ends or more; "spare" — the cores isolated
    in the box; "warnings" by code. The switch or point a joint or a warning names gets its
    number on the sheets and its short name (as out[].number and out[].to): it may be a point no
    cable of this box goes to. A line of several cables (decision 2026-12-18): its cores and
    their ends carry "part" — the cable of the line, from 1."""
    several = {rid for rid, cs in w.cores if any(c.cable for c in cs)}

    def core_of(c: Core, rid: str) -> dict[str, object]:
        out: dict[str, object] = {"color": c.color, "role": c.role}
        if c.key is not None:
            out["key"] = c.key
        if c.remark is not None:
            out["remark"] = c.remark
        if rid in several:
            out["part"] = c.cable + 1
        return out

    def end_of(e: End) -> dict[str, object]:
        out: dict[str, object] = {"cable": f"wire:{e.run}", "color": e.color}
        if e.run in several:
            out["part"] = e.cable + 1
        return out

    def joint_of(j: BoxJoint) -> dict[str, object]:
        out: dict[str, object] = {"role": j.role}
        if j.role == "SW":
            out |= {"key": j.key, "switch": f"point:{j.switch}", "assumed": j.assumed}
        elif j.switch is not None:  # T1 / T2 / T1' / T2': the set's pass switch A
            out["switch"] = f"point:{j.switch}"
            if j.key is not None:  # the traveller pair, with two cross switches and more
                out["key"] = j.key
        if j.switch is not None:
            out |= named(j.switch)
        out["ends"] = [end_of(e) for e in j.ends]
        return out

    def named(pid: str) -> dict[str, object]:
        out: dict[str, object] = {"label": short(pid)}
        if pid in numbers:
            out["number"] = numbers[pid]
        return out

    return {
        "cores": {f"wire:{rid}": [core_of(c, rid) for c in cs] for rid, cs in w.cores},
        "joints": [joint_of(j) for j in w.joints],
        "spare": [end_of(e) for e in w.spare],
        "warnings": [_warning(x, named) for x in w.warnings],
    }


Named = Callable[[str], dict[str, object]]


def _warning(x: BoxWarning, named: Named) -> dict[str, object]:
    out: dict[str, object] = {"code": x.code}
    if x.switch is not None:
        out["switch"] = f"point:{x.switch}"
    if x.point is not None:
        out["point"] = f"point:{x.point}"
    if x.key is not None:
        out["key"] = x.key
    pid = x.switch or x.point
    if pid is not None:
        out |= named(pid)
    return out


def splice_card(
    fb: FlushBoxJoints,
    method: Splice,
    wiring: Wiring,
    numbers: Mapping[str, int],
    points: Mapping[str, ElectricalPoint],
    short: Callable[[str], str],
) -> dict[str, object]:
    """Joints in the flush box of a point (decision 2026-11-25), for its card in the viewer: the
    method (the studio setting), the cable in and the cables out as in the box card, the devices
    tapped, and each joined conductor — how many wires, which cables out it joins (the cable in
    always), the taps, and what with: Wago clamps by model or one crimp sleeve. A cable out that
    is not in a conductor's joint comes off the device terminals (the switched wire, the
    travellers). deep: the flush box must be DEEP_BOX_MM deep and more."""
    labels = {x.id: x.label for x in wiring.boxes}
    runs = {r.id: r for r in wiring.runs}
    feed = runs.get(fb.feed) if fb.feed is not None else None
    return {
        "method": method,
        "deep_mm": DEEP_BOX_MM,
        "in": _cable_in(feed, labels, points, short) if feed is not None else None,
        "out": [_cable_out(runs[i], labels, numbers, points, short) for i in fb.outs],
        "devices": fb.devices,
        "joints": [
            {
                "conductor": j.conductor,
                "wires": j.wires,
                "out": [f"wire:{i}" for i in j.outs],
                "taps": j.taps,
                "clamps": j.clamps if method == "wago" else [],
                "sleeves": 1 if method == "crimp" else 0,
            }
            for j in fb.joints
        ],
    }


def _end_key(end: str, labels: Mapping[str, str], points: Mapping[str, object]) -> str | None:
    if end == "board":
        return "board"
    if end in labels:
        return f"box:{end}"
    return f"point:{end}" if end in points else None


def _cable_in(
    r: Run,
    labels: Mapping[str, str],
    points: Mapping[str, ElectricalPoint],
    short: Callable[[str], str],
) -> dict[str, object]:
    """The cable feeding a box or a flush box: where from, group, type, length."""
    return {
        "key": f"wire:{r.id}",
        "from": short(r.source),
        "from_key": _end_key(r.source, labels, points),
        "group": r.group,
        "mark": r.mark,
        "length_m": _length_m(r),
    }


def _cable_out(
    r: Run,
    labels: Mapping[str, str],
    numbers: Mapping[str, int],
    points: Mapping[str, ElectricalPoint],
    short: Callable[[str], str],
) -> dict[str, object]:
    """A cable leaving a box or a flush box: where to (a box or a point with its number)."""
    pt = points.get(r.target)
    return {
        "key": f"wire:{r.id}",
        "to": short(r.target),
        "to_key": _end_key(r.target, labels, points),
        "kind": "box" if r.target in labels else "point",
        "point_type": pt.type.value if pt is not None else None,
        "number": numbers.get(r.target),
        "group": r.group,
        "mark": r.mark,
        "length_m": _length_m(r),
    }


def _box_no(label: str) -> int:
    """Number of a box label: "К12" → 12."""
    digits = "".join(ch for ch in label if ch.isdigit())
    return int(digits) if digits else 0


def _length_m(run: Run) -> float:
    return round(run.length_mm / 1000, 1)
