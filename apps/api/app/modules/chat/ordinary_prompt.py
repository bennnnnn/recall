"""Ordinary chat's shorter prompt: the turn's read calls the message everyday chat, and the
reply gets its turn rules without the packs that drafts, code, lessons and calculations need.

"For ordinary chat, it must be fast" (the owner, 2026-11-22). The everyday model's first word
came 2.8 s after the request on a median prompt of 9.9k tokens, about 1.2 s on 2.5k; most of
the difference was the format contract, the calculation layout and the draft, privacy and
clarification rules every turn carried, chat about dinner included.

The prompt is built before the read is in (``prompt_builder``). A turn whose words ask for
no shape of their own (no draft, code, lesson, chart, subject, reminder, setting or several
requests, nothing about the user: ``prompt_sections.may_be_ordinary``, ``prompt_format._plain``)
also gets its second system message rendered the ordinary way (``PromptTurn.ordinary``), held
beside the prompt. When the read says the message is
everyday chat, with no result to work out, no picture to draw and no hard reasoning
(``is_ordinary``), ``decided_turn`` puts it in place of the full one before anything else
changes the prompt. With no read in time, or any other answer, the full prompt stands.

Only that message changes: the first system message (the same on every turn) and the
history keep their place, so a provider caching the prefix still can.

The same turn rendered as play is held beside them (``play_turn``): when the read says the
message is play to answer in kind, its rules message and its context after the history (no
scan layout, no clock) take the place of both.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision

# The effort of a question an ordinary reply answers: one the read calls hard keeps the full
# rules, as its thinking does.
_ORDINARY_EFFORTS = frozenset({"none", "low"})
# A photo above the answer is an everyday reply's; a graph, a diagram, a molecule or a
# painting is drawn under its own contract.
_ORDINARY_PICTURES = frozenset({"none", "photo"})


@dataclass(frozen=True)
class PlayPrompt:
    """The turn rendered as play: its rules message, and its context as built and as play."""

    rules: str
    context: str
    play_context: str


@dataclass(frozen=True)
class OrdinaryPrompt:
    """The turn's rules message as built, the same message for ordinary chat, and the turn as
    play (``play_turn``)."""

    full: str
    compact: str
    play: PlayPrompt | None = None

    def apply(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """``messages`` with the compact rules in place of the full ones; None when no system
        message holds the full rules as built (something changed them since)."""
        return _swapped(messages, self.full, self.compact)

    def apply_play(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """``messages`` with play's rules in place of the full ones, and play's context in
        place of the context as built (without the scan layout when something changed it
        since); None with no play rendering or no full rules as built."""
        if self.play is None:
            return None
        swapped = _swapped(messages, self.full, self.play.rules)
        if swapped is None:
            return None
        if self.play.context == self.play.play_context:
            return swapped
        with_context = _swapped(swapped, self.play.context, self.play.play_context)
        if with_context is not None:
            return with_context
        from app.modules.chat.message_notes import without_reader_note

        return without_reader_note(swapped)


def _swapped(
    messages: list[dict[str, Any]], built: str, instead: str
) -> list[dict[str, Any]] | None:
    """``messages`` with ``instead`` in the first system message that holds ``built``."""
    for index, message in enumerate(messages):
        if message.get("role") == "system" and message.get("content") == built:
            return [*messages[:index], {**message, "content": instead}, *messages[index + 1 :]]
    return None


def is_ordinary(read: TurnDecision) -> bool:
    """The read calls the message everyday chat: no subject, no result worked out, no picture
    drawn for it, and not a hard question."""
    return (
        read.subject == "everyday"
        and read.work is not True
        and read.effort in _ORDINARY_EFFORTS
        and (read.picture is None or read.picture in _ORDINARY_PICTURES)
    )
