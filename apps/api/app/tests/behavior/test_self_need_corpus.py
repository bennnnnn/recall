"""Questions labelled by whether they ask what Recall knows about the user
(``self_need_corpus``).

The self read is measured with real calls (``memory_read_eval self``); this holds offline
that the set is whole, that it holds the live chat's misses, and the measure.
"""

from __future__ import annotations

from app.modules.turn_reading.routing import is_broad_self_question
from app.tests.behavior.memory_read_eval import READS, LabelledTurn, Outcome, load, rates

TURNS = load(READS["self"].corpus)


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    assert len(TURNS) >= 60
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.yes for turn in group) >= len(group) / 3
        assert sum(not turn.yes for turn in group) >= len(group) / 3


def test_it_holds_the_asks_the_phrase_rule_missed() -> None:
    """The live chat's asks (2026-12-03) that read only the facts nearest their words: the
    read, not the phrase rule, is what takes them."""
    missed = [
        "hiii. what do u know about me so far",
        "what else do you have saved about me? list it",
        "what do you remember about me right now",
        "ok whatever. what do you know about me, full list",
        "what else. like school, my job, my family",
    ]
    asks = {turn.prompt for turn in TURNS if turn.yes}
    for line in missed:
        assert line in asks
        assert not is_broad_self_question(line)


def test_the_measure_counts_yes_on_asks_and_on_the_rest() -> None:
    def outcome(yes: bool, odds: list[float]) -> Outcome:
        return Outcome(LabelledTurn(id="t", yes=yes, prompt="p"), odds=odds)

    outcomes = [outcome(True, [0.9, 0.4]), outcome(False, [0.7, 0.1])]
    assert rates(outcomes, 0.5) == (0.5, 0.5)
