"""Follow-up questions under an answer, about what the user just asked.

One structured call on ``memory-model`` reads the question and the reply. A
subject problem gets a why, a what-if and a next step; any other real question
gets the next things a person would ask about the same topic. Small talk,
drafts, personal updates and short replies make no call, and every question is
one short line in the user's voice (both rules: ``related_questions``). The
strings are cached in Redis under the assistant message id so reopening the
chat does not call the model again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.readings import read_off_loop
from app.core.turn_spend import outside_turn
from app.core.validation import LOCALE_NAMES
from app.gateways.litellm_gateway import complete_structured
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision.self_read import asks_about_self
from app.modules.chat.follow_up_thread import Followed
from app.modules.chat.related.model_prompts import GENERAL_SYSTEM as _GENERAL_SYSTEM
from app.modules.chat.related.model_prompts import SUBJECT_SYSTEM as _SYSTEM
from app.modules.chat.related.related_questions import (
    MAX_QUESTIONS,
    accepted_questions,
    answer_excerpt,
    follow_up_topic,
    reply_said,
    topic_anchors,
)
from app.modules.chat.reply_language import plain_language
from app.modules.chat.transport.stream_accum import Completion
from app.modules.chat.transport.stream_events import build_related_prompts_event
from app.modules.chat.turn_prep.followups import role_content_dicts
from app.modules.chat.worked.worked_language import headings_language
from app.modules.notifications.engagement_state import FOLLOW_UP_TTL_SECONDS, follow_up_entry
from app.services.quota import global_spend_exceeded
from app.services.stem.problem_followup import follow_up_lines, message_role_content
from app.services.text.locale import locale_display_name
from app.services.text.text_language import one_script, script_of_language, text_language
from app.services.text.text_normalize import collapse_ws

logger = logging.getLogger(__name__)

RELATED_PROMPTS_TIMEOUT_SECONDS = 6.0
RELATED_PROMPTS_TTL_SECONDS = 7 * 24 * 60 * 60
_QUESTION_CHARS = 500
# Five short questions in JSON, after the facts the reply told; 256 cut the fifth off.
_CANDIDATE_TOKENS = 640
_KEY = "related_prompts:{message_id}"
_FORGET_BATCH = 500
# The questions shown in one chat, newest first. It names the user, so the account purge
# (``purge_user_redis_keys``) drops it; a deleted chat's expires like its replies' cache.
_SHOWN_KEY = "related_prompts:shown:{user_id}:{chat_id}"
# Three replies' worth, and the user's last few lines: what a new set must not repeat.
_SHOWN_KEPT = 3 * MAX_QUESTIONS
_EARLIER_USER_LINES = 6
_EARLIER_LINE_WORDS = 20
# The replies before this one the chip model reads, each cut to a summary's length.
_EARLIER_REPLIES = 2
_EARLIER_CHARS = 600


class RelatedQuestions(BaseModel):
    # The general rules ask first whether the message asks anything; False means none. Told
    # only to return an empty list for news and corrections, the model wrote chips under 25
    # of 60 such turns (live test turns, 2026-12-03).
    asks: bool | None = None
    # Asked for five; three are shown, so a weak one is dropped, not a failed call. The first
    # list field: a bare array the model returns is read as the questions.
    questions: list[str] = Field(default_factory=list, max_length=2 * MAX_QUESTIONS)
    # What the reply and the earlier replies already told, written before the questions (the
    # prompt's order) so none asks it again; read by no code. Told only to ask nothing the
    # reply answers, the model asked "When does the match start?" under the kickoff time
    # (round 2, 2026-12-06). Any shape passes: a list written another way never costs the
    # questions.
    told: list[Any] = Field(default_factory=list)


# A line this short names no language of its own ("why?", "how so?").
_SHORT_LINE_WORDS = 3
_CODE = re.compile(r"`[^`]*`")


def _questions_language(question: str, answer: str) -> str | None:
    """The app language this chat is plainly in: a worked reply's headings name it, else the
    user's line, else the reply. None for another language, or too little to tell."""
    headings = headings_language(answer)
    if headings not in (None, "en"):
        return headings
    if any(_beyond_the_app(text) for text in (question, answer)):
        return None
    asked = plain_language(question) or text_language(question)
    told = headings or plain_language(answer) or text_language(answer)
    # "why?" is typed in any chat: the reply above the questions says which language it is in.
    if len(question.split()) <= _SHORT_LINE_WORDS:
        return told or asked
    return asked or told


