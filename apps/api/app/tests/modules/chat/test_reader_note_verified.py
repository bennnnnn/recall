"""A turn carrying a verified solve sends no scan-layout note: its reply is the worked
layout its subject's policy states (``turn_prep.augment``)."""

from __future__ import annotations

import pytest

from app.modules.chat.message_notes import without_reader_note
from app.modules.chat.prompt_constants.care import DISTRESS_RULE
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.chat.turn_prep.augment import for_the_solve
from app.modules.chat.turn_trace import begin_turn_trace


def test_the_reader_note_goes_and_the_other_notes_stay() -> None:
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
        {"role": "system", "content": f"clock\n\n{READER_NOTE}\n\n{DISTRESS_RULE}"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
    ]
    out = without_reader_note(messages)
    assert out[2]["content"] == f"clock\n\n{DISTRESS_RULE}"
    assert out[:2] == messages[:2] and out[3] == messages[3]


def test_a_user_line_quoting_the_note_keeps_it() -> None:
    messages = [{"role": "user", "content": READER_NOTE}]
    assert without_reader_note(messages) == messages


def test_a_message_holding_only_the_note_goes() -> None:
    messages = [{"role": "system", "content": READER_NOTE}, {"role": "user", "content": "hi"}]
    assert without_reader_note(messages) == [{"role": "user", "content": "hi"}]


def _turn() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "rules"},
        {"role": "system", "content": f"clock\n\n{READER_NOTE}"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
    ]


@pytest.mark.parametrize(
    ("verified", "asks_more", "note_kept"),
    [
        (True, False, False),
        # "Solve 2x + 5 = 17 and explain what an equation is": the explanation is laid out.
        (True, True, True),
        (False, False, True),
    ],
)
def test_only_a_verified_solve_alone_drops_the_note_and_says_so(
    verified: bool, asks_more: bool, note_kept: bool
) -> None:
    trace = begin_turn_trace("test")
    out = for_the_solve(_turn(), verified=verified, asks_more=asks_more)
    assert any(READER_NOTE in message["content"] for message in out) is note_kept
    assert ("subject.no_reader_note" in trace.prompt_rules) is not note_kept
