"""The turn as ordinary chat and as play (``ordinary_prompt``): which turns may take either, and
the system messages they send."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from app.modules.chat import response_tone as response_tone_service
from app.modules.chat.ordinary_prompt import OrdinaryPrompt
from app.modules.chat.prompt.prompt_format import asks_no_shape
from app.modules.chat.prompt.prompt_profile import should_include_profile_email
from app.modules.chat.prompt.prompt_rules import render_rules
from app.modules.chat.prompt.prompt_sections import (
    CONTEXT_SECTIONS,
    STABLE_SECTIONS,
    TURN_SECTIONS,
    PromptSection,
    PromptTurn,
    style_turn_args,
)
from app.modules.chat.prompt_constants.everyday import EVERYDAY_RULES
from app.modules.chat.prompt_constants.format import TONE_IS_WORDS
from app.modules.chat.turn_prep.intents import asks_a_reminder, asks_a_setting
from app.modules.chat.turn_trace import untraced
from app.modules.turn_reading.profile_ask import (
    is_profile_fact_question,
    is_profile_recall_pushback,
)

# Ordinary chat's rules message, after ``EVERYDAY_RULES`` (``ordinary_prompt``): the user's own
# lines, then what this message's words ask for (``TURN_SECTIONS``).
_USER_SECTIONS: tuple[PromptSection, ...] = (
    PromptSection(
        lambda _t: True,
        lambda t: [
            response_tone_service.tone_hint(t.user.response_tone),
            TONE_IS_WORDS,
            response_tone_service.emoji_hint(t.user.emoji_use),
        ],
        name="tone",
    ),
    *(s for s in STABLE_SECTIONS if s.name in {"custom_instructions", "locale"}),
)


def _may_be_ordinary(turn: PromptTurn) -> bool:
    """The turn may take ordinary chat's rules when its read calls it everyday chat: a
    question to answer, not small talk (already short), a reminder, a setting, a picture, a
    subject's follow-up, several requests or a file or photo of its own, and not about the
    user, their email or what they said before, whose privacy and memory rules it keeps
    whole."""
    query = turn.query
    if not (turn.settings.ordinary_prompt_enabled and query) or turn.lightweight:
        return False
    if turn.followup is not None or turn.multi or turn.holds_attachment:
        return False
    if turn.recalls_shared_past or turn.minimal_personal_context:
        return False
    # A reminder or a setting is its own path's, as the plan reads it (``intents.part_kind``);
    # a picture, a photo or a problem is the read's to name.
    if asks_a_reminder(query) or asks_a_setting(query):
        return False
    return not (
        is_profile_fact_question(query)
        or is_profile_recall_pushback(query)
        or should_include_profile_email(query)
    )


def _everyday_shape(turn: PromptTurn) -> bool:
    """The turn's words ask for no shape of their own (``prompt_format.asks_no_shape``)."""
    return asks_no_shape(**style_turn_args(turn))


def ordinary_prompt_for(
    turn: PromptTurn, stable: str, rules: str, context: str
) -> OrdinaryPrompt | None:
    """The turn for ordinary chat (``ordinary_prompt``) and as play (``play_turn``), beside the
    ``stable``, ``rules`` and ``context`` messages as built; None when it may take neither.
    Its everyday rendering is None when its words gave it a shape of its own ("My wife is
    driving me crazy" takes the disclosure pack), though the read may still call it play.
    Rendered untraced: the trace names what the turn sends (``read.ordinary_prompt``,
    ``read.play_prompt``)."""
    if not _may_be_ordinary(turn):
        return None

    def told(sections: Sequence[PromptSection], shown: PromptTurn) -> str:
        return "\n\n".join(render_rules(sections, shown))

    played, everyday = replace(turn, play=True), replace(turn, ordinary=True)
    with untraced():
        return OrdinaryPrompt(
            built=(stable, rules, context),
            everyday=(
                EVERYDAY_RULES,
                told((*_USER_SECTIONS, *TURN_SECTIONS), everyday),
                told(CONTEXT_SECTIONS, everyday),
            )
            if _everyday_shape(turn)
            else None,
            play=(stable, told(TURN_SECTIONS, played), told(CONTEXT_SECTIONS, played)),
        )