def _beyond_the_app(text: str) -> bool:
    """Plainly in a language or a script the app has no language for (German, Arabic)."""
    script, language = one_script(text), text_language(text)
    if script is not None and script not in {script_of_language(code) for code in LOCALE_NAMES}:
        return True
    return language is not None and language not in LOCALE_NAMES


def _language_line(language: str | None, locale: str | None) -> str:
    """Said last, naming the language outright and no other. Told only "in the language they
    wrote in", a Spanish problem got English questions (2026-12-06); told "Spanish questions in a
    Spanish chat" as the example, "3x=3" in an English chat got Spanish ones (2026-12-28)."""
    if language is not None:
        return f"Write every question in {LOCALE_NAMES[language]}, the language of this chat."
    return (
        "Write every question in the language the user writes in this chat "
        f"(their app is in {locale_display_name(locale)})."
    )


def _in_language(questions: list[str], language: str | None) -> list[str]:
    """The questions without any plainly in another language than the chat's."""
    if language is None:
        return questions
    # Code is in no language: "Comment combiner `if` et `not` ?" is French.
    return [each for each in questions if text_language(_CODE.sub(" ", each)) in (None, language)]


async def generate_related_questions(
    settings: Settings,
    question: str,
    answer: str,
    prior: Sequence[Any] | None = None,
    *,
    allow_general: bool = True,
    shown: Sequence[str] = (),
    followed: Followed | None = None,
    locale: str | None = None,
) -> list[str]:
    """Up to three short follow-up questions about what the user asked.

    None repeats what the chat already asked: the user's earlier lines, or the questions
    ``shown`` under earlier replies. A tapped one of those stays on its problem.
    ``followed``: what the turn's reads say the line follows (``chat.follow_up_read``).
    """
    # The subject readers parse with SymPy: read them in the pool, never on the loop.
    topic = await read_off_loop(
        follow_up_topic,
        question,
        answer,
        role_content_dicts(prior or []),
        allow_general=allow_general,
        shown=tuple(shown),
        followed=followed,
        timeout=settings.subject_read_timeout_seconds,
    )
    if topic is None:
        return []
    kind, problem = topic
    excerpt = answer_excerpt(answer)
    if not excerpt:
        return []
    lines = []
    if kind == "subject":
        if problem is not None and problem != question:
            lines.append(f"Problem:\n{collapse_ws(problem)[:_QUESTION_CHARS]}")
        lines.append(f"Student question:\n{collapse_ws(question)[:_QUESTION_CHARS]}")
        system = _SYSTEM
        anchors = None
    else:
        lines.append(f"Question:\n{collapse_ws(question)[:_QUESTION_CHARS]}")
        system = _GENERAL_SYSTEM
        anchors = topic_anchors(question, answer)
    said = _earlier_replies(prior)
    if said:
        lines.append(f"Earlier replies in this chat (already told):\n{said}")
    lines.append(f"Reply:\n{reply_said(answer) or excerpt}")
    earlier = [*_earlier_user_lines(question, problem, prior), *shown]
    if earlier:
        listed = "\n".join(f"- {collapse_ws(line)[:_QUESTION_CHARS]}" for line in earlier)
        lines.append(
            f"Already asked or suggested in this chat (never again, even reworded):\n{listed}"
        )
    language = _questions_language(question, answer)
    lines.append(_language_line(language, locale))
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(lines)},
    ]
    raw = await _ask_for_questions(settings, messages)
    if raw is None:
        return []
    kept = await _accepted(
        settings, question, _in_language(raw, language), problem, anchors, earlier
    )
    if raw and len(kept) < MAX_QUESTIONS:
        # The filter dropped some (vague, off-topic, a repeat): one more ask, for others.
        have = "\n".join(f"- {q}" for q in kept) or "- (none)"
        retry = [
            *messages,
            {
                "role": "user",
                "content": f"Kept so far:\n{have}\nWrite five different ones, same rules.",
            },
        ]
        more = _in_language(await _ask_for_questions(settings, retry) or [], language)
        kept = await _accepted(settings, question, [*kept, *more], problem, anchors, earlier)
    # Always three, or none: one or two lines read as a half-finished list.
    return kept if len(kept) == MAX_QUESTIONS else []


