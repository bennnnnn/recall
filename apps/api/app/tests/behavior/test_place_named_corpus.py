"""Nearby asks labelled by whether the message or the chat names the place
(``place_named_corpus``).

The Decider's ``place`` is measured with real calls (``place_named_eval``); this holds offline
that the set is whole, that the asks the capital-letter rule missed are in it, and the
measure.
"""

from __future__ import annotations

from app.modules.web_search import names_its_place
from app.tests.behavior.place_named_eval import Outcome, PlaceTurn, load, rates

TURNS = load()


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    assert len(TURNS) >= 40
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.named for turn in group) >= len(group) / 3
        assert sum(not turn.named for turn in group) >= len(group) / 3


def test_the_chat_tests_misses_are_in_it() -> None:
    """maya#45 and daniel#142 (2026-12-03): the place was named, in lower case."""
    named = {turn.prompt for turn in TURNS if turn.named}
    for prompt in (
        "Best nursing schools in ohio?",
        "where can i get a cheap oil change near east point, like saturday morning",
    ):
        assert prompt in named
        assert not names_its_place(prompt)


def test_the_measure_counts_places_on_named_asks_and_on_the_rest() -> None:
    def outcome(named: bool, odds: list[float]) -> Outcome:
        return Outcome(PlaceTurn(id="t", named=named, prompt="p"), odds=odds)

    outcomes = [outcome(True, [0.9, 0.4]), outcome(False, [0.7, 0.1])]
    assert rates(outcomes, 0.5) == (0.5, 0.5)
