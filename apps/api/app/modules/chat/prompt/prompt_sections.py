"""The system prompt as ordered sections, and the contracts placed beside the user turn.

Each ``PromptSection`` says when it applies to a ``PromptTurn`` and what text it adds.
The prompt is ordered most stable first, so a provider can reuse an earlier turn's
prefix (prompt caching), the chat's history included. ``STABLE_SECTIONS`` is the first
system message, the same text on every turn for this user: who Recall is, the tone and
unclear-message rules, their own instructions and language. ``TURN_SECTIONS`` is the
second: the rules this kind of turn needs (length, style, lookups), the profile (none
on a greeting or social turn) and the chat's summary; consecutive turns of one kind
send it unchanged. The history comes next. ``CONTEXT_SECTIONS`` is what changes on
every turn (the clock, what memory, files and the schedule returned for this message,
and the notes that hang on it): it goes in a system message after the history, so it
never breaks the prefix before it. A section whose text can change from one turn to
the next never goes before the history. Each is every applying section in table order,
a blank line between parts. ``NEARBY_CONTRACTS`` go in one system message just before
the user turn, after the context.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import response_tone as response_tone_service
from app.modules.chat.clarify_turn import clarify_reply_hint
from app.modules.chat.continuation_subject import exchange_pairs, is_resume_request
from app.modules.chat.emoji_repeat import repeat_notes
from app.modules.chat.json_output import JSON_OUTPUT_HINT, is_json_request
from app.modules.chat.lesson.lesson_layout import lesson_contract, steps_contract
from app.modules.chat.lesson.lesson_progress import resumes_course
from app.modules.chat.message_notes import message_notes
from app.modules.chat.model_routing.thinking import follows_a_cut_off_reply
from app.modules.chat.opener_repeat import repeated_opener_note
from app.modules.chat.prompt.prompt_context_hints import (
    integration_hints,
    lookup_hints,
    search_off_hints,
    slim_geo_hints,
)
from app.modules.chat.prompt.prompt_format import (
    _layout_format_hint,
    _style_format_hints,
    asks_no_shape,
    code_question_layout,
    layout_is_open,
)
from app.modules.chat.prompt.prompt_memory import memory_notes, memory_status_note
from app.modules.chat.prompt.prompt_profile import (
    TRAVEL_WITHOUT_LOCATION,
    custom_instructions_block,
    format_user_name_only_block,
    format_user_profile_block,
    should_include_profile_email,
)
from app.modules.chat.prompt.prompt_rules import PromptRule
from app.modules.chat.prompt.prompt_subjects import SUBJECT_HINTS
from app.modules.chat.prompt_constants import (
    ADVICE_PERSONALIZE_HINT,
    ASSISTANT_IDENTITY,
    ASSISTANT_NAME_RULE,
    BREVITY_REQUEST_HINT,
    CAREER_PERSONALIZE_HINT,
    CODE_INK_REMINDER,
    CONTINUE_HINT,
    CORRECTION_HINT,
    CUT_OFF_REPLY_NOTE,
    EXAMPLE_PERSONALIZE_HINT,
    FACT_GROUNDING_HINT,
    GREETING_RULE,
    LIGHTWEIGHT_ANSWER_HINT,
    LIGHTWEIGHT_REPLY_HINT,
    MATH_FENCE_SAFETY_HINT,
    NO_SELF_TALK_RULE,
    PERSONAL_DISCLOSURE_HINT,
    PROFILE_FACT_HINT,
    SETTINGS_ASK_REMINDER,
    SETTINGS_IN_APP_HINT,
    SHORT_RESPONSE_FORMAT_HINT,
    STYLE_HINTS,
    TODO_IN_APP_HINT,
    TONE_RULES,
    UNCLEAR_MESSAGE_HINT,
    is_bare_writing_line,
    learning_plan_contract,
    many_parts_hint,
    programming_lesson_contract,
    repeated_greeting_hint,
    writing_format_hint,
)
from app.modules.chat.prompt_constants.conversation import summary_lead
from app.modules.chat.prompt_constants.multi_part import multi_part_contract
from app.modules.chat.prompt_constants.practice import practice_asked_notes
from app.modules.chat.prompt_constants.privacy import (
    NO_INVENTED_FACTS_RULE,
    NO_SENDING_RULE,
    PRIVACY_CONTEXT_HINT,
)
from app.modules.chat.prompt_constants.reactions import clock_is_relevant
from app.modules.chat.turn_prep.intents import asks_a_reminder, asks_a_setting
from app.modules.chat.turn_prep.saved_place import profile_place
from app.modules.turn_reading.capabilities import is_capabilities_question, names_a_setting
from app.modules.turn_reading.conversation import greeting_run, is_correction, is_social_opener
from app.modules.turn_reading.length import (
    MANY_PARTS,
    asked_parts,
    is_brevity_request,
    reply_length,
)
from app.modules.turn_reading.lesson_flow import (
    active_lesson_step,
    lesson_after_gap,
    outline_awaits_pick,
)
from app.modules.turn_reading.personal import (
    is_career_personal_question,
    is_personal_disclosure_turn,
    teach_me_after_a_disclosure,
)
from app.modules.turn_reading.plan import TurnPlan
from app.modules.turn_reading.profile_ask import (
    is_profile_fact_question,
    is_profile_recall_pushback,
)
from app.modules.turn_reading.routing import EMOJI, is_short_reply
from app.modules.turn_reading.teaching import (
    is_learning_plan_request,
    is_standing_preference,
)
from app.modules.turn_reading.turn import teaching_of
from app.services.prompt_safety import wrap_saved_memory, wrap_untrusted
from app.services.subjects.registry import SUBJECTS, SubjectName
from app.services.text import locale as locale_service
from app.services.time import time_context as time_context_service
from app.services.time.day_planning import is_day_planning_question

if TYPE_CHECKING:
    from app.modules.memory import ChatMemoryDone


# A wave alone is a greeting: it keeps the greeting hint.
_WAVE = "👋"
_PLAY_PRIVACY = (NO_INVENTED_FACTS_RULE, NO_SENDING_RULE, PRIVACY_CONTEXT_HINT)


@dataclass(frozen=True)
class PromptTurn:
    """What one turn's system prompt is built from."""

    user: User
    settings: Settings
    query_text: str | None
    local_tz: str
    lightweight: bool
    # Name-only profile (none on a greeting or social turn) and no integration context:
    # casual or not about the user.
    slim: bool
    # Memory or earlier chats may answer this turn (slim turns state them on their own).
    recall_memory: bool
    advice_memory: bool
    minimal_personal_context: bool
    prompt_location: str | None
    summary: str | None
    memory_block: str
    attachment_rag_block: str
    todos_section: str | None
    chat_history_rag_block: str
    # The completed exchange before this turn (``PromptWindow.exchange``).
    exchange: list[Any]
    followup: SubjectName | None
    # The separate requests the message holds (``turn_prep.intents``), when more than one.
    plan: TurnPlan | None = None
    # How the memory read went ("ok", "partial", "unavailable"); see prompt_memory.
    memory_status: str = "ok"
    memory_whole: bool = False  # ``memory_block`` holds every saved fact (a store read whole)
    # Saving to memory is paused (spend cap) on a "remember …" turn.
    memory_paused: bool = False
    # What this line's forget or remember did before the reply
    # (``prompt_memory.apply_memory_command``); None when it holds none of them.
    memory_done: ChatMemoryDone | None = None
    # "What did we decide last time": an earlier chat may answer this turn.
    recalls_shared_past: bool = False
    # The message carries its own file or photo: "the pdf I attached" names it, not the past.
    holds_attachment: bool = False
    asked_practice: tuple[str, ...] = ()  # what the chat's practice cards already asked
    # How many of the chat's first messages ``summary`` stands for.
    summarized: int = 0
    # Rendered for ordinary chat (``ordinary_prompt``): the turn's shorter rules message.
    ordinary: bool = False
    # Rendered for play (``play_turn``): conversation answered in kind, with no layout,
    # lookup or clarification rules and no clock.
    play: bool = False

    @property
    def query(self) -> str:
        return self.query_text or ""

    @property
    def chat_only(self) -> bool:
        """Small talk or play: no layout, lookup or fact rules."""
        return self.lightweight or self.play

    @cached_property
    def plays(self) -> bool:
        """Answered as play (``play_turn``): the read called it play, or it is small talk
        that is no greeting (an emoji, a laugh, thanks), which the rules decide without the
        read. An emoji run in the owner's chat (2026-12-05) got "🐒 Hey there! Want to chat
        about something?" on every emoji under the small-talk hint; with play's hint after
        the history, Claude Haiku riffed on the run in 10 of 10 tries. Not a short answer to
        the last reply ("no" to a wrong capital is a dispute, not a jab), a wave, or a file
        sent with no words."""
        if self.play:
            return True
        if not self.lightweight or self.holds_attachment or not self.query.strip():
            return False
        # "no 🙄" answers the last reply as "no" does.
        if is_short_reply(EMOJI.sub(" ", self.query)) or _WAVE in self.query:
            return False
        return greeting_run(self.query, exchange_pairs(self.exchange)) == 0

    @cached_property
    def style_hints(self) -> list[str]:
        """The layout and writing hints (``prompt_format``), worked out once per turn."""
        return [] if self.chat_only else _style_hints(self)

    @cached_property
    def steps_open(self) -> bool:
        """The turn's words give its reply no layout of their own, so the read may give it
        the ```steps card (``steps_turn``)."""
        return not self.lightweight and layout_is_open(**_style_turn_args(self))

    @property
    def length_hint(self) -> str:
        # No account-wide length: each message says how long it wants ("briefly",
        # "in detail").
        if self.lightweight:
            return STYLE_HINTS["short"]
        return STYLE_HINTS["detailed" if reply_length(self.query) == "detailed" else "balanced"]

    @property
    def multi(self) -> bool:
        return self.plan is not None and self.plan.multi


