"""Lane order of a bundle (decision 2026-11-17): cables lie in the order of where they leave it."""

from __future__ import annotations

import itertools
from dataclasses import replace

from shapely.geometry import LineString

from floorplan_engine.electrical.bundles import (
    SOCKET_STACK_MAX,
    STACK_MAX,
    bundles,
    lane_numbers,
    lane_paths,
    lanes,
    offset_path,
    plane_lanes,
    segments,
    side,
    stack_size,
)
from floorplan_engine.electrical.mounting_conduits import one_conduit
from floorplan_engine.electrical.wiring_model import Run
from floorplan_engine.model.geometry import Vec


def _laid(paths: list[list[Vec]]) -> list[list[Vec]]:
    segs = segments(paths)
    off = lanes(segs, 30.0, 1000.0, None, paths)
    return [
        offset_path(p, [off.get((k, i), 0.0) for i in range(len(p) - 1)])
        for k, p in enumerate(paths)
    ]


def test_cables_from_the_panel_do_not_cross() -> None:
    """From one panel point up, then right along one line; each leaves the line at its own spot,
    up or down. Laid in lanes, no two cables cross: the order at the panel already fits."""
    ends = [(1000, 1), (2000, -1), (3000, 1), (4000, -1), (5000, 1)]
    paths = [
        [Vec(0, 0), Vec(0, 1000), Vec(float(x), 1000), Vec(float(x), 1000 + 2000 * d)]
        for x, d in ends
    ]
    laid = _laid(paths)
    for a, b in itertools.combinations(laid, 2):
        # the start is the panel point, shifted into the lane: drop it, cables may touch there
        assert not LineString([p.as_tuple() for p in a[1:]]).intersects(
            LineString([p.as_tuple() for p in b[1:]])
        )


def test_cables_on_one_route_do_not_cross_at_turns() -> None:
    """Three cables the same way to one drop (an oven, a hob and a hood on one wall) never part:
    their order holds through both turns, so they do not cross at the panel."""
    route = [Vec(0, 0), Vec(0, 1000), Vec(3000, 1000), Vec(3000, -1000)]
    laid = _laid([list(route) for _ in range(3)])
    for a, b in itertools.combinations(laid, 2):
        assert not LineString([p.as_tuple() for p in a]).intersects(
            LineString([p.as_tuple() for p in b])
        )


def test_side_by_where_routes_part() -> None:
    """Along +x: the cable turning up (to the left) lies on + (up), one going on lies below it;
    a vertical line, along +y: the cable turning right lies on + (right)."""
    up = [Vec(0, 0), Vec(1000, 0), Vec(1000, 1000)]
    on = [Vec(0, 0), Vec(3000, 0)]
    segs = segments([up, on])
    assert side([up, on], segs[0], segs[2], 0.0, 1000.0) == 1
    assert side([up, on], segs[2], segs[0], 0.0, 1000.0) == -1
    right = [Vec(0, 0), Vec(0, 1000), Vec(1000, 1000)]
    left = [Vec(0, 0), Vec(0, 1000), Vec(-1000, 1000)]
    vs = segments([right, left])
    assert side([right, left], vs[0], vs[2], 0.0, 1000.0) == 1
    same = segments([on, on])
    assert side([on, on], same[0], same[1], 0.0, 3000.0) == 0  # never part


def _five_from_the_panel() -> list[list[Vec]]:
    """Five cables along one line to x = 6000, leaving it upward one by one at 1000…5000."""
    return [
        [Vec(0, 0), Vec(float(x), 0), Vec(float(x), 1000)] for x in (1000, 2000, 3000, 4000, 5000)
    ]


def test_stack_up_to_four_split_evenly_beside() -> None:
    """Decisions 2026-12-14 and 2026-12-20: stackable cables lie up to STACK_MAX in one lane (one
    pad), in the order they leave the bundle; five cables need two pads and split evenly, 3 + 2
    (not 4 + 1), the next stack beside, at the same spot."""
    paths = _five_from_the_panel()
    segs = segments(paths)
    numbers = lane_numbers(segs, paths, dict.fromkeys(range(5), 1))
    pieces = bundles(segs, {}, numbers)
    first = min(pieces, key=lambda b: b.lo)  # all five
    assert STACK_MAX == 4
    assert len(first.runs) == 5 and sorted(len(s) for s in first.stacks) == [2, 3]
    # Neighbours across the bundle stack, the full stack from the end of the least route
    assert set(first.stacks) == {(0, 1, 2), (3, 4)}
    # Where cables have left, the rest stay in their stacks: never more than STACK_MAX per lane
    assert all(len(s) <= STACK_MAX for b in pieces for s in b.stacks)
    # Deterministic
    assert lane_numbers(segs, paths, dict.fromkeys(range(5), 1)) == numbers


