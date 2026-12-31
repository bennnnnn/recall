"""What the latest message is, said beside it: a list of values, "What?" or "How?" at the
last reply, the values of the problem the last reply worked, a number naming an item of its
list, owning a mistake when told of one, no recap of what the chat settled, how a reply is
laid out to be scanned, a frightening turn met plainly, the user's Emoji setting, and the
language it is written in.

These sit nearest the user's turn (``prompt_sections.CONTEXT_SECTIONS``): a small model
follows the note closest to the message. A lesson, its outline and a clarify card read
"I don't get it" their own way (a new explanation under the lesson's title, the request
answered now), so the "say it again" note stays out of them.
"""

from __future__ import annotations

from typing import Any

from app.modules.chat.clarify_turn import clarify_reply_hint
from app.modules.chat.continuation_subject import exchange_pairs
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt.prompt_repeats import without_part as _without
from app.modules.chat.prompt_constants.care import DISTRESS_RULE
from app.modules.chat.prompt_constants.conversation import NO_RECAP_NOTE, OWN_MISTAKE_HINT
from app.modules.chat.prompt_constants.everyday import EVERYDAY_LAYOUT
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.chat.prompt_constants.list_reference import list_reference_hint
from app.modules.chat.prompt_constants.play import PLAY_HINT
from app.modules.chat.prompt_constants.reply_missed import reply_how_hint, reply_missed_hint
from app.modules.chat.prompt_constants.school_question import question_hint, school_question_hint
from app.modules.chat.prompt_constants.shared_numbers import shared_numbers_hint
from app.modules.chat.prompt_constants.worked_values import worked_values_hint
from app.modules.chat.reply_language import reply_language_hint
from app.modules.chat.response_tone import FRIEND_TALK, emoji_note, friend_talk_note
from app.modules.turn_reading.lesson_flow import active_lesson_step, outline_awaits_pick
from app.modules.turn_reading.personal import is_personal_disclosure_turn
from app.modules.turn_reading.turn import teaching_of


def _in_lesson(exchange: list[Any]) -> bool:
    """A lesson's step or an outline awaiting a pick: it lays out its own sections."""
    return bool(active_lesson_step(exchange) or outline_awaits_pick(exchange))


def message_notes(
    query: str,
    exchange: list[Any],
    user: Any,
    memory_block: str = "",
    *,
    light: bool = False,
    play: bool = False,
    ordinary: bool = False,
) -> list[str]:
    """The notes that apply to this message, in order; its language last, nearest it. Small
    talk (``light``) is never laid out to scan; play (``chat.play_turn``) gets play's hint and
    only what any conversation needs: no recap, the distress rule, the Emoji line and the
    language. Play's hint rides here, after the history: before it, Claude Haiku held to the
    stiff register of its own earlier replies ("I'm an AI, so I don't get frightened") in 3 of
    3 tries of the owner's chat, after it in none. ``ordinary`` chat's own layout note
    (``EVERYDAY_LAYOUT``) takes the place of the scan layout's and a factual question's."""
    pairs = exchange_pairs(exchange)
    if play:
        recap = NO_RECAP_NOTE if any(role == "assistant" for role, _ in pairs) else None
        emoji = emoji_note(user.emoji_use, memory_block)
        language = reply_language_hint(query, pairs, user.custom_instructions)
        friend = friend_talk_note(user.response_tone)
        played = (PLAY_HINT, recap, DISTRESS_RULE, emoji, friend, language)
        return [note for note in played if note]
    lesson = _in_lesson(exchange)
    # A lesson, an outline awaiting a pick, or the turn after a clarify card.
    own_way = lesson or clarify_reply_hint(query, pairs) is not None
    missed = None if own_way else reply_missed_hint(query, pairs) or reply_how_hint(query, pairs)
    # A lesson (its first one too), outline or clarify card places its own emoji.
    teaching = teaching_of(query)
    lesson_like = own_way or teaching
    emoji = None if lesson_like else emoji_note(user.emoji_use, memory_block)
    language = reply_language_hint(query, pairs, user.custom_instructions)
    # A lesson teaches its own way; a school exercise asked in it is still the lesson's.
    # Any other question gets a school exercise's note or a factual question's.
    exercise_note = school_question_hint if ordinary else question_hint
    school = None if lesson_like else exercise_note(query)
    pointed = None if own_way else list_reference_hint(query, pairs)
    # A message about the problem the last reply worked: that reply's values.
    worked = None if own_way else worked_values_hint(query, pairs)
    # "I said …", "thats wrong", "u misunderstood me": the model checks and owns it.
    after_reply = any(role == "assistant" for role, _ in pairs)
    owned = OWN_MISTAKE_HINT if after_reply else None
    # A lesson walks its own steps and recaps on purpose.
    recap = NO_RECAP_NOTE if after_reply and not lesson_like else None
    # A lesson lays out its own sections; every other reply is written to be scanned, the
    # answer after a clarify card too ("best laptop for me?", then the picks).
    reader = None if light or lays_out_its_own(query, exchange) else READER_NOTE
    if reader and ordinary:
        reader = EVERYDAY_LAYOUT
    # News told in the first person ("i got the job!!!") keeps the full prompt when the read
    # does not call it play, and is chat all the same.
    chat = light or ordinary or is_personal_disclosure_turn(query)
    chatting = chat and not lesson_like and question_hint(query) is None
    notes = (
        shared_numbers_hint(query),
        # The problem's values, then what the message asks of them nearer it.
        worked,
        missed,
        pointed,
        owned,
        recap,
        school,
        reader,
        # Beside every message: in an emergency role-play (2026-11-15) the free plan's model
        # told the user when to fire a gun with the rule only at the top of the prompt.
        DISTRESS_RULE,
        emoji,
        friend_talk_note(user.response_tone) if chatting else None,
        language,
    )
    return [note for note in notes if note]


def lays_out_its_own(query: str, exchange: list[Any]) -> bool:
    """A lesson's step, an outline awaiting a pick, or a lesson asked for: it lays out its own
    sections, with no scan-layout note."""
    return _in_lesson(exchange) or teaching_of(query)


def with_reader_note(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``messages`` with the scan-layout note again, beside the user's line, when a verified
    solve's turn took it away and the solve then went (``decision.instant_by_read``)."""
    for message in messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str) and READER_NOTE in content:
            return messages
    return inject_before_last_user(messages, READER_NOTE)


def without_reader_note(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A verified solve supplies its own layout."""
    return _without_notes(messages, (READER_NOTE,))


def for_social_response(messages: list[dict[str, Any]], *, plain: bool) -> list[dict[str, Any]]:
    """Replace competing style instructions. Keep language, safety and the conversation.

    A refusal or apology needs no list of follow-up actions. Support and a
    check-in may accompany a practical question, so leave its layout in place.
    """
    notes = (PLAY_HINT, FRIEND_TALK)
    return _without_notes(messages, (*notes, READER_NOTE, EVERYDAY_LAYOUT) if plain else notes)


def _without_notes(messages: list[dict[str, Any]], notes: tuple[str, ...]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            revised = content
            for note in notes:
                revised = _without(revised, note)
            if revised != content:
                if not revised:
                    continue
                message = {**message, "content": revised}
        out.append(message)
    return out