PromptSection = PromptRule[PromptTurn]


def _always(_turn: PromptTurn) -> bool:
    return True


def _present(text: str | None) -> list[str]:
    return [text] if text else []


def _social(turn: PromptTurn) -> bool:
    """A greeting, "how are you" or short social turn, which asks for nothing else. A file
    captioned "hi" is a full turn (``turn_prep/context``), never small talk."""
    if turn.holds_attachment:
        return False
    return turn.lightweight or bool(turn.query and is_social_opener(turn.query))


def _profile(turn: PromptTurn) -> list[str]:
    if turn.slim:
        return [format_user_name_only_block(turn.user)]
    return [
        format_user_profile_block(
            turn.user,
            location_override=turn.prompt_location,
            include_email=should_include_profile_email(turn.query_text),
        )
    ]


def _style_turn_args(turn: PromptTurn) -> dict[str, Any]:
    """What the style hints read about the turn (``prompt_format``)."""
    query = turn.query
    lesson = active_lesson_step(turn.exchange)
    outline_pick = not lesson and outline_awaits_pick(turn.exchange)
    after_gap = bool(lesson) and lesson_after_gap(turn.exchange)
    # Greetings ("good morning!", "how are you?") and pasted fragments are compact. A yes is
    # not: it asks for what the last reply offered, a recipe or a plan in its own shape, and
    # the turn's read says how short a reply it wants (``FOLLOW_NOTES``).
    compact = not (lesson or outline_pick) and bool(
        query and (is_bare_writing_line(query) or is_social_opener(query))
    )
    return {
        "query_text": turn.query_text,
        "is_day_plan": bool(query and is_day_planning_question(query)),
        "minimal_personal_context": turn.minimal_personal_context,
        "compact": compact,
        "lesson": lesson,
        "outline_pick": outline_pick,
        "lesson_after_gap": after_gap,
        "prior_messages": exchange_pairs(turn.exchange),
        "multi": turn.multi,
        "resuming": resumes_course(query, turn.memory_block),
    }


