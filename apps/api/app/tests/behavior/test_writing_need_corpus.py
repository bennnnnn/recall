"""Messages labelled by whether they ask for a piece of writing (``writing_need_corpus``).

The Decider's ``writes`` is measured with real calls (``writing_need_eval``); this holds
offline that the set is whole, and that it covers the app's languages.
"""

from __future__ import annotations

from app.tests.behavior.writing_need_eval import Outcome, load, report_read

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


def test_missing_reads_give_no_verdict() -> None:
    """One good read and the rest failed said "ship" (review of #3219)."""
    held = [t for t in TURNS if t.holdout]
    whole = [Outcome(turn, odds=[1.0 if turn.writes else 0.0]) for turn in held]
    assert "(ship;" in report_read(whole, [], 0.5)
    whole[-1] = Outcome(held[-1], unread=1)
    report = report_read(whole, [], 0.5)
    assert "no verdict: 1 reads missing" in report and "(ship;" not in report
