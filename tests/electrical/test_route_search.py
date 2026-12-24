"""route_search: the memo of a build (search_memo, remembered)."""

from __future__ import annotations

from floorplan_engine.electrical.route_search import remembered, search_memo


def test_remembered_makes_once_per_key_inside_memo() -> None:
    calls: list[str] = []

    def make(tag: str) -> list[str]:
        calls.append(tag)
        return [tag]

    with search_memo():
        a = remembered(("k", 1), lambda: make("a"))
        assert remembered(("k", 1), lambda: make("b")) is a
        assert remembered(("k", 2), lambda: make("c")) == ["c"]
        with search_memo():  # a nested block uses the outer memo
            assert remembered(("k", 1), lambda: make("d")) is a
    assert calls == ["a", "c"]


def test_remembered_outside_memo_makes_every_time() -> None:
    assert remembered(("k",), lambda: [1]) is not remembered(("k",), lambda: [1])