def _style_hints(turn: PromptTurn) -> list[str]:
    return _style_format_hints(
        **_style_turn_args(turn),
        image_generation_enabled=turn.settings.image_generation_enabled,
        image_search_enabled=turn.settings.image_search_enabled,
        ordinary=turn.ordinary,
    )


def may_be_ordinary(turn: PromptTurn) -> bool:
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


def everyday_shape(turn: PromptTurn) -> bool:
    """The turn's words ask for no shape of their own (``prompt_format.asks_no_shape``)."""
    return asks_no_shape(**_style_turn_args(turn))


def _integrations(turn: PromptTurn) -> list[str]:
    """The turn's context blocks. Play gets no to-do list: the read called the line no request,
    and an overdue list loaded for its nudge was brought into venting ("my dad says soccer
    wont get me anywhere" got "Your chem lab report is due tomorrow at 7:00, and your cleats
    need packing"; QA chat, 2026-12-10). A line asking about the list is a request, not play."""
    return integration_hints(
        settings=turn.settings,
        query_text=turn.query_text,
        local_tz=turn.local_tz,
        user_locale=turn.user.locale,
        location_for_context=turn.prompt_location or profile_place(turn.user, turn.local_tz),
        prompt_location=turn.prompt_location,
        memory_block=turn.memory_block,
        attachment_rag_block=turn.attachment_rag_block,
        todos_section=None if turn.play else turn.todos_section,
        chat_history_rag_block=turn.chat_history_rag_block,
    )


