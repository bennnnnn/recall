"""The picture read's message is text to read, never a question to answer."""

from __future__ import annotations

from app.services.stem.figure_read_message import figure_read_message


def test_the_message_is_marked_to_read_not_answer() -> None:
    """Sent bare, "what does the discriminant mean, like visually" was answered in prose and
    no picture was drawn (6 of 45 reads, 2026-12-12)."""
    alone = figure_read_message("what does it mean visually", [], question_chars=100)
    with_earlier = figure_read_message("and now?", ["solve x^2 = 4"], question_chars=100)
    for message in (alone, with_earlier):
        assert message.startswith("Read this, do not answer it")
    assert "what does it mean visually" in alone and "solve x^2 = 4" in with_earlier
