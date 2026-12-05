"""The user message a subject's figure read sends its model: the question, with the user's
earlier lines above it when there are any."""

from __future__ import annotations

from collections.abc import Sequence

# Each earlier line is context, not the question: its start is enough.
_EARLIER_CHARS = 600


def figure_read_message(question: str, earlier: Sequence[str], *, question_chars: int) -> str:
    """The question cut to ``question_chars``, under the user's earlier lines when there are
    any, each cut to its start."""
    before = [text[:_EARLIER_CHARS] for text in earlier if text.strip()]
    if not before:
        return question[:question_chars]
    joined = "\n".join(f"- {text}" for text in before)
    return f"Earlier user messages:\n{joined}\n\nLast message: {question[:question_chars]}"