def _slim_geo(turn: PromptTurn) -> list[str]:
    """Where the user is, or how to answer a way there when nobody knows (ordinary chat's
    rules say that themselves)."""
    hints = slim_geo_hints(turn)
    return [h for h in hints if not (turn.ordinary and h == TRAVEL_WITHOUT_LOCATION)]


def _slim_memory(turn: PromptTurn) -> list[str]:
    parts = []
    if turn.memory_block:
        parts.append(wrap_saved_memory(turn.memory_block))
    return [*parts, *_present(turn.chat_history_rag_block)]


def _gives_advice(turn: PromptTurn) -> bool:
    return (
        turn.slim
        and turn.recall_memory
        and turn.advice_memory
        and not (turn.query and is_capabilities_question(turn.query))
    )


def _replied(turn: PromptTurn) -> bool:
    return any(message.role == "assistant" for message in turn.exchange)


def _resumes(turn: PromptTurn) -> bool:
    """After a reply, "continue" resumes it; in a lesson it asks for the next lesson."""
    if not is_resume_request(turn.query_text) or not _replied(turn):
        return False
    return not (active_lesson_step(turn.exchange) or outline_awaits_pick(turn.exchange))


def _after_cut_off(turn: PromptTurn) -> bool:
    """The reply just before this message ran out of room (``stream_accum`` "interrupted"):
    the one rule thinking reads too (``follows_a_cut_off_reply``)."""
    return follows_a_cut_off_reply(turn.exchange)


def _many_parts(turn: PromptTurn) -> list[str]:
    parts = 0 if turn.lightweight else asked_parts(turn.query_text)
    if parts < MANY_PARTS:
        return []
    return [many_parts_hint(parts, turn.settings.max_output_tokens)]


def _card_reply(turn: PromptTurn) -> str | None:
    return clarify_reply_hint(turn.query_text, exchange_pairs(turn.exchange))


def _after_card(turn: PromptTurn) -> bool:
    return _card_reply(turn) is not None


def _advice(turn: PromptTurn) -> list[str]:
    query = turn.query
    if query and (is_profile_fact_question(query) or is_profile_recall_pushback(query)):
        # A failed memory read must not become "I don't have that yet" (memory_notes).
        return [] if memory_status_note(turn) else [PROFILE_FACT_HINT]
    if query and teaching_of(query):
        return [EXAMPLE_PERSONALIZE_HINT]
    if query and is_career_personal_question(query):
        return [CAREER_PERSONALIZE_HINT]
    return [ADVICE_PERSONALIZE_HINT]


# The same text on every turn for this user: the gateway marks it for the models that
# cache only a marked prefix. A section goes here only when its text never depends on
# the turn (its kind, its words, the clock or what was loaded for it).
STABLE_SECTIONS: tuple[PromptSection, ...] = (
    PromptSection(
        _always,
        lambda _t: [
            ASSISTANT_IDENTITY,
            ASSISTANT_NAME_RULE,
            NO_SELF_TALK_RULE,
        ],
        name="identity",
    ),
    # The guard after the user's own tone and emoji lines, so "funny" cannot override
    # answer-first format (``TONE_FORMAT_GUARD``): the order is measured, not the cache's.
    PromptSection(
        _always,
        lambda t: [
            response_tone_service.tone_hint(t.user.response_tone),
            response_tone_service.emoji_hint(t.user.emoji_use),
            *TONE_RULES,
            GREETING_RULE,
        ],
        name="tone",
    ),
    # "Bo" or "gd" may be a typo, another language or a half-typed message: the
    # model, which sees the conversation, decides; no word list or length gate.
    PromptSection(
        _always,
        lambda _t: [UNCLEAR_MESSAGE_HINT, SETTINGS_IN_APP_HINT, TODO_IN_APP_HINT],
        name="unclear_message",
    ),
    PromptSection(
        _always, lambda t: _present(custom_instructions_block(t.user)), name="custom_instructions"
    ),
    PromptSection(
        _always, lambda t: _present(locale_service.locale_system_hint(t.user.locale)), name="locale"
    ),
)