async def _accepted(
    settings: Settings,
    question: str,
    raw: list[str],
    problem: str | None,
    anchors: set[str] | None,
    earlier: list[str],
) -> list[str]:
    """``accepted_questions`` in the SymPy pool: it asks each candidate's subject."""
    kept = await read_off_loop(
        accepted_questions,
        question,
        raw,
        problem,
        anchors,
        earlier,
        timeout=settings.subject_read_timeout_seconds,
    )
    return kept or []


def _earlier_user_lines(
    question: str, problem: str | None, prior: Sequence[Any] | None
) -> list[str]:
    """The user's last few short lines before this one, newest first: what they asked.
    Not the problem the turn follows up (a what-if on it is the point), nor a pasted
    passage, whose every topic would read as asked."""
    lines: list[str] = []
    for message in reversed(prior or ()):
        role, content = message_role_content(message)
        if role != "user" or not content or not content.strip():
            continue
        if content in (question, problem) or len(content.split()) > _EARLIER_LINE_WORDS:
            continue
        lines.append(content)
        if len(lines) == _EARLIER_USER_LINES:
            break
    return lines


def _earlier_replies(prior: Sequence[Any] | None) -> str:
    """The chat's last replies before this one, newest first: what it already told the
    user. Under a car loan's next question the chips asked "What interest rate did you
    use?" and "How long is the loan term?", both in the reply before (round 2, 2026-12-06)."""
    replies: list[str] = []
    for message in reversed(prior or ()):
        role, content = message_role_content(message)
        if role == "assistant" and content and (said := reply_said(content, _EARLIER_CHARS)):
            replies.append(f"- {said}")
            if len(replies) == _EARLIER_REPLIES:
                break
    return "\n".join(replies)


