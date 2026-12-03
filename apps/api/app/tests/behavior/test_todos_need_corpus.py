"""Questions labelled by whether they only ask what the user's saved to-dos hold
(``todos_need_corpus``).

The Decider's ``todos`` is measured with real calls (``todos_need_eval``); this holds offline
that the set is whole, that the turns the word rules missed are in it, and the measure.
"""

from __future__ import annotations

from app.modules.todos.read_asks import asks_to_read_reminders
from app.tests.behavior.todos_need_eval import Outcome, TodosTurn, load, rates

TURNS = load()


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    assert len(TURNS) >= 50
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.todos for turn in group) >= len(group) / 3
        assert sum(not turn.todos for turn in group) >= len(group) / 3


def test_the_chat_tests_misses_are_in_it() -> None:
    """The 500-turn chat test's list questions the word rules did not read (2026-12-03): the
    read is what reads them now."""
    missed = [
        "oh ok. whats on my to do list rn",
        "do i have anything on my to do list",
        "ok cool. totally different, whats on my to do list this week",
        "do i have anything on my to do list for this week",
    ]
    asked = {turn.prompt for turn in TURNS if turn.todos}
    for prompt in missed:
        assert prompt in asked
        assert not asks_to_read_reminders(prompt)


def test_the_measure_counts_reads_on_list_questions_and_on_the_rest() -> None:
    def outcome(todos: bool, odds: list[float]) -> Outcome:
        return Outcome(TodosTurn(id="t", todos=todos, prompt="p"), odds=odds)

    outcomes = [outcome(True, [0.9, 0.4]), outcome(False, [0.7, 0.1])]
    assert rates(outcomes, 0.5) == (0.5, 0.5)