# Ordinary chat's rules message, after ``EVERYDAY_RULES`` (``ordinary_prompt``): the user's own
# lines, then what this message's words ask for (``TURN_SECTIONS`` below).
EVERYDAY_USER_SECTIONS: tuple[PromptSection, ...] = (
    PromptSection(
        _always,
        lambda t: [
            response_tone_service.tone_hint(t.user.response_tone),
            response_tone_service.emoji_hint(t.user.emoji_use),
        ],
        name="tone",
    ),
    *(s for s in STABLE_SECTIONS if s.name in {"custom_instructions", "locale"}),
)


def _social_hint(turn: PromptTurn) -> str:
    """A greeting after a greeting is noticed, not answered as the first one, and a short
    answer that is no greeting is never answered with one."""
    prior = exchange_pairs(turn.exchange)
    run = greeting_run(turn.query, prior)
    if run == 0:
        # A wave alone greets, though no greeting words are left once its emoji is read.
        return LIGHTWEIGHT_REPLY_HINT if _WAVE in turn.query else LIGHTWEIGHT_ANSWER_HINT
    if run == 1:
        return LIGHTWEIGHT_REPLY_HINT
    last_reply = next((content for role, content in reversed(prior) if role == "assistant"), None)
    return repeated_greeting_hint(run, last_reply)


def _followup_section(subject: SubjectName) -> PromptSection:
    """A turn that only continues ``subject``'s last problem gets its follow-up hints."""
    hints = SUBJECT_HINTS[subject]
    return PromptSection(
        lambda t: t.followup == subject,
        lambda _t: list(hints.followup),
        name=f"{subject}_followup",
    )


# What the kind of turn needs, steadiest first so consecutive turns share a long
# prefix: the style the message asks for, the length, the profile (none on a greeting or
# social turn, name only on a slim turn, the email on a draft, the device location on a
# nearby ask), then the chat's summary (rewritten every few turns of a long chat).
# Nothing here may change from one turn of a kind to the next: the history after it is
# cached only behind it.
TURN_SECTIONS: tuple[PromptSection, ...] = (
    # Lightweight/chit-chat turns skipped the math guardrails entirely,
    # so incidental `$...$` rendered as raw ```latex. A two-line fence
    # safety hint is enough — not the full math pack.
    PromptSection(
        lambda t: t.lightweight,
        lambda t: (
            [MATH_FENCE_SAFETY_HINT]
            if t.plays
            else [_social_hint(t), SHORT_RESPONSE_FORMAT_HINT, MATH_FENCE_SAFETY_HINT]
        ),
        name="lightweight_social",
    ),
    # Play the read called keeps what every ordinary turn keeps of the privacy rules (a roast
    # with saved facts names none), and the maths fence's safety line small talk keeps.
    PromptSection(
        lambda t: t.play,
        lambda _t: [*_PLAY_PRIVACY, MATH_FENCE_SAFETY_HINT],
        name="play_privacy",
    ),
    PromptSection(lambda t: not t.chat_only, lambda t: t.style_hints, name="style_hints"),
    # A fact that may have changed is looked up or offered, never guessed.
    PromptSection(
        lambda t: not (t.chat_only or t.ordinary),
        lambda _t: [FACT_GROUNDING_HINT],
        name="fact_grounding",
    ),
    # After the rules every turn of a kind shares: "in detail" changes this line alone.
    PromptSection(
        lambda t: not (t.plays or (t.ordinary and reply_length(t.query) != "detailed")),
        lambda t: [t.length_hint],
        name="length",
    ),
    PromptSection(
        # Nothing to look up with this turn: say so, never offer (``search_off_hints``).
        lambda t: not t.chat_only,
        lambda t: search_off_hints(t.user, t.settings),
        name="web_search_off",
    ),
    PromptSection(
        lambda t: not (t.slim or t.play), lambda t: lookup_hints(t.settings), name="lookup_hints"
    ),
    # A greeting or a short social turn ("Hi", "Lol", "Good morning") gets no name: told it
    # with "never greet them with it", Qwen 3.7, HY4 and Haiku still opened on "Hey Bini!"
    # (2026-12-06), and neither a "who am I" nor a draft to sign is ever such a turn.
    PromptSection(lambda t: not _social(t), _profile, name="profile"),
    # M8: inject the rolling summary even on the slim path. A slim long thread
    # (lightweight / not rich_context) still drops everything older than the
    # recent window from the prompt — without the summary the model loses all
    # context from earlier in the conversation. The summary is already
    # computed and is just a string, so including it is free.
    # "Summarize today" once listed only the last 6 of a 100-turn chat's topics (2026-11-07).
    PromptSection(
        lambda t: bool(t.summary),
        lambda t: [
            wrap_untrusted("conversation summary", f"{summary_lead(t.summarized)}\n{t.summary}")
        ],
        name="summary",
    ),
)