def test_stack_size_splits_evenly() -> None:
    """As few pads as STACK_MAX allows, the cables shared evenly: the most per pad."""
    assert [stack_size(n) for n in (1, 4, 5, 6, 7, 8, 9, 12, 13)] == [4, 4, 3, 3, 4, 4, 3, 4, 4]


def _many_from_the_panel(n: int) -> list[list[Vec]]:
    """n cables along one line, leaving it upward one by one."""
    return [[Vec(0, 0), Vec(1000.0 * k, 0), Vec(1000.0 * k, 1000)] for k in range(1, n + 1)]


def test_stacks_at_the_start_of_the_line_are_even() -> None:
    """Where all the cables lie side by side: 4 on one pad, 6 → 3 + 3, 7 → 4 + 3, 9 → 3 + 3 + 3;
    farther on, as cables leave, a stack never grows past what it had."""
    for n, sizes in ((4, [4]), (6, [3, 3]), (7, [3, 4]), (9, [3, 3, 3])):
        paths = _many_from_the_panel(n)
        segs = segments(paths)
        pieces = bundles(segs, {}, lane_numbers(segs, paths, dict.fromkeys(range(n), 1)))
        first = min(pieces, key=lambda b: b.lo)
        assert sorted(len(s) for s in first.stacks) == sorted(sizes), n
        assert all(len(s) <= STACK_MAX for b in pieces for s in b.stacks)


def test_a_line_of_two_cables_counts_twice_in_a_stack() -> None:
    """Decision 2026-12-18: a line of two cables (two 2x1.5 to a switch) puts both on the pad, so
    a stack holds it and one more cable, not two more."""
    paths = _five_from_the_panel()
    segs = segments(paths)
    numbers = lane_numbers(segs, paths, {0: 2, 1: 1, 2: 1, 3: 1, 4: 1})
    first = min(bundles(segs, {}, numbers), key=lambda b: b.lo)
    assert set(first.stacks) == {(0, 1), (2, 3, 4)}


def test_a_cable_that_may_not_stack_has_a_lane_and_breaks_the_stack() -> None:
    """A heavy or conduit cable (not in stack) lies alone in its lane; without stack every cable
    has a lane, as before."""
    paths = _five_from_the_panel()
    segs = segments(paths)
    numbers = lane_numbers(segs, paths, dict.fromkeys((0, 1, 3, 4), 1))  # 2 — a heavy line
    first = min(bundles(segs, {}, numbers), key=lambda b: b.lo)
    assert (2,) in first.stacks
    assert all(len(s) == 1 or 2 not in s for s in first.stacks)
    plain = min(bundles(segs, {}, lane_numbers(segs, paths)), key=lambda b: b.lo)
    assert len(plain.stacks) == 5


def test_a_stack_is_drawn_as_one_lane() -> None:
    """The cables of a stack have one offset on the sheet: one band."""
    paths = _five_from_the_panel()
    segs = segments(paths)
    numbers = lane_numbers(segs, paths, dict.fromkeys(range(5), 1))
    off = lanes(segs, 30.0, 1000.0, None, paths, numbers)
    first = min(bundles(segs, off, numbers), key=lambda b: b.lo)
    by_stack = [{off[(k, 0)] for k in st} for st in first.stacks]
    assert all(len(v) == 1 for v in by_stack)
    assert first.band == (-15.0, 15.0)  # two lanes, one step apart


def test_at_most_two_socket_lines_in_a_stack() -> None:
    """Decision 2026-12-21: no more than SOCKET_STACK_MAX socket lines on one pad, light lines
    fill the rest up to STACK_MAX. 3 sockets and a light — two pads, split evenly 2 + 2, wherever
    the light lies; 2 sockets and 2 lights — one pad, as before."""
    assert SOCKET_STACK_MAX == 2
    paths = _many_from_the_panel(4)
    segs = segments(paths)
    every = dict.fromkeys(range(4), 1)
    for sockets, stacks in (
        ({0, 1, 2}, {(0, 1), (2, 3)}),  # S S S L
        ({0, 1, 3}, {(0, 1), (2, 3)}),  # S S L S
        ({0, 2, 3}, {(0, 1), (2, 3)}),  # S L S S
        ({0, 1}, {(0, 1, 2, 3)}),  # S S L L: one pad
    ):
        pieces = bundles(segs, {}, lane_numbers(segs, paths, every, sockets=sockets))
        assert set(min(pieces, key=lambda b: b.lo).stacks) == stacks, sockets
        for b in pieces:
            assert all(sum(k in sockets for k in st) <= SOCKET_STACK_MAX for st in b.stacks)


