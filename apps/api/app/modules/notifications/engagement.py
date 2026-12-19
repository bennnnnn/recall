"""The engagement pushes: which are owed now, and what each one says and opens.

Built only from rows and records the server already keeps; no model call. The
answer-ready cycle (every minute) reads the replies nobody saw (``engagement_state``);
the nudge cycle (every half hour) reads a page of quiet users
(``engagement_repository.nudge_candidates``). Each push carries only its kind and chat
(and a follow-up's question, which the phone puts in the composer). The rules are
``engagement_rules``; the words ``engagement_copy``. ``background/engagement_push_scheduler``
sends them and records the delivered ones (``record_sent``).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Message, PushToken, User
from app.modules.conversation import history as conversation_history
from app.modules.memory import courses
from app.modules.memory.switch import memory_switch_on
from app.modules.notifications.engagement_copy import (
    DETAIL_MAX_CHARS,
    engagement_text,
    shows_on_lock_screen,
)
from app.modules.notifications.engagement_repository import nudge_candidates, record_push
from app.modules.notifications.engagement_rules import (
    EngagementKind,
    Nudge,
    PushHistory,
    answer_hour_open,
    history_after_push,
    may_nudge,
    next_answer_hour,
    pick_nudge,
)
from app.modules.notifications.engagement_state import (
    UNSEEN_MAX_AGE_SECONDS,
    chat_read_at,
    in_app_at,
    latest_follow_up,
    unseen_replies_due,
)
from app.modules.notifications.push import OutboundPush, append_outbound
from app.modules.notifications.reply_opening import reply_opening
from app.services.text.attachment_refs import without_attachment_refs
from app.services.text.text_language import text_language

# An answer waits this long after it saved before its push: the phone may come back.
ANSWER_READY_WAIT_SECONDS = 60
# A course whose line has not moved in this long is no lesson in progress.
COURSE_IN_PROGRESS = timedelta(days=30)
# Quiet users read per page of the nudge cycle.
NUDGE_PAGE_ROWS = 500
# Not delivered within the hour (the phone was off): dropped, never shown long after.
ENGAGEMENT_TTL_SECONDS = 60 * 60
# Not urgent: an engagement push does not wake a phone in Doze.
ENGAGEMENT_PRIORITY = "normal"


@dataclass(frozen=True)
class EngagementPush:
    """One push for one user, and the history their row keeps once it is delivered."""

    user_id: UUID
    title: str
    body: str
    data: dict[str, str]
    history: PushHistory
    # The unseen reply an answer-ready push is for (its entry in ``engagement_state``).
    entry: str | None = None


@dataclass
class AnswerReadyBatch:
    pushes: list[EngagementPush] = field(default_factory=list)
    # The unseen replies that owe no push (read, the user still in the app, pushes off, gone).
    settled: list[str] = field(default_factory=list)
    # Replies waiting, each with the score it is due again at: through the user's quiet
    # hours (their end), or behind another of theirs pushed this minute (the next minute).
    # A waiting entry is not read again every minute until then.
    deferred: dict[str, float] = field(default_factory=dict)


def _push(
    user: User,
    kind: EngagementKind,
    chat_id: UUID,
    *,
    detail: str | None,
    last_turn_at: datetime | None,
    now: datetime,
    lesson: int | None = None,
    question: str | None = None,
) -> EngagementPush:
    title, body = engagement_text(kind, user.locale, detail=detail, lesson=lesson)
    data = {"kind": kind, "chat_id": str(chat_id)}
    if question:
        data["question"] = question
    history = history_after_push(
        PushHistory.of(user), kind=kind, chat_id=chat_id, last_turn_at=last_turn_at, now=now
    )
    return EngagementPush(user.id, title, body, data, history)


def _reaches(user: User | None) -> bool:
    return (
        user is not None
        and user.push_notifications_enabled is not False
        and user.push_engagement_enabled is not False
    )


async def _answer_ready_for(
    session: AsyncSession, redis: Redis, message: Message | None, now: datetime
) -> EngagementPush | datetime | Literal["drop"]:
    """The push an unseen reply owes now; or when it may be owed (the end of the user's
    quiet hours); or ``drop`` (read since, the user still in the app, the account or chat
    gone, pushes off)."""
    if message is None or message.role != "assistant" or message.user_id is None:
        return "drop"
    # A wait for the morning never makes a day-old reply news.
    if (now - message.created_at).total_seconds() > UNSEEN_MAX_AGE_SECONDS:
        return "drop"
    user = await session.get(User, message.user_id)
    if user is None or not _reaches(user):
        return "drop"
    saved = message.created_at.timestamp()
    read_at = await chat_read_at(redis, user.id, message.chat_id)
    if read_at is not None and read_at >= saved:
        return "drop"
    # Another chat read since the reply saved: the user switched chats in the app, never
    # left it, and the reply waits in the drawer.
    active_at = await in_app_at(redis, user.id)
    if active_at is not None and active_at >= saved:
        return "drop"
    # The answer to a question just asked: no nudge's hours or daily cap, only quiet hours.
    if not answer_hour_open(user, now):
        return next_answer_hour(user, now)
    chat = await conversation_history.get_chat(session, message.chat_id, user.id)
    if chat is None:
        return "drop"
    # The answer's subject is held to the same check as the answer: the chat's title ("HIV
    # test window") and the question it answers ("I'm 8 weeks pregnant, can I drink port on
    # the trip?" under "Weekend trip to Lisbon") make a harmless opening private too. With
    # neither to read (an untitled chat asked only a photo), the subject is unknown: no words.
    title = (chat.title or "").strip()
    subject = [line for line in (title, await _question_of(session, message)) if line]
    private = not subject or not all(shows_on_lock_screen(line, user.locale) for line in subject)
    opening = None if private else reply_opening(message.content or "", min_chars=DETAIL_MAX_CHARS)
    # An opening with words enough to tell must read as English: the sensitivity check knows
    # English words only, and "Oui, le train de nuit circule…" is all ASCII. A shorter one (a
    # short reply: "Yes, 17 is prime.") is held to ``shows_on_lock_screen``'s own reading.
    if opening and len(opening.split()) >= _TELLS_LANGUAGE and text_language(opening) != "en":
        opening = None
    return _push(
        user, "answer_ready", chat.id, detail=opening, last_turn_at=message.created_at, now=now
    )


# Words from which an answer's opening that does not read as English is taken for another
# language (``text_language`` names nine in ten English openings of a push's length).
_TELLS_LANGUAGE = 8


async def _question_of(session: AsyncSession, reply: Message) -> str:
    """The user's words the reply answers, without its picture and file markers; "" when the
    line before it is not theirs or holds no words."""
    before = await conversation_history.messages_before(session, reply.chat_id, reply, limit=1)
    if not before or before[-1].role != "user":
        return ""
    return without_attachment_refs(before[-1].content or "").strip()


async def answer_ready_pushes(
    session: AsyncSession, redis: Redis, *, now: datetime
) -> AnswerReadyBatch:
    """The pushes the unseen replies a minute old owe: one a user a minute; another of
    theirs due in the same minute (two held through quiet hours) waits for the next."""
    batch = AnswerReadyBatch()
    pushed: set[UUID] = set()
    for raw in await unseen_replies_due(redis, now=now, wait_seconds=ANSWER_READY_WAIT_SECONDS):
        try:
            message_id = UUID(raw)
        except ValueError:
            batch.settled.append(raw)
            continue
        message = await conversation_history.message_by_id(session, message_id)
        if message is not None and message.user_id in pushed:
            batch.deferred[raw] = now.timestamp() + 60 - ANSWER_READY_WAIT_SECONDS
            continue
        owed = await _answer_ready_for(session, redis, message, now)
        if isinstance(owed, datetime):
            # Due again once that hour comes, as if noted a minute before it.
            batch.deferred[raw] = owed.timestamp() - ANSWER_READY_WAIT_SECONDS
        elif isinstance(owed, EngagementPush):
            pushed.add(owed.user_id)
            batch.pushes.append(replace(owed, entry=raw))
        else:
            batch.settled.append(raw)
    return batch


async def _is_last_reply(session: AsyncSession, chat_id: UUID, message_id: UUID) -> bool:
    newest = await conversation_history.recent_messages(session, chat_id, limit=1)
    return bool(newest) and newest[-1].id == message_id and newest[-1].role == "assistant"


async def _nudge_options(
    session: AsyncSession, redis: Redis, user: User, *, now: datetime
) -> list[Nudge]:
    """Every nudge the user's data offers: their course (memory on), the last reply's
    follow-up question, and the last chat."""
    options: list[Nudge] = []
    if memory_switch_on(user):
        course = await courses.latest_course(session, user.id, since=now - COURSE_IN_PROGRESS)
        if course is not None:
            options.append(Nudge("lesson", course.chat_id, course.subject, course.lesson + 1))
    chat = await conversation_history.latest_chat(session, user.id)
    if chat is None:
        return options
    follow = await latest_follow_up(redis, user.id)
    if (
        follow is not None
        and follow.chat_id == chat.id
        and await _is_last_reply(session, chat.id, follow.message_id)
    ):
        options.append(Nudge("follow_up", chat.id, follow.question))
    options.append(Nudge("pick_up", chat.id, chat.title))
    return options


async def _nudge_for(
    session: AsyncSession, redis: Redis, user: User, last_turn_at: datetime, *, now: datetime
) -> EngagementPush | None:
    history = PushHistory.of(user)
    if not may_nudge(user, history, last_turn_at=last_turn_at, now=now):
        return None
    options = await _nudge_options(session, redis, user, now=now)
    nudge = pick_nudge(options, idle=now - last_turn_at, history=history, last_turn_at=last_turn_at)
    if nudge is None:
        return None
    return _push(
        user,
        nudge.kind,
        nudge.chat_id,
        detail=nudge.detail,
        last_turn_at=last_turn_at,
        now=now,
        lesson=nudge.lesson,
        question=nudge.detail if nudge.kind == "follow_up" else None,
    )


async def nudge_page(
    session: AsyncSession,
    redis: Redis,
    *,
    now: datetime,
    after: UUID | None,
    limit: int = NUDGE_PAGE_ROWS,
) -> tuple[list[EngagementPush], UUID | None]:
    """The nudges one page of quiet users gets, and the id the next page starts after
    (None when this page was the last)."""
    rows = await nudge_candidates(session, now=now, after=after, limit=limit)
    pushes = [
        push
        for user, last_turn_at in rows
        if (push := await _nudge_for(session, redis, user, last_turn_at, now=now)) is not None
    ]
    return pushes, (rows[-1][0].id if len(rows) >= limit else None)


def messages_for(
    pushes: Iterable[EngagementPush], tokens: Iterable[PushToken]
) -> list[tuple[OutboundPush, EngagementPush]]:
    """Each push's message to each of its user's devices."""
    by_user: dict[UUID, list[PushToken]] = {}
    for token in tokens:
        by_user.setdefault(token.user_id, []).append(token)
    out: list[tuple[OutboundPush, EngagementPush]] = []
    for push in pushes:
        messages: list[OutboundPush] = []
        append_outbound(
            messages,
            by_user.get(push.user_id, []),
            title=push.title,
            body=push.body,
            data=dict(push.data),
            ttl_seconds=ENGAGEMENT_TTL_SECONDS,
            priority=ENGAGEMENT_PRIORITY,
        )
        out.extend((message, push) for message in messages)
    return out


async def record_sent(session: AsyncSession, pushes: Iterable[EngagementPush]) -> int:
    """Keep each delivered push's history on its user's row; no commit. How many."""
    count = 0
    for push in {push.user_id: push for push in pushes}.values():
        await record_push(session, push.user_id, push.history)
        count += 1
    return count