# What changes on every turn, after the history: the clock (to the second), what
# memory, files and the schedule returned for this message, and the notes and
# follow-up policies that hang on it. Before the history, any of it would leave the
# whole history uncached.
CONTEXT_SECTIONS: tuple[PromptSection, ...] = (
    # Not on a greeting, an ack, a reaction or play unless it names a time (reactions.py).
    PromptSection(
        lambda t: clock_is_relevant(t.chat_only, t.query_text),
        lambda t: [
            time_context_service.format_now_awareness(t.local_tz, t.user.locale, t.query_text)
        ],
        name="clock",
    ),
    PromptSection(lambda t: not t.slim, _integrations, name="integrations"),
    # A slim turn: "Coffee near me" needs the place and its layout, "Can I walk?" the place.
    PromptSection(lambda t: t.slim, _slim_geo, name="slim_geo"),
    PromptSection(lambda t: t.slim and t.recall_memory, _slim_memory, name="slim_memory"),
    PromptSection(_gives_advice, _advice, name="advice"),
    PromptSection(_always, memory_notes, name="memory_notes"),
    PromptSection(
        _always,
        lambda t: message_notes(
            t.query,
            t.exchange,
            t.user,
            t.memory_block,
            light=t.lightweight,
            play=t.plays,
            ordinary=t.ordinary,
        ),
        name="message_notes",
    ),
    # The emoji the last replies signed off on, named: the reply picks another or none.
    PromptSection(
        _always,
        lambda t: repeat_notes(
            t.query, t.exchange, t.user.emoji_use, multi=t.multi, followup=t.followup is not None
        ),
        name="emoji_repeat",
    ),
    # An exclamation the last reply opened with ("HAHA"), named: this one opens another way.
    PromptSection(
        _always,
        lambda t: [n] if (n := repeated_opener_note(exchange_pairs(t.exchange))) else [],
        name="opener_repeat",
    ),
    # A turn that only continues a subject's last problem: that subject's follow-up hints.
    *(_followup_section(adapter.name) for adapter in SUBJECTS),
    # Keep the acknowledgement contract closest to the user turn. Memory and
    # integration context is appended after the style pack and can otherwise
    # tempt the model into an unsolicited plan even though no task was asked.
    PromptSection(
        lambda t: (
            bool(t.query)
            and not t.play
            and is_personal_disclosure_turn(t.query)
            and not is_standing_preference(t.query)
            # "my textbook is in english … teach me osmolarity" asks for a lesson (sofia#44).
            and not teach_me_after_a_disclosure(t.query)
        ),
        lambda _t: [PERSONAL_DISCLOSURE_HINT],
        name="personal_disclosure",
    ),
)


# Repeat only the machine-checkable turn contract immediately before the
# current user message. Smaller low-latency models follow nearby system
# constraints more reliably than a clause inside the large base prompt.
def part_shape_hints(text: str) -> list[str]:
    """One request's own length or layout: "in one sentence" binds only its request."""
    if is_brevity_request(text):
        return [BREVITY_REQUEST_HINT]
    writing = writing_format_hint(text)
    if writing:
        return [writing]
    hints = _present(_layout_format_hint(text))
    if is_learning_plan_request(text):
        hints.extend(_present(learning_plan_contract(text)))
    elif teaching_of(text):
        hints.extend(_present(programming_lesson_contract(text)))
    return hints


