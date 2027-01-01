"""Similar questions for under a reply: what the answering model is asked for, and its
optional list taken off the streamed text.

Owner, 2027-01-01: questions like a search page's related searches or a homework site's close
problems ("x² = 4" gives "Solve x² = x + 1", "how to become smart" gives "Effective ways of
reading"), never a what-if or a why about the answer just given; none to three of them.
"""

import json
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

from pydantic import BaseModel, Field

_MARKER = "<raylem-questions>"
_MAX_TRAILER = 4096

_SIMILAR = (
    "zero to three similar questions, like a search page's related searches. "
    "After a maths, physics or chemistry problem: other problems close to it, by the same or a "
    "neighbouring method, changed in form and not only in numbers (after x² = 4: Solve "
    "x² = x + 1), each with every given and unit it needs and a real answer, never the answer "
    "itself. After any other genuine question: nearby topics useful to learn next (after how "
    "to become smart: Effective ways of reading), never a follow-up on the answer given. "
    "No what-if, and no why about that answer. Each stands alone, clear to someone who never "
    "saw this chat. Natural plain text, no LaTeX (x², √x, θ), 4 to 28 words, at most 160 "
    "characters, a ? only on a question. "
    "No repeats. Fewer, or none, when nothing useful is near. "
)

QUESTION_NOTE = (
    "Metadata, only after the complete final answer and outside all fences: "
    f"{_SIMILAR}"
    "Match the answer's language. Omit metadata for small talk, drafts, personal updates, tool "
    "calls or questions awaiting the user. "
    "After every other answer, a how-to, an explanation or a worked problem, end with one "
    "final line in this format:\n" + _MARKER + '{"questions":["..."]}'
)

# A reply the server wrote whole (a directly solved "Solve x+1=2") has no answering model.
SOLVED_SYSTEM = (
    f'Read a problem and its answer, then write {_SIMILAR}Return JSON {{"questions": ["..."]}}.'
)


def with_question_prefix(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put the shared instructions inside the gateway's first system breakpoint.

    Only the answering call needs this format. Leave the prompt used for tool
    selection, history and retries unchanged.
    """
    if messages and messages[0].get("role") == "system":
        first = messages[0]
        content = first.get("content")
        if isinstance(content, str):
            return [{**first, "content": f"{QUESTION_NOTE}\n\n{content}"}, *messages[1:]]
    return [{"role": "system", "content": QUESTION_NOTE}, *messages]


class RelatedQuestions(BaseModel):
    asks: bool = True
    questions: list[str] = Field(max_length=6)


class QuestionStream:
    """One round only. Drain the provider for billing even when the trailer is invalid."""

    def __init__(self) -> None:
        self.result: RelatedQuestions | None = None
        self.answer_ended = False

    async def answer(self, tokens: AsyncIterator[str]) -> AsyncGenerator[str]:
        pending = ""
        trailer: str | None = None
        async for token in tokens:
            if trailer is not None:
                if len(trailer) <= _MAX_TRAILER:
                    trailer += token[: _MAX_TRAILER + 1]
                # Let the consumer check Stop while the hidden tail is streaming.
                yield ""
                continue
            text = pending + token
            pending = ""
            visible, marker, payload = text.partition(_MARKER)
            if marker:
                self.answer_ended = True
                trailer = payload[: _MAX_TRAILER + 1]
            else:
                # Only a suffix that might start the marker needs one more chunk.
                start = text.rfind("<", -len(_MARKER))
                if start >= 0 and _MARKER.startswith(text[start:]):
                    visible, pending = text[:start], text[start:]
            if visible:
                yield visible
        if pending and not pending.startswith("<raylem"):
            yield pending
        if trailer is not None and len(trailer) <= _MAX_TRAILER:
            try:
                # The object alone: models often close the marker like a tag after it.
                listed, _end = json.JSONDecoder().raw_decode(trailer.lstrip())
                self.result = RelatedQuestions.model_validate(listed, strict=True)
            except (ValueError, RecursionError):
                pass
