"""The user message a subject's figure read sends its model: the question, with the user's
earlier lines above it when there are any."""

from __future__ import annotations

from collections.abc import Sequence

# Each earlier line is context, not the question: its start is enough.
_EARLIER_CHARS = 600


# The message is text to read, never a question to answer: sent bare, "what does the
# discriminant actually mean, like visually" was answered in prose until the tokens ran out,
# and "still confused, can you explain it another way" got "I'm not sure which question you
# mean" (6 of 45 maths reads, QA chat 2026-12-12): no JSON, so no picture.
_READ_ONLY = "Read this, do not answer it; reply with the JSON only."


def figure_read_message(question: str, earlier: Sequence[str], *, question_chars: int) -> str:
    """The question cut to ``question_chars``, under the user's earlier lines when there are
    any, each cut to its start, marked as text to read."""
    before = [text[:_EARLIER_CHARS] for text in earlier if text.strip()]
    if not before:
        return f"{_READ_ONLY}\nMessage: {question[:question_chars]}"
    joined = "\n".join(f"- {text}" for text in before)
    return (
        f"{_READ_ONLY}\nEarlier user messages:\n{joined}\n\n"
        f"Last message: {question[:question_chars]}"
    )