async def _ask_for_questions(
    settings: Settings, messages: list[dict[str, str]]
) -> list[str] | None:
    """The model's candidate questions, or None when the call failed or timed out."""
    try:
        parsed = await asyncio.wait_for(
            complete_structured(
                settings=settings,
                model_alias=ROUTING.background,
                messages=messages,
                schema=RelatedQuestions,
                max_tokens=_CANDIDATE_TOKENS,
                timeout_seconds=RELATED_PROMPTS_TIMEOUT_SECONDS,
                allow_fallback=False,
            ),
            timeout=RELATED_PROMPTS_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        logger.warning("Related questions timed out")
        return None
    except Exception:
        logger.warning("Related questions failed", exc_info=True)
        return None
    if parsed is None:
        return None
    return [] if parsed.asks is False else list(parsed.questions)


def _cache_key(message_id: str) -> str:
    return _KEY.format(message_id=message_id)


async def forget_related_prompts(redis: Redis, message_ids: Sequence[str]) -> int:
    """Drop cached questions for these replies. Returns how many keys went."""
    removed = 0
    keys = [_cache_key(message_id) for message_id in message_ids]
    for start in range(0, len(keys), _FORGET_BATCH):
        removed += int(await redis.unlink(*keys[start : start + _FORGET_BATCH]) or 0)
    return removed


async def shown_in_chat(redis: Redis, user_id: str, chat_id: str) -> list[str]:
    """The questions shown under this chat's last replies, newest first."""
    try:
        raw = await redis.get(_SHOWN_KEY.format(user_id=user_id, chat_id=chat_id))
        data = json.loads(raw) if isinstance(raw, (str, bytes)) and raw else []
    except Exception:
        logger.warning("Shown follow-ups read failed", exc_info=True)
        return []
    return [item for item in data if isinstance(item, str)] if isinstance(data, list) else []


async def load_related_prompts(redis: Redis, message_id: str) -> list[str]:
    """Cached questions for one assistant message. A miss does not call the model."""
    try:
        raw = await redis.get(_cache_key(message_id))
    except Exception:
        logger.warning("Related questions cache read failed", exc_info=True)
        return []
    if not isinstance(raw, str) or not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    prompts = [item.strip() for item in data if isinstance(item, str) and item.strip()]
    return prompts[:MAX_QUESTIONS]


async def _related_prompts_event(
    redis: Redis,
    settings: Settings,
    *,
    message_id: str,
    question: str,
    answer: str,
    prior: Sequence[Any] | None = None,
    allow_general: bool = True,
    chat: tuple[str, str] | None = None,
    followed: Followed | None = None,
    locale: str | None = None,
) -> dict[str, Any] | None:
    if await global_spend_exceeded(redis, settings):
        return None
    # A line asking what Recall knows about the user asks nothing to dig into: under the
    # list of facts the chips asked "Who are my best friends?" (round 2, 2026-12-06). The
    # turn's self read says so (``decision.self_read``), never a phrase.
    allow_general = allow_general and not await asks_about_self(settings)
    shown = await shown_in_chat(redis, *chat) if chat is not None else []
    prompts = await generate_related_questions(
        settings,
        question,
        answer,
        prior,
        allow_general=allow_general,
        shown=shown,
        followed=followed,
        locale=locale,
    )
    if not prompts:
        return None
    try:
        # One round trip: the reply's questions, the chat's record of what it showed, and
        # the latest reply's first question, which a nudge offers back days later.
        async with redis.pipeline(transaction=False) as pipe:
            pipe.set(_cache_key(message_id), json.dumps(prompts), ex=RELATED_PROMPTS_TTL_SECONDS)
            if chat is not None:
                user_id, chat_id = chat
                pipe.set(
                    _SHOWN_KEY.format(user_id=user_id, chat_id=chat_id),
                    json.dumps([*prompts, *shown][:_SHOWN_KEPT]),
                    ex=RELATED_PROMPTS_TTL_SECONDS,
                )
                entry = follow_up_entry(
                    user_id=user_id, chat_id=chat_id, message_id=message_id, question=prompts[0]
                )
                if entry is not None:
                    pipe.set(*entry, ex=FOLLOW_UP_TTL_SECONDS)
            await pipe.execute()
    except Exception:
        logger.warning("Related questions cache write failed", exc_info=True)
    return build_related_prompts_event(message_id, prompts)


def _read_by_the_turn(
    question: str, prior: Sequence[Any] | None, followed: Followed | None = None
) -> bool:
    """Whether ``follow_up_topic`` can run on the loop: the subjects it asks are readings
    the turn already made in the pool. It asks them of each line with its blanks
    collapsed, and the turn read the lines as written, so a line with a break or a run of
    blanks would be read again here (38 ms for a 4,000-character problem pasted over
    many lines). Such a turn's topic is read with its questions, in the pool, as is one
    whose followed problem is none of the user lines the turn read (``follow_up_lines``):
    a problem the assistant posed, or one further back."""
    # Only the lines the turn read: a problem the read named from further back was read
    # again here, on the loop (live chat, 2026-12-09).
    lines = [question, *follow_up_lines(prior or ())]
    if followed is not None and followed.problem is not None and followed.problem not in lines:
        return False
    return all(collapse_ws(line) == line for line in lines)


def schedule_related_prompts(
    redis: Redis,
    settings: Settings,
    *,
    message_id: str,
    question: str,
    answer: str,
    prior: Sequence[Any] | None = None,
    allow_general: bool = True,
    completion: Completion | None = None,
    chat: tuple[str, str] | None = None,
    followed: Followed | None = None,
    locale: str | None = None,
) -> asyncio.Task[dict[str, Any] | None] | None:
    """Start the model call without waiting. The transport sends the event after done.

    ``prior`` is the turn's recent window, which ties a "why?" to its problem.
    ``chat`` (user id, chat id) keeps the questions shown in it, so none comes back.
    ``allow_general`` is off for a turn that was never a question (a greeting,
    an instant reply); subject follow-ups do not depend on it. A reply that was
    stopped or cut off (``completion``) gets none. ``followed``: what the turn's reads say
    the line follows (``chat.follow_up_read``), which decides the questions' problem.
    ``locale``: the app's language, for a chat with too few words to tell its own.
    """
    if completion not in (None, "complete") or not collapse_ws(answer):
        return None
    # The questions the chat showed are read with the questions: until then any line may
    # be a tapped one, so a line on a topic of its own is not judged here.
    if _read_by_the_turn(question, prior, followed) and (
        follow_up_topic(
            question, answer, prior, allow_general=allow_general, shown=None, followed=followed
        )
        is None
    ):
        return None
    # Shown after the reply saves, so never the turn's cost (``turn_spend.outside_turn``).
    return create_background_task(
        outside_turn(
            _related_prompts_event(
                redis,
                settings,
                message_id=message_id,
                question=question,
                answer=answer,
                prior=prior,
                allow_general=allow_general,
                chat=chat,
                followed=followed,
                locale=locale,
            )
        ),
        name="related_prompts",
    )
