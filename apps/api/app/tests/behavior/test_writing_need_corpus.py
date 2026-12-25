"""Messages labelled by whether they ask for a piece of writing (``writing_need_corpus``).

The Decider's ``writes`` is measured with real calls (``writing_need_eval``); this holds
offline that the set is whole, and that it covers the app's languages.
"""

from __future__ import annotations

from app.tests.behavior.writing_need_eval import load

TURNS = load()


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.writes for turn in group) >= len(group) / 3
        assert sum(not turn.writes for turn in group) >= len(group) / 3


def test_both_halves_ask_in_other_scripts() -> None:
    for holdout in (False, True):
        for first, last in (("\u0400", "\u04ff"), ("\u0900", "\u097f"), ("\u1200", "\u137f")):
            assert any(
                turn.writes and any(first <= char <= last for char in turn.prompt)
                for turn in TURNS
                if turn.holdout is holdout
            )
