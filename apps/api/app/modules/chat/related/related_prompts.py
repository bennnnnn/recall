"""Similar questions under an answer, close to what the user just asked.

The reply stream supplies the candidates; only local checks and caching run here. A reply
the server solved and wrote itself has no answering model, so its candidates come from one
small call after ``done``, best-effort and never in the stream's way.
The strings are cached in Redis under the assistant message id so reopening the
chat does not call the model again.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from typing import Any

from redis.asyncio import Redis

from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.readings import read_off_loop
from app.core.turn_spend import outside_turn
from app.gateways.litellm_gateway import complete_structured
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision.self_read import asks_about_self
from app.modules.chat.follow_up_thread import Followed
from app.modules.chat.related.model_prompts import SOLVED_SYSTEM, RelatedQuestions
from app.modules.chat.related.related_questions import (
    MAX_QUESTIONS,
    accepted_questions,
    answer_excerpt,
    follow_up_topic,
)
from app.modules.chat.transport.stream_accum import Completion
from app.modules.chat.transport.stream_events import build_related_prompts_event
from app.modules.chat.turn_prep.followups import role_content_dicts
from app.modules.notifications.engagement_state import FOLLOW_UP_TTL_SECONDS, follow_up_entry
from app.services.quota import global_spend_exceeded
from app.services.stem.problem_followup import follow_up_lines, message_role_content
from app.services.text.locale import locale_display_name
from app.services.text.text_normalize import collapse_ws

logger = logging.getLogger(__name__)

RELATED_PROMPTS_TTL_SECONDS = 7 * 24 * 60 * 60
_KEY = "related_prompts:{message_id}"
_FORGET_BATCH = 500
# The one call after ``done``, for a reply the server wrote: three short lines of JSON.
_AFTER_DONE_SECONDS = 6.0
_AFTER_DONE_TOKENS = 320
_PROBLEM_CHARS = 500
# The questions shown in one chat, newest first. It names the user, so the account purge
# (``purge_user_redis_keys``) drops it; a deleted chat's expires like its replies' cache.
_SHOWN_KEY = "related_prompts:shown:{user_id}:{chat_id}"
# Three replies' worth, and the user's last few lines: what a new set must not repeat.
_SHOWN_KEPT = 3 * MAX_QUESTIONS
_EARLIER_USER_LINES = 6
_EARLIER_LINE_WORDS = 20


async def validated_questions(
    settings: Settings,
    question: str,
    answer: str,
    prior: Sequence[Any] | None = None,
    *,
    allow_general: bool = True,
    shown: Sequence[str] = (),
    followed: Followed | None = None,
    result: RelatedQuestions | None,
    locale: str | None = None,
) -> list[str]:
    """Up to three questions similar to what the user asked.

    None repeats what the chat already asked: the user's earlier lines, or the questions
    ``shown`` under earlier replies. A tapped one of those stays on its problem.
    ``followed``: what the turn's reads say the line follows (``chat.follow_up_read``).
    """
    if result is not None and (not result.asks or not result.questions):
        return []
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
    said = answer_excerpt(answer)
    if not said:
        return []
    earlier = [*_earlier_user_lines(question, problem, prior), *shown]
    if result is None:
        result = await _ask_after_done(settings, problem or question, said, earlier, locale)
        if result is None:
            return []
    kept = await read_off_loop(
        accepted_questions,
        question,
        result.questions,
        problem,
        earlier,
        practice=kind == "subject",
        timeout=settings.subject_read_timeout_seconds,
    )
    return kept or []


async def _ask_after_done(
    settings: Settings, problem: str, answer: str, earlier: Sequence[str], locale: str | None
) -> RelatedQuestions | None:
    """The questions for a reply no model wrote ("Solve x+1=2"); None when the call fails."""
    lines = [f"Problem:\n{collapse_ws(problem)[:_PROBLEM_CHARS]}", f"Answer:\n{answer}"]
    if earlier:
        lines.append("Already asked in this chat (never again):\n" + "\n".join(earlier))
    lines.append(
        "Write in the language of the problem, or when it is only maths in "
        f"{locale_display_name(locale)}."
    )
    try:
        return await complete_structured(
            settings=settings,
            model_alias=ROUTING.background,
            messages=[
                {"role": "system", "content": SOLVED_SYSTEM},
                {"role": "user", "content": "\n\n".join(lines)},
            ],
            schema=RelatedQuestions,
            max_tokens=_AFTER_DONE_TOKENS,
            timeout_seconds=_AFTER_DONE_SECONDS,
            allow_fallback=False,
        )
    except Exception:
        logger.warning("Similar questions failed", exc_info=True)
        return None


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
    result: RelatedQuestions | None,
    locale: str | None = None,
) -> dict[str, Any] | None:
    if await global_spend_exceeded(redis, settings):
        return None
    # A line asking what Recall knows about the user asks nothing to dig into: under the
    # list of facts the chips asked "Who are my best friends?" (round 2, 2026-12-06). The
    # turn's self read says so (``decision.self_read``), never a phrase.
    allow_general = allow_general and not await asks_about_self(settings)
    shown = await shown_in_chat(redis, *chat) if chat is not None else []
    prompts = await validated_questions(
        settings,
        question,
        answer,
        prior,
        allow_general=allow_general,
        shown=shown,
        followed=followed,
        result=result,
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
    result: RelatedQuestions | None,
    locale: str | None = None,
) -> asyncio.Task[dict[str, Any] | None] | None:
    """Validate and cache the streamed candidates. The transport sends the event after done.
    ``result`` None asks for them then: the server wrote the reply, so no model named any.

    ``prior`` is the turn's recent window, which ties a "why?" to its problem.
    ``chat`` (user id, chat id) keeps the questions shown in it, so none comes back.
    ``allow_general`` is off for a turn that was never a question (a greeting,
    an instant reply); subject follow-ups do not depend on it. A reply that was
    stopped or cut off (``completion``) gets none. ``followed``: what the turn's reads say
    the line follows (``chat.follow_up_read``), which decides the questions' problem.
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
    # The answer call already accounted for the metadata tokens; a call made here counts on
    # the Redis spend counter.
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
                result=result,
                locale=locale,
            )
        ),
        name="related_prompts",
    )
