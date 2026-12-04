"""Lines naming a removal, labelled by whether they ask Recall to forget something about the
user (``forget_need_corpus``).

The forget read is measured with real calls (``memory_read_eval forget``); this holds offline
that the set is whole, that every forget in it is one the read is asked about, and that it
holds the live chat's forgets the rule's words missed.
"""

from __future__ import annotations

from app.modules import memory as memory_service
from app.tests.behavior.memory_read_eval import READS, load

TURNS = load(READS["forget"].corpus)


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    assert len(TURNS) >= 40
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.yes for turn in group) >= len(group) / 3
        assert sum(not turn.yes for turn in group) >= len(group) / 3


def test_every_forget_is_a_line_the_read_is_asked_about() -> None:
    """The read is asked only of a line naming a removal: a forget here that names none
    would be one no turn ever asks about."""
    for turn in TURNS:
        if turn.yes:
            assert memory_service.names_a_removal(turn.prompt), turn.prompt


def test_it_holds_the_forgets_the_rule_missed() -> None:
    missed = [
        "ok. also forget the thing about my niece doing physics, not important",
        "i told you to forget the wifi thing already, its fixed. why is it back",
        "its thursday the 10th not friday. also forget the cat thing thats embarrassing lol",
    ]
    forgets = {turn.prompt for turn in TURNS if turn.yes}
    for line in missed:
        assert line in forgets
        assert memory_service.memory_command(line) != "forget"
