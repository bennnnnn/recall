"""A turn carrying a verified solve sends no scan-layout note: its reply is the worked
layout its subject's policy states (``turn_prep.augment``)."""

from __future__ import annotations

from app.modules.chat.message_notes import without_reader_note
from app.modules.chat.prompt_constants.care import DISTRESS_RULE
from app.modules.chat.prompt_constants.format import READER_NOTE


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