def _multi_part(turn: PromptTurn) -> list[str]:
    """Every request answered, each in its own section and its own shape."""
    plan = turn.plan
    if plan is None:
        return []
    shapes = [part_shape_hints(part.text) for part in plan.parts]
    return [multi_part_contract(plan, shapes)]


def with_problem_pictures(messages: list[dict[str, Any]], plan: TurnPlan) -> list[dict[str, Any]]:
    """The prompt with ``plan``'s contract saying its picture parts are the problem's: the
    read, in after the prompt was built, calls the message a STEM question asking to see a
    graph, diagram or molecule. Unchanged when the plan has one part or no picture part."""
    if not plan.multi:
        return messages
    shapes = [part_shape_hints(part.text) for part in plan.parts]
    built = multi_part_contract(plan, shapes)
    drawn = multi_part_contract(plan, shapes, problem_pictures=True)
    if built == drawn:
        return messages
    return [
        {**message, "content": message["content"].replace(built, drawn)}
        if isinstance(message.get("content"), str) and built in message["content"]
        else message
        for message in messages
    ]


# A message with several requests gets the lesson contracts per request, in its own.
NEARBY_CONTRACTS: tuple[PromptSection, ...] = (
    PromptSection(
        lambda t: bool(t.query) and not t.multi and is_learning_plan_request(t.query),
        lambda t: _present(learning_plan_contract(t.query)),
        name="learning_plan_contract",
    ),
    PromptSection(
        lambda t: (
            bool(t.query)
            and not t.multi
            and teaching_of(t.query)
            and not resumes_course(t.query, t.memory_block)
        ),
        lambda t: _present(programming_lesson_contract(t.query)),
        name="programming_lesson_contract",
    ),
    # Beside the message too: a lesson's shape, steps asked for in words, the chat's earlier cards.
    PromptSection(_always, lambda t: lesson_contract(t.style_hints), name="lesson_contract"),
    PromptSection(_always, lambda t: steps_contract(t.style_hints), name="steps_contract"),
    PromptSection(_always, lambda t: practice_asked_notes(t.asked_practice), name="practice_asked"),
    # Pasted code to explain or fix: the `$...$` math rule must not reach its values.
    PromptSection(
        lambda t: not t.lightweight and bool(code_question_layout(t.query_text)),
        lambda _t: [CODE_INK_REMINDER],
        name="code_ink",
    ),
    # The message after a clarify card: the picks, a skip, or something typed instead.
    PromptSection(_after_card, lambda t: _present(_card_reply(t)), name="card_reply"),
    # "continue" resumes the last reply; it does not start over or recap.
    PromptSection(_resumes, lambda _t: [CONTINUE_HINT], name="continue"),
    # The last reply ran out of room: going on, in any language, picks up where it stopped.
    PromptSection(_after_cut_off, lambda _t: [CUT_OFF_REPLY_NOTE], name="cut_off_reply"),
    # "no, I said I'm vegetarian": the correction wins over what the last reply assumed.
    PromptSection(
        lambda t: bool(t.query) and _replied(t) and is_correction(t.query),
        lambda _t: [CORRECTION_HINT],
        name="correction",
    ),
    # "Use the pro model by default": no card; the reply says where, not "done".
    PromptSection(
        lambda t: names_a_setting(t.query_text),
        lambda _t: [SETTINGS_ASK_REMINDER],
        name="settings_ask",
    ),
    # Asked-for JSON is checked at finalize (``json_output``); say the shape up front.
    PromptSection(
        lambda t: is_json_request(t.query_text), lambda _t: [JSON_OUTPUT_HINT], name="json_output"
    ),
    # More than one reply holds: it says up front which it answers (a worksheet: finalize).
    PromptSection(lambda t: t.plan is None or not t.plan.worksheet, _many_parts, name="many_parts"),
    # Last, closest to the user turn: what the reply must hold.
    PromptSection(lambda t: t.multi, _multi_part, name="multi_part"),
)
