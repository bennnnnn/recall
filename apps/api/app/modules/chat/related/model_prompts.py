"""Separate the answering model's optional question list from its streamed reply."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

from pydantic import BaseModel, Field, ValidationError

_MARKER = "<raylem-questions>"
_MAX_TRAILER = 4096

QUESTION_NOTE = (
    "Optional metadata only after the complete final answer, outside all fences. "
    "For a solved problem write one to three new self-contained practice questions using the "
    "same method and difficulty with changed values or scenarios. Include all givens "
    "and units, no answers or commentary. Up to 28 words and 160 characters each. "
    "For other genuine questions use closely related, unanswered questions (up to "
    "12 words and 64 characters). Match the answer's language, plain text, no LaTeX, "
    "end each with ?. Skip repeats. Omit metadata if none useful, for small talk, "
    "drafts, personal updates, tool calls or questions awaiting the user. "
    "Otherwise append one final line in this format (practice is false for other topics):\n"
    + _MARKER
    + '{"practice":true,"questions":["..."]}'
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
    practice: bool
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
                self.result = RelatedQuestions.model_validate_json(trailer, strict=True)
            except ValidationError:
                pass