def test_stack_size_counts_the_pads_the_socket_cap_needs() -> None:
    assert stack_size(4, 3) == 2 and stack_size(4, 2) == STACK_MAX  # 3 sockets: two pads
    assert stack_size(5, 4) == 3 and stack_size(7, 5) == 3  # 3 + 2; three pads: 3 + 2 + 2
    assert stack_size(9, 0) == stack_size(9) == 3


def test_socket_cap_splits_greedily_in_the_order() -> None:
    """The order across the bundle is kept: 4 sockets then 3 lights (S S S S L L L) — the third
    socket starts a new pad, the lights fill it, the last light — a third pad."""
    paths = _many_from_the_panel(7)
    segs = segments(paths)
    numbers = lane_numbers(segs, paths, dict.fromkeys(range(7), 1), sockets={0, 1, 2, 3})
    first = min(bundles(segs, {}, numbers), key=lambda b: b.lo)
    assert set(first.stacks) == {(0, 1), (2, 3, 4, 5), (6,)}


def test_plane_lanes_caps_socket_lines_and_keeps_led_alone() -> None:
    """From the runs (Run.socket, Run.stack): three socket lines and a light in two stacks; a
    12 V LED line (decision 2026-12-21: not stackable) is a lane of its own beside them."""
    runs = tuple(
        replace(r, stack=k != 4, socket=k < 3) for k, r in enumerate(_runs(_many_from_the_panel(5)))
    )
    runs = (*runs[:4], replace(runs[4], mark="2x1.5", circuit="low", led=True))
    first = min(plane_lanes(runs, "ceiling").bundles({}), key=lambda b: b.lo)
    assert set(first.stacks) == {(0, 1), (2, 3), (4,)}


def _runs(paths: list[list[Vec]], heavy: tuple[int, ...] = ()) -> tuple[Run, ...]:
    return tuple(
        Run(f"r{k}", "QF1", "3x2.5", False, "board", f"p{k}", tuple(p), 1000.0, 900.0, 0.0, 0.0,
            heavy=k in heavy)
        for k, p in enumerate(paths)
    )  # fmt: skip


def _conduits(runs: tuple[Run, ...]) -> list[tuple[tuple[int, ...], ...]]:
    """The cables of each conduit on every bundle piece."""
    return [b.stacks for b in plane_lanes(runs, "ceiling", one_conduit).bundles({})]


def test_cables_of_one_conduit_share_a_lane() -> None:
    """Decision 2026-12-15: up to three cables per conduit, a conduit is one lane on the sheet."""
    runs = _runs(_five_from_the_panel())
    first = max(_conduits(runs), key=lambda stacks: sum(map(len, stacks)))
    assert set(first) == {(0, 1, 2), (3, 4)}
    paths, pieces = lane_paths(runs, None, {"ceiling": one_conduit})
    assert len({(p[0].x, p[0].y) for p in paths}) == 2
    assert max(len(b.stacks) for b in pieces) == 2
    plain, _ = lane_paths(runs, None)  # the router's view: every cable in a lane of its own
    assert len({(p[0].x, p[0].y) for p in plain}) == 5


def test_a_heavy_line_is_alone_and_breaks_the_conduit() -> None:
    first = max(_conduits(_runs(_five_from_the_panel(), (2,))), key=lambda s: sum(map(len, s)))
    assert set(first) == {(0, 1), (2,), (3, 4)}


def test_a_conduit_keeps_its_cables_all_the_way() -> None:
    """A cable cannot move from conduit to conduit: on every piece, round every turn, the cables
    lie with mates of one conduit only, and all its cables there are in one lane."""
    ways = [(1000, 1), (1000, -1), (3000, 1), (3000, -1), (4000, 1), (5000, -1), (5000, 1)]
    paths = [[Vec(0, 0), Vec(0, 2000), Vec(float(x), 2000), Vec(float(x), 2000 + 900.0 * up)]
             for x, up in ways]  # fmt: skip
    plane = plane_lanes(_runs(paths), "ceiling", one_conduit)
    assert set(plane.groups) == set(range(len(ways)))
    for b in plane.bundles({}):
        together: dict[int, set[int]] = {}
        for k in b.runs:
            together.setdefault(plane.groups[k], set()).add(k)
        assert {frozenset(st) for st in b.stacks} == {frozenset(v) for v in together.values()}
        assert all(len(st) <= 3 for st in b.stacks)


def test_cables_parted_by_another_do_not_share() -> None:
    """Two cables with a heavy one between them on a later stretch are not put in one conduit."""
    paths = _five_from_the_panel()[:3]
    runs = _runs(paths, (1,))
    assert all(len(st) == 1 for stacks in _conduits(runs) for st in stacks)
